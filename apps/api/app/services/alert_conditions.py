"""Alert conditions: parsing, validation and evaluation over numeric series. Pure: no database, no I/O.

A condition compares a LEFT series with a RIGHT series or a fixed value:

    {"left": {"series": "rsi", "params": [14]}, "op": "crosses_above", "right": {"value": 70}}
    {"left": {"series": "close"}, "op": "crosses_below", "right": {"series": "sma", "params": [200]}}

Operators
  is_above / is_below          true on every bar where the comparison holds (state)
  crosses_above / crosses_below  true only on the bar where it BECOMES true (transition)

A bar is never evaluated from missing data: an undefined value (indicator warm-up), or, for a crossing,
a previous bar that is not the immediately preceding session, is skipped and reported, not guessed.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np

OPS = ("is_above", "is_below", "crosses_above", "crosses_below")
OP_PHRASE = {"is_above": "is above", "is_below": "is below", "crosses_above": "crossed above", "crosses_below": "crossed below"}
OP_LABEL = {"is_above": "is above", "is_below": "is below", "crosses_above": "crosses above", "crosses_below": "crosses below"}

# series -> (number of params, defaults)
SERIES: dict[str, tuple[int, tuple]] = {
    "close": (0, ()), "open": (0, ()), "high": (0, ()), "low": (0, ()), "volume": (0, ()),
    "sma": (1, (20,)), "ema": (1, (20,)), "rsi": (1, (14,)), "atr": (1, (14,)),
    "macd": (3, (12, 26, 9)), "macd_signal": (3, (12, 26, 9)), "macd_hist": (3, (12, 26, 9)),
    "bb_upper": (2, (20, 2.0)), "bb_middle": (2, (20, 2.0)), "bb_lower": (2, (20, 2.0)),
}
PRICE_SERIES = {"close", "open", "high", "low"}
LABELS = {"close": "Close", "open": "Open", "high": "High", "low": "Low", "volume": "Volume", "sma": "SMA", "ema": "EMA",
          "rsi": "RSI", "atr": "ATR", "macd": "MACD", "macd_signal": "MACD signal", "macd_hist": "MACD histogram",
          "bb_upper": "Bollinger upper", "bb_middle": "Bollinger middle", "bb_lower": "Bollinger lower"}


class ConditionError(ValueError):
    """The condition is malformed (HTTP 422)."""


@dataclass(frozen=True)
class SeriesRef:
    name: str
    params: tuple = ()

    def to_json(self) -> dict:
        return {"series": self.name, **({"params": list(self.params)} if self.params else {})}

    @property
    def label(self) -> str:
        base = LABELS[self.name]
        if not self.params:
            return base
        if self.name.startswith("macd"):
            return f"{base} ({','.join(f'{p:g}' for p in self.params)})"
        return f"{base}({','.join(f'{p:g}' for p in self.params)})"


@dataclass(frozen=True)
class Condition:
    left: SeriesRef
    op: str
    right: SeriesRef | float

    def to_json(self) -> dict:
        right = self.right.to_json() if isinstance(self.right, SeriesRef) else {"value": self.right}
        return {"left": self.left.to_json(), "op": self.op, "right": right}

    @property
    def kind(self) -> str:
        return "price" if self.left.name in PRICE_SERIES and not isinstance(self.right, SeriesRef) else "indicator"

    def describe(self) -> str:
        right = self.right.label if isinstance(self.right, SeriesRef) else f"{self.right:g}"
        return f"{self.left.label} {OP_LABEL[self.op]} {right}"


def parse_series(obj: object) -> SeriesRef:
    if not isinstance(obj, dict) or "series" not in obj:
        raise ConditionError("a series must look like {\"series\": \"rsi\", \"params\": [14]}")
    name = obj["series"]
    if name not in SERIES:
        raise ConditionError(f"unknown series {name!r}; choose from {sorted(SERIES)}")
    n, defaults = SERIES[name]
    raw = obj.get("params") or []
    if not isinstance(raw, list) or len(raw) > n:
        raise ConditionError(f"{name} takes {n} parameter(s)")
    params = list(defaults)
    for i, v in enumerate(raw):
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
            raise ConditionError(f"{name}: parameters must be finite numbers")
        params[i] = float(v) if isinstance(defaults[i], float) else int(v)
    p = tuple(params)
    if name in ("sma", "ema", "atr", "rsi") and not 2 <= p[0] <= 500:
        raise ConditionError(f"{name} period must be between 2 and 500")
    if name.startswith("macd") and (not (2 <= p[0] < p[1] <= 500) or not 1 <= p[2] <= 200):
        raise ConditionError("macd needs 2 <= fast < slow <= 500 and signal 1..200")
    if name.startswith("bb_") and (not 2 <= p[0] <= 500 or not 0.1 <= p[1] <= 5):
        raise ConditionError("bollinger needs period 2..500 and deviation 0.1..5")
    return SeriesRef(name, p)


def parse_condition(obj: object) -> Condition:
    if not isinstance(obj, dict):
        raise ConditionError("condition must be an object")
    op = obj.get("op")
    if op not in OPS:
        raise ConditionError(f"op must be one of {OPS}")
    left = parse_series(obj.get("left"))
    r = obj.get("right")
    if not isinstance(r, dict):
        raise ConditionError("right must be {\"value\": number} or a series")
    if "value" in r:
        v = r["value"]
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
            raise ConditionError("right value must be a finite number")
        right: SeriesRef | float = float(v)
    else:
        right = parse_series(r)
    if isinstance(right, SeriesRef) and right == left:
        raise ConditionError("both sides are the same series")
    return Condition(left, op, right)


# --------------------------------------------------------------------------- computing series
def required_series(cond: Condition) -> list[SeriesRef]:
    return [cond.left] + ([cond.right] if isinstance(cond.right, SeriesRef) else [])


def compute_series(ref: SeriesRef, o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray, engine) -> np.ndarray:
    """Values aligned to the bars; NaN where undefined (warm-up)."""
    n = ref.name
    if n == "close":
        return c
    if n == "open":
        return o
    if n == "high":
        return h
    if n == "low":
        return lo
    if n == "volume":
        return v
    if n == "sma":
        return engine.sma(c, int(ref.params[0]))
    if n == "ema":
        return engine.ema(c, int(ref.params[0]))
    if n == "rsi":
        return engine.rsi(c, int(ref.params[0]))
    if n == "atr":
        return engine.atr(h, lo, c, int(ref.params[0]))
    if n.startswith("macd"):
        m, s, hist = engine.macd(c, int(ref.params[0]), int(ref.params[1]), int(ref.params[2]))
        return {"macd": m, "macd_signal": s, "macd_hist": hist}[n]
    u, mid, low = engine.bbands(c, int(ref.params[0]), float(ref.params[1]))
    return {"bb_upper": u, "bb_middle": mid, "bb_lower": low}[n]


# --------------------------------------------------------------------------- evaluating
@dataclass
class Hit:
    index: int
    left: float
    right: float


@dataclass
class EvalResult:
    hits: list[Hit] = field(default_factory=list)
    skipped: list[tuple[int, str]] = field(default_factory=list)       # (bar index, reason)
    evaluated: int = 0


def evaluate_bars(op: str, left: np.ndarray, right: np.ndarray, indices: Iterable[int],
                  previous_is_consecutive: Callable[[int], bool], valid: Callable[[int], bool] = lambda i: True) -> EvalResult:
    """Evaluate `op` on the given bar indices. Never infers a value: undefined or invalid bars are skipped."""
    res = EvalResult()
    crossing = op.startswith("crosses")
    for i in indices:
        if not valid(i):
            res.skipped.append((i, "invalid_bar"))
            continue
        l, r = left[i], right[i]
        if not (np.isfinite(l) and np.isfinite(r)):
            res.skipped.append((i, "insufficient_data"))
            continue
        if crossing:
            if i == 0 or not previous_is_consecutive(i):
                res.skipped.append((i, "gap"))
                continue
            pl, pr = left[i - 1], right[i - 1]
            if not (np.isfinite(pl) and np.isfinite(pr)):
                res.skipped.append((i, "insufficient_data"))
                continue
            fired = (pl <= pr and l > r) if op == "crosses_above" else (pl >= pr and l < r)
        else:
            fired = l > r if op == "is_above" else l < r
        res.evaluated += 1
        if fired:
            res.hits.append(Hit(i, float(l), float(r)))
    return res


def format_message(ticker: str, cond: Condition, hit: Hit, bar_date: str) -> str:
    right = cond.right.label if isinstance(cond.right, SeriesRef) else f"{cond.right:g}"
    right_val = f" ({hit.right:.4g})" if isinstance(cond.right, SeriesRef) else ""
    return f"{ticker}: {cond.left.label} {hit.left:.4g} {OP_PHRASE[cond.op]} {right}{right_val} on {bar_date}"


def consecutive_checker(sessions_index: dict, dates: Sequence) -> Callable[[int], bool]:
    """previous_is_consecutive(i): bar i-1 is the session immediately before bar i on the venue calendar."""
    def check(i: int) -> bool:
        a, b = sessions_index.get(dates[i - 1]), sessions_index.get(dates[i])
        return a is not None and b is not None and b - a == 1
    return check
