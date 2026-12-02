"""Create/upgrade the SQLite database and optionally load the test universe into the master.

Usage: python scripts/init_db.py [--db data/fsmi.db] [--seed-universe]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.config import Settings
from app.db.connection import open_db, transaction
from app.services.coverage import load_universe
from app.services.investments import ImportRow, import_row, set_provider_mapping


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", type=Path, default=Settings().db_path)
    ap.add_argument("--seed-universe", action="store_true",
                    help="load config/test-universe.csv as approved investments")
    a = ap.parse_args()
    conn = open_db(a.db)
    print(f"Database ready: {a.db}")
    if a.seed_universe:
        n = 0
        with transaction(conn):
            for r in load_universe(ROOT / "config" / "test-universe.csv", "eodhd"):
                out = import_row(conn, ImportRow(r.name, r.type, r.currency, r.symbol, r.venue_mic, r.isin))
                if out.action == "created":
                    conn.execute("UPDATE investment SET approved_status='approved' WHERE id=?",
                                 (out.investment_id,))
                    for prov in ("eodhd", "fixture"):
                        set_provider_mapping(conn, out.investment_id, prov, r.provider_symbol)
                    n += 1
        print(f"Seeded {n} investments from config/test-universe.csv")


if __name__ == "__main__":
    main()
