"""Alerts on weekly bars, FX pairs and managed funds. Reuses the controllable-clock environment of test_alerts."""
import pytest
from app.services.alerts import AlertError
from app.services.investments import ImportRow, create_investment

from tests.integration.test_alerts import ABOVE_ZERO, MON, WED, Env, utc

FRI_NEXT = utc(2026, 12, 4)                     # NZ late evening: the week of 30 Nov is complete
CROSS_ABOVE_ONE = {"left": {"series": "close"}, "op": "crosses_above", "right": {"value": 1.0}}


@pytest.fixture
async def env():
    return Env()


# ------------------------------------------------------------------------------------------------ weekly bars
async def test_a_weekly_rule_waits_for_the_week_to_finish(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO, timeframe="W")          # true on every bar, so only completeness holds it back
    env.advance(WED)                                                         # the week of 30 Nov is only half over
    s = await env.svc.evaluate_all()
    assert s.events_fired == 0 and env.events() == []
    env.advance(FRI_NEXT)
    s = await env.svc.evaluate_all()
    assert s.events_fired == 1
    ev = env.events()[0]
    assert ev["bar_timestamp"] == "2026-11-30" and "the week of 2026-11-30" in ev["message"]
    assert ev["source_timestamp"]                                            # the data source's own time for that week's last day
    assert (await env.svc.evaluate_all()).events_fired == 0                  # and never twice
    assert env.svc.list_rules(env.alice)[0]["description"].endswith("(weekly bars)")
    assert env.svc.list_rules(env.alice)[0]["timeframe"] == "W"


async def test_a_weekly_rule_does_not_back_fire_on_the_week_it_was_created_in(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO, timeframe="W")          # created Friday 27 Nov
    env.advance(MON)
    await env.svc.evaluate_all()
    assert env.events() == []                                                # the week of 23 Nov began before the rule existed


async def test_weekly_and_daily_rules_on_one_instrument_are_independent(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO, timeframe="D")
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO, timeframe="W")
    env.advance(WED)
    await env.svc.evaluate_all()
    assert [e["bar_timestamp"] for e in env.events()] == ["2026-12-02", "2026-12-01", "2026-11-30"]      # daily only: 3 new sessions
    env.advance(FRI_NEXT)
    await env.svc.evaluate_all()
    assert sum(1 for e in env.events() if "week of" in e["message"]) == 1


async def test_weekly_preview_uses_completed_weeks_only(env):
    inv = await env.add()
    env.advance(WED)
    out = env.svc.preview(inv, ABOVE_ZERO, 10, "W")
    assert out["description"].endswith("(weekly bars)") and out["last_bar"] == "2026-11-23"    # the forming week is excluded
    assert all("the week of" in f["message"] for f in out["fires"]) and out["fires"]
    with pytest.raises(AlertError, match="timeframe"):
        env.svc.preview(inv, ABOVE_ZERO, 10, "X")


# ------------------------------------------------------------------------------------------------ FX
async def test_an_fx_pair_can_have_alerts(env):
    fx = await env.add("NZDUSD", "NZDUSD.FOREX", None, "USD", type_="FX")
    env.svc.create_rule(env.alice, fx, ABOVE_ZERO)
    env.advance(MON)
    s = await env.svc.evaluate_all()
    assert s.events_fired == 1 and env.events()[0]["ticker"] == "NZDUSD"
    assert env.svc.list_rules(env.alice)[0]["status"] == "ok"


# ------------------------------------------------------------------------------------------------ managed funds
class FundEnv:
    def __init__(self, env):
        self.env = env
        self.fund = create_investment(env.conn, ImportRow("Harbour NZ Index Shares Fund", "FUND", "NZD", "HNZI"), approved_status="approved")

    def nav(self, valuation_date, nav, status="ok", source="Harbour"):
        self.env.conn.execute(
            "INSERT INTO fund_nav(investment_id, valuation_date, nav, source, source_document, quality_status) VALUES (?,?,?,?,?,?)",
            (self.fund, valuation_date, nav, source, "unit-prices.pdf", status))

    def policy(self, cadence, days):
        self.env.conn.execute("INSERT OR REPLACE INTO fund_policy(investment_id, expected_cadence, stale_after_days) VALUES (?,?,?)",
                              (self.fund, cadence, days))


@pytest.fixture
def fund(env):
    return FundEnv(env)


