from datetime import UTC, date, datetime

import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.jobs.scheduler import run_cycle
from app.main import create_app
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from fastapi.testclient import TestClient

from tests.helpers import Spy

FRI = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
WED = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
ABOVE_ZERO = {"left": {"series": "close"}, "op": "is_above", "right": {"value": 0.01}}


class Clock:
    def __init__(self, ctx, spy, now):
        self.ctx, self.spy = ctx, spy
        self.set(now)

    def set(self, now):
        self.now = now
        self.spy.set_now(now)
        self.ctx.ingestion.clock = lambda: now
        self.ctx.alerts.clock = lambda: now


@pytest.fixture
def api():
    conn = connect(":memory:")
    migrate(conn)
    spy = Spy(FRI)
    inv = create_investment(conn, ImportRow("Fisher & Paykel Healthcare", "SHARE", "NZD", "FPH", "XNZE"), approved_status="approved")
    set_provider_mapping(conn, inv, "fixture", "FPH.NZ")
    fund = create_investment(conn, ImportRow("A Fund", "FUND", "NZD", "AF"), approved_status="approved")
    app = create_app(Settings(scheduler_enabled=False, default_user="alice"), spy, conn)
    with TestClient(app) as c:
        c.inv, c.fund, c.conn, c.spy = inv, fund, conn, spy
        c.clock = Clock(app.state.ctx, spy, FRI)
        # history stored as of Friday, so rules are armed from Friday's bar
        import asyncio
        asyncio.run(app.state.ctx.ingestion.ensure_bars(inv, date(2024, 1, 2)))
        yield c


def hdr(name):
    return {"x-fs-user": name}


def body(api, **over):
    return {"investment_id": api.inv, "condition": ABOVE_ZERO, **over}


def test_create_list_update_delete(api):
    rid = api.post("/api/alerts", json=body(api, name="FPH is up")).json()["id"]
    r = api.get("/api/alerts").json()[0]
    assert r["id"] == rid and r["name"] == "FPH is up" and r["ticker"] == "FPH" and r["status"] == "waiting"
    assert r["status_label"].startswith("Waiting") and r["condition"]["op"] == "is_above" and r["allow_stale"] is False
    api.put(f"/api/alerts/{rid}", json={"name": "Renamed", "allow_stale": True})
    r = api.get("/api/alerts", params={"investment_id": api.inv}).json()[0]
    assert r["name"] == "Renamed" and r["allow_stale"] is True
    api.put(f"/api/alerts/{rid}", json={"enabled": False})
    assert api.get("/api/alerts").json()[0]["status"] == "disabled"
    assert api.delete(f"/api/alerts/{rid}").status_code == 204
    assert api.get("/api/alerts").json() == []


@pytest.mark.parametrize("payload,fragment", [
    ({"condition": {"left": {"series": "nope"}, "op": "is_above", "right": {"value": 1}}}, "unknown series"),
    ({"condition": {"op": "is_above"}}, "series"),
    ({"condition": {"left": {"series": "close"}, "op": "wiggles", "right": {"value": 1}}}, "op must be"),
    ({"investment_id": "nope"}, "unknown investment"),
])
def test_validation_errors_are_clear(api, payload, fragment):
    r = api.post("/api/alerts", json=body(api, **payload))
    assert r.status_code == 422 and fragment in r.text
    assert api.get("/api/alerts").json() == []


def test_funds_accept_nav_rules_but_say_why_other_series_and_weekly_are_refused(api):
    assert api.post("/api/alerts", json=body(api, investment_id=api.fund)).status_code == 201        # close = the NAV
    cond = {"left": {"series": "volume"}, "op": "is_above", "right": {"value": 1}}
    r = api.post("/api/alerts", json=body(api, investment_id=api.fund, condition=cond))
    assert r.status_code == 422 and "only has NAVs" in r.json()["detail"]
    r = api.post("/api/alerts", json=body(api, investment_id=api.fund, timeframe="W"))
    assert r.status_code == 422 and "weekly bars do not apply" in r.json()["detail"]


def test_timeframe_is_validated_stored_and_listed(api):
    assert api.post("/api/alerts", json=body(api, timeframe="M")).status_code == 422
    rid = api.post("/api/alerts", json=body(api, timeframe="W")).json()["id"]
    r = next(x for x in api.get("/api/alerts").json() if x["id"] == rid)
    assert r["timeframe"] == "W" and r["description"].endswith("(weekly bars)")
    assert api.post("/api/alerts/preview", json={"investment_id": api.inv, "condition": body(api)["condition"], "timeframe": "W"}).status_code == 200


