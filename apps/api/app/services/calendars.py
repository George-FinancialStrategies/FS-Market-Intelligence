"""Exchange calendars: which sessions exist, so weekends/holidays are never polled or flagged missing."""
from __future__ import annotations

from datetime import date, time
from functools import cache
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import pandas as pd

# MIC -> calendar name used by exchange_calendars (NASDAQ and NYSE Arca share the NYSE holidays).
_CAL_ALIASES = {"XNAS": "XNYS", "ARCX": "XNYS", "XNYS": "XNYS", "XNZE": "XNZE", "XASX": "XASX",
                "XAMS": "XAMS", "XLON": "XLON"}
_TZ = {"XNZE": "Pacific/Auckland", "XASX": "Australia/Sydney", "XNYS": "America/New_York",
       "XNAS": "America/New_York", "ARCX": "America/New_York", "XAMS": "Europe/Amsterdam",
       "XLON": "Europe/London"}
_CLOSE = {"XNZE": time(16, 45), "XASX": time(16, 10), "XNYS": time(16, 0), "XNAS": time(16, 0),
          "ARCX": time(16, 0), "XAMS": time(17, 40), "XLON": time(16, 35)}
FX_MIC = "FX"  # FX trades on weekdays; modelled without holidays.


@cache
def _cal(mic: str):
    return xc.get_calendar(_CAL_ALIASES[mic])


def timezone(mic: str) -> ZoneInfo:
    return ZoneInfo(_TZ.get(mic, "UTC"))


def sessions(mic: str | None, start: date, end: date) -> list[date]:
    """Trading sessions in [start, end] inclusive."""
    if not mic or mic == FX_MIC or mic not in _CAL_ALIASES:
        return [d.date() for d in pd.bdate_range(start, end)]
    cal = _cal(mic)
    lo, hi = max(pd.Timestamp(start), cal.first_session), min(pd.Timestamp(end), cal.last_session)
    if lo > hi:
        return []
    return [s.date() for s in cal.sessions_in_range(lo, hi)]


def is_session(mic: str | None, d: date) -> bool:
    return bool(sessions(mic, d, d))


def previous_sessions(mic: str | None, end: date, n: int) -> list[date]:
    """The last n sessions on or before `end` (oldest first)."""
    out: list[date] = []
    span = max(30, n * 2)
    while len(out) < n:
        out = sessions(mic, pd.Timestamp(end) - pd.Timedelta(days=span), end)
        span *= 2
        if span > 4000:
            break
    return out[-n:]


def close_time(mic: str | None) -> time:
    return _CLOSE.get(mic or "", time(17, 0))


def last_completed_session(mic: str | None, now_utc, buffer_minutes: int = 45) -> date:
    """Latest session whose close (plus a buffer for the data to settle) has passed."""
    from datetime import datetime, timedelta  # local: keep module imports minimal

    local = now_utc.astimezone(timezone(mic or FX_MIC))
    today = local.date()
    sess = sessions(mic, today - timedelta(days=15), today)
    cutoff = datetime.combine(today, close_time(mic)) + timedelta(minutes=buffer_minutes)
    if sess and sess[-1] == today and local.replace(tzinfo=None) < cutoff:
        sess = sess[:-1]
    return sess[-1]


def sync_calendar_table(conn, mic: str, start: date, end: date) -> int:
    """Persist open/closed days for a venue so weekends and holidays are explicit rows."""
    from datetime import timedelta

    open_days = set(sessions(mic, start, end))
    rows, d = [], start
    while d <= end:
        is_open = d in open_days
        note = None if is_open else ("weekend" if d.weekday() >= 5 else "holiday")
        rows.append((mic, d.isoformat(), int(is_open), note))
        d += timedelta(days=1)
    conn.executemany(
        "INSERT INTO exchange_calendar(mic, date, is_open, note) VALUES (?,?,?,?) "
        "ON CONFLICT(mic, date) DO UPDATE SET is_open=excluded.is_open, note=excluded.note", rows)
    return len(rows)
