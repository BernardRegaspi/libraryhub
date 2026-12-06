from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

MANILA = ZoneInfo("Asia/Manila")
_LENGTHS = {"today": 1, "7d": 7, "14d": 14, "30d": 30}


def parse_range(raw: str | None) -> str:
    if raw is None:
        return "14d"
    if raw not in _LENGTHS:
        raise ValueError(raw)
    return raw


def window_dates(range_key: str, today: date) -> list[date]:
    count = _LENGTHS[range_key]
    start = today - timedelta(days=count - 1)
    return [start + timedelta(days=offset) for offset in range(count)]


def day_bounds_iso(day: date) -> tuple[str, str]:
    start = datetime(day.year, day.month, day.day, tzinfo=MANILA)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()