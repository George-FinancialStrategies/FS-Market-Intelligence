import json
from datetime import UTC, date, datetime

import pytest
from app.analytics import indicators as ind
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.providers.models import BarInterval
from app.services.indicators import IndicatorService, parse_spec
from app.services.ingestion import IngestionService
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from fastapi.testclient import TestClient

FRI = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)    # NZ Fri 23:00, week complete
WED = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)     # NZ Wed 23:00, week and month still open
SPECS = [parse_spec(t) for t in ("sma:20", "ema:20", "rsi:14", "macd", "bbands:20,2", "atr:14", "volume")]


class Env:
    def __init__(self, now=FRI):
        self.conn = connect(":memory:")
        migrate(self.conn)
        self.now = now
        self.provider = FixtureProvider(now=now)
        self.ing = IngestionService(self.conn, self.provider, clock=lambda: self.now)
        self.svc = IndicatorService(self.conn, engine=ind.PurePythonEngine(), clock=lambda: self.now)

    async def add(self, ticker="FPH", sym="FPH.NZ", mic="XNZE", ccy="NZD", start=date(2024, 1, 2)):
        i = create_investment(self.conn, ImportRow(ticker, "SHARE", ccy, ticker, mic), approved_status="approved")
        set_provider_mapping(self.conn, i, "fixture", sym)
        await self.ing.ensure_bars(i, start)
        return i

    def run(self, inv, interval=BarInterval.D1, specs=SPECS, **kw):
        return self.svc.compute(inv, interval, specs, "fixture", **kw)


@pytest.fixture
async def env():
    return Env()


def by_key(res):
    return {i["key"]: i for i in res["indicators"]}


async def test_all_indicators_computed_with_expected_shape(env):
    inv = await env.add()
    res = env.run(inv)
    k = by_key(res)
    assert set(k) == {"sma_20", "ema_20", "rsi_14", "macd_12_26_9", "bbands_20_2", "atr_14", "volume_20"}
    assert [ln["name"] for ln in k["macd_12_26_9"]["lines"]] == ["macd", "signal", "histogram"]
    assert [ln["name"] for ln in k["bbands_20_2"]["lines"]] == ["upper", "middle", "lower"]
    assert k["rsi_14"]["levels"] == [30, 70] and k["sma_20"]["pane"] == "price" and k["rsi_14"]["pane"] == "separate"
    rsi = [p["value"] for p in k["rsi_14"]["lines"][0]["points"]]
    assert rsi and all(0 <= v <= 100 for v in rsi)
    n = res["bars"]
    assert len(k["sma_20"]["lines"][0]["points"]) == n - 19          # warm-up points are omitted
    vol = k["volume_20"]["lines"][0]["points"]
    assert vol and {"time", "value", "up"} <= set(vol[0])
    assert res["provenance"]["licence_class"] == "fixture" and res["engine"] == "pure"


async def test_second_request_is_served_from_cache(env):
    inv = await env.add()
    env.run(inv)
    assert env.svc.computations == len(SPECS)
    res = env.run(inv)
    assert env.svc.computations == len(SPECS) and all(i["cached"] for i in res["indicators"])
    assert env.conn.execute("SELECT COUNT(*) FROM indicator_cache").fetchone()[0] == len(SPECS)
    row = env.conn.execute("SELECT * FROM indicator_cache LIMIT 1").fetchone()
    assert row["data_fingerprint"] and row["engine"] == "pure" and row["bar_count"] > 0


async def test_different_params_are_cached_separately(env):
    inv = await env.add()
    env.run(inv, specs=[parse_spec("sma:20")])
    env.run(inv, specs=[parse_spec("sma:50")])
    assert env.svc.computations == 2
    env.run(inv, specs=[parse_spec("sma:20"), parse_spec("sma:50")])
    assert env.svc.computations == 2


async def test_revised_bar_invalidates_the_cache(env):
    inv = await env.add()
    before = env.run(inv, specs=[parse_spec("sma:5")])["indicators"][0]["lines"][0]["points"][-1]["value"]
    env.conn.execute("UPDATE price_observation SET close=close*1.5 WHERE investment_id=? AND timestamp="
                     "(SELECT MAX(timestamp) FROM price_observation)", (inv,))
    res = env.run(inv, specs=[parse_spec("sma:5")])
    assert env.svc.computations == 2 and not res["indicators"][0]["cached"]
    assert res["indicators"][0]["lines"][0]["points"][-1]["value"] > before


