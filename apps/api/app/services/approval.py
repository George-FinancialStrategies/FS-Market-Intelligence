"""Approve, reject or deactivate investments (the screen behind the Data tab's approval card).

Only the privileged routes call this; the permission check lives in the API layer, like the master import.
Every change is written to the audit log with the previous value.
"""
from __future__ import annotations

import sqlite3

from app.services.audit import audit

STATUSES = ("approved", "pending", "rejected")
LIMIT = 200


def list_investments(conn: sqlite3.Connection, *, status: str | None = None, q: str | None = None,
                     limit: int = LIMIT) -> dict:
    """Newest first. status filters on approved_status; q matches name, ticker or ISIN (case-insensitive)."""
    where, args = [], []
    if status:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        where.append("i.approved_status = ?")
        args.append(status)
    if q and q.strip():
        like = f"%{q.strip().lower().replace('%', '').replace('_', '')}%"
        where.append("""(lower(i.fs_name) LIKE ? OR EXISTS (SELECT 1 FROM identifier d WHERE d.investment_id=i.id
                         AND d.scheme IN ('TICKER','ISIN') AND d.valid_to IS NULL AND lower(d.value) LIKE ?))""")
        args += [like, like]
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = conn.execute(
        f"""SELECT i.id, i.fs_name, i.type, i.currency, i.venue_mic, i.manager, i.approved_status, i.active, i.created_at,
                   (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL LIMIT 1) AS ticker,
                   (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='ISIN' AND d.valid_to IS NULL LIMIT 1) AS isin
            FROM investment i {clause} ORDER BY i.created_at DESC, i.fs_name LIMIT ?""", (*args, limit + 1)).fetchall()
    counts = {r["approved_status"]: r["n"] for r in conn.execute(
        "SELECT approved_status, COUNT(*) AS n FROM investment GROUP BY approved_status")}
    return {"items": [dict(r) for r in rows[:limit]], "truncated": len(rows) > limit,
            "counts": {s: counts.get(s, 0) for s in STATUSES}}


def set_approval(conn: sqlite3.Connection, investment_id: str, *, status: str | None, active: bool | None,
                 user_id: int | None) -> dict:
    """Change approved_status and/or active. Raises LookupError (unknown id) or ValueError (bad request)."""
    if status is None and active is None:
        raise ValueError("nothing to change: give a status and/or active")
    if status is not None and status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    cur = conn.execute("SELECT approved_status, active FROM investment WHERE id=?", (investment_id,)).fetchone()
    if cur is None:
        raise LookupError("unknown investment")
    sets: dict = {}
    if status is not None and status != cur["approved_status"]:
        sets["approved_status"] = status
    if active is not None and int(active) != cur["active"]:
        sets["active"] = int(active)
    if sets:
        conn.execute(f"UPDATE investment SET {', '.join(f'{k}=?' for k in sets)}, "
                     "updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (*sets.values(), investment_id))
        audit(conn, "approval_change", "investment", investment_id, user_id,
              {"from": {k: cur[k] for k in sets}, "to": sets})
    return {"id": investment_id, "approved_status": sets.get("approved_status", cur["approved_status"]),
            "active": bool(sets.get("active", cur["active"])), "changed": bool(sets)}
