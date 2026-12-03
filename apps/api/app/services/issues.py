"""data_quality_issue helpers: one open issue per (investment, provider, kind), resolved when fixed."""
from __future__ import annotations

import sqlite3
from datetime import datetime


def _ts(now: datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def raise_issue(conn: sqlite3.Connection, investment_id: str | None, provider: str | None,
                kind: str, severity: str, detail: str, now: datetime) -> None:
    row = conn.execute(
        "SELECT id FROM data_quality_issue WHERE COALESCE(investment_id,'')=COALESCE(?, '') AND "
        "COALESCE(provider,'')=COALESCE(?, '') AND kind=? AND resolved_at IS NULL",
        (investment_id, provider, kind)).fetchone()
    if row:
        conn.execute("UPDATE data_quality_issue SET last_seen=?, detail=?, severity=? WHERE id=?",
                     (_ts(now), detail, severity, row["id"]))
    else:
        conn.execute(
            "INSERT INTO data_quality_issue(investment_id, provider, kind, severity, detail, "
            "first_seen, last_seen) VALUES (?,?,?,?,?,?,?)",
            (investment_id, provider, kind, severity, detail, _ts(now), _ts(now)))


def resolve_issue(conn: sqlite3.Connection, investment_id: str | None, provider: str | None,
                  kind: str, now: datetime) -> None:
    conn.execute(
        "UPDATE data_quality_issue SET resolved_at=? WHERE COALESCE(investment_id,'')=COALESCE(?, '') "
        "AND COALESCE(provider,'')=COALESCE(?, '') AND kind=? AND resolved_at IS NULL",
        (_ts(now), investment_id, provider, kind))


def open_issues(conn: sqlite3.Connection, investment_id: str | None = None) -> list[dict]:
    sql = "SELECT * FROM data_quality_issue WHERE resolved_at IS NULL"
    args: tuple = ()
    if investment_id:
        sql, args = sql + " AND investment_id=?", (investment_id,)
    return [dict(r) for r in conn.execute(sql + " ORDER BY severity DESC, last_seen DESC", args)]
