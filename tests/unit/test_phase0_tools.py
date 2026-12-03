from datetime import date
from pathlib import Path

from app.providers.fixture import FixtureProvider
from app.providers.models import BarInterval, ProviderMapping
from app.services.coverage import UniverseRow, check_instrument, load_universe
from app.services.reconcile import compare, reconcile

ROOT = Path(__file__).resolve().parents[2]
AS_OF = date(2026, 11, 27)
P = FixtureProvider(as_of=AS_OF)


def test_universe_csv_has_the_report_examples():
    syms = {r.symbol for r in load_universe(ROOT / "config" / "test-universe.csv", "eodhd")}
    assert {"FPH", "AIA", "MEL", "CEN", "MFT", "IFT", "CBA", "BHP", "CSL", "VAS", "MVW", "MSFT",
            "AAPL", "NVDA", "VOO", "VT", "ASML", "NZDUSD", "NZDAUD"} <= syms


async def test_fixture_universe_all_pass_or_warn():
    for row in load_universe(ROOT / "config" / "test-universe.csv", "eodhd"):
        res = await check_instrument(P, row, AS_OF)
        assert res.status in ("PASS", "WARN"), (row.symbol, res.notes)
        assert res.history_found and res.last_date and not res.gap_dates
        if row.type == "FX":
            assert res.dividends is None
        else:
            assert res.currency == row.currency


async def test_gap_is_detected_and_fails():
    row = UniverseRow("TESTGAP", "gap", "SHARE", "XNZE", "NZD", None, "TESTGAP.NZ")
    res = await check_instrument(P, row, AS_OF)
    assert res.status == "FAIL" and len(res.gap_dates) == 3


async def test_unknown_symbol_fails_cleanly():
    row = UniverseRow("NOPE", "x", "SHARE", "XNZE", "NZD", None, "NOPE.NZ")
    res = await check_instrument(P, row, AS_OF)
    assert res.status == "FAIL" and "NotFound" in res.notes[0]


async def test_wrong_currency_fails():
    row = UniverseRow("FPH", "x", "SHARE", "XNZE", "USD", None, "FPH.NZ")
    assert (await check_instrument(P, row, AS_OF)).status == "FAIL"


async def test_reconcile_detects_difference_and_missing():
    row = next(r for r in load_universe(ROOT / "config" / "test-universe.csv", "eodhd")
               if r.symbol == "FPH")
    inst = await P.resolve(ProviderMapping("fixture", row.provider_symbol))
    inst_bars = (await P.get_bars(inst, BarInterval.D1, date(2026, 11, 2), AS_OF)).bars
    ref = {b.date: b.close for b in inst_bars}
    ds = sorted(ref)
    ref[ds[0]] *= 1.05                         # 5% off
    ref[date(2026, 11, 29)] = 10.0             # a date the provider does not have
    res = (await reconcile(P, {"FPH": row}, {"FPH": ref}, tol_pct=0.1))[0]
    assert res.mismatched == 1 and res.missing_provider == 1 and not res.passed
    assert res.ok == len(ds) - 1 and res.short_reference


def test_compare_tolerance_boundary():
    s = compare("X", {date(2026, 1, 2): 100.0}, {date(2026, 1, 2): 100.1}, tol_pct=0.1)
    assert s.passed
    s = compare("X", {date(2026, 1, 2): 100.0}, {date(2026, 1, 2): 100.2}, tol_pct=0.1)
    assert not s.passed
