from datetime import date, timedelta

import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.investments import ImportRow, create_investment
from app.services.tabular import MAX_BYTES
from fastapi.testclient import TestClient

TODAY = date.today()
D = lambda n: (TODAY - timedelta(days=n)).isoformat()


def build(settings=None):
    conn = connect(":memory:")
    migrate(conn)
    ids = {
        "HNZI": create_investment(conn, ImportRow("Harbour NZ Index Shares Fund", "FUND", "NZD", "HNZI"), approved_status="approved"),
        "MILF": create_investment(conn, ImportRow("Milford Trans-Tasman Equity Fund", "FUND", "NZD", "MILF"), approved_status="approved"),
        "FPH": create_investment(conn, ImportRow("Fisher & Paykel", "SHARE", "NZD", "FPH", "XNZE"), approved_status="approved"),
    }
    app = create_app(settings or Settings(scheduler_enabled=False, default_user="alice"), FixtureProvider(), conn)
    return app, conn, ids


@pytest.fixture
def api():
    app, conn, ids = build()
    with TestClient(app) as c:
        c.conn, c.ids = conn, ids
        yield c


def up(text, name="navs.csv"):
    return {"file": (name, text.encode() if isinstance(text, str) else text, "text/csv")}


def hdr(n):
    return {"x-fs-user": n}


NAVS = "fund,valuation_date,nav,distribution,source,source_document\n" + "\n".join(
    [f"HNZI,{D(3)},1.2500,,Harbour,unit-prices.pdf", f"HNZI,{D(2)},1.2600,0.01,Harbour,unit-prices.pdf",
     f"MILF,{D(60)},2.1000,,Milford,factsheet-q3.pdf"]) + "\n"


def test_list_shows_every_fund_with_latest_nav_and_freshness_and_no_shares(api):
    r = api.get("/api/funds").json()
    assert r["can_edit"] is True and {f["ticker"] for f in r["funds"]} == {"HNZI", "MILF"}
    assert all(f["last"] is None and f["freshness"]["status"] == "no_data" and f["nav_count"] == 0 for f in r["funds"])
    assert r["default_stale_days"] == {"daily": 4, "weekly": 10, "monthly": 40, "quarterly": 100}
    api.post("/api/funds/import", files=up(NAVS))
    funds = {f["ticker"]: f for f in api.get("/api/funds").json()["funds"]}
    assert funds["HNZI"]["last"]["nav"] == 1.26 and funds["HNZI"]["freshness"]["status"] == "fresh" and funds["HNZI"]["nav_count"] == 2
    assert funds["MILF"]["freshness"]["status"] == "stale" and funds["MILF"]["freshness"]["age_days"] == 60
    assert funds["HNZI"]["last"]["source"] == "Harbour" and funds["HNZI"]["last"]["source_document"] == "unit-prices.pdf"


def test_preview_changes_nothing_and_matches_the_real_import(api):
    dry = api.post("/api/funds/import", files=up(NAVS), data={"dry_run": "true"}).json()
    assert dry["dry_run"] is True and dry["inserted"] == 3 and dry["rejected"] == []
    assert api.conn.execute("SELECT COUNT(*) FROM fund_nav").fetchone()[0] == 0
    real = api.post("/api/funds/import", files=up(NAVS)).json()
    assert real["dry_run"] is False and real["inserted"] == 3
    again = api.post("/api/funds/import", files=up(NAVS)).json()
    assert (again["inserted"], again["unchanged"]) == (0, 3)


def test_provenance_is_mandatory_but_defaults_can_supply_it(api):
    bare = f"fund,valuation_date,nav\nHNZI,{D(2)},1.25\n"
    r = api.post("/api/funds/import", files=up(bare)).json()
    assert r["inserted"] == 0 and "provenance required" in r["rejected"][0]["reason"]
    r2 = api.post("/api/funds/import", files=up(bare), data={"default_source": "Harbour", "default_document": "march.pdf"}).json()
    assert r2["inserted"] == 1
    row = api.conn.execute("SELECT source, source_document FROM fund_nav").fetchone()
    assert (row["source"], row["source_document"]) == ("Harbour", "march.pdf")


