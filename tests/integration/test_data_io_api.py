import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.tabular import MAX_BYTES, read_table
from fastapi.testclient import TestClient

MASTER = (
    "fs_name,type,ticker,venue_mic,currency,isin,approved_status,map_fixture\n"
    "Fisher & Paykel Healthcare,SHARE,FPH,XNZE,NZD,NZFAPE0001S2,approved,FPH.NZ\n"
    "Commonwealth Bank,SHARE,CBA,XASX,AUD,AU000000CBA7,approved,CBA.AU\n"
    "Vanguard S&P 500 ETF,ETF,VOO,ARCX,USD,US9229083632,pending,VOO.US\n"
)


def build(settings=None):
    conn = connect(":memory:")
    migrate(conn)
    app = create_app(settings or Settings(scheduler_enabled=False, default_user="alice"), FixtureProvider(), conn)
    return app, conn


@pytest.fixture
def api():
    app, conn = build()
    with TestClient(app) as c:
        c.conn = conn
        yield c


def up(content, name="x.csv", ctype="text/csv"):
    return {"file": (name, content if isinstance(content, bytes) else content.encode(), ctype)}


def hdr(n):
    return {"x-fs-user": n}


def seed(api):
    r = api.post("/api/investments/import", files=up(MASTER))
    assert r.status_code == 200 and r.json()["created"] == 3, r.text


