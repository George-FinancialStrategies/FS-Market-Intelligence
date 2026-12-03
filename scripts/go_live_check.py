"""Go-live gate: is a real market-data provider allowed and ready to be used?

Usage:
  python scripts/go_live_check.py [--provider eodhd] [--db data/fsmi.db] [--matrix docs/data-licensing/RIGHTS_MATRIX.md]

Checks (see app/services/readiness.py): rights answered in writing, licence class, adapter enabled, API key present, and every
approved investment mapped to the provider. It never contacts the provider and never prints the key.
Exit code 1 if anything FAILs, so it can be used as a gate. With the fixture provider there is nothing to check (it is not market data).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.config import Settings, load_env_file
from app.db.connection import connect, migrate
from app.secrets import get_secret
from app.services import readiness as r

# One entry per real adapter. Add a line here when you add a provider (README: "How to add a data provider").
PROVIDERS = {
    "eodhd": {"matrix": "EODHD", "enabled_flag": "FS_EODHD_ENABLED", "licence_env": "FS_EODHD_LICENCE_CLASS", "key": "EODHD_API_KEY"},
}


def main() -> int:
    load_env_file()
    s = Settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--provider", default=s.provider)
    ap.add_argument("--db", type=Path, default=s.db_path)
    ap.add_argument("--matrix", type=Path, default=ROOT / "docs" / "data-licensing" / "RIGHTS_MATRIX.md")
    a = ap.parse_args()
    name = a.provider.lower()

    if name == "fixture":
        print("Provider is 'fixture': generated sample data, not market data. Nothing to check; it is never a go-live provider.")
        return 0
    spec = PROVIDERS.get(name)
    if spec is None:
        print(f"Unknown provider {name!r}. Known: {', '.join(sorted(PROVIDERS))}", file=sys.stderr)
        return 2

    try:
        has_key = bool(get_secret(spec["key"]))
    except RuntimeError:            # a configured secret file that cannot be read counts as "no key", with the reason elsewhere
        has_key = False
    conn = connect(a.db)
    migrate(conn)
    checks = [
        r.check_rights(a.matrix, spec["matrix"]),
        r.check_licence(os.environ.get(spec["licence_env"], "unconfirmed")),
        r.check_enabled(os.environ.get(spec["enabled_flag"], "").lower() in ("1", "true", "yes", "on"), spec["enabled_flag"]),
        r.check_key(has_key, spec["key"]),
        r.check_mappings(conn, name),
    ]
    print(r.render(name, checks))
    return 1 if r.overall(checks) == r.FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