def test_the_file_name_is_the_default_source_document(api):
    r = api.post("/api/funds/import", files=up(f"fund,valuation_date,nav\nHNZI,{D(2)},1.25\n", "harbour-2026-12.csv"),
                 data={"default_source": "Harbour"}).json()
    assert r["inserted"] == 1
    assert api.conn.execute("SELECT source_document FROM fund_nav").fetchone()[0] == "harbour-2026-12.csv"


def test_bad_rows_are_reported_with_their_line_and_good_rows_still_saved(api):
    text = ("fund,valuation_date,nav,source,source_document\n"
            f"HNZI,{D(2)},1.25,H,d.pdf\nNOPE,{D(2)},1,H,d.pdf\nHNZI,{(TODAY + timedelta(days=3)).isoformat()},1,H,d.pdf\nHNZI,{D(4)},-1,H,d.pdf\nFPH,{D(2)},9,H,d.pdf\n")
    r = api.post("/api/funds/import", files=up(text)).json()
    assert r["inserted"] == 1 and [x["line"] for x in r["rejected"]] == [3, 4, 5, 6]
    assert "unknown or ambiguous fund" in r["rejected"][0]["reason"] and "future" in r["rejected"][1]["reason"]
    assert "unknown or ambiguous fund" in r["rejected"][3]["reason"]               # a share is not a fund


def test_alternative_headers_dates_and_delimiters_are_understood(api):
    text = f"Fund Name;Date;Unit Price;Source;Document\nHarbour NZ Index Shares Fund;{(TODAY - timedelta(days=2)).strftime('%d/%m/%Y')};1,25;H;d.pdf\n"
    # a decimal comma is NOT guessed at: it must be rejected, not misread as 125
    r = api.post("/api/funds/import", files=up(text)).json()
    assert r["inserted"] == 0 and "not a number" in r["rejected"][0]["reason"]
    ok = text.replace("1,25", "1.25")
    assert api.post("/api/funds/import", files=up(ok)).json()["inserted"] == 1


def test_history_shows_provenance_newest_first_and_only_for_funds(api):
    api.post("/api/funds/import", files=up(NAVS))
    h = api.get(f"/api/funds/{api.ids['HNZI']}/nav").json()
    assert h["fund"].startswith("Harbour") and [n["valuation_date"] for n in h["navs"]] == [D(2), D(3)]
    assert h["navs"][0]["source_document"] == "unit-prices.pdf" and h["navs"][0]["distribution"] == 0.01 and h["navs"][0]["imported_at"]
    assert api.get(f"/api/funds/{api.ids['FPH']}/nav").status_code == 404
    assert api.get("/api/funds/nope/nav").status_code == 404
    assert len(api.get(f"/api/funds/{api.ids['HNZI']}/nav", params={"limit": 1}).json()["navs"]) == 1


def test_per_fund_stale_thresholds_change_the_verdict(api):
    api.post("/api/funds/import", files=up(NAVS))
    milf = api.ids["MILF"]                                                       # last NAV is 60 days old
    assert api.put(f"/api/funds/{milf}/policy", json={"expected_cadence": "monthly"}).json()["status"] == "stale"      # 40-day default
    r = api.put(f"/api/funds/{milf}/policy", json={"expected_cadence": "quarterly"}).json()
    assert r["status"] == "fresh" and r["stale_after_days"] == 100                 # quarterly funds are not "stale" at 60 days
    r = api.put(f"/api/funds/{milf}/policy", json={"expected_cadence": "quarterly", "stale_after_days": 30}).json()
    assert r["status"] == "stale" and r["stale_after_days"] == 30
    fund = next(f for f in api.get("/api/funds").json()["funds"] if f["id"] == milf)
    assert fund["policy_is_explicit"] is True and fund["freshness"]["cadence"] == "quarterly"


