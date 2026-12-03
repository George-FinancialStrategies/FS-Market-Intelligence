"""Indicator service: stored bars -> split-adjusted OHLCV -> engine -> cached, chart-ready series.

Rules:
  * computed server-side, on split-adjusted prices (no dividend adjustment: the TradingView default);
  * weekly/monthly series are derived locally from daily bars before computing;
  * missing sessions are never filled: indicators run over bars that exist and the response reports
    gaps, staleness and a partial last bar so the UI can badge them;
  * results are cached per (investment, interval, indicator, params) and validated against a hash of
    the exact input bars, so a revised bar, a new split or a new session invalidates them.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import numpy as np

from app.analytics import indicators as ind
from app.analytics import performance as pf
from app.analytics.resample import resample
from app.providers.models import Bar, BarInterval
from app.services import bars as bars_svc
from app.services import calendars

PRICE_PANE, SEPARATE_PANE = "price", "separate"
_PERIOD = (2, 500)


class IndicatorSpecError(ValueError):
    pass


@dataclass(frozen=True)
class Spec:
    name: str
    params: tuple

    @property
    def key(self) -> str:
        return "_".join([self.name, *(f"{p:g}" if isinstance(p, float) else str(p) for p in self.params)])

    @property
    def params_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.params).encode()).hexdigest()[:16]

    @property
    def label(self) -> str:
        return f"{self.name.upper()} {','.join(str(p) for p in self.params)}".strip()

    @property
    def warmup(self) -> int:
        p = self.params
        if self.name == "macd":
            return p[1] + p[2] - 2
        return p[0] if self.name in ("rsi", "atr") else p[0] - 1


DEFAULTS: dict[str, tuple] = {"sma": (20,), "ema": (20,), "rsi": (14,), "macd": (12, 26, 9),
                              "bbands": (20, 2.0), "atr": (14,), "volume": (20,)}


def parse_spec(text: str) -> Spec:
    """'sma:50', 'macd:12,26,9', 'bbands:20,2', 'volume' -> validated Spec."""
    name, _, rest = text.strip().lower().partition(":")
    if name not in DEFAULTS:
        raise IndicatorSpecError(f"unknown indicator {name!r}; choose from {sorted(DEFAULTS)}")
    try:
        raw = [x for x in rest.split(",") if x.strip()]
        params = list(DEFAULTS[name])
        if raw:
            if len(raw) > len(params):
                raise IndicatorSpecError(f"{name} takes at most {len(params)} parameter(s)")
            for i, x in enumerate(raw):
                params[i] = float(x) if isinstance(DEFAULTS[name][i], float) else int(x)
    except ValueError:
        raise IndicatorSpecError(f"bad parameters in {text!r}") from None
    p = tuple(params)
    for i, v in enumerate(p):
        if name == "bbands" and i == 1:
            if not 0.1 <= v <= 5:
                raise IndicatorSpecError("bbands deviation must be between 0.1 and 5")
        elif name == "macd" and i == 2:
            if not 1 <= v <= 200:
                raise IndicatorSpecError("macd signal must be between 1 and 200")
        elif not _PERIOD[0] <= v <= _PERIOD[1]:
            raise IndicatorSpecError(f"{name} period must be between {_PERIOD[0]} and {_PERIOD[1]}")
    if name == "macd" and not p[0] < p[1]:
        raise IndicatorSpecError("macd needs fast < slow")
    return Spec(name, p)


@dataclass
class Frame:
    dates: list[date]
    o: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray
    v: np.ndarray
    has_ohlc: bool
    has_volume: bool
    flags: list[str]
    freshness: bars_svc.Freshness
    provenance: dict | None
    gaps: int
    partial_last_bar: bool

    def fingerprint(self, interval: str) -> str:
        h = hashlib.sha256()
        h.update(f"{ind.INDICATOR_VERSION}|{interval}|".encode())
        h.update(np.array([d.toordinal() for d in self.dates], dtype=np.int64).tobytes())
        for a in (self.o, self.h, self.lo, self.c, self.v):
            h.update(np.nan_to_num(a, nan=-1.0).tobytes())
        return h.hexdigest()


def _f(x) -> float:
    return float("nan") if x is None else float(x)


def load_frame(conn: sqlite3.Connection, investment_id: str, interval: BarInterval, source: str,
               now: datetime, buffer_minutes: int = 45) -> Frame:
    res = bars_svc.get_bars(conn, investment_id, BarInterval.D1, date(1900, 1, 1), now.date(),
                            source=source, now=now, buffer_minutes=buffer_minutes)
    daily = res.bars
    splits = [(date.fromisoformat(r["ex_date"]), r["ratio"]) for r in conn.execute(
        "SELECT ex_date, ratio FROM corporate_action WHERE investment_id=? AND action_type='SPLIT' "
        "AND source=?", (investment_id, source))]
    applied, flags = pf.applied_splits({b.date: b.close for b in daily}, splits)
    adj: list[Bar] = []
    for b in daily:
        f = pf.split_factor(b.date, applied)
        adj.append(Bar(b.date, None if b.open is None else b.open / f, None if b.high is None else b.high / f,
                       None if b.low is None else b.low / f, b.close / f, None,
                       None if b.volume is None else b.volume * f, b.quality_flags))
    bars = resample(adj, interval) if interval is not BarInterval.D1 else adj
    partial = False
    if bars and interval is not BarInterval.D1:
        partial = _is_partial(conn, investment_id, daily[-1].date, interval)
    arr = {k: np.array([_f(getattr(b, k)) for b in bars]) for k in ("open", "high", "low", "close", "volume")}
    has_ohlc = bool(bars) and not np.isnan(arr["open"]).any() and not np.isnan(arr["high"]).any() \
        and not np.isnan(arr["low"]).any()
    has_vol = bool(bars) and bool(np.nan_to_num(arr["volume"]).sum() > 0)
    return Frame([b.date for b in bars], arr["open"], arr["high"], arr["low"], arr["close"],
                 np.nan_to_num(arr["volume"]), has_ohlc, has_vol, flags, res.freshness, res.provenance,
                 len(res.gaps), partial)


def _is_partial(conn: sqlite3.Connection, investment_id: str, last_day: date, interval: BarInterval) -> bool:
    """True if the last weekly/monthly bar is still forming (sessions remain in its period)."""
    mic, _, _ = bars_svc.venue_for(conn, investment_id)
    if interval is BarInterval.W1:
        period_end = last_day + timedelta(days=6 - last_day.weekday())
    else:
        nxt = (last_day.replace(day=28) + timedelta(days=4)).replace(day=1)
        period_end = nxt - timedelta(days=1)
    return bool(calendars.sessions(mic, last_day + timedelta(days=1), period_end))


@dataclass
class _Out:
    lines: dict[str, np.ndarray]
    status: str = "ok"
    note: str | None = None


class IndicatorService:
    def __init__(self, conn: sqlite3.Connection, engine: ind.IndicatorEngine | None = None,
                 clock=None, buffer_minutes: int = 45):
        self.conn = conn
        self.engine = engine or ind.get_engine()
        self.clock = clock or (lambda: datetime.now(UTC))
        self.buffer = buffer_minutes
        self.computations = 0          # engine runs (cache misses), for tests and monitoring

    # ------------------------------------------------------------------ public
    def compute(self, investment_id: str, interval: BarInterval, specs: list[Spec], source: str,
                start: date | None = None, end: date | None = None) -> dict:
        now = self.clock()
        fr = load_frame(self.conn, investment_id, interval, source, now, self.buffer)
        fp = fr.fingerprint(interval.value)
        results = []
        for spec in specs:
            out, cached = self._get(investment_id, interval, spec, fr, fp)
            results.append(self._present(spec, out, fr, start, end, cached))
        warnings = self._warnings(fr, interval, specs)
        f = fr.freshness
        return {
            "investment_id": investment_id, "interval": interval.value, "engine": self.engine.name,
            "bars": len(fr.dates), "last_bar": fr.dates[-1].isoformat() if fr.dates else None,
            "adjustments": {"splits": "applied to OHLC and volume", "dividends": "not applied",
                            "flags": fr.flags},
            "provenance": fr.provenance, "gaps": fr.gaps, "partial_last_bar": fr.partial_last_bar,
            "freshness": {"status": f.status, "is_stale": f.is_stale, "reason": f.reason,
                          "last_bar_date": f.last_bar_date.isoformat() if f.last_bar_date else None},
            "warnings": warnings, "indicators": results,
        }

    # ------------------------------------------------------------------ internals
    def _get(self, investment_id: str, interval: BarInterval, spec: Spec, fr: Frame, fp: str) -> tuple[_Out, bool]:
        row = self.conn.execute(
            "SELECT payload_json, data_fingerprint FROM indicator_cache WHERE investment_id=? AND "
            "interval=? AND indicator=? AND params_hash=?",
            (investment_id, interval.value, spec.name, spec.params_hash)).fetchone()
        if row and row["data_fingerprint"] == fp:
            p = json.loads(row["payload_json"])
            return _Out({k: np.array([np.nan if x is None else x for x in v]) for k, v in p["lines"].items()},
                        p["status"], p.get("note")), True
        out = self._run(spec, fr)
        self.computations += 1
        payload = json.dumps({"lines": {k: [None if np.isnan(x) else float(x) for x in v]
                                        for k, v in out.lines.items()},
                              "status": out.status, "note": out.note})
        self.conn.execute(
            """INSERT INTO indicator_cache(investment_id, interval, indicator, params_hash, last_bar_ts,
               payload_json, computed_at, data_fingerprint, engine, bar_count) VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(investment_id, interval, indicator, params_hash) DO UPDATE SET
               last_bar_ts=excluded.last_bar_ts, payload_json=excluded.payload_json,
               computed_at=excluded.computed_at, data_fingerprint=excluded.data_fingerprint,
               engine=excluded.engine, bar_count=excluded.bar_count""",
            (investment_id, interval.value, spec.name, spec.params_hash,
             fr.dates[-1].isoformat() if fr.dates else "", payload,
             self.clock().strftime("%Y-%m-%dT%H:%M:%SZ"), fp, self.engine.name, len(fr.dates)))
        return out, False

    def _run(self, spec: Spec, fr: Frame) -> _Out:
        n, e, p = len(fr.dates), self.engine, spec.params
        if n == 0:
            return _Out({}, "unavailable", "no bars stored")
        nan = np.full(n, np.nan)
        if spec.name == "sma":
            return _Out({"sma": e.sma(fr.c, p[0])})
        if spec.name == "ema":
            return _Out({"ema": e.ema(fr.c, p[0])})
        if spec.name == "rsi":
            return _Out({"rsi": e.rsi(fr.c, p[0])})
        if spec.name == "macd":
            m, s, h = e.macd(fr.c, *p)
            return _Out({"macd": m, "signal": s, "histogram": h})
        if spec.name == "bbands":
            u, m, lo = e.bbands(fr.c, p[0], p[1])
            return _Out({"upper": u, "middle": m, "lower": lo})
        if spec.name == "atr":
            if not fr.has_ohlc:
                return _Out({"atr": nan}, "unavailable", "needs high/low data, which this source does not provide")
            return _Out({"atr": e.atr(fr.h, fr.lo, fr.c, p[0])})
        if spec.name == "volume":
            if not fr.has_volume:
                return _Out({"volume_sma": nan}, "unavailable", "no volume data for this instrument")
            return _Out({"volume_sma": e.sma(fr.v, p[0])})
        raise IndicatorSpecError(spec.name)

    def _present(self, spec: Spec, out: _Out, fr: Frame, start: date | None, end: date | None,
                 cached: bool) -> dict:
        keep = [i for i, d in enumerate(fr.dates) if (start is None or d >= start) and (end is None or d <= end)]

        def points(arr: np.ndarray) -> list[dict]:
            return [{"time": fr.dates[i].isoformat(), "value": float(arr[i])} for i in keep
                    if i < len(arr) and not np.isnan(arr[i])]

        lines: list[dict] = []
        if out.status == "ok" or spec.name == "volume":
            if spec.name in ("sma", "ema", "rsi", "atr"):
                lines = [{"name": spec.name, "kind": "line", "points": points(out.lines[spec.name])}]
            elif spec.name == "macd":
                lines = [{"name": "macd", "kind": "line", "points": points(out.lines["macd"])},
                         {"name": "signal", "kind": "line", "points": points(out.lines["signal"])},
                         {"name": "histogram", "kind": "histogram", "points": points(out.lines["histogram"])}]
            elif spec.name == "bbands":
                lines = [{"name": k, "kind": "line", "points": points(out.lines[k])}
                         for k in ("upper", "middle", "lower")]
            elif spec.name == "volume" and fr.has_volume:
                up = np.r_[True, fr.c[1:] >= fr.c[:-1]] if not fr.has_ohlc else fr.c >= fr.o
                lines = [{"name": "volume", "kind": "histogram", "points": [
                    {"time": fr.dates[i].isoformat(), "value": float(fr.v[i]), "up": bool(up[i])} for i in keep]},
                    {"name": "volume_sma", "kind": "line", "points": points(out.lines["volume_sma"])}]
        return {"key": spec.key, "name": spec.name, "label": spec.label, "params": list(spec.params),
                "pane": PRICE_PANE if spec.name in ("sma", "ema", "bbands") else SEPARATE_PANE,
                "levels": [30, 70] if spec.name == "rsi" else None, "warmup_bars": spec.warmup,
                "status": out.status, "note": out.note, "cached": cached, "lines": lines}

    @staticmethod
    def _warnings(fr: Frame, interval: BarInterval, specs: list[Spec]) -> list[str]:
        w: list[str] = []
        if fr.freshness.is_stale:
            w.append(f"Data is stale: {fr.freshness.reason}. Indicators end at the last stored bar.")
        if fr.gaps:
            w.append(f"{fr.gaps} expected session(s) have no stored bar; indicators were computed over "
                     "the bars that exist and may be distorted around the gaps.")
        if fr.partial_last_bar:
            w.append(f"The last {interval.value} bar is still forming; its indicator values will change.")
        short = [s.label for s in specs if len(fr.dates) <= s.warmup]
        if short:
            w.append("Not enough history yet for: " + ", ".join(short))
        return w


__all__ = ["DEFAULTS", "IndicatorService", "IndicatorSpecError", "Spec", "load_frame", "parse_spec"]
