"""Phase 0: print a pass/fail coverage table for the configured provider.

Usage:
  python scripts/check_coverage.py [--universe config/test-universe.csv] [--provider fixture|eodhd]
                                   [--sessions 30] [--as-of YYYY-MM-DD] [--json]

Exit code is 1 if any instrument FAILs. The fixture provider needs no API key.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.config import Settings, load_env_file
from app.providers.base import ProviderError
from app.providers.registry import get_provider
from app.services.coverage import check_instrument, load_universe, render_table


async def main() -> int:
    load_env_file()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--universe", type=Path, default=ROOT / "config" / "test-universe.csv")
    ap.add_argument("--provider", help="override FS_PROVIDER")
    ap.add_argument("--sessions", type=int, default=30)
    ap.add_argument("--as-of", type=date.fromisoformat, default=None,
                    help="check every instrument against this date (default: each venue's last completed session)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    a = ap.parse_args()

    base = Settings()
    settings = Settings(provider=a.provider.lower()) if a.provider else base
    try:
        provider = get_provider(settings)
    except ProviderError as exc:
        print(f"Provider unavailable: {exc}", file=sys.stderr)
        return 2
    rows = load_universe(a.universe, provider.name)
    caps = provider.capabilities()
    print(f"Provider: {provider.name}  licence_class={caps.licence_class}  as-of={a.as_of or 'last completed session per venue'}\n")
    results = [await check_instrument(provider, r, a.as_of, a.sessions) for r in rows]
    if a.json:
        print(json.dumps([asdict(r) for r in results], default=str, indent=2))
    else:
        print(render_table(results))
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