@pytest.mark.parametrize("body", [{"expected_cadence": "hourly"}, {"expected_cadence": "daily", "stale_after_days": 0},
                                  {"expected_cadence": "daily", "stale_after_days": 9999}, {}])
def test_policy_validation(api, body):
    assert api.put(f"/api/funds/{api.ids['HNZI']}/policy", json=body).status_code == 422


def test_policy_for_a_share_or_unknown_id_is_404(api):
    assert api.put(f"/api/funds/{api.ids['FPH']}/policy", json={"expected_cadence": "daily"}).status_code == 404
    assert api.put("/api/funds/nope/policy", json={"expected_cadence": "daily"}).status_code == 404


def test_a_stale_fund_is_named_in_the_comparison_warnings_and_flagged(api):
    rows = [f"{t},{D(n)},{1 + n / 100:.4f},H,d.pdf" for t in ("HNZI", "MILF") for n in (20, 15, 10)]
    api.post("/api/funds/import", files=up("fund,valuation_date,nav,source,source_document\n" + "\n".join(rows) + "\n"))
    api.put(f"/api/funds/{api.ids['HNZI']}/policy", json={"expected_cadence": "weekly", "stale_after_days": 14})     # 10 days old: fresh
    api.put(f"/api/funds/{api.ids['MILF']}/policy", json={"expected_cadence": "daily", "stale_after_days": 2})       # 10 days old: stale
    j = api.post("/api/compare", json={"investment_ids": [api.ids["HNZI"], api.ids["MILF"]], "start": D(30), "end": D(0)}).json()
    assert any("Milford" in w and "stale" in w.lower() for w in j["warnings"])
    assert not any("Harbour" in w and "stale" in w.lower() for w in j["warnings"])
    rows_by = {r["ticker"]: r for r in j["table"]}
    assert "stale" in rows_by["MILF"]["flags"] and "stale" not in rows_by["HNZI"]["flags"] and "fund_nav" in rows_by["HNZI"]["flags"]
    meta = {m["investment_id"]: m for m in j["meta"]}
    assert meta[api.ids["MILF"]]["freshness"]["is_stale"] and not meta[api.ids["HNZI"]]["freshness"]["is_stale"]
    assert meta[api.ids["HNZI"]]["provenance"]["source_document"] == "d.pdf"


def test_only_approval_editors_may_import_or_change_thresholds():
    app, conn, ids = build(Settings(scheduler_enabled=False, default_user="alice", group_editors=frozenset({"carol"})))
    with TestClient(app) as c:
        assert c.get("/api/funds").json()["can_edit"] is False                    # everyone can read
        assert c.post("/api/funds/import", files=up(NAVS)).status_code == 403
        assert c.put(f"/api/funds/{ids['HNZI']}/policy", json={"expected_cadence": "daily"}).status_code == 403
        assert c.post("/api/funds/import", files=up(NAVS), headers=hdr("carol")).json()["inserted"] == 3
        assert c.put(f"/api/funds/{ids['HNZI']}/policy", json={"expected_cadence": "weekly"}, headers=hdr("carol")).status_code == 200
        assert conn.execute("SELECT COUNT(*) FROM fund_nav").fetchone()[0] == 3


def test_bad_uploads(api):
    assert api.post("/api/funds/import", files=up(b"", "x.csv")).status_code == 422
    assert api.post("/api/funds/import", files=up("a,b\n1,2", "x.pdf")).status_code == 422
    assert api.post("/api/funds/import", files=up(b"a\n" + b"x" * (MAX_BYTES + 5))).status_code == 413
    assert api.post("/api/funds/import").status_code == 422


def test_imports_are_audited_but_previews_are_not(api):
    api.post("/api/funds/import", files=up(NAVS), data={"dry_run": "true"})
    assert api.conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='import_fund_nav'").fetchone()[0] == 0
    api.post("/api/funds/import", files=up(NAVS))
    assert api.conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='import_fund_nav'").fetchone()[0] == 1
