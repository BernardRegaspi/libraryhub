from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.attendance_clock import library_is_closed, scheduled_visit_end

MANILA = ZoneInfo("Asia/Manila")


def test_no_limit_ends_at_five_pm_on_the_check_in_day():
    check_in = datetime(2026, 12, 12, 10, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, None)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_four_hour_limit_from_ten_am_ends_at_two_pm():
    check_in = datetime(2026, 12, 12, 10, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, 4)
    assert end == datetime(2026, 12, 12, 14, 0, tzinfo=MANILA)
    assert reason == "session_limit"


def test_four_hour_limit_from_two_pm_ends_at_five_pm():
    check_in = datetime(2026, 12, 12, 14, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, 4)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_equal_limit_and_closing_uses_closing_time():
    check_in = datetime(2026, 12, 12, 13, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, 4)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_overnight_visit_keeps_the_check_in_day_closing_time():
    check_in = datetime(2026, 12, 12, 16, 50, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, None)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_library_is_closed_at_five_pm():
    assert library_is_closed(datetime(2026, 12, 12, 17, 0, tzinfo=MANILA))
    assert not library_is_closed(datetime(2026, 12, 12, 16, 59, 59, tzinfo=MANILA))