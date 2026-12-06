from datetime import UTC, date, datetime

import pytest

from app.services.dashboard_range import MANILA, day_bounds_iso, parse_range, window_dates


def test_omitted_range_is_fourteen_days():
    assert parse_range(None) == "14d"


def test_known_ranges_pass_through():
    assert parse_range("today") == "today"
    assert parse_range("7d") == "7d"
    assert parse_range("30d") == "30d"


def test_unknown_range_is_rejected():
    with pytest.raises(ValueError):
        parse_range("90d")


def test_windows_are_inclusive_and_oldest_first():
    today = date(2026, 12, 6)
    assert window_dates("today", today) == [today]
    assert window_dates("7d", today)[0] == date(2026, 11, 30)
    assert window_dates("7d", today)[-1] == today
    assert len(window_dates("14d", today)) == 14
    assert window_dates("14d", today)[0] == date(2026, 11, 23)
    thirty = window_dates("30d", today)
    assert len(thirty) == 30
    assert thirty[0] == date(2026, 11, 7)
    assert thirty[-1] == today


def test_day_bounds_are_manila_midnights():
    start, end = day_bounds_iso(date(2026, 12, 6))
    assert start == "2026-12-06T00:00:00+08:00"
    assert end == "2026-12-07T00:00:00+08:00"


def test_utc_evening_is_the_next_manila_date():
    now = datetime(2026, 12, 6, 16, 30, tzinfo=UTC)
    manila_day = now.astimezone(MANILA).date()
    assert manila_day == date(2026, 12, 7)