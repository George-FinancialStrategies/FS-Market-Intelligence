"""SQLite connection (WAL, foreign keys on) and a small forward-only migration runner."""
from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.config import REPO_ROOT

MIGRATIONS_DIR = REPO_ROOT / "migrations"
_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    pass


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    p = str(path)
    if p != ":memory:":
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    if p != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE ... COMMIT/ROLLBACK (the connection is in autocommit mode)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def _files(directory: Path) -> list[tuple[int, str, Path]]:
    out = []
    for f in sorted(directory.glob("*.sql")):
        m = _NAME.match(f.name)
        if not m:
            raise MigrationError(f"bad migration filename {f.name!r} (want 0001_name.sql)")
        out.append((int(m.group(1)), f.name, f))
    versions = [v for v, _, _ in out]
    if len(set(versions)) != len(versions):
        raise MigrationError("duplicate migration version numbers")
    return out


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def migrate(conn: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations in order. Each runs atomically. Returns names applied."""
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migration (
        version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL,
        applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))""")
    applied = {r["version"]: r for r in conn.execute("SELECT * FROM schema_migration")}
    files = _files(directory)
    for v, name, path in files:
        if v in applied and applied[v]["checksum"] != _checksum(path):
            raise MigrationError(f"migration {name} was modified after being applied")
    known = {v for v, _, _ in files}
    if missing := sorted(set(applied) - known):
        raise MigrationError(f"database has migrations missing from disk: {missing}")
    done = []
    for v, name, path in files:
        if v in applied:
            continue
        script = path.read_text(encoding="utf-8")
        # name matches _NAME and the checksum is hex, so inlining them is safe. The bookkeeping
        # insert is inside the same transaction so a crash cannot leave a half-recorded migration.
        record = (f"INSERT INTO schema_migration(version, name, checksum) "
                  f"VALUES ({v}, '{name}', '{_checksum(path)}');")
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{script}\n{record}\nCOMMIT;")
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"{name} failed: {exc}") from exc
        done.append(name)
    return done


def open_db(path: str | Path) -> sqlite3.Connection:
    conn = connect(path)
    migrate(conn)
    return conn
