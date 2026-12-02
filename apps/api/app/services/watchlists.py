"""Watchlists (personal) and approved groups (shared, approved investments only)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from app.db.connection import transaction
from app.services import bars as bars_svc
from app.services.audit import audit
from app.services.links import tradingview_url


class WatchlistError(ValueError):
    """Validation problem (HTTP 422)."""


class WatchlistNotFound(LookupError):
    """Unknown list or not visible to this user (HTTP 404)."""


class WatchlistForbidden(PermissionError):
    """User may not change this list (HTTP 403)."""


DEFAULT_NAME = "My watchlist"


def _visible(conn: sqlite3.Connection, watchlist_id: int, user_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM watchlist WHERE id=?", (watchlist_id,)).fetchone()
    if r is None or (r["kind"] == "personal" and r["owner_user_id"] != user_id):
        raise WatchlistNotFound(f"watchlist {watchlist_id} not found")
    return r


def _check_editable(row: sqlite3.Row, user_id: int, can_edit_groups: bool) -> None:
    if row["kind"] == "approved_group" and not can_edit_groups:
        raise WatchlistForbidden("you are not allowed to change approved groups")
    if row["kind"] == "personal" and row["owner_user_id"] != user_id:
        raise WatchlistNotFound("watchlist not found")


def readable_watchlist(conn: sqlite3.Connection, watchlist_id: int, user_id: int) -> sqlite3.Row:
    """The list if this user may see it (own personal list or any approved group)."""
    return _visible(conn, watchlist_id, user_id)


def editable_watchlist(conn: sqlite3.Connection, watchlist_id: int, user_id: int, can_edit_groups: bool) -> sqlite3.Row:
    """The list if this user may change it; raises WatchlistNotFound / WatchlistForbidden otherwise."""
    row = _visible(conn, watchlist_id, user_id)
    _check_editable(row, user_id, can_edit_groups)
    return row


def list_watchlists(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    if not conn.execute("SELECT 1 FROM watchlist WHERE owner_user_id=? LIMIT 1", (user_id,)).fetchone():
        conn.execute("INSERT INTO watchlist(name, owner_user_id, kind) VALUES (?,?, 'personal')",
                     (DEFAULT_NAME, user_id))
    rows = conn.execute(
        """SELECT w.id, w.name, w.kind, w.owner_user_id, w.created_at,
                  (SELECT COUNT(*) FROM watchlist_item i WHERE i.watchlist_id=w.id) AS item_count
           FROM watchlist w WHERE w.kind='approved_group' OR w.owner_user_id=?
           ORDER BY (w.kind='approved_group') DESC, lower(w.name)""", (user_id,)).fetchall()
    return [dict(r) for r in rows]


def create_watchlist(conn: sqlite3.Connection, user_id: int, name: str, kind: str = "personal",
                     can_edit_groups: bool = True) -> int:
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise WatchlistError("name must be 1-80 characters")
    if kind not in ("personal", "approved_group"):
        raise WatchlistError("kind must be personal or approved_group")
    if kind == "approved_group" and not can_edit_groups:
        raise WatchlistForbidden("you are not allowed to create approved groups")
    owner = user_id if kind == "personal" else None
    try:
        with transaction(conn):
            cur = conn.execute("INSERT INTO watchlist(name, owner_user_id, kind) VALUES (?,?,?)",
                               (name, owner, kind))
            audit(conn, "create", "watchlist", cur.lastrowid, user_id, {"name": name, "kind": kind})
    except sqlite3.IntegrityError:
        raise WatchlistError(f"a list called {name!r} already exists") from None
    return int(cur.lastrowid)


def rename_watchlist(conn: sqlite3.Connection, watchlist_id: int, user_id: int, name: str,
                     can_edit_groups: bool) -> None:
    row = _visible(conn, watchlist_id, user_id)
    _check_editable(row, user_id, can_edit_groups)
    name = (name or "").strip()
    if not name or len(name) > 80:
        raise WatchlistError("name must be 1-80 characters")
    try:
        with transaction(conn):
            conn.execute("UPDATE watchlist SET name=? WHERE id=?", (name, watchlist_id))
            audit(conn, "rename", "watchlist", watchlist_id, user_id, {"name": name})
    except sqlite3.IntegrityError:
        raise WatchlistError(f"a list called {name!r} already exists") from None


def delete_watchlist(conn: sqlite3.Connection, watchlist_id: int, user_id: int, can_edit_groups: bool) -> None:
    row = _visible(conn, watchlist_id, user_id)
    _check_editable(row, user_id, can_edit_groups)
    with transaction(conn):
        conn.execute("DELETE FROM watchlist WHERE id=?", (watchlist_id,))
        audit(conn, "delete", "watchlist", watchlist_id, user_id, {"name": row["name"]})


def _validate_investments(conn: sqlite3.Connection, ids: list[str], kind: str) -> None:
    for i in ids:
        r = conn.execute("SELECT fs_name, active, approved_status FROM investment WHERE id=?", (i,)).fetchone()
        if r is None or not r["active"]:
            raise WatchlistError(f"unknown or inactive investment {i}")
        if kind == "approved_group" and r["approved_status"] != "approved":
            raise WatchlistError(f"{r['fs_name']} is not approved, so it cannot join an approved group")


def set_items(conn: sqlite3.Connection, watchlist_id: int, user_id: int, ids: list[str],
              can_edit_groups: bool) -> list[str]:
    """Replace the list's contents (order preserved, duplicates dropped). Returns newly added ids."""
    row = _visible(conn, watchlist_id, user_id)
    _check_editable(row, user_id, can_edit_groups)
    ordered = list(dict.fromkeys(ids))
    _validate_investments(conn, ordered, row["kind"])
    before = {r["investment_id"] for r in conn.execute(
        "SELECT investment_id FROM watchlist_item WHERE watchlist_id=?", (watchlist_id,))}
    with transaction(conn):
        conn.execute("DELETE FROM watchlist_item WHERE watchlist_id=?", (watchlist_id,))
        conn.executemany("INSERT INTO watchlist_item(watchlist_id, investment_id, position) VALUES (?,?,?)",
                         [(watchlist_id, i, n) for n, i in enumerate(ordered)])
        audit(conn, "set_items", "watchlist", watchlist_id, user_id, {"count": len(ordered)})
    return [i for i in ordered if i not in before]


