"""Run the Phase 0 scripts as a user would, against the fixture provider (no API key)."""
import os
import subprocess
import sys
from datetime import UTC, date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], check=False, cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, "FS_PROVIDER": "fixture"})


def test_check_coverage_passes_on_fixture_universe():
    p = run("scripts/check_coverage.py")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "0 FAIL of 19" in p.stdout and "FPH" in p.stdout


def test_coverage_default_uses_each_venues_last_completed_session():
    """Regression: an NZ morning must not flag US instruments for a session that has not closed yet."""
    import asyncio
    from datetime import datetime

    from app.providers.fixture import FixtureProvider
    from app.services.coverage import check_instrument, load_universe

    now = datetime(2026, 12, 2, 20, 0, tzinfo=UTC)          # Thu 3 Dec 09:00 in Auckland (NZX not open yet); NYSE Wed 2 Dec not yet closed
    provider = FixtureProvider(now=now)
    rows = {r.symbol: r for r in load_universe(ROOT / "config" / "test-universe.csv", "eodhd")}

    async def run():
        return {s: await check_instrument(provider, rows[s], None, 30, now) for s in ("MSFT", "VOO", "FPH", "CBA")}

    results = asyncio.run(run())
    assert all(r.status in ("PASS", "WARN") for r in results.values()), {s: r.notes for s, r in results.items()}
    assert results["MSFT"].last_date.isoformat() == "2026-12-01"      # US: Tuesday's close is the latest completed
    assert results["FPH"].last_date.isoformat() == "2026-12-02"       # NZ: Thursday has not opened yet, Wednesday closed


def test_reconcile_script_flags_a_bad_reference(tmp_path):
    import asyncio

    from app.providers.fixture import FixtureProvider
    from app.providers.models import BarInterval, ProviderMapping

    async def closes():
        pr = FixtureProvider()
        inst = await pr.resolve(ProviderMapping("fixture", "FPH.NZ"))
        end = date.today() - timedelta(days=1)
        return (await pr.get_bars(inst, BarInterval.D1, end - timedelta(days=50), end)).bars

    bars = asyncio.run(closes())[-30:]
    ref = tmp_path / "ref.csv"
    ref.write_text("symbol,date,close\n" + "\n".join(
        f"FPH,{b.date},{b.close * (1.02 if i == 5 else 1):.4f}" for i, b in enumerate(bars)))
    p = run("scripts/reconcile.py", str(ref))
    assert p.returncode == 1 and "MISMATCH" in p.stdout and "FAIL" in p.stdout
