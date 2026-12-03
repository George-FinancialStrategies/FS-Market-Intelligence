import io

import pytest
from app.services import master_io
from app.services.audit import get_or_create_user
from app.services.investments import ImportRow, create_investment, set_provider_mapping
from app.services.tabular import read_table
from openpyxl import Workbook

HEAD = "fs_name,type,ticker,venue_mic,currency,isin,approved_status\n"
FPH = "Fisher & Paykel Healthcare,SHARE,FPH,XNZE,NZD,NZFAPE0001S2,"
CBA = "Commonwealth Bank of Australia,SHARE,CBA,XASX,AUD,AU000000CBA7,"


def imp(conn, text, *, can_approve=False, dry_run=False, name="m.csv", user=None):
    return master_io.import_master(conn, name, text.encode() if isinstance(text, str) else text, user_id=user,
                                   can_approve=can_approve, dry_run=dry_run)


def count(conn, table="investment"):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class TestImport:
    def test_new_rows_are_created_pending_with_identifiers(self, conn):
        r = imp(conn, HEAD + FPH + "\n" + CBA + "\n")
        assert (r.count("created"), r.count("error")) == (2, 0)
        row = conn.execute("SELECT * FROM investment WHERE fs_name LIKE 'Fisher%'").fetchone()
        assert row["approved_status"] == "pending" and row["currency"] == "NZD" and row["venue_mic"] == "XNZE"
        ids = {(i["scheme"], i["value"]) for i in conn.execute("SELECT * FROM identifier WHERE investment_id=?", (row["id"],))}
        assert ids == {("TICKER", "FPH"), ("ISIN", "NZFAPE0001S2")}

    def test_reimporting_the_same_file_changes_nothing(self, conn):
        imp(conn, HEAD + FPH + "\n")
        r = imp(conn, HEAD + FPH + "\n")
        assert (r.count("matched"), r.count("created")) == (1, 0) and count(conn) == 1
        assert r.rows[0].message == "already in the master, unchanged"

    def test_duplicate_rows_within_a_file_collapse_to_one_investment(self, conn):
        r = imp(conn, HEAD + FPH + "\n" + FPH + "\n")
        assert (r.count("created"), r.count("matched")) == (1, 1) and count(conn) == 1

    def test_aliases_and_case_and_spacing_are_tolerated(self, conn):
        r = imp(conn, "Name, Symbol ,Exchange,CCY,Type\nMeridian Energy,mel,xnze,nzd,share\n")
        assert r.count("created") == 1
        assert conn.execute("SELECT value FROM identifier WHERE scheme='TICKER'").fetchone()[0] == "MEL"

    def test_xlsx_is_accepted(self, conn):
        wb = Workbook()
        ws = wb.active
        ws.append(["fs_name", "type", "ticker", "venue_mic", "currency"])
        ws.append(["Auckland Airport", "SHARE", "AIA", "XNZE", "NZD"])
        buf = io.BytesIO()
        wb.save(buf)
        assert imp(conn, buf.getvalue(), name="m.xlsx").count("created") == 1

    @pytest.mark.parametrize("row,fragment", [
        (",SHARE,FPH,XNZE,NZD,,", "fs_name is required"),
        ("X,BOND,FPH,XNZE,NZD,,", "type must be one of"),
        ("X,SHARE,FPH,XNZE,NZ,,", "3-letter"),
        ("X,SHARE,FPH,XNZE,12D,,", "3-letter"),
        ("X,SHARE,FPH,NZX,NZD,,", "4-character"),
        ("X,SHARE,FPH,,NZD,,", "venue_mic is required for shares and ETFs"),
        ("X,ETF,VOO,,USD,,", "venue_mic is required"),
        ("X,SHARE,,XNZE,NZD,,", "ticker or an ISIN"),
        ("X,SHARE,FPH,XNZE,NZD,NZFAPE0001S3,", "not valid"),
        ("X,SHARE,FPH,XNZE,NZD,,maybe", "approved_status must be"),
    ])
    def test_every_validation_rule_reports_a_clear_error_and_creates_nothing(self, conn, row, fragment):
        r = imp(conn, HEAD + row + "\n")
        assert r.rows[0].status == "error" and fragment in r.rows[0].message
        assert count(conn) == 0

    def test_a_bad_row_never_stops_the_good_ones_and_line_numbers_are_exact(self, conn):
        r = imp(conn, HEAD + FPH + "\n" + "X,BOND,Z,XNZE,NZD,,\n" + CBA + "\n")
        assert [x.status for x in r.rows] == ["created", "error", "created"] and [x.line for x in r.rows] == [2, 3, 4]
        assert count(conn) == 2

    def test_fx_and_funds_need_no_venue(self, conn):
        r = imp(conn, "fs_name,type,ticker,currency\nNZD/USD,FX,NZDUSD,USD\nHarbour NZ Index Shares,FUND,HNZI,NZD\n")
        assert (r.count("created"), r.count("error")) == (2, 0)

    def test_a_similar_name_goes_to_the_review_queue_and_is_never_merged(self, conn):
        imp(conn, HEAD + FPH + "\n")
        r = imp(conn, HEAD + "Fisher and Paykel Healthcare Ltd,SHARE,FPHX,XASX,AUD,,\n")
        assert r.rows[0].status == "queued" and r.rows[0].review_id and "not merged" in r.rows[0].message
        assert count(conn) == 1                                                     # nothing created, nothing merged
        q = master_io.list_review(conn)
        assert len(q) == 1 and q[0]["row"]["ticker"] == "FPHX" and q[0]["candidate"]["ticker"] == "FPH"
        assert q[0]["match_score"] >= 0.82 and q[0]["source_file"] == "m.csv" and q[0]["row_number"] == 2

    def test_a_known_isin_on_another_venue_is_a_new_listing_not_a_review_item(self, conn):
        imp(conn, HEAD + FPH + "\n")
        r = imp(conn, HEAD + "Fisher & Paykel Healthcare,SHARE,FPH,XASX,AUD,NZFAPE0001S2,\n")
        assert r.rows[0].status == "created" and count(conn) == 2