def add_item(conn: sqlite3.Connection, watchlist_id: int, user_id: int, investment_id: str,
             can_edit_groups: bool) -> bool:
    row = _visible(conn, watchlist_id, user_id)
    _check_editable(row, user_id, can_edit_groups)
    _validate_investments(conn, [investment_id], row["kind"])
    pos = conn.execute("SELECT COALESCE(MAX(position)+1, 0) FROM watchlist_item WHERE watchlist_id=?",
                       (watchlist_id,)).fetchone()[0]
    with transaction(conn):
        cur = conn.execute("INSERT OR IGNORE INTO watchlist_item(watchlist_id, investment_id, position) "
                           "VALUES (?,?,?)", (watchlist_id, investment_id, pos))
        if cur.rowcount:
            audit(conn, "add_item", "watchlist", watchlist_id, user_id, {"investment_id": investment_id})
    return bool(cur.rowcount)


def remove_item(conn: sqlite3.Connection, watchlist_id: int, user_id: int, investment_id: str,
                can_edit_groups: bool) -> None:
    row = _visible(conn, watchlist_id, user_id)
    _check_editable(row, user_id, can_edit_groups)
    with transaction(conn):
        conn.execute("DELETE FROM watchlist_item WHERE watchlist_id=? AND investment_id=?",
                     (watchlist_id, investment_id))
        audit(conn, "remove_item", "watchlist", watchlist_id, user_id, {"investment_id": investment_id})


