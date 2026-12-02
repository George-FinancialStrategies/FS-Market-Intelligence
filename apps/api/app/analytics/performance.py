"""Performance maths. Pure functions, no I/O.

Conventions (from the research report):
  * price return      R = P_t / P_0 - 1
  * total return      TR_t = TR_{t-1} * (P_t + D_t) / P_{t-1}   (splits adjusted consistently)
  * daily return      r_t = V_t / V_{t-1} - 1  (only between consecutive observed sessions)
  * cumulative        R_cum = V_end / V_start - 1
  * annualised        R_ann = (1 + R_cum)^(1/Y) - 1, Y in years (days / 365.25)
  * volatility        sd(r_t, ddof=1) * sqrt(periods_per_year)   (252 for daily)
  * max drawdown      min_t( V_t / max_{u<=t} V_u - 1 )
  * NZD conversion    1 + R_NZD = (1 + R_local) * (1 + R_FX)
  * normalised        100 * V_t / V_start, all series exactly 100 on the common start date

Series are dict[date, float] of OBSERVED values. Nothing here fills a missing date: a missing
observation is simply absent, and statistics only use pairs that really are consecutive sessions.
"""
from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

Series = dict[date, float]

TRADING_DAYS = 252
DAYS_PER_YEAR = 365.25
# Annualise only windows of about a year or more. A "1 year" window built from trading sessions is a few
# days short of 365.25 (it starts on the first session after the cut-off), so allow for that edge.
MIN_ANNUALISE_YEARS = 0.95
MINOR_UNITS = {"GBX": ("GBP", 100.0), "GBp": ("GBP", 100.0), "ZAc": ("ZAR", 100.0)}


class MissingFx(LookupError):
    pass


# --------------------------------------------------------------------------- basic returns
def price_return(p0: float, p1: float) -> float:
    if p0 <= 0:
        raise ValueError("start price must be positive")
    return p1 / p0 - 1


def compound_returns(*rs: float) -> float:
    """(1+r1)(1+r2)... - 1. For NZD: compound_returns(R_local, R_fx). Never add percentages."""
    out = 1.0
    for r in rs:
        out *= 1 + r
    return out - 1


def years_between(d0: date, d1: date) -> float:
    return (d1 - d0).days / DAYS_PER_YEAR


def annualise(cumulative: float, years: float) -> float | None:
    if years <= 0 or 1 + cumulative <= 0:
        return None
    return (1 + cumulative) ** (1 / years) - 1


# --------------------------------------------------------------------------- splits / total return
@dataclass
class AdjustedSeries:
    prices: Series
    dividends: Series
    flags: list[str] = field(default_factory=list)


def split_adjust(closes: Series, dividends: Series, splits: Iterable[tuple[date, float]]) -> AdjustedSeries:
    """Put prices and dividends on a single split-adjusted basis (latest share count).

    `ratio` is new shares per old share (2.0 = 2-for-1). Observations before the ex-date are divided
    by the ratio. If the data already shows no discontinuity at the ex-date (provider supplied
    split-adjusted closes) the split is NOT applied again and a flag is raised, because applying it
    twice would silently destroy the return series.
    """
    applied, flags = applied_splits(closes, splits)
    prices = {d: v / split_factor(d, applied) for d, v in closes.items()}
    divs = {d: v / split_factor(d, applied) for d, v in dividends.items()}
    return AdjustedSeries(prices, divs, flags)


def applied_splits(closes: Series, splits: Iterable[tuple[date, float]]
                   ) -> tuple[list[tuple[date, float]], list[str]]:
    """Splits that really need applying to `closes`, plus flags for ones the data already reflects."""
    flags: list[str] = []
    dates = sorted(closes)
    applied: list[tuple[date, float]] = []
    for ex, ratio in sorted(splits):
        if ratio <= 0:
            raise ValueError("split ratio must be positive")
        before = [d for d in dates if d < ex]
        after = [d for d in dates if d >= ex]
        if before and after:
            observed = closes[before[-1]] / closes[after[0]]
            if abs(math.log(observed / ratio)) > abs(math.log(observed)):
                flags.append(f"split_already_applied:{ex.isoformat()}")
                continue
        applied.append((ex, ratio))
    return applied, flags


def split_factor(d: date, applied: Iterable[tuple[date, float]]) -> float:
    """Divide a pre-split price by this (multiply a pre-split volume by it)."""
    f = 1.0
    for ex, ratio in applied:
        if d < ex:
            f *= ratio
    return f


