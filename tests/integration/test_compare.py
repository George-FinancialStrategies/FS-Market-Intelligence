import itertools
from datetime import date, timedelta

import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.funds import import_navs, set_fund_policy
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from fastapi.testclient import TestClient

TODAY = date.today()
YEAR_AGO = TODAY - timedelta(days=365)


@pytest.fixture
def env():
    conn = connect(":memory:")
    migrate(conn)
    ids = {}
    universe = [
        ("FPH", "Fisher & Paykel Healthcare", "SHARE", "XNZE", "NZD", "FPH.NZ"),
        ("CBA", "Commonwealth Bank", "SHARE", "XASX", "AUD", "CBA.AU"),
        ("NVDA", "NVIDIA", "SHARE", "XNAS", "USD", "NVDA.US"),
        ("VOO", "Vanguard S&P 500 ETF", "ETF", "ARCX", "USD", "VOO.US"),
    ]
    for tk, name, typ, mic, ccy, sym in universe:
        ids[tk] = create_investment(conn, ImportRow(name, typ, ccy, tk, mic), approved_status="approved")
        set_provider_mapping(conn, ids[tk], "fixture", sym)
    for pair, ccy in (("NZDUSD", "USD"), ("NZDAUD", "AUD")):
        ids[pair] = create_investment(conn, ImportRow(pair, "FX", ccy, pair), approved_status="approved")
    app = create_app(Settings(scheduler_enabled=False, default_user="t"), FixtureProvider(), conn)
    with TestClient(app) as c:
        c.ids, c.conn = ids, conn
        yield c


def post(c, tickers, **kw):
    body = {"investment_ids": [c.ids[t] for t in tickers], "start": YEAR_AGO.isoformat(),
            "end": TODAY.isoformat(), **kw}
    return c.post("/api/compare", json=body)


def test_all_series_start_at_exactly_100_and_table_is_complete(env):
    j = post(env, ["FPH", "CBA", "VOO"]).json()
    assert j["window"]["base_date"] >= YEAR_AGO.isoformat()
    base_idx = j["dates"].index(j["window"]["base_date"])
    assert [s["values"][base_idx] for s in j["series"]] == [100.0, 100.0, 100.0]
    row = j["table"][0]
    for k in ("price_return", "total_return", "annualised_return", "volatility", "max_drawdown",
              "base_date", "end_date", "observations", "flags"):
        assert k in row
    assert row["max_drawdown"] <= 0 and row["volatility"] > 0
    assert all(m["provenance"]["licence_class"] == "fixture" for m in j["meta"])


def test_series_show_none_not_carry_forward_on_other_calendars(env):
    j = post(env, ["FPH", "VOO"]).json()    # NZX and NYSE have different holidays
    fph, voo = j["series"][0]["values"], j["series"][1]["values"]
    # Every union date where one market was closed is None for that market, never a repeated value.
    assert any(f is None for f in fph) or any(v is None for v in voo)
    for series in (fph, voo):
        runs = [(a, b) for a, b in itertools.pairwise(series) if a is not None and a == b]
        assert not runs, "a value was carried forward into the next date"


def test_total_return_exceeds_price_return_for_a_dividend_payer(env):
    row = post(env, ["FPH"]).json()["table"][0]
    assert row["total_return"] > row["price_return"]


def test_nzd_price_return_is_compounded_not_added(env):
    j = post(env, ["VOO"], currency="NZD", basis="price").json()
    row = j["table"][0]
    b, e = row["base_date"], row["end_date"]
    fx = {r["date"]: r["rate"] for r in env.conn.execute(
        "SELECT date, rate FROM fx_rate WHERE base='NZD' AND quote='USD'")}
    bars = {r["timestamp"]: r["close"] for r in env.conn.execute(
        "SELECT timestamp, close FROM price_observation")}
    r_local = bars[e] / bars[b] - 1
    r_fx = (1 / fx[e]) / (1 / fx[b]) - 1            # USD measured in NZD
    assert row["price_return"] == pytest.approx((1 + r_local) * (1 + r_fx) - 1, abs=1e-9)
    assert row["price_return"] != pytest.approx(r_local + r_fx, abs=1e-6)
    assert j["meta"][0]["fx"] == "NZD/USD" and j["currency"] == "NZD"


def test_nzd_view_without_fx_pair_is_a_clear_error(env):
    env.conn.execute("DELETE FROM investment WHERE type='FX'")
    r = post(env, ["VOO"], currency="NZD")
    assert r.status_code == 422 and "NZD/USD" in r.json()["detail"]


def test_split_is_adjusted_and_crosschecks_against_provider(env):
    r = env.post("/api/compare", json={"investment_ids": [env.ids["NVDA"]], "start": "2024-05-01",
                                       "end": "2024-07-31", "basis": "price"})
    row = r.json()["table"][0]
    assert row["price_return"] > -0.5, "raw 10:1 split drop leaked into the return"
    flags = row["flags"]
    assert "adjusted_close_mismatch" not in flags and not any("split_already" in f for f in flags)
    assert row["max_drawdown"] > -0.5


def test_stale_series_limits_the_window_and_is_reported(env):
    post(env, ["FPH", "CBA"])                                       # ingest both
    cutoff = (TODAY - timedelta(days=20)).isoformat()
    env.conn.execute("DELETE FROM price_observation WHERE investment_id=? AND timestamp>?",
                     (env.ids["CBA"], cutoff))
    j = post(env, ["FPH", "CBA"], refresh=False).json()
    assert j["window"]["end_date"] <= cutoff
    assert any("stale" in w.lower() for w in j["warnings"])
    assert any("Window ends" in w for w in j["warnings"])
    cba = next(m for m in j["meta"] if m["investment_id"] == env.ids["CBA"])
    assert cba["freshness"]["is_stale"]


