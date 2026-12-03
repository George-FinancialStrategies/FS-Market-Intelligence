import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.investments import ImportRow, create_investment
from fastapi.testclient import TestClient


def build(settings):
    conn = connect(":memory:")
    migrate(conn)
    ids = {
        "FPH": create_investment(conn, ImportRow("Fisher & Paykel Healthcare", "SHARE", "NZD", "FPH", "XNZE", isin="NZFAPE0001S2"),
                                 approved_status="approved"),
        "NEW": create_investment(conn, ImportRow("Newco Holdings", "SHARE", "NZD", "NEWC", "XNZE")),
        "BAD": create_investment(conn, ImportRow("Dubious Fund", "FUND", "NZD", "DUBI"), approved_status="rejected"),
    }
    return create_app(settings, FixtureProvider(), conn), conn, ids


@pytest.fixture
def api():
    app, conn, ids = build(Settings(scheduler_enabled=False, default_user="alice"))
    with TestClient(app) as c:
        c.conn, c.ids = conn, ids
        yield c


@pytest.fixture
def team():
    app, conn, ids = build(Settings(scheduler_enabled=False, default_user="alice", group_editors=frozenset({"alice"})))
    with TestClient(app) as c:
        c.conn, c.ids = conn, ids
        yield c


def tickers(r):
    return {i["ticker"] for i in r.json()["items"]}


def test_list_filters_by_status_and_reports_counts(api):
    r = api.get("/api/approvals")
    assert tickers(r) == {"FPH", "NEWC", "DUBI"}
    assert r.json()["counts"] == {"approved": 1, "pending": 1, "rejected": 1} and r.json()["can_edit"] is True
    assert tickers(api.get("/api/approvals", params={"status": "pending"})) == {"NEWC"}
    assert api.get("/api/approvals", params={"status": "bogus"}).status_code == 422


def test_search_matches_name_ticker_and_isin_and_ignores_wildcards(api):
    assert tickers(api.get("/api/approvals", params={"q": "paykel"})) == {"FPH"}
    assert tickers(api.get("/api/approvals", params={"q": "newc"})) == {"NEWC"}
    assert tickers(api.get("/api/approvals", params={"q": "nzfape0001"})) == {"FPH"}
    # a lone % or _ must not turn into "match everything"
    assert tickers(api.get("/api/approvals", params={"q": "zzz%"})) == set()


def test_approve_then_reject_then_deactivate_and_audit(api):
    inv = api.ids["NEW"]
    r = api.post(f"/api/approvals/{inv}", json={"status": "approved"})
    assert r.json() == {"id": inv, "approved_status": "approved", "active": True, "changed": True}
    assert api.post(f"/api/approvals/{inv}", json={"status": "approved"}).json()["changed"] is False
    assert api.post(f"/api/approvals/{inv}", json={"active": False}).json()["active"] is False
    assert api.post(f"/api/approvals/{inv}", json={"status": "rejected"}).json()["approved_status"] == "rejected"
    row = api.conn.execute("SELECT approved_status, active FROM investment WHERE id=?", (inv,)).fetchone()
    assert (row["approved_status"], row["active"]) == ("rejected", 0)
    log = api.conn.execute("SELECT detail_json FROM audit_log WHERE action='approval_change' AND entity_id=? ORDER BY id", (inv,)).fetchall()
    assert len(log) == 3          # the no-op approve wrote nothing
    assert '"from": {"approved_status": "pending"}' in log[0]["detail_json"]


def test_bad_requests(api):
    inv = api.ids["NEW"]
    assert api.post(f"/api/approvals/{inv}", json={}).status_code == 422
    assert api.post(f"/api/approvals/{inv}", json={"status": "maybe"}).status_code == 422
    assert api.post("/api/approvals/does-not-exist", json={"status": "approved"}).status_code == 404


def test_only_approval_editors_may_change_and_nothing_changes_for_others(team):
    inv = team.ids["NEW"]
    assert team.get("/api/approvals", headers={"x-fs-user": "bob"}).json()["can_edit"] is False
    r = team.post(f"/api/approvals/{inv}", json={"status": "approved"}, headers={"x-fs-user": "bob"})
    assert r.status_code == 403
    assert team.conn.execute("SELECT approved_status FROM investment WHERE id=?", (inv,)).fetchone()[0] == "pending"
    assert team.post(f"/api/approvals/{inv}", json={"status": "approved"}).status_code == 200      # alice is an editor
