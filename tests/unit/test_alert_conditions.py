import numpy as np
import pytest
from app.analytics.indicators import PurePythonEngine
from app.services.alert_conditions import (
    ConditionError,
    Hit,
    SeriesRef,
    compute_series,
    evaluate_bars,
    format_message,
    parse_condition,
)

NAN = float("nan")


def arr(*v):
    return np.array(v, dtype=float)


def run(op, left, right, idx=None, consecutive=lambda i: True, valid=lambda i: True):
    left, right = arr(*left), arr(*right)
    return evaluate_bars(op, left, right, range(len(left)) if idx is None else idx, consecutive, valid)


class TestOperators:
    def test_crosses_above_fires_only_on_the_transition(self):
        res = run("crosses_above", [9, 11, 12, 13], [10, 10, 10, 10])
        assert [h.index for h in res.hits] == [1]                       # not on 2 and 3: already above

    def test_crosses_below_fires_only_on_the_transition(self):
        res = run("crosses_below", [11, 9, 8, 7], [10, 10, 10, 10])
        assert [h.index for h in res.hits] == [1]

    def test_touching_then_rising_counts_as_a_cross(self):
        assert [h.index for h in run("crosses_above", [10, 10, 11], [10, 10, 10]).hits] == [2]
        assert [h.index for h in run("crosses_below", [10, 10, 9], [10, 10, 10]).hits] == [2]

    def test_state_operators_fire_on_every_bar_while_true(self):
        assert [h.index for h in run("is_above", [9, 11, 12, 9], [10] * 4).hits] == [1, 2]
        assert [h.index for h in run("is_below", [9, 11, 12, 9], [10] * 4).hits] == [0, 3]

    def test_equal_values_are_neither_above_nor_below(self):
        assert run("is_above", [10], [10]).hits == [] and run("is_below", [10], [10]).hits == []

    def test_series_against_series_golden_cross(self):
        fast, slow = [1, 2, 4, 6], [3, 3, 3, 3]
        assert [h.index for h in run("crosses_above", fast, slow).hits] == [2]


class TestNeverGuesses:
    def test_undefined_values_are_skipped_not_evaluated(self):
        res = run("is_above", [NAN, NAN, 12], [10, 10, 10])
        assert [h.index for h in res.hits] == [2]
        assert res.skipped == [(0, "insufficient_data"), (1, "insufficient_data")] and res.evaluated == 1

    def test_a_crossing_needs_a_defined_previous_bar(self):
        res = run("crosses_above", [NAN, 11], [10, 10])
        assert res.hits == [] and (1, "insufficient_data") in res.skipped

    def test_a_crossing_never_spans_a_missing_session(self):
        # bar 2 follows a gap: 9 -> 11 over a missing day must NOT be called a cross
        res = run("crosses_above", [9, 9, 11], [10, 10, 10], consecutive=lambda i: i != 2)
        assert res.hits == [] and (2, "gap") in res.skipped

    def test_state_rules_do_not_care_about_gaps(self):
        res = run("is_above", [9, 9, 11], [10, 10, 10], consecutive=lambda i: False)
        assert [h.index for h in res.hits] == [2]

    def test_the_first_bar_cannot_cross(self):
        assert run("crosses_above", [11], [10]).skipped == [(0, "gap")]

    def test_invalid_bars_are_rejected_before_any_comparison(self):
        res = run("is_above", [11, 12], [10, 10], valid=lambda i: i != 0)
        assert [h.index for h in res.hits] == [1] and res.skipped == [(0, "invalid_bar")]

    def test_only_the_requested_bars_are_evaluated(self):
        res = run("is_above", [11, 11, 11, 11], [10] * 4, idx=[2, 3])
        assert [h.index for h in res.hits] == [2, 3] and res.evaluated == 2