class TestApprovalIsPrivileged:
    def test_non_editors_cannot_approve_on_import(self, conn):
        r = imp(conn, HEAD + FPH.replace("NZFAPE0001S2,", "NZFAPE0001S2,approved") + "\n", can_approve=False)
        assert r.rows[0].status == "created" and "pending: approval needs an approval editor" in r.rows[0].message
        assert conn.execute("SELECT approved_status FROM investment").fetchone()[0] == "pending"

    def test_editors_can_create_approved(self, conn):
        imp(conn, HEAD + FPH.replace("NZFAPE0001S2,", "NZFAPE0001S2,approved") + "\n", can_approve=True)
        assert conn.execute("SELECT approved_status FROM investment").fetchone()[0] == "approved"

    def test_bulk_approval_by_reimport_needs_an_editor(self, conn):
        imp(conn, HEAD + FPH + "\n")
        r = imp(conn, HEAD + FPH.replace("NZFAPE0001S2,", "NZFAPE0001S2,approved") + "\n", can_approve=False)
        assert r.rows[0].status == "matched" and "ignored: needs an approval editor" in r.rows[0].message
        assert conn.execute("SELECT approved_status FROM investment").fetchone()[0] == "pending"
        r = imp(conn, HEAD + FPH.replace("NZFAPE0001S2,", "NZFAPE0001S2,approved") + "\n", can_approve=True)
        assert r.rows[0].status == "updated" and "pending -> approved" in r.rows[0].message
        assert conn.execute("SELECT approved_status FROM investment").fetchone()[0] == "approved"

    def test_deactivation_needs_an_editor_too(self, conn):
        imp(conn, "fs_name,type,ticker,venue_mic,currency,active\nFisher,SHARE,FPH,XNZE,NZD,\n")
        deact = "fs_name,type,ticker,venue_mic,currency,active\nFisher,SHARE,FPH,XNZE,NZD,no\n"
        assert imp(conn, deact, can_approve=False).rows[0].status == "matched"
        assert conn.execute("SELECT active FROM investment").fetchone()[0] == 1
        assert imp(conn, deact, can_approve=True).rows[0].status == "updated"
        assert conn.execute("SELECT active FROM investment").fetchone()[0] == 0

    def test_matched_rows_only_fill_blank_metadata_never_overwrite(self, conn):
        imp(conn, "fs_name,type,ticker,venue_mic,currency,manager,style\nFisher,SHARE,FPH,XNZE,NZD,Original,\n")
        r = imp(conn, "fs_name,type,ticker,venue_mic,currency,manager,style\nFisher,SHARE,FPH,XNZE,NZD,Someone Else,Growth\n")
        row = conn.execute("SELECT manager, style FROM investment").fetchone()
        assert (row["manager"], row["style"]) == ("Original", "Growth") and r.rows[0].status == "updated"
        assert "style filled in" in r.rows[0].message and "manager" not in r.rows[0].message


