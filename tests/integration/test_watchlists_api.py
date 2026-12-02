import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from fastapi.testclient import TestClient


def build(settings=None):
    conn = connect(":memory:")
    migrate(conn)
    ids = {}
    for tk, name, typ, mic, ccy, sym, status in [
        ("FPH", "Fisher & Paykel Healthcare", "SHARE", "XNZE", "NZD", "FPH.NZ", "approved"),
        ("AIA", "Auckland International Airport", "SHARE", "XNZE", "NZD", "AIA.NZ", "approved"),
        ("MEL", "Meridian Energy", "SHARE", "XNZE", "NZD", "MEL.NZ", "pending"),
        ("VOO", "Vanguard S&P 500 ETF", "ETF", "ARCX", "USD", "VOO.US", "approved"),
    ]:
        ids[tk] = create_investment(conn, ImportRow(name, typ, ccy, tk, mic, f"ISIN{tk}"), approved_status=status)
        set_provider_mapping(conn, ids[tk], "fixture", sym)
    s = settings or Settings(scheduler_enabled=False, default_user="alice")
    app = create_app(s, FixtureProvider(), conn)
    return app, ids, conn


@pytest.fixture
def api():
    app, ids, conn = build()
    with TestClient(app) as c:
        c.ids, c.conn = ids, conn
        yield c


def as_user(name):
    return {"x-fs-user": name}


def test_default_personal_list_is_created_once(api):
    first = api.get("/api/watchlists").json()
    assert [w["name"] for w in first] == ["My watchlist"] and first[0]["kind"] == "personal"
    assert len(api.get("/api/watchlists").json()) == 1


def test_create_add_reorder_remove(api):
    wid = api.post("/api/watchlists", json={"name": "NZ core"}).json()["id"]
    assert api.post(f"/api/watchlists/{wid}/items", json={"investment_id": api.ids["FPH"]}).json() == {"added": True}
    assert api.post(f"/api/watchlists/{wid}/items", json={"investment_id": api.ids["FPH"]}).json() == {"added": False}
    api.put(f"/api/watchlists/{wid}", json={"investment_ids": [api.ids["AIA"], api.ids["FPH"], api.ids["AIA"]]})
    items = api.get(f"/api/watchlists/{wid}").json()["items"]
    assert [i["ticker"] for i in items] == ["AIA", "FPH"]                    # order kept, duplicate dropped
    api.delete(f"/api/watchlists/{wid}/items/{api.ids['AIA']}")
    assert [i["ticker"] for i in api.get(f"/api/watchlists/{wid}").json()["items"]] == ["FPH"]
    api.put(f"/api/watchlists/{wid}", json={"name": "NZ core 2"})
    assert api.delete(f"/api/watchlists/{wid}").status_code == 204
    assert api.get(f"/api/watchlists/{wid}").status_code == 404


def test_items_carry_last_close_change_and_freshness_without_fetching(api):
    wid = api.get("/api/watchlists").json()[0]["id"]
    api.put(f"/api/watchlists/{wid}", json={"investment_ids": [api.ids["FPH"]]})
    # the TestClient runs background tasks before returning, so the warm-up fetch has happened
    it = api.get(f"/api/watchlists/{wid}").json()["items"][0]
    assert it["last_close"] > 0 and it["change_pct"] is not None and it["freshness"]["status"] == "fresh"
    assert it["licence_class"] == "fixture" and it["currency"] == "NZD"
    api.conn.execute("DELETE FROM price_observation")
    empty = api.get(f"/api/watchlists/{wid}").json()["items"][0]
    assert empty["last_close"] is None and empty["freshness"]["status"] == "no_data"   # never invents a price


def test_personal_lists_are_private_to_their_owner(api):
    wid = api.post("/api/watchlists", json={"name": "Secret"}, headers=as_user("bob")).json()["id"]
    assert api.get(f"/api/watchlists/{wid}", headers=as_user("alice")).status_code == 404
    assert api.put(f"/api/watchlists/{wid}", json={"name": "x"}, headers=as_user("alice")).status_code == 404
    assert api.delete(f"/api/watchlists/{wid}", headers=as_user("alice")).status_code == 404
    assert "Secret" not in [w["name"] for w in api.get("/api/watchlists", headers=as_user("alice")).json()]


