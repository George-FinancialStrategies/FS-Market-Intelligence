"""Exchange calendars: which sessions exist, so weekends/holidays are never polled or flagged missing."""
from __future__ import annotations

from datetime import date, time
from functools import lru_cache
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


@lru_cache(maxsize=None)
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