def get_watchlist(conn: sqlite3.Connection, watchlist_id: int, user_id: int, source: str,
                  now: datetime, buffer_minutes: int = 45) -> dict:
    row = _visible(conn, watchlist_id, user_id)
    items = [summary(conn, r["investment_id"], source, now, buffer_minutes) for r in conn.execute(
        "SELECT investment_id FROM watchlist_item WHERE watchlist_id=? ORDER BY position", (watchlist_id,))]
    return {"id": row["id"], "name": row["name"], "kind": row["kind"], "items": items}


def item_ids(conn: sqlite3.Connection, watchlist_id: int) -> list[str]:
    return [r["investment_id"] for r in conn.execute(
        "SELECT investment_id FROM watchlist_item WHERE watchlist_id=? ORDER BY position", (watchlist_id,))]


def summary(conn: sqlite3.Connection, investment_id: str, source: str, now: datetime,
            buffer_minutes: int = 45) -> dict:
    """One watchlist row: identity, last close, day change and a freshness verdict (never a fetch)."""
    inv = conn.execute(
        "SELECT i.*, (SELECT value FROM identifier d WHERE d.investment_id=i.id AND d.scheme='TICKER' "
        "AND d.valid_to IS NULL LIMIT 1) AS ticker FROM investment i WHERE i.id=?", (investment_id,)).fetchone()
    last2 = conn.execute(
        "SELECT timestamp, close, licence_class, quality_flags FROM price_observation WHERE investment_id=? "
        "AND interval='1d' AND source=? ORDER BY timestamp DESC LIMIT 2", (investment_id, source)).fetchall()
    last_close = last2[0]["close"] if last2 else None
    change = (last2[0]["close"] / last2[1]["close"] - 1) if len(last2) == 2 and last2[1]["close"] else None
    fr = bars_svc.compute_freshness(conn, investment_id, "1d", source,
                                    date.fromisoformat(last2[0]["timestamp"]) if last2 else None, now,
                                    buffer_minutes) if inv["type"] != "FUND" else None
    return {"investment_id": investment_id, "ticker": inv["ticker"], "name": inv["fs_name"], "type": inv["type"],
            "currency": inv["currency"], "venue_mic": inv["venue_mic"], "approved_status": inv["approved_status"],
            "tradingview_url": tradingview_url(inv["ticker"], inv["venue_mic"], inv["type"]),
            "last_close": last_close, "change_pct": change,
            "last_date": last2[0]["timestamp"] if last2 else None,
            "licence_class": last2[0]["licence_class"] if last2 else None,
            "freshness": None if fr is None else {"status": fr.status, "is_stale": fr.is_stale,
                                                  "lag_sessions": fr.lag_sessions, "reason": fr.reason}}


def search(conn: sqlite3.Connection, query: str, limit: int = 20) -> list[dict]:
    """Ranked local search: exact ticker, ticker prefix, name prefix, then name contains."""
    q = query.strip()
    if not q:
        return []
    like_prefix, like_any = f"{q}%", f"%{q}%"
    rows = conn.execute(
        """SELECT i.id, i.fs_name AS name, i.type, i.venue_mic, i.currency, i.approved_status,
                  d.value AS ticker,
                  CASE WHEN lower(d.value)=lower(:q) THEN 0
                       WHEN d.value LIKE :p THEN 1
                       WHEN i.fs_name LIKE :p THEN 2
                       WHEN i.fs_name LIKE :a THEN 3 ELSE 4 END AS rank
           FROM investment i LEFT JOIN identifier d ON d.investment_id=i.id AND d.scheme='TICKER' AND d.valid_to IS NULL
           WHERE i.active=1 AND (d.value LIKE :p OR i.fs_name LIKE :a OR EXISTS (
                 SELECT 1 FROM identifier x WHERE x.investment_id=i.id AND x.valid_to IS NULL
                 AND x.scheme='ISIN' AND x.value LIKE :p))
           ORDER BY rank, (i.approved_status='approved') DESC, lower(i.fs_name) LIMIT :n""",
        {"q": q, "p": like_prefix, "a": like_any, "n": limit}).fetchall()
    out = [dict(r) for r in rows]
    for d in out:
        d.pop("rank")
    return out