def total_return_index(prices: Series, dividends: Series | None = None, base: float = 100.0) -> Series:
    """TR index over observed dates. A dividend whose ex-date falls between two observations is
    credited to the later observation; one before the first observation is ignored."""
    dates = sorted(prices)
    if not dates:
        return {}
    dividends = dividends or {}
    out = {dates[0]: base}
    for prev, cur in itertools.pairwise(dates):
        d = sum(v for ex, v in dividends.items() if prev < ex <= cur)
        out[cur] = out[prev] * (prices[cur] + d) / prices[prev]
    return out


def crosscheck_adjusted(tr_index: Series, adjusted_close: Series, tolerance: float = 0.01) -> tuple[float, bool]:
    """Compare our total-return index with the provider's adjusted_close (cross-check only).

    Returns (max relative divergence of the two cumulative paths, within_tolerance). Providers
    adjust for dividends slightly differently (P_t/(P_{t-1}-D) vs (P_t+D)/P_{t-1}), so a small
    divergence is normal; a large one means a split/dividend ledger problem.
    """
    common = sorted(set(tr_index) & set(adjusted_close))
    if len(common) < 2:
        return 0.0, True
    r0 = tr_index[common[0]] / adjusted_close[common[0]]
    worst = max(abs((tr_index[d] / adjusted_close[d]) / r0 - 1) for d in common)
    return worst, worst <= tolerance


# --------------------------------------------------------------------------- series statistics
def cumulative_return(series: Series, start: date | None = None, end: date | None = None) -> float | None:
    """From the first observation on/after `start` to the last on/before `end` (observed only)."""
    ds = [d for d in sorted(series) if (start is None or d >= start) and (end is None or d <= end)]
    if len(ds) < 2:
        return None
    return series[ds[-1]] / series[ds[0]] - 1


def simple_returns(series: Series, sessions: Sequence[date] | None = None) -> list[tuple[date, float]]:
    """r_t = V_t/V_{t-1} - 1 between *consecutive sessions* that both have an observation.

    With `sessions` (the venue calendar) a pair spanning a missing session is skipped, not turned
    into a multi-day "daily" return. Without it (e.g. irregular fund NAVs) consecutive observations
    are used as they stand.
    """
    ds = sorted(series)
    if sessions is not None:
        pos = {d: i for i, d in enumerate(sessions)}
        pairs = [(a, b) for a, b in itertools.pairwise(ds)
                 if a in pos and b in pos and pos[b] - pos[a] == 1]
    else:
        pairs = list(itertools.pairwise(ds))
    return [(b, series[b] / series[a] - 1) for a, b in pairs if series[a] > 0]


def volatility(returns: Sequence[float], periods_per_year: float = TRADING_DAYS) -> float | None:
    n = len(returns)
    if n < 2:
        return None
    mean = sum(returns) / n
    var = sum((r - mean) ** 2 for r in returns) / (n - 1)
    return math.sqrt(var) * math.sqrt(periods_per_year)


def max_drawdown(series: Series) -> tuple[float, date, date] | None:
    """(drawdown <= 0, peak date, trough date) of the worst peak-to-trough fall."""
    ds = sorted(series)
    if not ds:
        return None
    peak_d, peak_v = ds[0], series[ds[0]]
    worst, w_peak, w_trough = 0.0, ds[0], ds[0]
    for d in ds:
        v = series[d]
        if v > peak_v:
            peak_d, peak_v = d, v
        dd = v / peak_v - 1
        if dd < worst:
            worst, w_peak, w_trough = dd, peak_d, d
    return worst, w_peak, w_trough