class TestMasterImportExport:
    def test_export_route_is_not_shadowed_by_the_investment_id_route(self, api):
        seed(api)
        r = api.get("/api/investments/export.csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert r.headers["content-disposition"].startswith('attachment; filename="fs-investments-all-')
        assert r.content.startswith("﻿".encode())
        _, rows = read_table("e.csv", r.content)
        assert {x["ticker"] for _, x in rows} == {"FPH", "CBA", "VOO"} and rows[0][1]["map_fixture"]

    def test_approved_only_filter_and_bad_filter(self, api):
        seed(api)
        _, rows = read_table("e.csv", api.get("/api/investments/export.csv", params={"status": "approved"}).content)
        assert {x["ticker"] for _, x in rows} == {"FPH", "CBA"}
        assert api.get("/api/investments/export.csv", params={"status": "weird"}).status_code == 422

    def test_import_report_shape_and_dry_run_form_field(self, api):
        dry = api.post("/api/investments/import", files=up(MASTER), data={"dry_run": "true"}).json()
        assert dry["dry_run"] is True and dry["created"] == 3 and dry["total"] == 3 and dry["errors"] == 0
        assert api.get("/api/investments").json() == []                                # nothing written
        real = api.post("/api/investments/import", files=up(MASTER)).json()
        assert real["dry_run"] is False and {r["status"] for r in real["rows"]} == {"created"}
        again = api.post("/api/investments/import", files=up(MASTER)).json()
        assert again["matched"] == 3 and again["created"] == 0

    def test_default_user_can_approve_unless_group_editors_are_configured(self):
        app, conn = build(Settings(scheduler_enabled=False, default_user="alice", group_editors=frozenset({"carol"})))
        with TestClient(app) as c:
            r = c.post("/api/investments/import", files=up(MASTER)).json()
            assert r["can_approve"] is False
            assert conn.execute("SELECT COUNT(*) FROM investment WHERE approved_status='approved'").fetchone()[0] == 0
            assert "approval needs an approval editor" in r["rows"][0]["message"]
            r2 = c.post("/api/investments/import", files=up(MASTER), headers=hdr("carol")).json()
            assert r2["can_approve"] is True and r2["updated"] == 2                    # carol approves the two marked approved
            assert conn.execute("SELECT COUNT(*) FROM investment WHERE approved_status='approved'").fetchone()[0] == 2

    def test_bad_uploads_are_rejected_clearly(self, api):
        assert api.post("/api/investments/import", files=up(b"", "x.csv")).status_code == 422
        assert api.post("/api/investments/import", files=up("a,b\n1,2", "x.pdf")).status_code == 422
        big = api.post("/api/investments/import", files=up(b"a\n" + b"x" * (MAX_BYTES + 10)))
        assert big.status_code == 413 and "larger" in big.json()["detail"]
        assert api.post("/api/investments/import").status_code == 422                   # no file at all

    def test_a_file_of_only_bad_rows_is_a_report_not_an_error(self, api):
        r = api.post("/api/investments/import", files=up("fs_name,type,ticker,venue_mic,currency\nX,BOND,Z,XNZE,NZD\n"))
        assert r.status_code == 200 and r.json()["errors"] == 1 and "type must be one of" in r.json()["rows"][0]["message"]


class TestReviewQueue:
    def queue(self, api):
        seed(api)
        api.post("/api/investments/import", files=up(
            "fs_name,type,ticker,venue_mic,currency\nFisher and Paykel Healthcare Ltd,SHARE,FPHX,XASX,AUD\n"))
        return api.get("/api/review-queue").json()

    def test_lists_open_items_with_the_candidate_alongside(self, api):
        q = self.queue(api)
        assert q["can_resolve"] is True and len(q["items"]) == 1
        it = q["items"][0]
        assert it["row"]["ticker"] == "FPHX" and it["candidate"]["ticker"] == "FPH" and it["match_score"] >= 0.82
        assert it["status"] == "open" and it["source_file"] == "x.csv"

    @pytest.mark.parametrize("decision,investments,status", [("create", 4, "created"), ("merge", 3, "merged"), ("reject", 3, "rejected")])
    def test_a_person_decides_each_item(self, api, decision, investments, status):
        item = self.queue(api)["items"][0]
        r = api.post(f"/api/review-queue/{item['id']}/resolve", json={"decision": decision})
        assert r.status_code == 200 and r.json()["decision"] == decision
        assert api.conn.execute("SELECT COUNT(*) FROM investment").fetchone()[0] == investments
        assert api.get("/api/review-queue").json()["items"] == []
        assert [x["status"] for x in api.get("/api/review-queue", params={"status": status}).json()["items"]] == [status]

    def test_created_from_review_is_pending_not_approved(self, api):
        item = self.queue(api)["items"][0]
        api.post(f"/api/review-queue/{item['id']}/resolve", json={"decision": "create"})
        assert api.conn.execute("SELECT approved_status FROM investment WHERE fs_name LIKE 'Fisher and%'").fetchone()[0] == "pending"

    def test_errors(self, api):
        item = self.queue(api)["items"][0]
        assert api.post(f"/api/review-queue/{item['id']}/resolve", json={"decision": "shrug"}).status_code == 422
        api.post(f"/api/review-queue/{item['id']}/resolve", json={"decision": "reject"})
        assert api.post(f"/api/review-queue/{item['id']}/resolve", json={"decision": "reject"}).status_code == 404   # already decided
        assert api.post("/api/review-queue/9999/resolve", json={"decision": "reject"}).status_code == 404

    def test_only_approval_editors_can_resolve(self):
        app, _conn = build(Settings(scheduler_enabled=False, default_user="alice", group_editors=frozenset({"carol"})))
        with TestClient(app) as c:
            c.post("/api/investments/import", files=up(MASTER), headers=hdr("carol"))
            c.post("/api/investments/import", files=up("fs_name,type,ticker,venue_mic,currency\nFisher and Paykel Healthcare Ltd,SHARE,FPHX,XASX,AUD\n"))
            q = c.get("/api/review-queue").json()
            assert q["can_resolve"] is False and len(q["items"]) == 1                    # everyone can read it
            assert c.post(f"/api/review-queue/{q['items'][0]['id']}/resolve", json={"decision": "create"}).status_code == 403
            assert c.post(f"/api/review-queue/{q['items'][0]['id']}/resolve", json={"decision": "create"}, headers=hdr("carol")).status_code == 200


class TestWatchlistImportExport:
    def test_import_into_a_new_list_then_prices_are_warmed_in_the_background(self, api):
        seed(api)
        r = api.post("/api/watchlists/import", files=up("ticker,venue_mic\nFPH,XNZE\nCBA,XASX\nZZZ,\n"), data={"new_name": "My CSV list"}).json()
        assert (r["added"], r["unmatched"]) == (2, 1) and r["lists"][0]["created"] is True
        lid = r["lists"][0]["id"]
        rows = api.get(f"/api/watchlists/{lid}").json()["items"]
        assert [i["ticker"] for i in rows] == ["FPH", "CBA"]
        assert all(i["last_close"] for i in rows)                                       # TestClient runs the warm-up task

    def test_tradingview_txt_upload(self, api):
        seed(api)
        r = api.post("/api/watchlists/import", files=up("###Core,NZX:FPH,ASX:CBA,NASDAQ:NOPE", "tv.txt", "text/plain"),
                     data={"new_name": "From TV"}).json()
        assert r["format"] == "tradingview" and r["added"] == 2 and r["unmatched"] == 1

    def test_dry_run_creates_nothing(self, api):
        seed(api)
        r = api.post("/api/watchlists/import", files=up("ticker,venue_mic\nFPH,XNZE\n"), data={"new_name": "Ghost", "dry_run": "true"}).json()
        assert r["dry_run"] is True and r["added"] == 1
        assert "Ghost" not in [w["name"] for w in api.get("/api/watchlists").json()]

    def test_append_and_replace_into_an_existing_list(self, api):
        seed(api)
        lid = api.post("/api/watchlists", json={"name": "Mine"}).json()["id"]
        api.post("/api/watchlists/import", files=up("ticker,venue_mic\nFPH,XNZE\n"), data={"watchlist_id": str(lid)})
        api.post("/api/watchlists/import", files=up("ticker,venue_mic\nCBA,XASX\n"), data={"watchlist_id": str(lid)})
        assert [i["ticker"] for i in api.get(f"/api/watchlists/{lid}").json()["items"]] == ["FPH", "CBA"]
        api.post("/api/watchlists/import", files=up("ticker,venue_mic\nCBA,XASX\n"), data={"watchlist_id": str(lid), "mode": "replace"})
        assert [i["ticker"] for i in api.get(f"/api/watchlists/{lid}").json()["items"]] == ["CBA"]

    def test_errors_and_permissions(self, api):
        seed(api)
        f = up("ticker\nFPH\n")
        assert api.post("/api/watchlists/import", files=f).status_code == 422                          # no target
        assert api.post("/api/watchlists/import", files=up("name\nx\n"), data={"new_name": "L"}).status_code == 422
        assert api.post("/api/watchlists/import", files=up("ticker\nFPH\n"), data={"new_name": "L", "mode": "wipe"}).status_code == 422
        lid = api.post("/api/watchlists", json={"name": "Secret"}, headers=hdr("bob")).json()["id"]
        assert api.post("/api/watchlists/import", files=up("ticker\nFPH\n"), data={"watchlist_id": str(lid)}).status_code == 404
        assert api.get(f"/api/watchlists/{lid}/export.csv").status_code == 404

    def test_export_download_and_round_trip(self, api):
        seed(api)
        lid = api.post("/api/watchlists/import", files=up("ticker,venue_mic\nCBA,XASX\nFPH,XNZE\n"), data={"new_name": "Round trip"}).json()["lists"][0]["id"]
        r = api.get(f"/api/watchlists/{lid}/export.csv")
        assert r.status_code == 200 and 'filename="fs-watchlist-Round-trip-' in r.headers["content-disposition"]
        _, rows = read_table("e.csv", r.content)
        assert [x["ticker"] for _, x in rows] == ["CBA", "FPH"]
        copy = api.post("/api/watchlists/import", files=up(r.content), data={"new_name": "Copy"}).json()
        assert copy["added"] == 2 and copy["unmatched"] == 0