def test_approved_groups_are_shared_and_only_take_approved_investments(api):
    gid = api.post("/api/watchlists", json={"name": "FS approved", "kind": "approved_group"}).json()["id"]
    assert api.post(f"/api/watchlists/{gid}/items", json={"investment_id": api.ids["FPH"]}).status_code == 201
    r = api.post(f"/api/watchlists/{gid}/items", json={"investment_id": api.ids["MEL"]})   # pending
    assert r.status_code == 422 and "not approved" in r.json()["detail"]
    seen = api.get("/api/watchlists", headers=as_user("bob")).json()
    assert seen[0]["name"] == "FS approved" and seen[0]["kind"] == "approved_group" and seen[0]["item_count"] == 1
    assert api.get(f"/api/watchlists/{gid}", headers=as_user("bob")).status_code == 200


def test_group_editors_restriction():
    app, ids, _ = build(Settings(scheduler_enabled=False, default_user="alice", group_editors=frozenset({"carol"})))
    with TestClient(app) as c:
        assert c.post("/api/watchlists", json={"name": "G", "kind": "approved_group"}).status_code == 403
        gid = c.post("/api/watchlists", json={"name": "G", "kind": "approved_group"}, headers=as_user("carol")).json()["id"]
        assert c.post(f"/api/watchlists/{gid}/items", json={"investment_id": ids["FPH"]}).status_code == 403
        assert c.post(f"/api/watchlists/{gid}/items", json={"investment_id": ids["FPH"]},
                      headers=as_user("carol")).status_code == 201
        assert c.get(f"/api/watchlists/{gid}").status_code == 200             # everyone can read


def test_validation(api):
    assert api.post("/api/watchlists", json={"name": "  "}).status_code == 422
    assert api.post("/api/watchlists", json={"name": "x", "kind": "weird"}).status_code == 422
    api.post("/api/watchlists", json={"name": "dup"})
    assert api.post("/api/watchlists", json={"name": "dup"}).status_code == 422
    wid = api.get("/api/watchlists").json()[0]["id"]
    assert api.post(f"/api/watchlists/{wid}/items", json={"investment_id": "nope"}).status_code == 422


def test_manual_refresh_of_a_list(api):
    wid = api.get("/api/watchlists").json()[0]["id"]
    api.put(f"/api/watchlists/{wid}", json={"investment_ids": [api.ids["AIA"], api.ids["VOO"]]})
    r = api.post(f"/api/watchlists/{wid}/refresh").json()["refreshed"]
    assert set(r) == {api.ids["AIA"], api.ids["VOO"]} and set(r.values()) <= {"fetched", "up_to_date"}


def test_search_ranking_and_fields(api):
    r = api.get("/api/search", params={"q": "fph"}).json()
    assert r[0]["ticker"] == "FPH" and {"id", "name", "type", "venue_mic", "currency", "approved_status"} <= set(r[0])
    names = [x["ticker"] for x in api.get("/api/search", params={"q": "a"}).json()]
    assert names[0] == "AIA"                                              # ticker prefix beats name contains
    assert api.get("/api/search", params={"q": "ISINVOO"}).json()[0]["ticker"] == "VOO"
    assert api.get("/api/search", params={"q": "paykel"}).json()[0]["ticker"] == "FPH"
    assert api.get("/api/search", params={"q": ""}).json() == []
    assert api.get("/api/search", params={"q": "zzzz"}).json() == []


def test_watchlist_rows_and_investment_detail_carry_a_tradingview_link(api):
    wid = api.get("/api/watchlists").json()[0]["id"]
    api.put(f"/api/watchlists/{wid}", json={"investment_ids": [api.ids["FPH"], api.ids["VOO"]]})
    items = {i["ticker"]: i for i in api.get(f"/api/watchlists/{wid}").json()["items"]}
    assert items["FPH"]["tradingview_url"].endswith("symbol=NZX%3AFPH")
    assert items["VOO"]["tradingview_url"].endswith("symbol=AMEX%3AVOO")
    assert api.get(f"/api/investments/{api.ids['FPH']}").json()["tradingview_url"].endswith("NZX%3AFPH")
