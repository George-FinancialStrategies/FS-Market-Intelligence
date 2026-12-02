from datetime import date

from app.services import calendars


def test_nz_holiday_and_weekend_are_not_sessions():
    assert not calendars.is_session("XNZE", date(2026, 12, 25))   # Christmas
    assert not calendars.is_session("XNZE", date(2026, 11, 28))   # Saturday
    assert calendars.is_session("XNZE", date(2026, 11, 27))


def test_nyse_thanksgiving_closed_but_nz_open():
    assert not calendars.is_session("XNYS", date(2026, 11, 26))
    assert calendars.is_session("XNZE", date(2026, 11, 26))
    assert not calendars.is_session("ARCX", date(2026, 11, 26))   # alias of NYSE calendar


def test_previous_sessions_count():
    s = calendars.previous_sessions("XASX", date(2026, 11, 27), 30)
    assert len(s) == 30 and s[-1] == date(2026, 11, 27)
