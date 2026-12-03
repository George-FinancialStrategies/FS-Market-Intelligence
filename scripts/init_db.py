"""Create/upgrade the SQLite database and optionally load the test universe into the master.

Usage: python scripts/init_db.py [--db data/fsmi.db] [--seed-universe]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.config import Settings, load_env_file
from app.db.connection import open_db
from app.services.seed import APPROVED_GROUP, seed_universe


def main() -> None:
    load_env_file()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", type=Path, default=Settings().db_path)
    ap.add_argument("--seed-universe", action="store_true",
                    help="load config/test-universe.csv as approved investments and an approved group")
    a = ap.parse_args()
    conn = open_db(a.db)
    print(f"Database ready: {a.db}")
    if a.seed_universe:
        n = seed_universe(conn)
        print(f"Seeded {n} investments from config/test-universe.csv (approved group: {APPROVED_GROUP!r})")


if __name__ == "__main__":
    main()