class TestParsing:
    def good(self, **over):
        c = {"left": {"series": "close"}, "op": "crosses_above", "right": {"value": 30}}
        return {**c, **over}

    def test_price_level_rule(self):
        c = parse_condition(self.good())
        assert c.kind == "price" and c.describe() == "Close crosses above 30"
        assert c.to_json() == {"left": {"series": "close"}, "op": "crosses_above", "right": {"value": 30.0}}

    def test_indicator_rules_and_defaults(self):
        c = parse_condition({"left": {"series": "rsi"}, "op": "is_above", "right": {"value": 70}})
        assert c.kind == "indicator" and c.left.params == (14,) and c.describe() == "RSI(14) is above 70"
        d = parse_condition({"left": {"series": "sma", "params": [50]}, "op": "crosses_above",
                             "right": {"series": "sma", "params": [200]}})
        assert d.describe() == "SMA(50) crosses above SMA(200)"
        m = parse_condition({"left": {"series": "macd_hist"}, "op": "crosses_above", "right": {"value": 0}})
        assert m.left.params == (12, 26, 9)

    def test_price_against_a_moving_average_is_an_indicator_rule(self):
        c = parse_condition({"left": {"series": "close"}, "op": "crosses_below", "right": {"series": "sma", "params": [200]}})
        assert c.kind == "indicator"

    @pytest.mark.parametrize("bad", [
        None, [], {}, {"op": "is_above"},
        {"left": {"series": "close"}, "op": "wiggles", "right": {"value": 1}},
        {"left": {"series": "nope"}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "close"}, "op": "is_above", "right": {}},
        {"left": {"series": "close"}, "op": "is_above", "right": {"value": "ten"}},
        {"left": {"series": "close"}, "op": "is_above", "right": {"value": float("inf")}},
        {"left": {"series": "close"}, "op": "is_above", "right": {"value": True}},
        {"left": {"series": "close", "params": [5]}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "sma", "params": [1]}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "sma", "params": [9999]}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "macd", "params": [26, 12, 9]}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "bb_upper", "params": [20, 9]}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "rsi", "params": ["x"]}, "op": "is_above", "right": {"value": 1}},
        {"left": {"series": "sma", "params": [20]}, "op": "is_above", "right": {"series": "sma", "params": [20]}},
    ])
    def test_malformed_conditions_are_rejected(self, bad):
        with pytest.raises(ConditionError):
            parse_condition(bad)


class TestSeriesValues:
    def test_compute_matches_the_indicator_engine(self):
        rng = np.random.default_rng(3)
        c = 100 + rng.normal(size=300).cumsum()
        h, lo, o, v = c + 1, c - 1, c, np.full(300, 1000.0)
        e = PurePythonEngine()
        assert np.allclose(compute_series(SeriesRef("close"), o, h, lo, c, v, e), c)
        assert np.array_equal(compute_series(SeriesRef("sma", (20,)), o, h, lo, c, v, e), e.sma(c, 20), equal_nan=True)
        assert np.array_equal(compute_series(SeriesRef("rsi", (14,)), o, h, lo, c, v, e), e.rsi(c, 14), equal_nan=True)
        hist = compute_series(SeriesRef("macd_hist", (12, 26, 9)), o, h, lo, c, v, e)
        assert np.array_equal(hist, e.macd(c, 12, 26, 9)[2], equal_nan=True)
        assert np.isnan(compute_series(SeriesRef("sma", (200,)), o, h, lo, c[:50], v[:50], e)).all()   # warm-up stays undefined


def test_messages_name_the_instrument_values_and_bar():
    c = parse_condition({"left": {"series": "close"}, "op": "crosses_above", "right": {"series": "sma", "params": [50]}})
    msg = format_message("FPH", c, Hit(5, 31.2, 30.5), "2026-12-02")
    assert msg == "FPH: Close 31.2 crossed above SMA(50) (30.5) on 2026-12-02"
    p = parse_condition({"left": {"series": "rsi"}, "op": "is_below", "right": {"value": 30}})
    assert format_message("CBA", p, Hit(0, 28.123456, 30), "2026-12-02") == "CBA: RSI(14) 28.12 is below 30 on 2026-12-02"
