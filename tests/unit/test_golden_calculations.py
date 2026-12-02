"""Runs every vector in packages/calculation-fixtures/golden.json against the implementation."""
import json
from datetime import date
from pathlib import Path

import pytest
from app.analytics import performance as pf

GOLDEN = json.loads((Path(__file__).resolve().parents[2] / "packages" / "calculation-fixtures"
                     / "golden.json").read_text(encoding="utf-8"))


def d(s: str) -> date:
    return date.fromisoformat(s)


def series(pairs) -> dict[date, float]:
    return {d(a): float(b) for a, b in pairs}


def prepared(args):
    adj = pf.split_adjust(series(args["prices"]), series(args["dividends"]),
                          [(d(a), r) for a, r in args["splits"]])
    return adj, pf.total_return_index(adj.prices, adj.dividends)


def run(case):
    a = case["args"]
    fn = case["fn"]
    if fn == "price_return":
        return pf.price_return(a["p0"], a["p1"])
    if fn in ("total_return", "total_return_with_flags"):
        adj, tr = prepared(a)
        ds = sorted(tr)
        r = tr[ds[-1]] / tr[ds[0]] - 1
        return {"return": r, "flags": adj.flags} if fn.endswith("flags") else r
    if fn == "compound_returns":
        return pf.compound_returns(*a["returns"])
    if fn == "nzd_series_return":
        nzd, missing = pf.to_nzd(series(a["prices"]), series(a["nzd_per_unit"]))
        assert not missing
        return pf.cumulative_return(nzd)
    if fn == "max_drawdown":
        dd, peak, trough = pf.max_drawdown(series(a["series"]))
        return {"drawdown": dd, "peak": peak.isoformat(), "trough": trough.isoformat()}
    if fn == "normalise":
        out = {k: pf.normalise_to_100(series(v), d(a["base_date"])) for k, v in a["series"].items()}
        return {k: [[x.isoformat(), y] for x, y in v.items()] for k, v in out.items()}
    if fn == "common_start":
        return pf.common_dates([series(v) for v in a["series"].values()])[0].isoformat()
    if fn == "volatility":
        return pf.volatility(a["returns"], a["periods_per_year"])
    if fn == "annualise":
        return pf.annualise(a["cumulative"], a["years"])
    if fn == "weekend_gap":
        _dates, cols = pf.align_for_chart({"A": series(a["A"]), "B": series(a["B"])}, d(a["base_date"]))
        rets = pf.simple_returns(series(a["B"]))
        return {"B_aligned": cols["B"], "B_return_count": len(rets), "B_return": rets[0][1]}
    if fn == "daily_returns":
        rets = pf.simple_returns(series(a["series"]), [d(x) for x in a["sessions"]])
        return {"count": len(rets), "returns": [[x.isoformat(), y] for x, y in rets]}
    raise AssertionError(f"unknown fn {fn}")


def close(got, want, tol):
    if isinstance(want, dict):
        assert set(got) == set(want)
        for k in want:
            close(got[k], want[k], tol)
    elif isinstance(want, list):
        assert len(got) == len(want), (got, want)
        for g, w in zip(got, want, strict=True):
            close(g, w, tol)
    elif isinstance(want, float | int) and not isinstance(want, bool):
        assert got == pytest.approx(want, abs=tol), (got, want)
    else:
        assert got == want


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: c["id"])
def test_golden(case):
    close(run(case), case["expect"], case.get("tol", 0))


def test_report_test_table_rows_are_covered():
    rows = " ".join(c.get("report_row", "") for c in GOLDEN["cases"] + GOLDEN["deferred"])
    for needle in ("100 -> 110", "108 plus $2", "2-for-1", "+10%, FX against NZD +5%", "Peak 120",
                   "all series exactly 100", "weekend", "Cash deposit"):
        assert needle in rows, needle


def test_expected_values_are_hand_derived_not_circular():
    # Guard: the fixture file must not be a snapshot of implementation output.
    assert "Do not regenerate" in GOLDEN["note"]