def infer_periods_per_year(dates: Sequence[date]) -> float:
    """Observations per year from the median gap, for irregular series such as fund NAVs."""
    ds = sorted(dates)
    gaps = sorted((b - a).days for a, b in itertools.pairwise(ds))
    if not gaps:
        return TRADING_DAYS
    median = gaps[len(gaps) // 2]
    return DAYS_PER_YEAR / max(median, 1)


# --------------------------------------------------------------------------- alignment / normalise
def common_dates(series_list: Sequence[Series], start: date | None = None,
                 end: date | None = None) -> list[date]:
    """Dates on which EVERY series has a real observation."""
    if not series_list:
        return []
    ds = set.intersection(*(set(s) for s in series_list))
    return sorted(d for d in ds if (start is None or d >= start) and (end is None or d <= end))


def normalise_to_100(series: Series, base_date: date) -> Series:
    """100 * V_t / V_base over observed dates >= base_date. base_date must be observed."""
    if base_date not in series:
        raise KeyError(f"no observation on base date {base_date}")
    base = series[base_date]
    return {d: 100.0 * v / base for d, v in sorted(series.items()) if d >= base_date}


def align_for_chart(series: dict[str, Series], base_date: date) -> tuple[list[date], dict[str, list[float | None]]]:
    """Union of dates >= base; each series shows None where it has no observation (no carry-forward)."""
    norm = {k: normalise_to_100(s, base_date) for k, s in series.items()}
    dates = sorted({d for s in norm.values() for d in s})
    return dates, {k: [s.get(d) for d in dates] for k, s in norm.items()}


# --------------------------------------------------------------------------- currency
def to_nzd(series: Series, nzd_per_unit: Series) -> tuple[Series, list[date]]:
    """Multiply by the same-day NZD-per-unit rate. Days with no rate are dropped and returned."""
    out: Series = {}
    missing: list[date] = []
    for d, v in series.items():
        fx = nzd_per_unit.get(d)
        if fx is None:
            missing.append(d)
        else:
            out[d] = v * fx
    return out, sorted(missing)


def nzd_per_unit_from_pair(ccy: str, pairs: dict[tuple[str, str], Series]) -> Series:
    """Daily NZD value of one unit of `ccy` from stored pairs (base, quote).

    NZD/XXX (XXX per 1 NZD) is inverted; XXX/NZD is used as is.
    """
    if ccy == "NZD":
        raise ValueError("NZD needs no conversion")
    if ("NZD", ccy) in pairs:
        return {d: 1.0 / r for d, r in pairs[("NZD", ccy)].items() if r > 0}
    if (ccy, "NZD") in pairs:
        return dict(pairs[(ccy, "NZD")])
    raise MissingFx(f"no NZD/{ccy} rate available")


def minor_unit(ccy: str) -> tuple[str, float]:
    """('GBX' -> ('GBP', 100.0)): prices quoted in pence must be divided before conversion."""
    return MINOR_UNITS.get(ccy, (ccy, 1.0))


# --------------------------------------------------------------------------- summary row
@dataclass
class RiskRow:
    base_date: date | None
    end_date: date | None
    observations: int
    price_return: float | None
    total_return: float | None
    annualised_total_return: float | None
    volatility: float | None
    max_drawdown: float | None
    drawdown_peak: date | None
    drawdown_trough: date | None
    excluded_returns: int
    flags: list[str] = field(default_factory=list)


def risk_row(prices: Series, tr: Series, start: date, end: date, *, sessions: Sequence[date] | None,
             periods_per_year: float | None = None) -> RiskRow:
    """Price/total return, annualised return, volatility and drawdown over [start, end] (observed)."""
    ds = [d for d in sorted(prices) if start <= d <= end]
    flags: list[str] = []
    if len(ds) < 2:
        return RiskRow(ds[0] if ds else None, ds[-1] if ds else None, len(ds), None, None, None, None,
                       None, None, None, 0, ["insufficient_data"])
    b, e = ds[0], ds[-1]
    window_prices = {d: prices[d] for d in ds}
    window_tr = {d: tr[d] for d in ds if d in tr}
    pr = window_prices[e] / window_prices[b] - 1
    trr = window_tr[e] / window_tr[b] - 1
    yrs = years_between(b, e)
    ann = annualise(trr, yrs) if yrs >= MIN_ANNUALISE_YEARS else None
    if yrs < MIN_ANNUALISE_YEARS:
        flags.append("period_under_1y")
    rets = simple_returns(window_tr, sessions)
    excluded = (len(ds) - 1) - len(rets) if sessions is not None else 0
    if excluded:
        flags.append("returns_excluded_for_missing_sessions")
    ppy = periods_per_year or (TRADING_DAYS if sessions is not None else infer_periods_per_year(ds))
    vol = volatility([r for _, r in rets], ppy)
    dd = max_drawdown(window_tr)
    return RiskRow(b, e, len(ds), pr, trr, ann, vol, dd[0] if dd else None, dd[1] if dd else None,
                   dd[2] if dd else None, excluded, flags)
