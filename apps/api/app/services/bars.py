"""Read side: stored bars -> series with provenance, freshness and gaps.

Rules (from the research report):
  * Missing data is MARKED (gap / stale), never silently forward-filled.
  * Weekly and monthly bars are derived locally from the stored daily bars.
  * Only rows from the requested `source` are read, so fixture and real data never mix.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.analytics.resample import resample
from app.providers.models import Bar, BarInterval, Flag
from app.services import calendars


@dataclass
class Freshness:
    status: str                          # fresh | stale | no_data
    last_bar_date: date | None
    expected_last_session: date | None
    lag_sessions: int
    last_success_at: str | None
    fetch_failing: bool
    backoff_until: str | None
    reason: str | None = None

    @property
    def is_stale(self) -> bool:
        return self.status != "fresh"


@dataclass
class BarsResult:
    investment_id: str
    interval: BarInterval
    currency: str | None
    bars: list[Bar]
    provenance: dict | None
    freshness: Freshness
    gaps: list[date] = field(default_factory=list)


def venue_for(conn: sqlite3.Connection, investment_id: str) -> tuple[str | None, str, str]:
    r = conn.execute("SELECT venue_mic, type, currency FROM investment WHERE id=?",
                     (investment_id,)).fetchone()
    if r is None:
        raise LookupError(f"unknown investment {investment_id}")
    mic = calendars.FX_MIC if r["type"] == "FX" else r["venue_mic"]
    return mic, r["type"], r["currency"]


def compute_freshness(conn: sqlite3.Connection, investment_id: str, interval: str, provider: str,
                      last_bar: date | None, now: datetime, buffer_minutes: int = 45) -> Freshness:
    mic, _, _ = venue_for(conn, investment_id)
    expected = calendars.last_completed_session(mic, now, buffer_minutes)
    fs = conn.execute("SELECT * FROM fetch_state WHERE investment_id=? AND interval=? AND provider=?",
                      (investment_id, interval, provider)).fetchone()
    failing = bool(fs and fs["consecutive_failures"] > 0)
    backoff = fs["backoff_until"] if fs and fs["backoff_until"] and fs["backoff_until"] > now.strftime(
        "%Y-%m-%dT%H:%M:%SZ") else None
    if last_bar is None:
        return Freshness("no_data", None, expected, 0, fs["last_success_at"] if fs else None,
                         failing, backoff, "no bars stored")
    lag = sum(1 for d in calendars.sessions(mic, last_bar, expected) if d > last_bar)
    status = "fresh" if lag == 0 else "stale"
    reason = None
    if lag:
        reason = f"latest bar {last_bar} is {lag} session(s) behind {expected}"
        if failing:
            reason += "; last fetch failed"
    return Freshness(status, last_bar, expected, lag, fs["last_success_at"] if fs else None,
                     failing, backoff, reason)


def find_gaps(conn: sqlite3.Connection, investment_id: str, have: set[date], start: date,
              end: date) -> list[date]:
    """Expected sessions with no stored bar, between the first and last stored bar in the window."""
    if not have:
        return []
    mic, _, _ = venue_for(conn, investment_id)
    lo, hi = max(start, min(have)), min(end, max(have))
    return [d for d in calendars.sessions(mic, lo, hi) if d not in have]


def get_bars(conn: sqlite3.Connection, investment_id: str, interval: BarInterval, start: date,
             end: date, *, source: str, now: datetime | None = None,
             buffer_minutes: int = 45) -> BarsResult:
    now = now or datetime.now(UTC)
    rows = conn.execute(
        """SELECT * FROM price_observation WHERE investment_id=? AND interval='1d' AND source=?
           AND timestamp BETWEEN ? AND ? ORDER BY timestamp""",
        (investment_id, source, start.isoformat(), end.isoformat())).fetchall()
    daily = [Bar(date.fromisoformat(r["timestamp"]), r["open"], r["high"], r["low"], r["close"],
                 r["adjusted_close"], r["volume"], tuple(json.loads(r["quality_flags"])))
             for r in rows]
    latest = conn.execute(
        "SELECT MAX(timestamp) AS t FROM price_observation WHERE investment_id=? AND interval='1d' "
        "AND source=?", (investment_id, source)).fetchone()["t"]
    fresh = compute_freshness(conn, investment_id, "1d", source,
                              date.fromisoformat(latest) if latest else None, now, buffer_minutes)
    gaps = find_gaps(conn, investment_id, {b.date for b in daily}, start, end)
    bars = resample(daily, interval) if interval is not BarInterval.D1 else daily
    prov = None
    if rows:
        last = rows[-1]
        flags = {f for b in bars for f in b.quality_flags}
        if interval is not BarInterval.D1:
            flags.add(Flag.DERIVED)
        if fresh.is_stale:
            flags.add(Flag.STALE)
        if gaps:
            flags.add(Flag.GAP)
        prov = {"source": last["source"], "retrieved_at": last["retrieved_at"],
                "source_timestamp": last["source_timestamp"], "licence_class": last["licence_class"],
                "is_adjusted": bool(last["is_adjusted"]), "is_delayed": bool(last["is_delayed"]),
                "quality_flags": sorted(flags)}
    cur = conn.execute("SELECT currency FROM investment WHERE id=?", (investment_id,)).fetchone()
    return BarsResult(investment_id, interval, cur["currency"] if cur else None, bars, prov, fresh, gaps)
