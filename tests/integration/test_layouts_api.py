import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.investments import ImportRow, create_investment
from fastapi.testclient import TestClient


@pytest.fixture
def api():
    conn = connect(":memory:")
    migrate(conn)
    ids = {t: create_investment(conn, ImportRow(t, "SHARE", "NZD", t, "XNZE"), approved_status="approved")
           for t in ("FPH", "AIA")}
    app = create_app(Settings(scheduler_enabled=False, default_user="alice"), FixtureProvider(), conn)
    with TestClient(app) as c:
        c.ids, c.conn = ids, conn
        yield c


def body(api, **over):
    base = {
        "name": "Daily + weekly", "panel_count": 2, "link_symbol": True, "link_timeframe": False, "link_crosshair": True,
        "panels": [
            {"slot": 0, "investment_id": api.ids["FPH"], "timeframe": "1d", "indicators": ["sma50", "rsi"], "options": {"range": "1Y"}},
            {"slot": 1, "investment_id": api.ids["FPH"], "timeframe": "1w", "indicators": ["macd"], "options": {"range": "1Y"}},
        ],
    }
    return {**base, **over}


def as_user(n):
    return {"x-fs-user": n}


def test_create_get_list_roundtrip(api):
    lid = api.post("/api/layouts", json=body(api)).json()["id"]
    got = api.get(f"/api/layouts/{lid}").json()
    assert got["name"] == "Daily + weekly" and got["panel_count"] == 2
    assert (got["link_symbol"], got["link_timeframe"], got["link_crosshair"]) == (True, False, True)
    assert [p["timeframe"] for p in got["panels"]] == ["1d", "1w"]
    assert got["panels"][0]["indicators"] == ["sma50", "rsi"] and got["panels"][1]["options"] == {"range": "1Y"}
    assert [x["name"] for x in api.get("/api/layouts").json()] == ["Daily + weekly"]


def test_put_replaces_panels_and_flags(api):
    lid = api.post("/api/layouts", json=body(api)).json()["id"]
    new = body(api, name="Four up", panel_count=4, link_timeframe=True, panels=[
        {"slot": i, "investment_id": api.ids["AIA"], "timeframe": "1mo", "indicators": [], "options": {}} for i in range(4)])
    assert api.put(f"/api/layouts/{lid}", json=new).status_code == 200
    got = api.get(f"/api/layouts/{lid}").json()
    assert got["name"] == "Four up" and len(got["panels"]) == 4 and got["link_timeframe"] is True
    assert api.conn.execute("SELECT COUNT(*) FROM layout_panel").fetchone()[0] == 4      # old panels gone, not appended


def test_layouts_are_private_per_user(api):
    lid = api.post("/api/layouts", json=body(api), headers=as_user("bob")).json()["id"]
    assert api.get(f"/api/layouts/{lid}").status_code == 404                       # alice cannot read bob's
    assert api.put(f"/api/layouts/{lid}", json=body(api)).status_code == 404
    assert api.delete(f"/api/layouts/{lid}").status_code == 404
    assert api.get("/api/layouts").json() == []
    # same name is fine for a different user
    assert api.post("/api/layouts", json=body(api)).status_code == 201


@pytest.mark.parametrize("mutate,msg", [
    (lambda b: b.update(panel_count=3), "panel_count"),
    (lambda b: b["panels"][0].update(slot=2), "outside"),
    (lambda b: b["panels"][1].update(slot=0), "duplicate"),
    (lambda b: b["panels"][0].update(timeframe="1h"), "timeframe"),
    (lambda b: b["panels"][0].update(indicators=["Bad Id!"]), "indicators"),
    (lambda b: b["panels"][0].update(indicators=["a", "a"]), "indicators"),
    (lambda b: b["panels"][0].update(options={"range": "7Y"}), "option"),
    (lambda b: b["panels"][0].update(options={"evil": "x"}), "option"),
    (lambda b: b["panels"][0].update(investment_id="nope"), "unknown investment"),
    (lambda b: b.update(name="  "), "String should have at least 1 character|name"),
])
def test_validation(api, mutate, msg):
    b = body(api)
    mutate(b)
    r = api.post("/api/layouts", json=b)
    assert r.status_code == 422 and r.text
    assert api.conn.execute("SELECT COUNT(*) FROM layout").fetchone()[0] == 0           # nothing half-saved


def test_duplicate_name_for_same_user_is_rejected_and_update_is_atomic(api):
    api.post("/api/layouts", json=body(api))
    assert api.post("/api/layouts", json=body(api)).status_code == 422
    other = api.post("/api/layouts", json=body(api, name="Other")).json()["id"]
    bad = body(api, name="Daily + weekly")                                              # collides on rename
    assert api.put(f"/api/layouts/{other}", json=bad).status_code == 422
    still = api.get(f"/api/layouts/{other}").json()
    assert still["name"] == "Other" and len(still["panels"]) == 2                       # rolled back, panels intact


def test_deleted_investment_becomes_an_empty_panel_not_a_broken_layout(api):
    lid = api.post("/api/layouts", json=body(api)).json()["id"]
    api.conn.execute("DELETE FROM investment WHERE id=?", (api.ids["FPH"],))
    got = api.get(f"/api/layouts/{lid}").json()
    assert [p["investment_id"] for p in got["panels"]] == [None, None]


def test_delete_and_audit(api):
    lid = api.post("/api/layouts", json=body(api)).json()["id"]
    assert api.delete(f"/api/layouts/{lid}").status_code == 204
    assert api.get("/api/layouts").json() == [] and api.conn.execute("SELECT COUNT(*) FROM layout_panel").fetchone()[0] == 0
    actions = [r[0] for r in api.conn.execute("SELECT action FROM audit_log WHERE entity='layout' ORDER BY id")]
    assert actions == ["save", "delete"]


def test_empty_panels_are_allowed(api):
    r = api.post("/api/layouts", json=body(api, panel_count=1, panels=[{"slot": 0, "timeframe": "1d"}]))
    assert r.status_code == 201
    assert api.get(f"/api/layouts/{r.json()['id']}").json()["panels"][0]["investment_id"] is None
