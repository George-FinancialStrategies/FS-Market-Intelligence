"""The series an alert rule is evaluated on: daily bars, weekly bars, or a managed fund's NAVs.

Everything the alert engine needs to stay safe is decided here, per kind of data, so the engine itself is the same for all of them:

  * `is_stale`   whether the data is too old to trust (market data: behind the latest completed session;
                 funds: older than that fund's own stale threshold)
  * `consecutive(i)`  whether bar i-1 directly precedes bar i, so a "crossing" never spans a missing bar
  * `valid(i)`   whether bar i may be used (finite positive close, not flagged suspect)
  * weekly views contain COMPLETED weeks only: the week still forming is dropped, so a rule can never fire on half a week
  * fund views are NAVs as published, and FX views are daily rates; neither has open/high/low/volume, so only close-based
    series are allowed on them
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np

from app.providers.models import BarInterval
from app.services import bars as bars_svc
from app.services import calendars
from app.services.alert_conditions import consecutive_checker
from app.services.funds import fund_freshness
from app.services.indicators import load_frame

TIMEFRAMES = ("D", "W")
# Series that mean something on a history of single values (NAVs, FX rates): no open/high/low/volume, and ATR needs a range.
CLOSE_ONLY_SERIES = {"close", "sma", "ema", "rsi", "macd", "macd_signal", "macd_hist", "bb_upper", "bb_middle", "bb_lower"}
_MONDAY = date(1970, 1, 5)


def week_index(d: date) -> int:
    return (d - _MONDAY).days // 7


@dataclass
class View:
    kind: str                                   # "D" | "W" | "FUND"
    dates: list[date]
    o: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray
    v: np.ndarray
    is_stale: bool
    stale_reason: str | None
    consecutive: Callable[[int], bool]
    valid: Callable[[int], bool]
    source_timestamp: Callable[[str], str | None]

    @property
    def iso(self) -> list[str]:
        return [d.isoformat() for d in self.dates]

    def bar_label(self, iso: str) -> str:
        return f"the week of {iso}" if self.kind == "W" else iso


def fx_pair(conn: sqlite3.Connection, investment_id: str) -> tuple[str, str]:
    """(base, quote) of an FX investment, from its ticker (NZDUSD -> NZD, USD), the way ingestion stores rates."""
    r = conn.execute("SELECT value FROM identifier WHERE investment_id=? AND scheme='TICKER' AND valid_to IS NULL LIMIT 1",
                     (investment_id,)).fetchone()
    t = (r["value"] if r else "").upper()
    return t[:3], t[3:6]


def investment_type(conn: sqlite3.Connection, investment_id: str) -> str:
    r = conn.execute("SELECT type FROM investment WHERE id=?", (investment_id,)).fetchone()
    if r is None:
        raise LookupError(f"unknown investment {investment_id}")
    return r["type"]


def latest_bar(conn: sqlite3.Connection, investment_id: str, source: str) -> str | None:
    if investment_type(conn, investment_id) == "FUND":
        return conn.execute("SELECT MAX(valuation_date) AS t FROM fund_nav WHERE investment_id=? AND quality_status<>'superseded'",
                            (investment_id,)).fetchone()["t"]
    if investment_type(conn, investment_id) == "FX":
        base, quote = fx_pair(conn, investment_id)
        return conn.execute("SELECT MAX(date) AS t FROM fx_rate WHERE base=? AND quote=? AND source=?",
                            (base, quote, source)).fetchone()["t"]
    return conn.execute("SELECT MAX(timestamp) AS t FROM price_observation WHERE investment_id=? AND interval='1d' AND source=?",
                        (investment_id, source)).fetchone()["t"]


def build_view(conn: sqlite3.Connection, investment_id: str, timeframe: str, source: str, now: datetime, buffer: int) -> View:
    kind = investment_type(conn, investment_id)
    if kind == "FUND":
        return _fund_view(conn, investment_id, now)
    if kind == "FX":
        return _fx_view(conn, investment_id, source, now, buffer)
    return _market_view(conn, investment_id, timeframe, source, now, buffer)


# ------------------------------------------------------------------------------------------------ market data
def _market_view(conn, investment_id, timeframe, source, now, buffer) -> View:
    weekly = timeframe == "W"
    frame = load_frame(conn, investment_id, BarInterval.W1 if weekly else BarInterval.D1, source, now, buffer)
    n = len(frame.dates)
    if weekly and frame.partial_last_bar and n:
        n -= 1                                   # the week still forming is not a bar yet
    dates = frame.dates[:n]
    o, h, lo, c, v = (a[:n] for a in (frame.o, frame.h, frame.lo, frame.c, frame.v))

    suspect_days = [date.fromisoformat(r["timestamp"]) for r in conn.execute(
        "SELECT timestamp FROM price_observation WHERE investment_id=? AND interval='1d' AND source=? AND quality_status<>'ok'",
        (investment_id, source))]
    if weekly:
        bad_weeks = {week_index(d) for d in suspect_days}
        valid = lambda i: week_index(dates[i]) not in bad_weeks and bool(np.isfinite(c[i])) and c[i] > 0
        consecutive = lambda i: week_index(dates[i]) - week_index(dates[i - 1]) == 1
    else:
        bad = set(suspect_days)
        valid = lambda i: dates[i] not in bad and bool(np.isfinite(c[i])) and c[i] > 0
        mic, _, _ = bars_svc.venue_for(conn, investment_id)
        idx = {d: k for k, d in enumerate(calendars.sessions(mic, dates[0], dates[-1]))} if dates else {}
        consecutive = consecutive_checker(idx, dates)

    def source_timestamp(iso: str) -> str | None:
        start = date.fromisoformat(iso)
        end = start + timedelta(days=6) if weekly else start
        r = conn.execute("SELECT source_timestamp FROM price_observation WHERE investment_id=? AND interval='1d' AND source=? "
                         "AND timestamp>=? AND timestamp<=? ORDER BY timestamp DESC LIMIT 1",
                         (investment_id, source, start.isoformat(), end.isoformat())).fetchone()
        return r["source_timestamp"] if r else None

    fr = frame.freshness
    return View("W" if weekly else "D", dates, o, h, lo, c, v, bool(fr.is_stale), fr.reason, consecutive, valid, source_timestamp)


# ------------------------------------------------------------------------------------------------ FX rates
def _fx_view(conn, investment_id, source, now, buffer) -> View:
    base, quote = fx_pair(conn, investment_id)
    rows = conn.execute("SELECT date, rate, source_timestamp FROM fx_rate WHERE base=? AND quote=? AND source=? ORDER BY date",
                        (base, quote, source)).fetchall()
    dates = [date.fromisoformat(r["date"]) for r in rows]
    stamps = {r["date"]: r["source_timestamp"] for r in rows}
    c = np.array([r["rate"] for r in rows], dtype=float)
    fr = bars_svc.compute_freshness(conn, investment_id, "1d", source, dates[-1] if dates else None, now, buffer)
    mic, _, _ = bars_svc.venue_for(conn, investment_id)
    idx = {d: k for k, d in enumerate(calendars.sessions(mic, dates[0], dates[-1]))} if dates else {}
    valid = lambda i: bool(np.isfinite(c[i])) and c[i] > 0
    return View("FX", dates, c.copy(), c.copy(), c.copy(), c, np.zeros(len(c)), bool(fr.is_stale), fr.reason,
                consecutive_checker(idx, dates), valid, lambda iso: stamps.get(iso))


# ------------------------------------------------------------------------------------------------ managed funds
def _fund_view(conn, investment_id, now) -> View:
    rows = conn.execute(
        """SELECT valuation_date, nav, quality_status, imported_at FROM fund_nav
           WHERE investment_id=? AND quality_status<>'superseded' ORDER BY valuation_date, imported_at""", (investment_id,)).fetchall()
    by_date: dict[str, sqlite3.Row] = {}
    for r in rows:
        by_date[r["valuation_date"]] = r                     # several sources for one date: the latest import wins
    items = [by_date[k] for k in sorted(by_date)]
    dates = [date.fromisoformat(r["valuation_date"]) for r in items]
    c = np.array([r["nav"] for r in items], dtype=float)
    zeros = np.zeros(len(c))
    fr = fund_freshness(conn, investment_id, now.date())
    limit = fr["stale_after_days"]
    if fr["status"] == "no_data":
        reason = "no NAVs stored for this fund"
    else:
        reason = f"latest NAV is {fr['age_days']} days old; this fund's limit is {limit} days" if fr["is_stale"] else None
    suspect = {r["valuation_date"] for r in items if r["quality_status"] != "ok"}
    valid = lambda i: dates[i].isoformat() not in suspect and bool(np.isfinite(c[i])) and c[i] > 0
    # NAVs arrive at the fund's own cadence, so "consecutive" means no gap longer than that fund's stale threshold.
    consecutive = lambda i: (dates[i] - dates[i - 1]).days <= limit
    return View("FUND", dates, c.copy(), c.copy(), c.copy(), c, zeros, bool(fr["is_stale"]), reason, consecutive, valid,
                lambda iso: iso)                                      # the NAV's own valuation date is the "as of"
