"""Reconcile provider closes against a reference CSV (e.g. exchange or issuer closes, 30 sessions).

Reference CSV columns: symbol,date,close   (date = YYYY-MM-DD; symbol = universe symbol).
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.providers.base import MarketDataProvider, ProviderError
from app.providers.models import BarInterval, ProviderInstrument
from app.services.coverage import UniverseRow

MIN_SESSIONS = 30


@dataclass
class Diff:
    symbol: str
    date: date
    reference: float
    provider: float | None
    abs_diff: float | None
    pct_diff: float | None
    status: str          # OK | MISMATCH | MISSING_PROVIDER


@dataclass
class SymbolSummary:
    symbol: str
    compared: int = 0
    ok: int = 0
    mismatched: int = 0
    missing_provider: int = 0
    max_abs_pct: float = 0.0
    short_reference: bool = False
    error: str | None = None
    diffs: list[Diff] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not (self.mismatched or self.missing_provider or self.error)


def load_reference(path: Path) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            out.setdefault(r["symbol"].strip(), {})[date.fromisoformat(r["date"].strip())] = float(
                r["close"])
    return out


def compare(symbol: str, reference: dict[date, float], provider_closes: dict[date, float],
            tol_pct: float) -> SymbolSummary:
    s = SymbolSummary(symbol, short_reference=len(reference) < MIN_SESSIONS)
    for d in sorted(reference):
        ref, got = reference[d], provider_closes.get(d)
        s.compared += 1
        if got is None:
            s.missing_provider += 1
            s.diffs.append(Diff(symbol, d, ref, None, None, None, "MISSING_PROVIDER"))
            continue
        pct = abs(got - ref) / abs(ref) * 100 if ref else float("inf")
        s.max_abs_pct = max(s.max_abs_pct, pct)
        ok = pct <= tol_pct
        s.ok += ok
        s.mismatched += not ok
        s.diffs.append(Diff(symbol, d, ref, got, got - ref, pct, "OK" if ok else "MISMATCH"))
    return s


async def reconcile(provider: MarketDataProvider, universe: dict[str, UniverseRow],
                    reference: dict[str, dict[date, float]], tol_pct: float = 0.1,
                    adjusted: bool = False) -> list[SymbolSummary]:
    results = []
    for symbol, ref in reference.items():
        row = universe.get(symbol)
        psym = row.provider_symbol if row else symbol
        try:
            if row and row.type == "FX":
                rates = await provider.get_fx(symbol[:3], symbol[3:6], min(ref), max(ref))
                closes = {r.date: r.rate for r in rates}
            else:
                inst = ProviderInstrument(provider.name, psym, type=row.type if row else "SHARE",
                                          venue_mic=row.venue_mic if row else None,
                                          currency=row.currency if row else None)
                ser = await provider.get_bars(inst, BarInterval.D1, min(ref), max(ref))
                closes = {b.date: (b.adjusted_close if adjusted and b.adjusted_close else b.close)
                          for b in ser.bars}
            results.append(compare(symbol, ref, closes, tol_pct))
        except ProviderError as exc:
            s = SymbolSummary(symbol, error=f"{type(exc).__name__}: {exc}")
            results.append(s)
    return results


def render(results: list[SymbolSummary], tol_pct: float, show_ok: bool = False) -> str:
    lines = [f"Reconciliation (tolerance {tol_pct}% of reference close)", ""]
    lines.append(f"{'Symbol':<10}{'Result':<8}{'Compared':>9}{'OK':>5}{'Mismatch':>9}"
                 f"{'Missing':>8}{'Max |diff| %':>14}  Notes")
    for s in results:
        notes = s.error or ("reference has < 30 sessions" if s.short_reference else "")
        lines.append(f"{s.symbol:<10}{('PASS' if s.passed else 'FAIL'):<8}{s.compared:>9}{s.ok:>5}"
                     f"{s.mismatched:>9}{s.missing_provider:>8}{s.max_abs_pct:>14.4f}  {notes}")
    bad = [d for s in results for d in s.diffs if show_ok or d.status != "OK"]
    if bad:
        lines += ["", f"{'Symbol':<10}{'Date':<12}{'Reference':>12}{'Provider':>12}{'Diff':>10}{'Diff %':>9}  Status"]
        for d in bad:
            prov = "-" if d.provider is None else f"{d.provider:.4f}"
            diff = "-" if d.abs_diff is None else f"{d.abs_diff:+.4f}"
            pct = "-" if d.pct_diff is None else f"{d.pct_diff:.3f}"
            lines.append(f"{d.symbol:<10}{d.date.isoformat():<12}{d.reference:>12.4f}{prov:>12}"
                         f"{diff:>10}{pct:>9}  {d.status}")
    return "\n".join(lines)
