"""Alert evaluation: staleness, gaps, dedupe, arming, catch-up, privacy. Uses a controllable clock."""
from datetime import UTC, date, datetime

import pytest
from app.analytics import indicators as ind
from app.db.connection import connect, migrate
from app.providers.base import TransientError
from app.services.alerts import AlertError, AlertNotFound, AlertService
from app.services.audit import get_or_create_user
from app.services.ingestion import IngestionService
from app.services.investments import ImportRow, create_investment, set_provider_mapping

from tests.helpers import Spy


def utc(y, m, d, h=10):
    return datetime(y, m, d, h, 0, tzinfo=UTC)


FRI, MON, TUE, WED = utc(2026, 11, 27), utc(2026, 11, 30), utc(2026, 12, 1), utc(2026, 12, 2)    # NZ evening: sessions closed
ABOVE_ZERO = {"left": {"series": "close"}, "op": "is_above", "right": {"value": 0.01}}              # true on every bar


class Env:
    def __init__(self, now=FRI, max_catchup=10):
        self.conn = connect(":memory:")
        migrate(self.conn)
        self.now = now
        self.provider = Spy(now)
        self.ing = IngestionService(self.conn, self.provider, clock=lambda: self.now)
        self.svc = AlertService(self.conn, "fixture", engine=ind.PurePythonEngine(), clock=lambda: self.now,
                                ingestion=self.ing, max_catchup=max_catchup)
        self.alice = get_or_create_user(self.conn, "alice")
        self.bob = get_or_create_user(self.conn, "bob")

    def advance(self, now):
        self.now = now
        self.provider.set_now(now)

    async def add(self, ticker="FPH", sym="FPH.NZ", mic="XNZE", ccy="NZD", start=date(2024, 1, 2), ingest=True, type_="SHARE"):
        i = create_investment(self.conn, ImportRow(ticker, type_, ccy, ticker, mic), approved_status="approved")
        set_provider_mapping(self.conn, i, "fixture", sym)
        if ingest:
            await self.ing.ensure_bars(i, start)
        return i

    def set_closes(self, inv, closes: dict[str, float]):
        for d, c in closes.items():
            self.conn.execute("UPDATE price_observation SET close=?, open=?, high=?, low=? WHERE investment_id=? AND timestamp=?",
                              (c, c, c, c, inv, d))

    def events(self, user=None):
        return self.svc.list_events(user or self.alice)


@pytest.fixture
async def env():
    return Env()


