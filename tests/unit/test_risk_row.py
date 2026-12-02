from datetime import date, timedelta

from app.analytics import performance as pf


def window(days: int, daily_growth: float = 0.0004):
    """Weekday prices over `days` calendar days ending 2026-11-27."""
    end = date(2026, 11, 27)
    ds = [end - timedelta(days=i) for i in range(days, -1, -1) if (end - timedelta(days=i)).weekday() < 5]
    prices = {d: 100 * (1 + daily_growth) ** k for k, d in enumerate(ds)}
    return prices, pf.total_return_index(prices), ds[0], ds[-1]


def row(days):
    prices, tr, a, b = window(days)
    return pf.risk_row(prices, tr, a, b, sessions=sorted(prices))


def test_a_one_year_window_is_annualised_despite_weekend_edges():
    r = row(364)                                  # what a "1Y" button actually yields: a few days under 365.25
    assert r.annualised_total_return is not None
    assert "period_under_1y" not in r.flags
    assert abs(r.annualised_total_return - r.total_return) < 0.01      # about one year, so about the same number


def test_short_windows_are_not_annualised_and_say_so():
    r = row(180)
    assert r.annualised_total_return is None
    assert "period_under_1y" in r.flags


def test_longer_windows_are_annualised_correctly():
    prices, tr, a, b = window(1826, 0.0003)
    r = pf.risk_row(prices, tr, a, b, sessions=sorted(prices))
    years = pf.years_between(a, b)
    assert r.annualised_total_return == (1 + r.total_return) ** (1 / years) - 1
    assert years > 4.9


def test_threshold_boundary():
    assert pf.MIN_ANNUALISE_YEARS == 0.95
    just_over = row(int(0.96 * 365.25))
    just_under = row(int(0.90 * 365.25))
    assert just_over.annualised_total_return is not None
    assert just_under.annualised_total_return is None
