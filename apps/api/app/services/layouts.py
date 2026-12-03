"""Saved chart layouts, per user. Stores UI arrangement only (no market data, no client data)."""
from __future__ import annotations

import json
import re
import sqlite3

from app.db.connection import transaction
from app.services.audit import audit

VALID_COUNTS = (1, 2, 4)
VALID_TIMEFRAMES = ("1d", "1w", "1mo")
VALID_RANGES = ("1M", "3M", "6M", "1Y", "5Y", "MAX")
_INDICATOR_ID = re.compile(r"^[a-z0-9_]{1,24}$")
MAX_INDICATORS = 12


class LayoutError(ValueError):
    """Validation problem (HTTP 422)."""


class LayoutNotFound(LookupError):
    """Unknown layout, or not owned by this user (HTTP 404)."""


def validate(payload: dict, conn: sqlite3.Connection) -> None:
    name = (payload.get("name") or "").strip()
    if not name or len(name) > 80:
        raise LayoutError("name must be 1-80 characters")
    count = payload.get("panel_count")
    if count not in VALID_COUNTS:
        raise LayoutError(f"panel_count must be one of {VALID_COUNTS}")
    panels = payload.get("panels") or []
    if len(panels) > count:
        raise LayoutError("more panels than panel_count")
    slots = [p["slot"] for p in panels]
    if len(set(slots)) != len(slots):
        raise LayoutError("duplicate panel slot")
    for p in panels:
        if not 0 <= p["slot"] < count:
            raise LayoutError(f"panel slot {p['slot']} is outside 0..{count - 1}")
        if p["timeframe"] not in VALID_TIMEFRAMES:
            raise LayoutError(f"timeframe must be one of {VALID_TIMEFRAMES}")
        inds = p.get("indicators") or []
        if len(inds) > MAX_INDICATORS or len(set(inds)) != len(inds) or not all(_INDICATOR_ID.match(i) for i in inds):
            raise LayoutError("indicators must be up to 12 distinct ids like 'sma50'")
        for k, v in (p.get("options") or {}).items():
            if k != "range" or v not in VALID_RANGES:
                raise LayoutError(f"unsupported panel option {k!r}={v!r}")
        inv = p.get("investment_id")
        if inv and not conn.execute("SELECT 1 FROM investment WHERE id=? AND active=1", (inv,)).fetchone():
            raise LayoutError(f"unknown investment {inv}")


def _panels(conn: sqlite3.Connection, layout_id: int) -> list[dict]:
    return [{"slot": r["slot"], "investment_id": r["investment_id"], "timeframe": r["timeframe"],
             "indicators": json.loads(r["indicators_json"]), "options": json.loads(r["options_json"])}
            for r in conn.execute("SELECT * FROM layout_panel WHERE layout_id=? ORDER BY slot", (layout_id,))]


def _row(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "name": r["name"], "panel_count": r["panel_count"],
            "link_symbol": bool(r["link_symbol"]), "link_timeframe": bool(r["link_timeframe"]),
            "link_crosshair": bool(r["link_crosshair"]), "updated_at": r["updated_at"]}


def list_layouts(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    return [_row(r) for r in conn.execute("SELECT * FROM layout WHERE user_id=? ORDER BY lower(name)", (user_id,))]


def get_layout(conn: sqlite3.Connection, layout_id: int, user_id: int) -> dict:
    r = conn.execute("SELECT * FROM layout WHERE id=? AND user_id=?", (layout_id, user_id)).fetchone()
    if r is None:
        raise LayoutNotFound(f"layout {layout_id} not found")
    return {**_row(r), "panels": _panels(conn, layout_id)}


def save_layout(conn: sqlite3.Connection, user_id: int, payload: dict, layout_id: int | None = None) -> int:
    """Create (layout_id None) or replace a layout and all of its panels atomically."""
    validate(payload, conn)
    name = payload["name"].strip()
    try:
        with transaction(conn):
            if layout_id is None:
                cur = conn.execute(
                    "INSERT INTO layout(user_id, name, panel_count, link_symbol, link_timeframe, link_crosshair) "
                    "VALUES (?,?,?,?,?,?)",
                    (user_id, name, payload["panel_count"], int(payload["link_symbol"]),
                     int(payload["link_timeframe"]), int(payload["link_crosshair"])))
                layout_id = int(cur.lastrowid)
            else:
                if conn.execute("SELECT 1 FROM layout WHERE id=? AND user_id=?", (layout_id, user_id)).fetchone() is None:
                    raise LayoutNotFound(f"layout {layout_id} not found")
                conn.execute(
                    "UPDATE layout SET name=?, panel_count=?, link_symbol=?, link_timeframe=?, link_crosshair=?, "
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
                    (name, payload["panel_count"], int(payload["link_symbol"]), int(payload["link_timeframe"]),
                     int(payload["link_crosshair"]), layout_id))
                conn.execute("DELETE FROM layout_panel WHERE layout_id=?", (layout_id,))
            conn.executemany(
                "INSERT INTO layout_panel(layout_id, slot, investment_id, timeframe, indicators_json, options_json) "
                "VALUES (?,?,?,?,?,?)",
                [(layout_id, p["slot"], p.get("investment_id"), p["timeframe"], json.dumps(p.get("indicators") or []),
                  json.dumps(p.get("options") or {})) for p in payload.get("panels") or []])
            audit(conn, "save", "layout", layout_id, user_id, {"name": name, "panels": payload["panel_count"]})
    except sqlite3.IntegrityError:
        raise LayoutError(f"you already have a layout called {name!r}") from None
    return layout_id


def delete_layout(conn: sqlite3.Connection, layout_id: int, user_id: int) -> None:
    if conn.execute("SELECT 1 FROM layout WHERE id=? AND user_id=?", (layout_id, user_id)).fetchone() is None:
        raise LayoutNotFound(f"layout {layout_id} not found")
    with transaction(conn):
        conn.execute("DELETE FROM layout WHERE id=?", (layout_id,))
        audit(conn, "delete", "layout", layout_id, user_id)
