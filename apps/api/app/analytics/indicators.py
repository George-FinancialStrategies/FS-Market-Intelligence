"""Technical indicators behind one interface, with TA-Lib or a pure NumPy fallback.

Both engines follow TA-Lib's conventions exactly (so results are interchangeable and cacheable
without caring which one ran):
  * outputs are float64 arrays the same length as the input, NaN during the warm-up;
  * EMA is seeded with the SMA of the first `n` values, alpha = 2 / (n + 1);
  * RSI uses Wilder smoothing seeded with the simple mean of the first `n` changes
    (first valid value at index n). A perfectly flat series gives the neutral 50 (TA-Lib >= 0.6;
    older releases returned 0, so that edge case is the one place versions differ);
  * ATR is Wilder-smoothed true range seeded with the mean of the first `n` true ranges
    (first valid value at index n);
  * Bollinger bands use the population standard deviation (ddof = 0);
  * MACD's two EMAs share one seed index (slow - 1) and, as in TA-Lib, all three MACD outputs
    start together once the signal line is valid (index slow + signal - 2).

Inputs must be finite. Indicators run over the bars that exist: a missing session is NOT filled,
so callers report gaps separately.
"""
from __future__ import annotations

import os
from typing import Protocol

import numpy as np

INDICATOR_VERSION = "1"


class IndicatorEngine(Protocol):
    name: str

    def sma(self, x: np.ndarray, n: int) -> np.ndarray: ...
    def ema(self, x: np.ndarray, n: int) -> np.ndarray: ...
    def rsi(self, x: np.ndarray, n: int) -> np.ndarray: ...
    def macd(self, x: np.ndarray, fast: int, slow: int, signal: int
             ) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...
    def bbands(self, x: np.ndarray, n: int, k: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]: ...
    def atr(self, high: np.ndarray, low: np.ndarray, close: np.ndarray, n: int) -> np.ndarray: ...


def _check(*arrays: np.ndarray) -> list[np.ndarray]:
    out = []
    for a in arrays:
        a = np.ascontiguousarray(a, dtype=np.float64)
        if a.ndim != 1:
            raise ValueError("indicator inputs must be 1-D")
        if not np.all(np.isfinite(a)):
            raise ValueError("indicator inputs must be finite (no NaN/inf/None)")
        out.append(a)
    if len({len(a) for a in out}) > 1:
        raise ValueError("indicator inputs must have equal length")
    return out


def _nan(n: int) -> np.ndarray:
    return np.full(n, np.nan)


class PurePythonEngine:
    """NumPy implementation, bit-compatible (to ~1e-10) with TA-Lib."""

    name = "pure"

    def sma(self, x, n):
        (x,) = _check(x)
        out = _nan(len(x))
        if n < 1:
            raise ValueError("period must be >= 1")
        if len(x) >= n:
            out[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).mean(axis=1)
        return out

    @staticmethod
    def _ema_from(x: np.ndarray, n: int, start: int) -> np.ndarray:
        """EMA whose first value sits at index `start`, seeded with mean(x[start-n+1 : start+1])."""
        out = _nan(len(x))
        if start - n + 1 < 0 or start >= len(x):
            return out
        k = 2.0 / (n + 1)
        out[start] = x[start - n + 1:start + 1].mean()
        for i in range(start + 1, len(x)):
            out[i] = x[i] * k + out[i - 1] * (1 - k)
        return out

    def ema(self, x, n):
        (x,) = _check(x)
        if n < 1:
            raise ValueError("period must be >= 1")
        return self._ema_from(x, n, n - 1)

    def rsi(self, x, n):
        (x,) = _check(x)
        if n < 2:
            raise ValueError("RSI period must be >= 2")
        out = _nan(len(x))
        if len(x) <= n:
            return out
        d = np.diff(x)
        gain, loss = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
        ag, al = gain[:n].mean(), loss[:n].mean()
        out[n] = 100.0 * ag / (ag + al) if (ag + al) != 0 else 50.0
        for i in range(n, len(d)):
            ag = (ag * (n - 1) + gain[i]) / n
            al = (al * (n - 1) + loss[i]) / n
            out[i + 1] = 100.0 * ag / (ag + al) if (ag + al) != 0 else 50.0
        return out

    def macd(self, x, fast, slow, signal):
        (x,) = _check(x)
        if not 1 <= fast < slow:
            raise ValueError("MACD needs fast < slow")
        m, s, h = _nan(len(x)), _nan(len(x)), _nan(len(x))
        if len(x) < slow + signal - 1:
            return m, s, h
        ef = self._ema_from(x, fast, slow - 1)
        es = self._ema_from(x, slow, slow - 1)
        line = ef - es                                   # NaN before slow - 1
        sig = self._ema_from(line, signal, slow - 1 + signal - 1)
        first = slow + signal - 2                        # TA-Lib: all outputs start together
        m[first:], s[first:], h[first:] = line[first:], sig[first:], line[first:] - sig[first:]
        return m, s, h

    def bbands(self, x, n, k):
        (x,) = _check(x)
        mid = self.sma(x, n)
        sd = _nan(len(x))
        if len(x) >= n:
            sd[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).std(axis=1)
        return mid + k * sd, mid, mid - k * sd

    def atr(self, high, low, close, n):
        h, lo, c = _check(high, low, close)
        if n < 1:
            raise ValueError("period must be >= 1")
        out = _nan(len(c))
        if len(c) <= n:
            return out
        tr = np.maximum.reduce([h[1:] - lo[1:], np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])])
        a = tr[:n].mean()
        out[n] = a
        for i in range(n, len(tr)):
            a = (a * (n - 1) + tr[i]) / n
            out[i + 1] = a
        return out


class TalibEngine:
    name = "talib"

    def __init__(self) -> None:
        import talib
        self._t = talib

    def sma(self, x, n):
        (x,) = _check(x)
        return self._t.SMA(x, n)

    def ema(self, x, n):
        (x,) = _check(x)
        return self._t.EMA(x, n)

    def rsi(self, x, n):
        (x,) = _check(x)
        return self._t.RSI(x, n)

    def macd(self, x, fast, slow, signal):
        (x,) = _check(x)
        return self._t.MACD(x, fast, slow, signal)

    def bbands(self, x, n, k):
        (x,) = _check(x)
        return self._t.BBANDS(x, n, k, k, 0)

    def atr(self, high, low, close, n):
        h, lo, c = _check(high, low, close)
        return self._t.ATR(h, lo, c, n)


def get_engine(preference: str | None = None) -> IndicatorEngine:
    """`auto` (default) uses TA-Lib when it imports cleanly, otherwise the pure fallback.

    Override with FS_INDICATOR_ENGINE=talib|pure|auto. Asking for talib when it is not installed is
    an error rather than a silent downgrade.
    """
    pref = (preference or os.environ.get("FS_INDICATOR_ENGINE", "auto")).lower()
    if pref == "pure":
        return PurePythonEngine()
    if pref in ("auto", "talib"):
        try:
            return TalibEngine()
        except ImportError:
            if pref == "talib":
                raise
            return PurePythonEngine()
    raise ValueError(f"unknown indicator engine {pref!r}")