async def test_a_fund_alert_fires_on_a_new_nav_crossing_a_level(env, fund):
    fund.nav("2026-11-20", 0.98)
    fund.nav("2026-11-24", 0.99)
    env.svc.create_rule(env.alice, fund.fund, CROSS_ABOVE_ONE)
    assert env.svc.list_rules(env.alice)[0]["armed_from"] == "2026-11-24"     # armed from the latest NAV, not from history
    fund.nav("2026-11-26", 1.02)                                             # a new NAV arrives (an import)
    s = await env.svc.evaluate_all()
    assert s.events_fired == 1 and env.provider.bar_calls == []              # no price feed is asked about a fund
    ev = env.events()[0]
    assert ev["bar_timestamp"] == "2026-11-26" and ev["value"] == 1.02 and ev["source_timestamp"] == "2026-11-26"
    assert ev["ticker"] == "HNZI"
    assert (await env.svc.evaluate_all()).events_fired == 0


async def test_a_fund_alert_stays_silent_when_the_nav_is_stale_by_that_funds_own_limit(env, fund):
    fund.nav("2026-11-20", 0.98)
    fund.nav("2026-11-24", 0.99)
    env.svc.create_rule(env.alice, fund.fund, CROSS_ABOVE_ONE)
    fund.nav("2026-11-26", 1.02)
    env.advance(utc(2026, 12, 12))                                           # 16 days later: far past a daily fund's 4-day limit
    s = await env.svc.evaluate_all()
    rule = env.svc.list_rules(env.alice)[0]
    assert s.events_fired == 0 and rule["status"] == "skipped_stale"
    assert "this fund's limit is 4 days" in rule["status_detail"]
    fund.policy("monthly", 40)                                               # the same data is fine for a monthly fund
    assert (await env.svc.evaluate_all()).events_fired == 1


async def test_a_fund_alert_never_fires_across_a_gap_longer_than_the_funds_cadence(env, fund):
    fund.nav("2026-10-20", 0.99)
    env.svc.create_rule(env.alice, fund.fund, CROSS_ABOVE_ONE)
    fund.nav("2026-11-26", 1.02)                                             # 37 days after the previous NAV: a daily fund is missing data
    s = await env.svc.evaluate_all()
    assert s.events_fired == 0 and s.skipped_bars["gap"] == 1
    assert env.events() == []


async def test_a_suspect_nav_is_never_used(env, fund):
    fund.nav("2026-11-24", 0.99)
    env.svc.create_rule(env.alice, fund.fund, CROSS_ABOVE_ONE)
    fund.nav("2026-11-26", 1.02, status="suspect")
    assert (await env.svc.evaluate_all()).events_fired == 0


async def test_a_fund_without_navs_reports_no_data(env, fund):
    env.svc.create_rule(env.alice, fund.fund, ABOVE_ZERO)
    s = await env.svc.evaluate_all()
    assert s.events_fired == 0 and env.svc.list_rules(env.alice)[0]["status"] == "skipped_no_data"


async def test_funds_only_accept_nav_based_series_and_no_weekly_bars(env, fund):
    for series in ("open", "high", "low", "volume", "atr"):
        with pytest.raises(AlertError, match="only has NAVs"):
            env.svc.create_rule(env.alice, fund.fund, {"left": {"series": series}, "op": "is_above", "right": {"value": 1}})
    with pytest.raises(AlertError, match="weekly bars do not apply"):
        env.svc.create_rule(env.alice, fund.fund, ABOVE_ZERO, timeframe="W")
    for series in ("sma", "ema", "rsi"):
        env.svc.create_rule(env.alice, fund.fund, {"left": {"series": series}, "op": "is_above", "right": {"value": 1}})
    rid = env.svc.list_rules(env.alice)[0]["id"]
    with pytest.raises(AlertError, match="only has NAVs"):                   # editing into a bad rule is refused too
        env.svc.update_rule(env.alice, rid, condition={"left": {"series": "volume"}, "op": "is_above", "right": {"value": 1}})


async def test_fund_preview_shows_when_it_would_have_fired(env, fund):
    for d, v in [("2026-11-10", 0.97), ("2026-11-13", 0.99), ("2026-11-17", 1.01), ("2026-11-20", 0.98), ("2026-11-24", 1.03)]:
        fund.nav(d, v)
    out = env.svc.preview(fund.fund, CROSS_ABOVE_ONE, 10)
    assert [f["bar"] for f in out["fires"]] == ["2026-11-17", "2026-11-24"] and out["stale"] is False
    with pytest.raises(AlertError, match="only has NAVs"):
        env.svc.preview(fund.fund, {"left": {"series": "volume"}, "op": "is_above", "right": {"value": 1}})