def test_rules_are_private_between_users(api):
    rid = api.post("/api/alerts", json=body(api)).json()["id"]
    assert api.get("/api/alerts", headers=hdr("bob")).json() == []
    assert api.put(f"/api/alerts/{rid}", json={"enabled": False}, headers=hdr("bob")).status_code == 404
    assert api.delete(f"/api/alerts/{rid}", headers=hdr("bob")).status_code == 404


def test_evaluate_events_and_acknowledge_flow(api):
    api.post("/api/alerts", json=body(api))
    assert api.get("/api/alerts/events").json() == {"unacknowledged": 0, "events": []}
    api.clock.set(WED)
    s = api.post("/api/alerts/evaluate").json()
    assert s["events_fired"] == 3 and s["rules_checked"] == 1 and s["statuses"] == {"ok": 1}
    ev = api.get("/api/alerts/events").json()
    assert ev["unacknowledged"] == 3 and len(ev["events"]) == 3
    e0 = ev["events"][0]
    assert {"id", "rule_id", "rule_name", "ticker", "bar_timestamp", "source_timestamp", "value", "message", "fired_at"} <= set(e0)
    assert api.post(f"/api/alerts/events/{e0['id']}/ack").status_code == 200
    assert api.get("/api/alerts/events", params={"unacknowledged": True}).json()["unacknowledged"] == 2
    assert api.post("/api/alerts/events/ack-all").json() == {"acknowledged": 2}
    only_new = api.get("/api/alerts/events", params={"unacknowledged": True}).json()
    assert only_new == {"unacknowledged": 0, "events": []}
    assert api.post("/api/alerts/evaluate").json()["events_fired"] == 0          # idempotent: nothing re-fires
    assert api.get("/api/alerts").json()[0]["last_event"]["bar_timestamp"] == "2026-12-02"


def test_events_are_private_and_cannot_be_acknowledged_by_others(api):
    api.post("/api/alerts", json=body(api))
    api.clock.set(WED)
    api.post("/api/alerts/evaluate")
    eid = api.get("/api/alerts/events").json()["events"][0]["id"]
    assert api.get("/api/alerts/events", headers=hdr("bob")).json() == {"unacknowledged": 0, "events": []}
    assert api.post(f"/api/alerts/events/{eid}/ack", headers=hdr("bob")).status_code == 404
    assert api.post("/api/alerts/events/ack-all", headers=hdr("bob")).json() == {"acknowledged": 0}
    assert api.get("/api/alerts/events").json()["unacknowledged"] == 3           # alice's are untouched


def test_stale_data_pauses_a_rule_and_the_api_explains_it(api):
    api.post("/api/alerts", json=body(api))
    api.clock.set(WED)
    api.spy.outage = __import__("app.providers.base", fromlist=["TransientError"]).TransientError("down")
    s = api.post("/api/alerts/evaluate").json()
    assert s["events_fired"] == 0 and s["statuses"] == {"skipped_stale": 1}
    r = api.get("/api/alerts").json()[0]
    assert r["status"] == "skipped_stale" and r["status_label"] == "Paused: data is stale" and "behind" in r["status_detail"]


def test_preview_endpoint(api):
    p = api.post("/api/alerts/preview", json={"investment_id": api.inv, "bars": 20,
                                              "condition": {"left": {"series": "rsi"}, "op": "is_below", "right": {"value": 101}}}).json()
    assert len(p["fires"]) == 20 and p["description"] == "RSI(14) is below 101"
    assert api.get("/api/alerts/events").json()["events"] == []                  # preview creates nothing
    assert api.get("/api/alerts").json() == []
    assert api.post("/api/alerts/preview", json={"investment_id": "nope", "condition": ABOVE_ZERO}).status_code == 404
    assert api.post("/api/alerts/preview", json={"investment_id": api.inv, "condition": {"op": "x"}}).status_code == 422
    assert api.post("/api/alerts/preview", json={"investment_id": api.inv, "condition": ABOVE_ZERO, "bars": 1}).status_code == 422


async def test_a_scheduler_tick_refreshes_then_evaluates_in_one_pass():
    from tests.integration.test_alerts import MON, Env
    e = Env()
    inv = await e.add()
    e.svc.create_rule(e.alice, inv, ABOVE_ZERO)
    e.advance(MON)
    out = await run_cycle(e.ing, e.svc)
    assert out["refreshed"][inv].status == "fetched"                             # refresh_due fetched Monday's bar...
    assert out["alerts"]["events_fired"] == 1                                    # ...and the same tick alerted on it
    again = await run_cycle(e.ing, e.svc)
    assert again["alerts"]["events_fired"] == 0 and again["refreshed"][inv].status == "up_to_date"
    assert (await run_cycle(e.ing, None))["alerts"] is None                      # alerts are optional in the cycle
