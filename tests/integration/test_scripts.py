"""Run the Phase 0 scripts as a user would, against the fixture provider (no API key)."""
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], check=False, cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, "FS_PROVIDER": "fixture"})


def test_check_coverage_passes_on_fixture_universe():
    p = run("scripts/check_coverage.py")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "0 FAIL of 19" in p.stdout and "FPH" in p.stdout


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
