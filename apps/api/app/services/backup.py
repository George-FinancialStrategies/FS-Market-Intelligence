"""Safe online backups of the SQLite database.

Uses SQLite's backup API, so it is consistent even while the server is running in WAL mode (copying the .db
file by hand while it is in use can produce a corrupt or stale copy). Every backup is integrity-checked before
it is kept, and old ones are pruned.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

PREFIX = "fsmi-"


class BackupError(RuntimeError):
    pass


def backup(db_path: Path, out_dir: Path, *, keep: int = 14, now: datetime | None = None) -> Path:
    """Write a consistent copy of `db_path` into `out_dir` and prune to the newest `keep` backups."""
    db_path, out_dir = Path(db_path), Path(out_dir)
    if not db_path.is_file():
        raise BackupError(f"database not found: {db_path}")
    if keep < 1:
        raise BackupError("keep must be at least 1")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    dest = out_dir / f"{PREFIX}{stamp}.db"
    if dest.exists():
        raise BackupError(f"{dest.name} already exists: wait a second and retry")
    tmp = dest.with_suffix(".db.partial")
    src = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
            result = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
    except sqlite3.Error as exc:
        tmp.unlink(missing_ok=True)
        raise BackupError(f"backup failed: {exc}") from None
    finally:
        src.close()
    if result != "ok":
        tmp.unlink(missing_ok=True)
        raise BackupError(f"the backup failed its integrity check: {result}")
    tmp.replace(dest)                                    # only a verified file ever gets the final name
    for old in sorted(out_dir.glob(f"{PREFIX}*.db"))[:-keep]:
        old.unlink()
    return dest


def restore_check(backup_path: Path) -> dict[str, int]:
    """Open a backup read-only and report row counts: proof it can be restored."""
    con = sqlite3.connect(f"file:{Path(backup_path).as_posix()}?mode=ro", uri=True)
    try:
        if (result := con.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            raise BackupError(f"integrity check failed: {result}")
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("investment", "price_observation", "watchlist", "alert_rule", "layout", "fund_nav")}
    except sqlite3.Error as exc:                         # not a database, truncated, wrong schema...
        raise BackupError(f"not a usable backup: {exc}") from None
    finally:
        con.close()
