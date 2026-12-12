from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

MANILA = ZoneInfo("Asia/Manila")


def attendance_now(db: Session) -> datetime:
    return db.execute(text("SELECT clock_timestamp()")).scalar_one()


def _as_manila(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=MANILA)
    return value.astimezone(MANILA)


def scheduled_visit_end(
    check_in_at: datetime,
    session_limit_hours: int | None,
) -> tuple[datetime, str]:
    local = _as_manila(check_in_at)
    closing = datetime(local.year, local.month, local.day, 17, 0, 0, tzinfo=MANILA)
    if session_limit_hours in (4, 5):
        limit_end = _as_manila(check_in_at) + timedelta(hours=session_limit_hours)
        if limit_end < closing:
            return limit_end, "session_limit"
    return closing, "closing_time"


def library_is_closed(now: datetime) -> bool:
    local = _as_manila(now)
    closing = datetime(local.year, local.month, local.day, 17, 0, 0, tzinfo=MANILA)
    return local >= closing