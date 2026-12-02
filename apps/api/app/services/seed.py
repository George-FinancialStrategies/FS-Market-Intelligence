"""Seed the investment master from config/test-universe.csv (dev, demo and e2e use)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.config import REPO_ROOT
from app.db.connection import transaction
from app.services.coverage import load_universe
from app.services.investments import ImportRow, import_row, set_provider_mapping

APPROVED_GROUP = "FS approved universe"


def seed_universe(conn: sqlite3.Connection, csv_path: Path | None = None) -> int:
    """Load the test universe as approved investments with fixture/eodhd mappings and an approved group."""
    path = csv_path or REPO_ROOT / "config" / "test-universe.csv"
    created = 0
    with transaction(conn):
        for r in load_universe(path, "eodhd"):
            out = import_row(conn, ImportRow(r.name, r.type, r.currency, r.symbol, r.venue_mic, r.isin))
            if out.action == "queued":
                raise RuntimeError(f"seed row {r.symbol!r} matched an existing name and went to the review queue; "
                                   "fix config/test-universe.csv so seeding is deterministic")
            if out.action == "created":
                conn.execute("UPDATE investment SET approved_status='approved' WHERE id=?", (out.investment_id,))
                for prov in ("eodhd", "fixture"):
                    set_provider_mapping(conn, out.investment_id, prov, r.provider_symbol)
                created += 1
        group = conn.execute("SELECT id FROM watchlist WHERE kind='approved_group' AND name=?",
                             (APPROVED_GROUP,)).fetchone()
        gid = group["id"] if group else conn.execute(
            "INSERT INTO watchlist(name, owner_user_id, kind) VALUES (?, NULL, 'approved_group')",
            (APPROVED_GROUP,)).lastrowid
        conn.execute(
            """INSERT OR IGNORE INTO watchlist_item(watchlist_id, investment_id, position)
               SELECT ?, i.id, ROW_NUMBER() OVER (ORDER BY i.type, i.fs_name) FROM investment i
               WHERE i.approved_status='approved' AND i.type NOT IN ('FX') AND i.active=1""", (gid,))
    return created