def test_fund_compared_without_fabricating_navs(env):
    fund = create_investment(env.conn, ImportRow("Harbour NZ Index Shares Fund", "FUND", "NZD", "HNZI"),
                             approved_status="approved")
    set_fund_policy(env.conn, fund, "weekly")
    fridays = [d for d in (YEAR_AGO + timedelta(days=i) for i in range(366)) if d.weekday() == 4]
    rows = [f"HNZI,{d},{1 + i * 0.001:.4f},Harbour,units.csv" for i, d in enumerate(fridays)]
    csv = "fund,valuation_date,nav,source,source_document\n" + "\n".join(rows)
    assert import_navs(env.conn, "n.csv", csv.encode()).ok
    j = env.post("/api/compare", json={"investment_ids": [env.ids["FPH"], fund],
                                       "start": YEAR_AGO.isoformat(), "end": TODAY.isoformat()}).json()
    nav_vals = j["series"][1]["values"]
    present = [d for d, v in zip(j["dates"], nav_vals, strict=True) if v is not None]
    assert set(present) <= {str(d) for d in fridays}                # only real valuation dates
    fund_row = j["table"][1]
    assert "fund_nav" in fund_row["flags"]
    assert 40 < fund_row["observations"] < 60                      # weekly, not daily-filled
    assert j["meta"][1]["provenance"]["source"] == "Harbour"


def test_validation_errors(env):
    assert post(env, ["FPH", "FPH"]).status_code == 422
    assert env.post("/api/compare", json={"investment_ids": ["nope"]}).status_code == 422
    assert post(env, ["NZDUSD"]).status_code == 422           # FX is a rate, not an investment
    assert post(env, ["FPH"], basis="weird").status_code == 422
    assert env.post("/api/compare", json={"investment_ids": []}).status_code == 422


def test_metrics_endpoint(env):
    j = env.get(f"/api/investments/{env.ids['FPH']}/metrics").json()
    assert j["metrics"]["total_return"] is not None and j["window"]["base_date"]


def test_compare_rows_carry_type_and_tradingview_link_and_funds_have_none(env):
    from app.services.funds import import_navs
    fund = create_investment(env.conn, ImportRow("Harbour NZ Index Shares Fund", "FUND", "NZD", "HNZI"),
                             approved_status="approved")
    fridays = [d for d in (YEAR_AGO + timedelta(days=i) for i in range(366)) if d.weekday() == 4]
    rows_csv = [f"HNZI,{d},{1 + i * 0.001:.4f},Harbour,units.csv" for i, d in enumerate(fridays)]
    csv = "\n".join(["fund,valuation_date,nav,source,source_document", *rows_csv])
    import_navs(env.conn, "n.csv", csv.encode())
    j = env.post("/api/compare", json={"investment_ids": [env.ids["FPH"], env.ids["VOO"], fund],
                                       "start": YEAR_AGO.isoformat(), "end": TODAY.isoformat()}).json()
    rows = {r["ticker"]: r for r in j["table"]}
    assert rows["FPH"]["tradingview_url"].endswith("NZX%3AFPH") and rows["FPH"]["type"] == "SHARE"
    assert rows["VOO"]["tradingview_url"].endswith("AMEX%3AVOO") and rows["VOO"]["type"] == "ETF"
    assert rows["HNZI"]["tradingview_url"] is None and rows["HNZI"]["type"] == "FUND"


def test_series_report_genuine_gaps_but_not_market_holidays(env):
    post(env, ["FPH", "VOO"])                                       # ingest both (different holiday calendars)
    dates = [r[0] for r in env.conn.execute(
        "SELECT timestamp FROM price_observation WHERE investment_id=? ORDER BY timestamp", (env.ids["FPH"],))]
    mid = dates[len(dates) // 2: len(dates) // 2 + 2]
    env.conn.execute("DELETE FROM price_observation WHERE investment_id=? AND timestamp IN (?,?)", (env.ids["FPH"], *mid))
    j = post(env, ["FPH", "VOO"], refresh=False).json()
    by = {s["investment_id"]: s for s in j["series"]}
    assert set(by[env.ids["FPH"]]["gap_dates"]) == set(mid)         # a real missing session is listed
    assert by[env.ids["VOO"]]["gap_dates"] == []                    # NYSE holidays are not gaps
    assert any(v is None for v in by[env.ids["VOO"]]["values"])      # but the values still have no entry on NZX-only days


def test_dates_dropped_for_missing_fx_are_listed_as_gaps(env):
    post(env, ["CBA"], currency="NZD")                               # ingests CBA and NZD/AUD
    fx_dates = [r[0] for r in env.conn.execute("SELECT date FROM fx_rate WHERE base='NZD' AND quote='AUD' ORDER BY date")]
    victim = fx_dates[-40]
    env.conn.execute("DELETE FROM fx_rate WHERE base='NZD' AND quote='AUD' AND date=?", (victim,))
    j = post(env, ["CBA"], currency="NZD", refresh=False).json()
    assert victim in j["series"][0]["gap_dates"]
    assert any("dropped" in w for w in j["warnings"])