class TestProviderMappings:
    def test_map_columns_set_provider_symbols(self, conn):
        imp(conn, "fs_name,type,ticker,venue_mic,currency,map_eodhd,map_fixture\nFisher,SHARE,FPH,XNZE,NZD,FPH.NZ,FPH.NZ\n")
        got = {r["provider"]: r["provider_symbol"] for r in conn.execute("SELECT * FROM provider_mapping")}
        assert got == {"eodhd": "FPH.NZ", "fixture": "FPH.NZ"}

    def test_a_symbol_already_used_by_another_investment_rejects_only_that_row(self, conn):
        imp(conn, "fs_name,type,ticker,venue_mic,currency,map_eodhd\nFisher,SHARE,FPH,XNZE,NZD,FPH.NZ\n")
        r = imp(conn, "fs_name,type,ticker,venue_mic,currency,map_eodhd\nAirport,SHARE,AIA,XNZE,NZD,FPH.NZ\nMeridian,SHARE,MEL,XNZE,NZD,MEL.NZ\n")
        assert [x.status for x in r.rows] == ["error", "created"]
        assert "already mapped to a different investment" in r.rows[0].message
        assert conn.execute("SELECT COUNT(*) FROM investment WHERE fs_name='Airport'").fetchone()[0] == 0   # rolled back with the row


