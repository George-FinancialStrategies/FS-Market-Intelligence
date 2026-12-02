"""Back up the SQLite database safely (works while the server is running).

Usage:
  python scripts/backup_db.py [--db data/fsmi.db] [--out backups] [--keep 14]
  python scripts/backup_db.py --verify backups/fsmi-20261203-090000.db     # prove a backup can be restored

To restore: stop the server, copy the chosen backup over the database file, start the server.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.config import Settings, load_env_file
from app.services.backup import BackupError, backup, restore_check


def main() -> int:
    load_env_file()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", type=Path, default=Settings().db_path)
    ap.add_argument("--out", type=Path, default=ROOT / "backups")
    ap.add_argument("--keep", type=int, default=14, help="how many backups to keep (default 14)")
    ap.add_argument("--verify", type=Path, help="open this backup read-only and print its row counts")
    a = ap.parse_args()
    try:
        if a.verify:
            counts = restore_check(a.verify)
            print(f"{a.verify.name}: integrity ok")
            for table, n in counts.items():
                print(f"  {table:<18}{n:>9}")
            return 0
        dest = backup(a.db, a.out, keep=a.keep)
    except BackupError as exc:
        print(f"{'Verification' if a.verify else 'Backup'} failed: {exc}", file=sys.stderr)
        return 1
    print(f"Backup written and verified: {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
