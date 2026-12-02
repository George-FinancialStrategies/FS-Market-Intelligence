"""Contract tests: EODHD adapter against a docs-derived fixture via a mocked transport."""
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.providers.base import AuthError, NotFound, ProviderDisabled, RateLimited, TransientError
from app.providers.eodhd import EodhdProvider, parse_split
from app.providers.models import BarInterval, Flag, LicenceClass, ProviderInstrument

FX = json.loads((Path(__file__).parent / "fixtures" / "eodhd_docs_sample.json").read_text())
INST = ProviderInstrument("eodhd", "AAPL.US", currency="USD", venue_mic="XNAS")
seen: list[httpx.Request] = []


def make(handler) -> EodhdProvider:
    def wrapped(req):
        seen.append(req)
        return handler(req)

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    return EodhdProvider(api_key="SECRET123", client=client, enabled=True)


def routes(req: httpx.Request) -> httpx.Response:
    p = req.url.path
    if p.startswith("/api/eod/"):
        return httpx.Response(200, json=FX["eod"])
    if p.startswith("/api/div/"):
        return httpx.Response(200, json=FX["div"])
    if p.startswith("/api/splits/"):
        return httpx.Response(200, json=FX["splits"])
    if p.startswith("/api/search/"):
        return httpx.Response(200, json=FX["search"])
    if p.startswith("/api/real-time/"):
        return httpx.Response(200, json=FX["real_time"])
    return httpx.Response(404)


async def test_bars_shape_and_provenance():
    s = await make(routes).get_bars(INST, BarInterval.D1, date(2024, 1, 2), date(2024, 1, 5))
    assert [b.close for b in s.bars] == [297.04, 294.2]
    assert s.bars[0].adjusted_close == 277.9465 and s.bars[0].volume == 4458400
    p = s.provenance
    assert (p.source, p.is_adjusted, p.is_delayed) == ("eodhd", True, True)
    assert p.licence_class is LicenceClass.UNCONFIRMED and p.retrieved_at and p.source_timestamp
    q = seen[-1].url.params
    assert q["from"] == "2024-01-02" and q["to"] == "2024-01-05" and q["fmt"] == "json"


async def test_missing_adjusted_close_is_flagged():
    rows = [{"date": "2024-01-02", "open": 1, "high": 2, "low": 1, "close": 1.5, "volume": 0}]
    s = await make(lambda r: httpx.Response(200, json=rows)).get_bars(
        INST, BarInterval.D1, date(2024, 1, 2), date(2024, 1, 2))
    assert {Flag.NO_ADJUSTED_CLOSE, Flag.ZERO_VOLUME} <= set(s.bars[0].quality_flags)


async def test_weekly_is_derived_locally_from_daily():
    s = await make(routes).get_bars(INST, BarInterval.W1, date(2024, 1, 2), date(2024, 1, 5))
    assert len(s.bars) == 1 and s.bars[0].close == 294.2
    assert Flag.DERIVED in s.provenance.quality_flags
    assert seen[-1].url.params["period"] == "d"


async def test_corporate_actions():
    acts = await make(routes).get_corporate_actions(INST, date(2020, 1, 1), date(2024, 12, 31))
    assert [(a.action_type, a.ex_date) for a in acts] == [("SPLIT", date(2020, 8, 31)),
                                                          ("DIVIDEND", date(2024, 2, 29))]
    assert acts[0].ratio == 4.0 and acts[1].amount == 1.67 and acts[1].currency == "USD"


def test_split_parsing():
    assert parse_split("2.000000/1.000000") == 2.0
    assert parse_split("1.000000/10.000000") == 0.1   # reverse split


async def test_search_and_quote():
    prov = make(routes)
    res = await prov.search("apple")
    assert res[0].symbol == "AAPL.US" and res[0].isin == "US0378331005" and res[0].type == "SHARE"
    quote = await prov.get_quote(INST)
    assert quote.price == 230.5 and quote.provenance.source_timestamp.year >= 2026
    assert Flag.DELAYED in quote.provenance.quality_flags


@pytest.mark.parametrize("status,exc", [(401, AuthError), (403, AuthError), (402, RateLimited),
                                        (429, RateLimited), (404, NotFound), (503, TransientError)])
async def test_error_mapping(status, exc):
    with pytest.raises(exc):
        await make(lambda r: httpx.Response(status)).get_bars(
            INST, BarInterval.D1, date(2024, 1, 1), date(2024, 1, 2))


async def test_retry_after_is_exposed():
    with pytest.raises(RateLimited) as e:
        await make(lambda r: httpx.Response(429, headers={"Retry-After": "7"})).get_quote(INST)
    assert e.value.retry_after == 7.0


async def test_disabled_by_default_and_key_never_leaks():
    with pytest.raises(ProviderDisabled):
        await EodhdProvider(api_key="x", enabled=False).get_quote(INST)

    def boom(req):
        raise httpx.ConnectError("failed", request=req)

    with pytest.raises(TransientError) as e:
        await make(boom).get_quote(INST)
    assert "SECRET123" not in str(e.value)
