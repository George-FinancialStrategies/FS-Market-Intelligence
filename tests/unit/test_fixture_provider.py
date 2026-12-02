from datetime import date

import pytest

from app.providers.base import MarketDataProvider, NotFound
from app.providers.fixture import FixtureProvider
from app.providers.models import BarInterval, Flag, LicenceClass, ProviderMapping
from app.services import calendars

P = FixtureProvider(as_of=date(2026, 11, 27))


def test_implements_protocol():
    assert isinstance(P, MarketDataProvider)


async def test_every_response_is_labelled_fixture():
    inst = (await P.search("FPH"))[0]
    s = await P.get_bars(inst, BarInterval.D1, date(2026, 1, 1), date(2026, 11, 27))
    prov = s.provenance
    assert prov.licence_class is LicenceClass.FIXTURE and Flag.FIXTURE in prov.quality_flags
    assert prov.source == "fixture" and prov.retrieved_at and prov.source_timestamp


async def test_only_real_sessions_and_deterministic():
    inst = (await P.search("FPH"))[0]
    a = await P.get_bars(inst, BarInterval.D1, date(2026, 1, 1), date(2026, 11, 27))
    b = await P.get_bars(inst, BarInterval.D1, date(2026, 1, 1), date(2026, 11, 27))
    assert [x.close for x in a.bars] == [x.close for x in b.bars]
    assert all(calendars.is_session("XNZE", x.date) for x in a.bars)
    assert not any(x.date.weekday() >= 5 for x in a.bars)


async def test_split_is_visible_in_raw_close_but_not_adjusted():
    inst = (await P.search("NVDA"))[0]
    s = await P.get_bars(inst, BarInterval.D1, date(2024, 6, 5), date(2024, 6, 14))
    by = {b.date: b for b in s.bars}
    pre, post = by[date(2024, 6, 7)], by[date(2024, 6, 10)]
    assert pre.close / post.close > 5                                # raw price drops ~10x
    assert abs(pre.adjusted_close / post.adjusted_close - 1) < 0.2   # adjusted is continuous
    acts = await P.get_corporate_actions(inst, date(2024, 1, 1), date(2024, 12, 31))
    assert [a.ratio for a in acts if a.action_type == "SPLIT"] == [10.0]


async def test_ohlc_consistent():
    inst = (await P.search("CBA"))[0]
    for b in (await P.get_bars(inst, BarInterval.D1, date(2025, 1, 1), date(2026, 1, 1))).bars:
        assert b.low <= min(b.open, b.close) and max(b.open, b.close) <= b.high


async def test_weekly_monthly_derived():
    inst = (await P.search("VOO"))[0]
    d = await P.get_bars(inst, BarInterval.D1, date(2026, 9, 1), date(2026, 9, 30))
    m = await P.get_bars(inst, BarInterval.M1, date(2026, 9, 1), date(2026, 9, 30))
    assert len(m.bars) == 1 and m.bars[0].close == d.bars[-1].close
    assert m.bars[0].high == max(b.high for b in d.bars) and Flag.DERIVED in m.bars[0].quality_flags


async def test_fx_and_unknowns():
    fx = await P.get_fx("NZD", "USD", date(2026, 11, 20), date(2026, 11, 27))
    assert fx and all(0.3 < r.rate < 1.2 for r in fx)
    inv = await P.get_fx("USD", "NZD", date(2026, 11, 20), date(2026, 11, 27))
    assert inv[0].rate == pytest.approx(1 / fx[0].rate, rel=1e-3)
    with pytest.raises(NotFound):
        await P.resolve(ProviderMapping("fixture", "NOPE.XX"))