# ------------------------------------------------------------------------------------------------ arming
async def test_a_new_rule_never_back_fires_on_history(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    s = await env.svc.evaluate_all()
    assert s.events_fired == 0 and env.events() == []
    assert env.svc.list_rules(env.alice)[0]["status"] == "waiting"


async def test_it_fires_on_the_next_completed_bar_with_both_timestamps(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(MON)
    s = await env.svc.evaluate_all()
    assert s.events_fired == 1
    ev = env.events()[0]
    assert ev["bar_timestamp"] == "2026-11-30" and ev["ticker"] == "FPH" and ev["value"] > 0
    assert ev["source_timestamp"] and ev["fired_at"] and ev["acknowledged_at"] is None
    assert "FPH: Close" in ev["message"] and "2026-11-30" in ev["message"]
    assert env.svc.list_rules(env.alice)[0]["status"] == "ok"


# ------------------------------------------------------------------------------------------------ dedupe
async def test_re_evaluating_never_duplicates_an_event(env):
    inv = await env.add()
    rid = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(MON)
    await env.svc.evaluate_all()
    again = await env.svc.evaluate_all()
    assert again.events_fired == 0 and len(env.events()) == 1
    # even if the bookkeeping were lost, the unique (rule, bar) key stops a duplicate
    env.conn.execute("UPDATE alert_rule SET last_evaluated_bar=NULL WHERE id=?", (rid,))
    forced = await env.svc.evaluate_all()
    assert forced.events_fired == 0 and len(env.events()) == 1


# ------------------------------------------------------------------------------------------------ stale / missing
async def test_a_rule_never_fires_from_stale_data_unless_explicitly_allowed(env):
    inv = await env.add()
    strict = env.svc.create_rule(env.alice, inv, ABOVE_ZERO, name="strict")
    lenient = env.svc.create_rule(env.alice, inv, ABOVE_ZERO, name="lenient", allow_stale=True)
    env.advance(MON)
    await env.ing.ensure_bars(inv, date(2024, 1, 2))                 # Monday's bar is stored...
    env.advance(WED)                                                 # ...but Tue and Wed never arrive: the provider is down
    env.provider.outage = TransientError("provider down")
    s = await env.svc.evaluate_all()
    rules = {r["id"]: r for r in env.svc.list_rules(env.alice)}
    assert rules[strict]["status"] == "skipped_stale" and "behind" in rules[strict]["status_detail"]
    assert rules[lenient]["status"] == "ok"
    fired = {e["rule_id"] for e in env.events()}
    assert fired == {lenient} and s.events_fired == 1                # only the explicitly lenient rule used the old bar
    assert s.statuses["skipped_stale"] == 1


async def test_a_stale_rule_catches_up_once_data_recovers_without_inventing_alerts(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(WED)
    env.provider.outage = TransientError("down")
    await env.svc.evaluate_all()
    assert env.events() == []                                        # silent while stale
    env.provider.outage = None
    env.conn.execute("UPDATE fetch_state SET backoff_until=NULL, consecutive_failures=0")
    s = await env.svc.evaluate_all()
    assert s.events_fired == 3                                       # Mon, Tue, Wed: real bars, each exactly once
    assert sorted(e["bar_timestamp"] for e in env.events()) == ["2026-11-30", "2026-12-01", "2026-12-02"]


async def test_no_data_means_no_alert_and_says_so():
    e = Env()
    inv = await e.add(ingest=False)
    e.provider.outage = TransientError("down")
    e.svc.create_rule(e.alice, inv, ABOVE_ZERO)
    s = await e.svc.evaluate_all()
    assert s.events_fired == 0 and e.svc.list_rules(e.alice)[0]["status"] == "skipped_no_data"


# ------------------------------------------------------------------------------------------------ invalid / gaps
async def test_a_crossing_is_not_reported_across_a_missing_session(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, {"left": {"series": "close"}, "op": "crosses_above", "right": {"value": 100}})
    env.advance(WED)
    await env.ing.ensure_bars(inv, date(2024, 1, 2))
    env.set_closes(inv, {"2026-11-27": 100, "2026-11-30": 95, "2026-12-01": 105, "2026-12-02": 106})
    env.conn.execute("DELETE FROM price_observation WHERE investment_id=? AND timestamp='2026-11-30'", (inv,))   # Monday missing
    s = await env.svc.evaluate_all()
    assert env.events() == []                                        # 100 -> 105 spans the gap: not a cross we can prove
    assert s.skipped_bars["gap"] >= 1
    assert "gap" in (env.svc.list_rules(env.alice)[0]["status_detail"] or "")


async def test_a_genuine_crossing_fires_exactly_once_on_the_crossing_bar(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, {"left": {"series": "close"}, "op": "crosses_above", "right": {"value": 100}})
    env.advance(WED)
    await env.ing.ensure_bars(inv, date(2024, 1, 2))
    env.set_closes(inv, {"2026-11-27": 100, "2026-11-30": 95, "2026-12-01": 105, "2026-12-02": 106})
    await env.svc.evaluate_all()
    assert [e["bar_timestamp"] for e in env.events()] == ["2026-12-01"]      # not again on Wednesday (already above)


async def test_suspect_bars_are_never_alerted_on(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(WED)
    await env.ing.ensure_bars(inv, date(2024, 1, 2))
    env.conn.execute("UPDATE price_observation SET quality_status='suspect' WHERE investment_id=? AND timestamp='2026-12-01'", (inv,))
    s = await env.svc.evaluate_all()
    assert sorted(e["bar_timestamp"] for e in env.events()) == ["2026-11-30", "2026-12-02"]
    assert s.skipped_bars["invalid_bar"] == 1


async def test_undefined_indicators_are_skipped_not_guessed():
    e = Env()
    inv = await e.add(start=date(2026, 6, 1))                        # ~130 bars: SMA(200) is still warming up
    # model a recently listed stock: the provider has nothing older, so there is nothing to back-fill
    e.conn.execute("DELETE FROM price_observation WHERE investment_id=? AND timestamp<'2026-06-01'", (inv,))
    e.conn.execute("UPDATE fetch_state SET oldest_ts='2000-01-01' WHERE investment_id=?", (inv,))
    e.svc.create_rule(e.alice, inv, {"left": {"series": "close"}, "op": "is_above", "right": {"series": "sma", "params": [200]}})
    e.advance(WED)
    s = await e.svc.evaluate_all()
    assert e.events() == [] and s.skipped_bars["insufficient_data"] >= 1
    assert "insufficient data" in (e.svc.list_rules(e.alice)[0]["status_detail"] or "")


# ------------------------------------------------------------------------------------------------ indicator rules
async def test_indicator_rule_uses_the_same_indicator_values_as_the_charts(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, {"left": {"series": "rsi", "params": [14]}, "op": "is_below", "right": {"value": 101}})
    env.advance(WED)
    await env.svc.evaluate_all()
    evs = env.events()
    assert len(evs) == 3 and all(0 <= e["value"] <= 100 for e in evs)
    from app.services.indicators import IndicatorService, parse_spec
    chart = IndicatorService(env.conn, engine=ind.PurePythonEngine(), clock=lambda: env.now).compute(
        inv, __import__("app.providers.models", fromlist=["BarInterval"]).BarInterval.D1, [parse_spec("rsi:14")], "fixture")
    last = {p["time"]: p["value"] for p in chart["indicators"][0]["lines"][0]["points"]}
    for e in evs:
        assert e["value"] == pytest.approx(last[e["bar_timestamp"]], abs=1e-9)


# ------------------------------------------------------------------------------------------------ catch-up, switches
async def test_catch_up_after_downtime_is_capped():
    e = Env(max_catchup=2)
    inv = await e.add()
    e.svc.create_rule(e.alice, inv, ABOVE_ZERO)
    e.advance(WED)
    await e.svc.evaluate_all()
    assert sorted(x["bar_timestamp"] for x in e.events()) == ["2026-12-01", "2026-12-02"]          # the latest two only


async def test_disabled_rules_do_nothing_and_re_enabling_does_not_back_fire(env):
    inv = await env.add()
    rid = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.svc.update_rule(env.alice, rid, enabled=False)
    env.advance(WED)
    await env.svc.evaluate_all()
    assert env.events() == [] and env.svc.list_rules(env.alice)[0]["status"] == "disabled"
    await env.ing.ensure_bars(inv, date(2024, 1, 2))
    env.svc.update_rule(env.alice, rid, enabled=True)                    # re-arm at the latest bar
    s = await env.svc.evaluate_all()
    assert s.events_fired == 0 and env.events() == []                    # the off period is not replayed
    env.advance(utc(2026, 12, 3, 5))                                     # next completed NZ session
    assert (await env.svc.evaluate_all()).events_fired == 1


async def test_changing_a_rule_re_arms_it(env):
    inv = await env.add()
    rid = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(WED)
    await env.svc.evaluate_all()
    before = len(env.events())
    env.svc.update_rule(env.alice, rid, condition={"left": {"series": "close"}, "op": "is_below", "right": {"value": 1e9}})
    assert (await env.svc.evaluate_all()).events_fired == 0              # no instant replay of old bars
    assert len(env.events()) == before


# ------------------------------------------------------------------------------------------------ fetching
async def test_only_instruments_with_rules_are_refreshed():
    e = Env()
    a = await e.add("FPH", "FPH.NZ", start=date(2023, 12, 1))        # history already covers what alerts ask for
    b = await e.add("AIA", "AIA.NZ", start=date(2023, 12, 1))
    e.svc.create_rule(e.alice, a, ABOVE_ZERO)
    e.advance(MON)
    e.provider.bar_calls.clear()
    await e.svc.evaluate_all()
    assert len(e.provider.bar_calls) == 1                               # FPH only: AIA has no rule so it is not polled
    assert e.conn.execute("SELECT MAX(timestamp) FROM price_observation WHERE investment_id=?", (b,)).fetchone()[0] == "2026-11-27"


async def test_evaluation_survives_a_provider_in_backoff(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(MON)
    env.provider.outage = TransientError("down")
    await env.svc.evaluate_all()                                        # sets a backoff
    s = await env.svc.evaluate_all()                                    # must not hammer the provider, must not crash
    assert s.events_fired == 0 and env.svc.list_rules(env.alice)[0]["status"] == "skipped_stale"


# ------------------------------------------------------------------------------------------------ rules CRUD / privacy
async def test_rules_and_events_are_private_per_user(env):
    inv = await env.add()
    rid = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(MON)
    await env.svc.evaluate_all()
    assert env.svc.list_rules(env.bob) == [] and env.events(env.bob) == []
    eid = env.events()[0]["id"]
    with pytest.raises(AlertNotFound):
        env.svc.acknowledge(env.bob, eid)
    with pytest.raises(AlertNotFound):
        env.svc.update_rule(env.bob, rid, enabled=False)
    with pytest.raises(AlertNotFound):
        env.svc.delete_rule(env.bob, rid)
    assert env.svc.unacknowledged_count(env.bob) == 0


async def test_acknowledge_one_and_all(env):
    inv = await env.add()
    env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(WED)
    await env.svc.evaluate_all()
    assert env.svc.unacknowledged_count(env.alice) == 3
    env.svc.acknowledge(env.alice, env.events()[0]["id"])
    assert env.svc.unacknowledged_count(env.alice) == 2
    assert len(env.svc.list_events(env.alice, unacknowledged=True)) == 2
    assert env.svc.acknowledge_all(env.alice) == 2 and env.svc.unacknowledged_count(env.alice) == 0


async def test_deleting_a_rule_removes_its_events(env):
    inv = await env.add()
    rid = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.advance(MON)
    await env.svc.evaluate_all()
    env.svc.delete_rule(env.alice, rid)
    assert env.events() == [] and env.conn.execute("SELECT COUNT(*) FROM alert_event").fetchone()[0] == 0


async def test_creation_rules(env):
    inv = await env.add()
    fund = create_investment(env.conn, ImportRow("A Fund", "FUND", "NZD", "AF"))
    fx = create_investment(env.conn, ImportRow("NZDUSD", "FX", "USD", "NZDUSD"))
    for bad in (fund, fx):
        with pytest.raises(AlertError, match="daily price bars"):
            env.svc.create_rule(env.alice, bad, ABOVE_ZERO)
    with pytest.raises(AlertError):
        env.svc.create_rule(env.alice, "nope", ABOVE_ZERO)
    with pytest.raises(AlertError):
        env.svc.create_rule(env.alice, inv, {"left": {"series": "nope"}, "op": "is_above", "right": {"value": 1}})
    rid = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    r = env.svc.list_rules(env.alice)[0]
    assert r["id"] == rid and r["name"] == "Close is above 0.01" and r["kind"] == "price" and r["ticker"] == "FPH"
    assert r["armed_from"] == "2026-11-27" and r["condition"]["op"] == "is_above"


async def test_a_corrupt_stored_rule_is_reported_not_fatal(env):
    inv = await env.add()
    good = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    bad = env.svc.create_rule(env.alice, inv, ABOVE_ZERO)
    env.conn.execute("UPDATE alert_rule SET condition_json='{not json' WHERE id=?", (bad,))
    env.advance(MON)
    s = await env.svc.evaluate_all()
    status = {r["id"]: r["status"] for r in env.svc.list_rules(env.alice)}
    assert status[bad] == "error" and status[good] == "ok" and s.events_fired == 1


# ------------------------------------------------------------------------------------------------ preview
async def test_preview_shows_past_firing_dates_without_storing_anything(env):
    inv = await env.add()
    p = env.svc.preview(inv, {"left": {"series": "rsi", "params": [14]}, "op": "is_below", "right": {"value": 101}}, bars=10)
    assert len(p["fires"]) == 10 and p["bars_considered"] == 10 and p["last_bar"] == "2026-11-27"
    assert env.conn.execute("SELECT COUNT(*) FROM alert_event").fetchone()[0] == 0
    assert env.conn.execute("SELECT COUNT(*) FROM alert_rule").fetchone()[0] == 0
    never = env.svc.preview(inv, {"left": {"series": "close"}, "op": "is_above", "right": {"value": 1e9}})
    assert never["fires"] == [] and never["bars_evaluated"] > 0


async def test_preview_flags_stale_data_and_rejects_bad_conditions(env):
    inv = await env.add()
    env.advance(WED)
    p = env.svc.preview(inv, ABOVE_ZERO)
    assert p["stale"] is True and p["stale_reason"]
    with pytest.raises(AlertError):
        env.svc.preview(inv, {"op": "is_above"})


async def test_preview_counts_what_it_could_not_evaluate():
    e = Env()
    inv = await e.add(start=date(2026, 9, 1))
    p = e.svc.preview(inv, {"left": {"series": "sma", "params": [200]}, "op": "is_above", "right": {"value": 1}})
    assert p["bars_evaluated"] == 0 and p["skipped"]["insufficient_data"] == p["bars_considered"]
