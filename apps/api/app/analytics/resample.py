"""Derive weekly/monthly bars locally from daily bars (never fetched separately)."""
from __future__ import annotations

from datetime import date

from app.providers.models import Bar, BarInterval, Flag


def _period_key(d: date, interval: BarInterval) -> tuple[int, int]:
    if interval is BarInterval.W1:
        iso = d.isocalendar()
        return (iso.year, iso.week)
    if interval is BarInterval.M1:
        return (d.year, d.month)
    raise ValueError(f"cannot resample to {interval}")


def resample(bars: list[Bar], interval: BarInterval) -> list[Bar]:
    """Aggregate daily bars. The bar date is the first session of the period, matching EODHD."""
    if interval is BarInterval.D1:
        return list(bars)
    out: list[Bar] = []
    group: list[Bar] = []
    key = None
    for b in sorted(bars, key=lambda x: x.date):
        k = _period_key(b.date, interval)
        if key is not None and k != key:
            out.append(_collapse(group))
            group = []
        key = k
        group.append(b)
    if group:
        out.append(_collapse(group))
    return out


def _collapse(g: list[Bar]) -> Bar:
    highs = [b.high for b in g if b.high is not None]
    lows = [b.low for b in g if b.low is not None]
    vols = [b.volume for b in g if b.volume is not None]
    flags = {f for b in g for f in b.quality_flags} | {Flag.DERIVED}
    return Bar(
        date=g[0].date, open=g[0].open, high=max(highs) if highs else None,
        low=min(lows) if lows else None, close=g[-1].close, adjusted_close=g[-1].adjusted_close,
        volume=sum(vols) if vols else None, quality_flags=tuple(sorted(flags)),
    )
