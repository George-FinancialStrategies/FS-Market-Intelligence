"""Phase 0: compare provider closes with a reference CSV you supply (about 30 sessions).

Reference CSV columns: symbol,date,close      e.g.  FPH,2026-11-27,29.84
Usage:
  python scripts/reconcile.py reference.csv [--universe config/test-universe.csv]
         [--provider fixture|eodhd] [--tolerance-pct 0.1] [--adjusted] [--show-ok]

Exit code is 1 if any symbol has a mismatch or missing provider close.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.config import Settings, load_env_file
from app.providers.base import ProviderError
from app.providers.registry import get_provider
from app.services.coverage import load_universe
from app.services.reconcile import load_reference, reconcile, render


async def main() -> int:
    load_env_file()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("reference", type=Path)
    ap.add_argument("--universe", type=Path, default=ROOT / "config" / "test-universe.csv")
    ap.add_argument("--provider")
    ap.add_argument("--tolerance-pct", type=float, default=0.1)
    ap.add_argument("--adjusted", action="store_true", help="compare adjusted_close, not raw close")
    ap.add_argument("--show-ok", action="store_true")
    a = ap.parse_args()

    settings = Settings(provider=a.provider.lower()) if a.provider else Settings()
    try:
        provider = get_provider(settings)
    except ProviderError as exc:
        print(f"Provider unavailable: {exc}", file=sys.stderr)
        return 2
    universe = {r.symbol: r for r in load_universe(a.universe, provider.name)}
    results = await reconcile(provider, universe, load_reference(a.reference),
                              a.tolerance_pct, a.adjusted)
    print(f"Provider: {provider.name}\n")
    print(render(results, a.tolerance_pct, a.show_ok))
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