async def test_new_bar_invalidates_the_cache(env):
    inv = await env.add()
    last = env.conn.execute("SELECT * FROM price_observation WHERE investment_id=? ORDER BY timestamp DESC LIMIT 1",
                            (inv,)).fetchone()
    env.conn.execute("DELETE FROM price_observation WHERE investment_id=? AND timestamp=?", (inv, last["timestamp"]))
    a = env.run(inv, specs=[parse_spec("ema:10")])
    cols = list(last.keys())
    env.conn.execute(f"INSERT INTO price_observation({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                     tuple(last[c] for c in cols))
    b = env.run(inv, specs=[parse_spec("ema:10")])
    assert env.svc.computations == 2
    assert b["bars"] == a["bars"] + 1 and b["last_bar"] == last["timestamp"]


async def test_values_do_not_depend_on_the_requested_window(env):
    inv = await env.add()
    full = env.run(inv, specs=[parse_spec("rsi:14"), parse_spec("macd")])
    cut = env.run(inv, specs=[parse_spec("rsi:14"), parse_spec("macd")], start=date(2026, 9, 1), end=date(2026, 10, 30))
    for a, b in zip(full["indicators"], cut["indicators"], strict=True):
        fa = {p["time"]: p["value"] for ln in a["lines"] for p in ln["points"] if ln["name"] == a["lines"][0]["name"]}
        fb = {p["time"]: p["value"] for p in b["lines"][0]["points"]}
        assert fb and all(t in fa and fa[t] == v for t, v in fb.items())
        assert min(fb) >= "2026-09-01" and max(fb) <= "2026-10-30"      # slicing, not recomputing a short series


async def test_split_does_not_create_a_spurious_crash():
    e = Env(datetime(2024, 7, 31, 12, 0, tzinfo=UTC))
    inv = await e.add("NVDA", "NVDA.US", "XNAS", "USD", date(2024, 1, 2))
    res = e.run(inv, specs=[parse_spec("sma:5"), parse_spec("atr:14"), parse_spec("volume:5")])
    k = by_key(res)
    sma = {p["time"]: p["value"] for p in k["sma_5"]["lines"][0]["points"]}
    assert max(abs(sma[b] / sma[a] - 1) for a, b in zip(sorted(sma), sorted(sma)[1:], strict=False)) < 0.2, \
        "raw 10:1 split leaked into the SMA"
    atr = [p["value"] for p in k["atr_14"]["lines"][0]["points"]]
    assert max(atr) < 3 * sorted(atr)[len(atr) // 2]                     # no ATR spike at the split
    assert res["adjustments"]["flags"] == [] and res["adjustments"]["splits"].startswith("applied")
    vol = {p["time"]: p["value"] for p in k["volume_5"]["lines"][0]["points"]}
    assert 0.2 < vol["2024-06-10"] / vol["2024-06-07"] < 5                # volume restated to the same share basis


async def test_weekly_and_monthly_are_derived_and_partial_bar_is_flagged():
    fri = Env(FRI)
    inv = await fri.add()
    d = fri.run(inv, BarInterval.D1, [parse_spec("sma:5")])
    w = fri.run(inv, BarInterval.W1, [parse_spec("sma:5")])
    m = fri.run(inv, BarInterval.M1, [parse_spec("sma:5")])
    assert w["bars"] < d["bars"] / 4 and m["bars"] < w["bars"] / 3
    assert not w["partial_last_bar"] and m["partial_last_bar"]            # Fri 27 Nov: week done, month not
    assert fri.conn.execute("SELECT COUNT(*) FROM price_observation WHERE interval<>'1d'").fetchone()[0] == 0
    wed = Env(WED)
    inv2 = await wed.add()
    res = wed.run(inv2, BarInterval.W1, [parse_spec("sma:5")])
    assert res["partial_last_bar"] and any("still forming" in x for x in res["warnings"])


async def test_gaps_and_staleness_are_reported_not_hidden(env):
    inv = await env.add()
    env.conn.execute("DELETE FROM price_observation WHERE timestamp IN ('2026-09-02','2026-09-03')")
    res = env.run(inv, specs=[parse_spec("sma:5")])
    assert res["gaps"] == 2 and any("no stored bar" in w for w in res["warnings"])
    assert not res["freshness"]["is_stale"]
    env.now = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)           # a session later, nothing fetched
    res2 = env.run(inv, specs=[parse_spec("sma:5")])
    assert res2["freshness"]["is_stale"] and any("stale" in w.lower() for w in res2["warnings"])
    assert res2["last_bar"] == "2026-11-27"                              # nothing invented after the last bar


async def test_missing_ohlc_and_volume_degrade_gracefully(env):
    inv = await env.add()
    env.conn.execute("UPDATE price_observation SET high=NULL WHERE timestamp='2026-10-01'")
    env.conn.execute("UPDATE price_observation SET volume=0")
    k = by_key(env.run(inv, specs=[parse_spec("atr:14"), parse_spec("sma:5"), parse_spec("volume")]))
    assert k["atr_14"]["status"] == "unavailable" and "high/low" in k["atr_14"]["note"] and not k["atr_14"]["lines"]
    assert k["volume_20"]["status"] == "unavailable" and "volume" in k["volume_20"]["note"]
    assert k["sma_5"]["status"] == "ok" and k["sma_5"]["lines"][0]["points"]


async def test_short_history_warns(env):
    inv = await env.add(start=date(2026, 11, 16))
    res = env.run(inv, specs=[parse_spec("sma:200")])
    assert any("Not enough history" in w for w in res["warnings"])
    assert res["indicators"][0]["lines"][0]["points"] == []


async def test_pure_and_talib_give_the_same_service_output():
    if ind.get_engine("auto").name != "talib":
        pytest.skip("TA-Lib not installed")
    e = Env()
    inv = await e.add()
    a = e.run(inv)
    e.conn.execute("DELETE FROM indicator_cache")
    e.svc = IndicatorService(e.conn, engine=ind.TalibEngine(), clock=lambda: e.now)
    b = e.run(inv)
    assert b["engine"] == "talib"
    for x, y in zip(a["indicators"], b["indicators"], strict=True):
        for lx, ly in zip(x["lines"], y["lines"], strict=True):
            assert [p["time"] for p in lx["points"]] == [p["time"] for p in ly["points"]]
            assert all(abs(p["value"] - q["value"]) < 1e-7 for p, q in zip(lx["points"], ly["points"], strict=True))


@pytest.fixture
def client():
    conn = connect(":memory:")
    migrate(conn)
    inv = create_investment(conn, ImportRow("Fisher & Paykel Healthcare", "SHARE", "NZD", "FPH", "XNZE"),
                            approved_status="approved")
    set_provider_mapping(conn, inv, "fixture", "FPH.NZ")
    app = create_app(Settings(scheduler_enabled=False, default_user="t"), FixtureProvider(), conn)
    with TestClient(app) as c:
        c.inv, c.conn = inv, conn
        yield c


def test_api_indicators_endpoint(client):
    r = client.get(f"/api/investments/{client.inv}/indicators",
                   params=[("ind", "sma:50"), ("ind", "rsi:14"), ("ind", "macd:12,26,9"), ("ind", "bbands:20,2")])
    j = r.json()
    assert r.status_code == 200 and [i["key"] for i in j["indicators"]] == ["sma_50", "rsi_14", "macd_12_26_9",
                                                                           "bbands_20_2"]
    assert j["freshness"]["status"] == "fresh" and j["provenance"]["licence_class"] == "fixture"
    again = client.get(f"/api/investments/{client.inv}/indicators", params=[("ind", "sma:50")]).json()
    assert again["indicators"][0]["cached"] is True
    json.dumps(j)                                                           # NaN-free, serialisable


def test_api_defaults_and_errors(client):
    assert len(client.get(f"/api/investments/{client.inv}/indicators").json()["indicators"]) == 3
    assert client.get(f"/api/investments/{client.inv}/indicators", params={"ind": "magic"}).status_code == 422
    assert client.get(f"/api/investments/{client.inv}/indicators",
                      params=[("ind", "sma:20"), ("ind", "sma:20")]).status_code == 422
    assert client.get("/api/investments/nope/indicators").status_code == 404
    w = client.get(f"/api/investments/{client.inv}/indicators", params={"interval": "1w", "ind": "sma:10"}).json()
    assert w["interval"] == "1w" and w["bars"] > 100
