import json
import sys
from pathlib import Path

import numpy as np
import pytest
from app.analytics import indicators as ind
from app.services.indicators import IndicatorSpecError, parse_spec

GOLDEN = json.loads((Path(__file__).resolve().parents[2] / "packages" / "calculation-fixtures"
                     / "indicators.json").read_text(encoding="utf-8"))
ENGINES = ["pure"] + (["talib"] if ind.get_engine("auto").name == "talib" else [])


def nan_list(arr):
    return [None if np.isnan(x) else float(x) for x in arr]


def check(got, want, tol):
    if isinstance(want, dict):
        for k, w in want.items():
            check(got[k], w, tol)
        return
    g = nan_list(got) if isinstance(got, np.ndarray) else got
    assert len(g) == len(want)
    for a, b in zip(g, want, strict=True):
        if b is None:
            assert a is None, (g, want)
        else:
            assert a == pytest.approx(b, abs=tol), (g, want)


def run(engine, case):
    a, fn = case["args"], case["fn"]
    arr = {k: np.array(v, float) for k, v in a.items() if isinstance(v, list)}
    if fn == "sma":
        return engine.sma(arr["x"], a["n"])
    if fn == "ema":
        return engine.ema(arr["x"], a["n"])
    if fn == "rsi":
        return engine.rsi(arr["x"], a["n"])
    if fn == "bbands":
        u, m, lo = engine.bbands(arr["x"], a["n"], a["k"])
        return {"upper": u, "middle": m, "lower": lo}
    if fn == "atr":
        return engine.atr(arr["high"], arr["low"], arr["close"], a["n"])
    if fn == "macd_const":
        m, s, h = engine.macd(np.full(a["length"], float(a["value"])), a["fast"], a["slow"], a["signal"])
        first = int(np.argmax(~np.isnan(m)))
        ok = all(first == int(np.argmax(~np.isnan(x))) for x in (s, h))
        zero = all(np.allclose(x[first:], 0, atol=1e-9) for x in (m, s, h))
        assert ok
        return {"first_valid": first, "all_zero_after": zero}
    raise AssertionError(fn)


@pytest.mark.parametrize("engine_name", ENGINES)
@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: c["id"])
def test_golden_vectors_for_each_engine(engine_name, case):
    engine = ind.get_engine(engine_name)
    got = run(engine, case)
    want = case["expect"]
    if case["fn"] == "macd_const":
        assert got == want
    else:
        check(got, want, case.get("tol", 1e-9))


def series(n=1500, seed=7):
    rng = np.random.default_rng(seed)
    c = 100 + rng.normal(size=n).cumsum() * 0.5
    return c, c + rng.uniform(0.1, 1.5, n), c - rng.uniform(0.1, 1.5, n)


@pytest.mark.skipif("talib" not in ENGINES, reason="TA-Lib not installed")
@pytest.mark.parametrize("seed", [1, 7, 42])
def test_pure_engine_matches_talib_everywhere(seed):
    p, t = ind.PurePythonEngine(), ind.TalibEngine()
    c, h, lo = series(seed=seed)
    pairs = {
        "sma": (p.sma(c, 20), t.sma(c, 20)), "ema": (p.ema(c, 50), t.ema(c, 50)),
        "rsi": (p.rsi(c, 14), t.rsi(c, 14)), "atr": (p.atr(h, lo, c, 14), t.atr(h, lo, c, 14)),
    }
    for k, (a, b) in zip(("macd", "bb"), ((p.macd(c, 12, 26, 9), t.macd(c, 12, 26, 9)),
                                          (p.bbands(c, 20, 2), t.bbands(c, 20, 2))), strict=True):
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            pairs[f"{k}{i}"] = (x, y)
    for name, (a, b) in pairs.items():
        assert np.array_equal(np.isnan(a), np.isnan(b)), f"{name}: warm-up differs"
        assert np.nanmax(np.abs(a - b)) < 1e-8, name


def test_fallback_when_talib_is_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "talib", None)         # makes `import talib` raise ImportError
    assert ind.get_engine("auto").name == "pure"
    with pytest.raises(ImportError):
        ind.get_engine("talib")                              # explicit request must not silently downgrade
    c, _, _ = series(300)
    assert not np.isnan(ind.get_engine("auto").rsi(c, 14)[-1])


def test_env_override_and_unknown(monkeypatch):
    monkeypatch.setenv("FS_INDICATOR_ENGINE", "pure")
    assert ind.get_engine().name == "pure"
    with pytest.raises(ValueError):
        ind.get_engine("magic")


@pytest.mark.parametrize("engine_name", ENGINES)
def test_inputs_must_be_finite_and_aligned(engine_name):
    e = ind.get_engine(engine_name)
    with pytest.raises(ValueError):
        e.sma(np.array([1, np.nan, 3.0]), 2)
    with pytest.raises(ValueError):
        e.atr(np.ones(5), np.ones(4), np.ones(5), 2)


@pytest.mark.parametrize("engine_name", ENGINES)
def test_short_series_is_all_warmup_not_an_error(engine_name):
    e = ind.get_engine(engine_name)
    assert np.isnan(e.sma(np.array([1.0, 2.0]), 5)).all()
    assert np.isnan(e.rsi(np.array([1.0, 2.0, 3.0]), 14)).all()
    assert all(np.isnan(x).all() for x in e.macd(np.arange(10.0), 12, 26, 9))


def test_rising_series_has_positive_macd_and_high_rsi():
    c = np.arange(1.0, 120.0)
    m, s, _ = ind.PurePythonEngine().macd(c, 12, 26, 9)
    assert m[-1] > 0 and not np.isnan(s[-1])
    assert ind.PurePythonEngine().rsi(c, 14)[-1] == 100.0


@pytest.mark.parametrize("text,key,warmup", [("sma:50", "sma_50", 49), ("rsi", "rsi_14", 14),
                                             ("macd:12,26,9", "macd_12_26_9", 33),
                                             ("bbands:20,2.5", "bbands_20_2.5", 19), ("volume", "volume_20", 19)])
def test_spec_parsing(text, key, warmup):
    s = parse_spec(text)
    assert s.key == key and s.warmup == warmup


@pytest.mark.parametrize("bad", ["magic", "sma:abc", "sma:1", "sma:9999", "macd:26,12,9", "bbands:20,9",
                                 "rsi:14,3", "atr:0"])
def test_bad_specs_are_rejected(bad):
    with pytest.raises(IndicatorSpecError):
        parse_spec(bad)