class TestDryRun:
    def test_preview_is_exactly_what_an_import_does_but_writes_nothing(self, conn):
        imp(conn, HEAD + FPH + "\n")
        before = (count(conn), count(conn, "identifier"), count(conn, "audit_log"), count(conn, "import_review_queue"))
        text = HEAD + FPH + "\n" + CBA + "\nFisher and Paykel Healthcare Ltd,SHARE,FPHX,XASX,AUD,,\nbad,BOND,X,XNZE,NZD,,\n"
        dry = imp(conn, text, dry_run=True)
        assert (count(conn), count(conn, "identifier"), count(conn, "audit_log"), count(conn, "import_review_queue")) == before
        real = imp(conn, text)
        assert [(r.status, r.line, r.message) for r in dry.rows] == [(r.status, r.line, r.message) for r in real.rows]
        assert dry.as_dict()["dry_run"] is True and real.as_dict()["dry_run"] is False
        assert count(conn) == before[0] + 1

    def test_a_crash_midway_rolls_everything_back(self, conn, monkeypatch):
        calls = {"n": 0}
        real = master_io.import_row

        def boom(*a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("disk on fire")
            return real(*a, **k)

        monkeypatch.setattr(master_io, "import_row", boom)
        with pytest.raises(RuntimeError):
            imp(conn, HEAD + FPH + "\n" + CBA + "\n")
        assert count(conn) == 0 and not conn.in_transaction


class TestExport:
    def build(self, conn):
        a = create_investment(conn, ImportRow("Fisher & Paykel Healthcare", "SHARE", "NZD", "FPH", "XNZE", "NZFAPE0001S2"), approved_status="approved")
        b = create_investment(conn, ImportRow("Meridian Energy", "SHARE", "NZD", "MEL", "XNZE"))
        c = create_investment(conn, ImportRow("Old Co", "SHARE", "NZD", "OLD", "XNZE"), approved_status="approved")
        conn.execute("UPDATE investment SET active=0 WHERE id=?", (c,))
        set_provider_mapping(conn, a, "eodhd", "FPH.NZ")
        set_provider_mapping(conn, b, "fixture", "MEL.NZ")

    def test_everything_by_default_with_status_and_provider_columns(self, conn):
        self.build(conn)
        headers, rows = read_table("e.csv", master_io.export_master(conn))
        assert headers[:4] == ["fs_name", "type", "ticker", "venue_mic"] and {"map_eodhd", "map_fixture"} <= set(headers)
        by = {r["ticker"]: r for _, r in rows}
        assert set(by) == {"FPH", "MEL", "OLD"}                                       # inactive and pending included
        assert by["FPH"]["approved_status"] == "approved" and by["MEL"]["approved_status"] == "pending"
        assert by["OLD"]["active"] == "no" and by["FPH"]["map_eodhd"] == "FPH.NZ" and by["MEL"]["map_eodhd"] == ""

    def test_approved_only_excludes_pending_and_inactive(self, conn):
        self.build(conn)
        _, rows = read_table("e.csv", master_io.export_master(conn, "approved"))
        assert [r["ticker"] for _, r in rows] == ["FPH"]

    def test_export_then_import_is_a_lossless_round_trip(self, conn):
        self.build(conn)
        data = master_io.export_master(conn)
        before = conn.execute("SELECT fs_name, type, currency, venue_mic, approved_status, active FROM investment ORDER BY fs_name").fetchall()
        r = imp(conn, data, can_approve=True)
        assert (r.count("created"), r.count("queued"), r.count("error")) == (0, 0, 0)
        assert r.count("matched") == 3
        after = conn.execute("SELECT fs_name, type, currency, venue_mic, approved_status, active FROM investment ORDER BY fs_name").fetchall()
        assert [tuple(x) for x in after] == [tuple(x) for x in before]

    def test_dangerous_names_are_neutralised_and_still_round_trip(self, conn):
        create_investment(conn, ImportRow('=HYPERLINK("http://evil","x")', "SHARE", "NZD", "EVL", "XNZE"))
        data = master_io.export_master(conn)
        assert b"'=HYPERLINK" in data and b",=HYPERLINK" not in data and not data.split(b"\r\n")[1].startswith(b"=")
        r = imp(conn, data)
        assert r.count("matched") == 1 and count(conn) == 1


def test_import_is_audited_with_counts_but_not_on_dry_run(conn):
    uid = get_or_create_user(conn, "alice")
    imp(conn, HEAD + FPH + "\n", user=uid, dry_run=True)
    assert count(conn, "audit_log") == 0
    imp(conn, HEAD + FPH + "\n", user=uid)
    row = conn.execute("SELECT action, user_id, detail_json FROM audit_log WHERE action='import_master'").fetchone()
    assert row["user_id"] == uid and '"created": 1' in row["detail_json"]


class TestAddingIsinsToExistingInvestments:
    """The common workflow: export the master, fill in ISINs in Excel, import it back."""

    NO_ISIN = "fs_name,type,ticker,venue_mic,currency,isin\nFisher & Paykel Healthcare,SHARE,FPH,XNZE,NZD,\n"
    WITH_ISIN = "fs_name,type,ticker,venue_mic,currency,isin\nFisher & Paykel Healthcare,SHARE,FPH,XNZE,NZD,NZFAPE0001S2\n"

    def isins(self, conn):
        return [r[0] for r in conn.execute("SELECT value FROM identifier WHERE scheme='ISIN' AND valid_to IS NULL")]

    def test_an_isin_for_a_known_ticker_attaches_instead_of_going_to_review(self, conn):
        imp(conn, self.NO_ISIN)
        r = imp(conn, self.WITH_ISIN)
        assert r.rows[0].status == "updated" and "ISIN NZFAPE0001S2 added" in r.rows[0].message
        assert count(conn) == 1 and count(conn, "import_review_queue") == 0
        assert self.isins(conn) == ["NZFAPE0001S2"]

    def test_importing_the_same_isin_again_is_then_simply_unchanged(self, conn):
        imp(conn, self.NO_ISIN)
        imp(conn, self.WITH_ISIN)
        r = imp(conn, self.WITH_ISIN)
        assert r.rows[0].status == "matched" and self.isins(conn) == ["NZFAPE0001S2"]

    def test_a_different_isin_than_the_one_on_record_is_a_conflict_and_changes_nothing(self, conn):
        imp(conn, self.WITH_ISIN)
        other = self.WITH_ISIN.replace("NZFAPE0001S2", "US0378331005")          # a valid ISIN, but not FPH's
        r = imp(conn, other)
        assert r.rows[0].status == "error" and "already recorded with ISIN NZFAPE0001S2" in r.rows[0].message
        assert self.isins(conn) == ["NZFAPE0001S2"] and count(conn) == 1

    def test_a_dry_run_reports_the_attach_without_doing_it(self, conn):
        imp(conn, self.NO_ISIN)
        r = imp(conn, self.WITH_ISIN, dry_run=True)
        assert r.rows[0].status == "updated" and self.isins(conn) == []

    def test_a_different_venue_with_the_same_isin_is_still_a_separate_listing(self, conn):
        imp(conn, self.WITH_ISIN)
        r = imp(conn, "fs_name,type,ticker,venue_mic,currency,isin\nFisher & Paykel Healthcare,SHARE,FPH,XASX,AUD,NZFAPE0001S2\n")
        assert r.rows[0].status == "created" and count(conn) == 2
