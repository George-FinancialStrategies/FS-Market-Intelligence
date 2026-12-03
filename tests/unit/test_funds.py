import io
from datetime import date

from app.services.funds import fund_freshness, import_navs, set_fund_policy
from app.services.investments import ImportRow, create_investment, import_row
from openpyxl import Workbook

TODAY = date(2026, 12, 2)
HEADER = "fund,valuation_date,nav,distribution,source,source_document\n"


def make_fund(conn, name="Harbour NZ Index Shares Fund", ticker="HNZI"):
    return import_row(conn, ImportRow(name, "FUND", "NZD", ticker)).investment_id


def nav_count(conn):
    return conn.execute("SELECT COUNT(*) FROM fund_nav").fetchone()[0]


def test_csv_import_with_provenance(conn):
    inv = make_fund(conn)
    csv = HEADER + "HNZI,2026-11-27,1.2345,,Harbour,unit-prices-2026-11-27.pdf\nHNZI,30/11/2026,1.2400,0.01,Harbour,unit-prices-2026-11-30.pdf\n"
    rep = import_navs(conn, "navs.csv", csv.encode(), today=TODAY)
    assert rep.ok and rep.inserted == 2
    r = conn.execute("SELECT * FROM fund_nav WHERE valuation_date='2026-11-30'").fetchone()
    assert r["nav"] == 1.24 and r["distribution"] == 0.01 and r["source"] == "Harbour"
    assert r["source_document"] == "unit-prices-2026-11-30.pdf" and r["investment_id"] == inv


def test_nz_date_order_is_day_first(conn):
    make_fund(conn)
    import_navs(conn, "n.csv", (HEADER + "HNZI,03/11/2026,1.0,,S,D\n").encode(), today=TODAY)
    assert conn.execute("SELECT valuation_date FROM fund_nav").fetchone()[0] == "2026-11-03"


def test_provenance_is_mandatory(conn):
    make_fund(conn)
    rep = import_navs(conn, "n.csv", (HEADER + "HNZI,2026-11-27,1.2,,,\n").encode(), today=TODAY)
    assert nav_count(conn) == 0 and "provenance" in rep.rejected[0][1]
    rep = import_navs(conn, "n.csv", (HEADER + "HNZI,2026-11-27,1.2,,,\n").encode(), today=TODAY,
                      default_source="Manager", default_document="n.csv")
    assert rep.ok and nav_count(conn) == 1


def test_bad_rows_are_reported_not_dropped(conn):
    make_fund(conn)
    csv = HEADER + ("HNZI,2026-11-27,-1,,S,D\n"           # negative
                    "HNZI,2027-01-01,1.0,,S,D\n"           # future
                    "HNZI,garbage,1.0,,S,D\n"
                    "NOPE,2026-11-27,1.0,,S,D\n"           # unknown fund
                    "HNZI,2026-11-26,1.0,,S,D\n")          # good
    rep = import_navs(conn, "n.csv", csv.encode(), today=TODAY)
    assert rep.inserted == 1 and [n for n, _ in rep.rejected] == [2, 3, 4, 5]
    assert "unknown" in rep.rejected[3][1]


def test_revision_unchanged_and_conflicting_duplicates(conn):
    make_fund(conn)
    row = "HNZI,2026-11-27,1.0,,S,D\n"
    import_navs(conn, "n.csv", (HEADER + row).encode(), today=TODAY)
    assert import_navs(conn, "n.csv", (HEADER + row).encode(), today=TODAY).unchanged == 1
    rep = import_navs(conn, "n.csv", (HEADER + "HNZI,2026-11-27,1.1,,S,D\n").encode(), today=TODAY)
    assert rep.updated == 1 and conn.execute("SELECT nav FROM fund_nav").fetchone()[0] == 1.1
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='nav_revised'").fetchone()[0] == 1
    rep = import_navs(conn, "n.csv", (HEADER + "HNZI,2026-11-26,1.0,,S,D\nHNZI,2026-11-26,2.0,,S,D\n").encode(), today=TODAY)
    assert len(rep.rejected) == 1 and "conflicting" in rep.rejected[0][1]


def test_xlsx_import(conn):
    make_fund(conn)
    wb = Workbook()
    ws = wb.active
    ws.append(["Fund", "Valuation_Date", "NAV", "Source", "Source_Document"])
    ws.append(["HNZI", date(2026, 11, 27), 1.5, "Harbour", "factsheet.xlsx"])
    buf = io.BytesIO()
    wb.save(buf)
    rep = import_navs(conn, "navs.xlsx", buf.getvalue(), today=TODAY)
    assert rep.ok and rep.inserted == 1


def test_ambiguous_fund_name_is_refused(conn):
    for t in ("TW1", "TW2"):   # direct inserts: import_row would (correctly) queue the second
        create_investment(conn, ImportRow("Twin Fund", "FUND", "NZD", t))
    rep = import_navs(conn, "n.csv", (HEADER + "Twin Fund,2026-11-27,1.0,,S,D\n").encode(), today=TODAY)
    assert nav_count(conn) == 0 and "ambiguous" in rep.rejected[0][1]


def test_per_fund_stale_thresholds(conn):
    daily, monthly = make_fund(conn, "Daily Fund", "DF"), make_fund(conn, "Monthly Fund", "MF")
    set_fund_policy(conn, monthly, "monthly")
    set_fund_policy(conn, daily, "daily", stale_after_days=2)
    csv = HEADER + "DF,2026-11-27,1,,S,D\nMF,2026-11-02,1,,S,D\n"
    import_navs(conn, "n.csv", csv.encode(), today=TODAY)
    d, m = fund_freshness(conn, daily, TODAY), fund_freshness(conn, monthly, TODAY)
    assert d["status"] == "stale" and d["age_days"] == 5 and d["stale_after_days"] == 2
    assert m["status"] == "fresh" and m["age_days"] == 30 and m["stale_after_days"] == 40
    empty = make_fund(conn, "Empty", "EM")
    assert fund_freshness(conn, empty, TODAY)["status"] == "no_data"
