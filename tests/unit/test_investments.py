from datetime import date

import pytest
from app.services.investments import (
    ImportRow,
    change_ticker,
    import_row,
    name_similarity,
    resolve_review,
    resolve_ticker,
    set_provider_mapping,
)


def row(**kw):
    base = {"fs_name": "Fisher & Paykel Healthcare", "type": "SHARE", "currency": "NZD",
            "ticker": "FPH", "venue_mic": "XNZE", "isin": "NZFAPE0001S2"}
    return ImportRow(**{**base, **kw})


def count(conn, table="investment"):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_create_then_exact_match(conn):
    a = import_row(conn, row())
    assert a.action == "created"
    b = import_row(conn, row())
    assert b.action == "matched" and b.investment_id == a.investment_id and count(conn) == 1


def test_same_isin_different_listing_is_a_separate_investment(conn):
    a = import_row(conn, row(fs_name="Dual listed co", ticker="DLC", isin="AU000000DLC1", venue_mic="XASX", currency="AUD"))
    b = import_row(conn, row(fs_name="Dual listed co NZ line", ticker="DLC", isin="AU000000DLC1", venue_mic="XNZE", currency="NZD"))
    assert a.action == b.action == "created" and a.investment_id != b.investment_id


def test_share_class_is_part_of_the_key(conn):
    a = import_row(conn, row(fs_name="Alpha Corp", ticker="ALP", isin="XX0001", share_class="A"))
    b = import_row(conn, row(fs_name="Alpha Corp B", ticker="ALPB", isin="XX0001", share_class="B"))
    assert a.investment_id != b.investment_id


def test_fuzzy_name_goes_to_review_never_auto_merged(conn):
    first = import_row(conn, row()).investment_id
    out = import_row(conn, row(fs_name="Fisher and Paykel Healthcare Ltd", ticker="FPHX", isin=None,
                               venue_mic="XASX", currency="AUD"), source_file="f.csv", row_number=7)
    assert out.action == "queued" and out.investment_id == first and out.review_id
    assert count(conn) == 1                                  # nothing merged, nothing created
    q = conn.execute("SELECT * FROM import_review_queue").fetchone()
    assert q["status"] == "open" and q["match_score"] >= 0.82 and q["row_number"] == 7


def test_review_decisions(conn):
    first = import_row(conn, row()).investment_id
    near = row(fs_name="Fisher & Paykel Healthcare Limited", ticker="FPH2", isin=None, currency="AUD", venue_mic="XASX")
    rid = import_row(conn, near).review_id
    assert resolve_review(conn, rid, "create", None) != first and count(conn) == 2
    rid2 = import_row(conn, row(fs_name="Fisher Paykel Healthcare", ticker="FPH3", isin=None, currency="USD", venue_mic="XNAS")).review_id
    assert resolve_review(conn, rid2, "reject", None) is None and count(conn) == 2
    with pytest.raises(LookupError):
        resolve_review(conn, rid2, "reject", None)           # already decided


def test_unrelated_names_do_not_queue(conn):
    import_row(conn, row())
    assert import_row(conn, row(fs_name="Mainfreight", ticker="MFT", isin=None)).action == "created"
    assert name_similarity("Mainfreight Ltd", "Mainfreight") > 0.9


def test_ticker_history_is_versioned(conn):
    inv = import_row(conn, row()).investment_id
    change_ticker(conn, inv, "FPH2", date(2025, 6, 1))
    assert resolve_ticker(conn, "FPH", "XNZE", date(2025, 1, 1)) == inv       # old ticker, old date
    assert resolve_ticker(conn, "FPH", "XNZE", date(2025, 7, 1)) is None      # retired
    assert resolve_ticker(conn, "FPH2", "XNZE", date(2025, 7, 1)) == inv
    assert resolve_ticker(conn, "FPH2", "XNZE", date(2025, 1, 1)) is None


def test_provider_mapping_carries_the_key(conn):
    inv = import_row(conn, row(share_class="ORD")).investment_id
    set_provider_mapping(conn, inv, "eodhd", "FPH.NZ")
    m = conn.execute("SELECT * FROM provider_mapping").fetchone()
    assert (m["isin"], m["share_class"], m["venue_mic"], m["currency"]) == ("NZFAPE0001S2", "ORD", "XNZE", "NZD")
    set_provider_mapping(conn, inv, "eodhd", "FPH.NZ2")       # update, not duplicate
    assert count(conn, "provider_mapping") == 1


def test_audit_log_records_creation(conn):
    import_row(conn, row())
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='create'").fetchone()[0] == 1


def test_similar_fx_pair_names_are_distinct_instruments_not_review_items(conn):
    a = import_row(conn, ImportRow("NZD/USD", "FX", "USD", "NZDUSD"))
    b = import_row(conn, ImportRow("NZD/AUD", "FX", "AUD", "NZDAUD"))
    assert a.action == b.action == "created" and a.investment_id != b.investment_id
    assert import_row(conn, ImportRow("NZD/USD", "FX", "USD", "NZDUSD")).action == "matched"   # exact still matches
    assert count(conn, "import_review_queue") == 0
