"""Phase 0 coverage check: does the configured provider give usable history for each instrument?"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from app.providers.base import MarketDataProvider, ProviderError
from app.providers.models import Bar, BarInterval, ProviderInstrument
from app.services import calendars

HISTORY_FROM = date(2000, 1, 1)
# The fixture provider mirrors EODHD-style symbols (FPH.NZ), so it reads the eodhd_symbol column.
SYMBOL_COLUMN_ALIAS = {"fixture": "eodhd"}


@dataclass
class UniverseRow:
    symbol: str
    name: str
    type: str
    venue_mic: str | None
    currency: str
    isin: str | None
    provider_symbol: str


@dataclass
class CoverageResult:
    row: UniverseRow
    status: str = "FAIL"                 # PASS | WARN | FAIL
    history_found: bool = False
    bar_count: int = 0
    first_date: date | None = None
    last_close: float | None = None
    last_date: date | None = None
    gap_dates: list[date] = field(default_factory=list)
    stale: bool = False
    dividends: int | None = None         # None = not applicable (FX)
    splits: int | None = None
    currency: str | None = None
    currency_ok: bool = True
    quality_flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def load_universe(path: Path, provider: str) -> list[UniverseRow]:
    rows = []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            col = f"{SYMBOL_COLUMN_ALIAS.get(provider, provider)}_symbol"
            ps = (r.get(col) or r.get("provider_symbol") or r["symbol"]).strip()
            rows.append(UniverseRow(r["symbol"].strip(), r.get("name", ""), r.get("type", "SHARE"),
                                    (r.get("venue_mic") or "").strip() or None,
                                    r.get("currency", "").strip(), (r.get("isin") or "").strip() or None,
                                    ps))
    return rows


def evaluate(row: UniverseRow, bars, actions, fx_ccy: str | None, series_currency: str | None,
             flags: list[str], as_of: date, n_sessions: int) -> CoverageResult:
    """Pure evaluation so it is unit-testable without a provider."""
    res = CoverageResult(row)
    res.bar_count = len(bars)
    res.history_found = bool(bars)
    res.quality_flags = sorted(set(flags) | {f for b in bars[-n_sessions:] for f in b.quality_flags})
    if not bars:
        res.notes.append("no history returned")
        return res
    res.first_date, res.last_date, res.last_close = bars[0].date, bars[-1].date, bars[-1].close
    mic = row.venue_mic if row.type != "FX" else calendars.FX_MIC
    expected = calendars.previous_sessions(mic, as_of, n_sessions)
    have = {b.date for b in bars}
    res.gap_dates = [d for d in expected if d not in have]
    if res.gap_dates:
        res.notes.append(f"{len(res.gap_dates)} missing session(s) in last {n_sessions}")
    # Stale: more than one expected session has passed since the latest bar.
    res.stale = sum(1 for d in expected if d > res.last_date) > 1
    if res.stale:
        res.notes.append(f"latest bar {res.last_date} is behind {expected[-1]}")
    if row.type == "FX":
        res.currency = fx_ccy
    else:
        res.dividends = sum(1 for a in actions if a.action_type == "DIVIDEND")
        res.splits = sum(1 for a in actions if a.action_type == "SPLIT")
        res.currency = series_currency
    res.currency_ok = (not row.currency) or (res.currency or row.currency) == row.currency
    if not res.currency_ok:
        res.notes.append(f"currency {res.currency} != expected {row.currency}")
    if row.type in ("SHARE", "ETF") and res.dividends == 0:
        res.notes.append("no dividends in history")
    if any(f in res.quality_flags for f in ("no_adjusted_close", "ohlc_inconsistent")):
        res.notes.append("data quality flags present")
    hard_fail = (not res.history_found) or res.gap_dates or res.stale or not res.currency_ok
    informational = {"fixture_data", "delayed", "derived"}
    soft = any(f not in informational for f in res.quality_flags) or (
        row.type in ("SHARE", "ETF") and res.dividends == 0)
    res.status = "FAIL" if hard_fail else ("WARN" if soft else "PASS")
    return res


async def check_instrument(provider: MarketDataProvider, row: UniverseRow, as_of: date | None = None,
                           n_sessions: int = 30, now: datetime | None = None) -> CoverageResult:
    """`as_of=None` (default) checks each instrument against ITS venue's last completed session, so a
    New Zealand morning does not flag US stocks whose latest session has not closed yet."""
    if as_of is None:
        mic = calendars.FX_MIC if row.type == "FX" else row.venue_mic
        as_of = calendars.last_completed_session(mic, now or datetime.now(UTC))
    inst = ProviderInstrument(provider.name, row.provider_symbol, row.name, row.type,
                              row.venue_mic, row.currency or None, row.isin)
    try:
        if row.type == "FX":
            base, quote = row.symbol[:3], row.symbol[3:6]
            rates = await provider.get_fx(base, quote, HISTORY_FROM, as_of)
            bars = [Bar(r.date, None, None, None, r.rate, None, None) for r in rates]
            flags = list(rates[0].provenance.quality_flags) if rates else []
            return evaluate(row, bars, [], quote, quote, flags, as_of, n_sessions)
        series = await provider.get_bars(inst, BarInterval.D1, HISTORY_FROM, as_of)
        actions = await provider.get_corporate_actions(inst, HISTORY_FROM, as_of)
        return evaluate(row, series.bars, actions, None, series.currency,
                        list(series.provenance.quality_flags), as_of, n_sessions)
    except ProviderError as exc:
        res = CoverageResult(row)
        res.notes.append(f"{type(exc).__name__}: {exc}")
        return res


def render_table(results: list[CoverageResult]) -> str:
    head = ["Symbol", "Type", "Status", "History", "Last close", "Last date", "Gaps(30)",
            "Div", "Split", "Ccy", "Flags / notes"]
    lines = []
    for r in results:
        hist = f"{r.bar_count} from {r.first_date}" if r.history_found else "none"
        lines.append([
            r.row.symbol, r.row.type, r.status, hist,
            "-" if r.last_close is None else f"{r.last_close:.4f}".rstrip("0").rstrip("."),
            str(r.last_date or "-"), str(len(r.gap_dates)),
            "n/a" if r.dividends is None else str(r.dividends),
            "n/a" if r.splits is None else str(r.splits),
            r.currency or "-", "; ".join([*r.quality_flags, *r.notes]) or "-"])
    widths = [max(len(str(x[i])) for x in [head, *lines]) for i in range(len(head) - 1)]
    fmt = lambda x: "  ".join(str(c).ljust(w) for c, w in zip(x[:-1], widths)) + "  " + x[-1]
    out = [fmt(head), "  ".join("-" * w for w in widths) + "  -----"]
    out += [fmt(x) for x in lines]
    n = {s: sum(r.status == s for r in results) for s in ("PASS", "WARN", "FAIL")}
    out.append(f"\n{n['PASS']} PASS, {n['WARN']} WARN, {n['FAIL']} FAIL of {len(results)}")
    return "\n".join(out)
