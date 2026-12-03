import sqlite3
from pathlib import Path

import pytest
from app.db.connection import MigrationError, connect, migrate, open_db, transaction

EXPECTED_TABLES = {
    "app_user", "investment", "identifier", "price_observation", "corporate_action", "fund_nav",
    "watchlist", "watchlist_item", "layout", "layout_panel", "alert_rule", "alert_event",
    "provider_mapping", "data_quality_issue", "audit_log", "import_review_queue", "fx_rate",
    "fund_policy", "exchange_calendar", "fetch_state", "indicator_cache", "schema_migration",
}


def tables(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_all_report_tables_exist(conn):
    assert EXPECTED_TABLES <= tables(conn)


def test_migrate_is_idempotent(conn):
    assert migrate(conn) == []
    on_disk = len(list((Path(__file__).resolve().parents[2] / "migrations").glob("*.sql")))
    assert conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0] == on_disk


def test_file_db_uses_wal_and_foreign_keys(tmp_path):
    c = open_db(tmp_path / "t.db")
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    c.close()


def test_modified_applied_migration_is_rejected(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "0001_a.sql").write_text("CREATE TABLE a(x);")
    c = connect(":memory:")
    migrate(c, d)
    (d / "0001_a.sql").write_text("CREATE TABLE a(x, y);")
    with pytest.raises(MigrationError, match="modified"):
        migrate(c, d)


def test_failed_migration_rolls_back_and_is_not_recorded(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "0001_a.sql").write_text("CREATE TABLE a(x);")
    (d / "0002_b.sql").write_text("CREATE TABLE b(x); CREATE TABLE a(x);")   # second statement fails
    c = connect(":memory:")
    with pytest.raises(MigrationError):
        migrate(c, d)
    assert "b" not in tables(c) and "a" in tables(c)
    assert [r[0] for r in c.execute("SELECT version FROM schema_migration")] == [1]


def test_foreign_keys_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO watchlist_item(watchlist_id, investment_id) VALUES (999, 'x')")


def _inv(conn, i="a", cur="NZD"):
    conn.execute("INSERT INTO investment(id, fs_name, type, currency) VALUES (?,?, 'SHARE', ?)", (i, i, cur))


def test_check_constraints(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO investment(id, fs_name, type, currency) VALUES ('x','x','BOND','NZD')")
    _inv(conn)
    with pytest.raises(sqlite3.IntegrityError):   # panel_count must be 1, 2 or 4
        conn.execute("INSERT INTO app_user(username) VALUES ('u')")
        conn.execute("INSERT INTO layout(user_id, name, panel_count) VALUES (1,'l',3)")
    with pytest.raises(sqlite3.IntegrityError):   # split needs a ratio
        conn.execute("INSERT INTO corporate_action(investment_id, action_type, ex_date, source) "
                     "VALUES ('a','SPLIT','2024-01-01','s')")


def test_alert_event_dedupes_by_rule_and_bar(conn):
    _inv(conn)
    conn.execute("INSERT INTO app_user(username) VALUES ('u')")
    conn.execute("INSERT INTO alert_rule(user_id, investment_id, kind, condition_json) VALUES (1,'a','price','{}')")
    ins = "INSERT INTO alert_event(rule_id, bar_timestamp, message, fired_at) VALUES (1,'2026-01-02','m','t')"
    conn.execute(ins)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(ins)


def test_current_identifier_is_unique_but_history_allowed(conn):
    _inv(conn, "a")
    _inv(conn, "b")
    ins = "INSERT INTO identifier(investment_id, scheme, value, exchange, valid_to) VALUES (?, 'TICKER', 'XYZ', 'XNZE', ?)"
    conn.execute(ins, ("a", "2020-01-01"))        # historical row
    conn.execute(ins, ("b", None))                # current row
    with pytest.raises(sqlite3.IntegrityError):   # a second *current* XYZ on the same venue
        conn.execute(ins, ("a", None))


def test_price_pk_prevents_duplicates(conn):
    _inv(conn)
    sql = ("INSERT INTO price_observation(investment_id, timestamp, interval, close, currency, source, "
           "ingested_at, retrieved_at, licence_class) VALUES ('a','2026-01-02','1d',1,'NZD','fixture','t','t','fixture')")
    conn.execute(sql)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


def test_transaction_rolls_back(conn):
    with pytest.raises(RuntimeError), transaction(conn):
        _inv(conn)
        raise RuntimeError
    assert conn.execute("SELECT COUNT(*) FROM investment").fetchone()[0] == 0


def test_real_migrations_dir_has_sequential_names():
    names = sorted(p.name for p in (Path(__file__).resolve().parents[2] / "migrations").glob("*.sql"))
    assert names[0].startswith("0001_")
