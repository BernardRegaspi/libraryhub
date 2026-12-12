from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MANILA = ZoneInfo("Asia/Manila")
_INVALID_RANGE = "Choose a start date and an end date within 366 days."


class AnalyticsError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _invalid_range() -> AnalyticsError:
    return AnalyticsError(422, "invalid_range", _INVALID_RANGE)


def _manila_midnight(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=MANILA)


def _end_after_date(d: date) -> datetime:
    return _manila_midnight(d + timedelta(days=1))


def resolve_range(
    preset: str,
    start: str | None,
    end: str | None,
    as_of: datetime,
) -> tuple[datetime, datetime]:
    as_of_manila = as_of.astimezone(MANILA)
    as_of_date = as_of_manila.date()

    if preset == "today":
        return _manila_midnight(as_of_date), _end_after_date(as_of_date)

    if preset == "yesterday":
        yesterday = as_of_date - timedelta(days=1)
        return _manila_midnight(yesterday), _end_after_date(yesterday)

    if preset == "this_week":
        monday = as_of_date - timedelta(days=as_of_date.weekday())
        return _manila_midnight(monday), _end_after_date(as_of_date)

    if preset == "this_month":
        first = as_of_date.replace(day=1)
        return _manila_midnight(first), _end_after_date(as_of_date)

    if preset == "custom":
        if not start or not end:
            raise _invalid_range()
        try:
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
        except ValueError:
            raise _invalid_range() from None
        if end_date < start_date:
            raise _invalid_range()
        inclusive_days = (end_date - start_date).days + 1
        if inclusive_days > 366:
            raise _invalid_range()
        return _manila_midnight(start_date), _end_after_date(end_date)

    raise _invalid_range()


def duration_band(seconds: int) -> str:
    if seconds < 30 * 60:
        return "under_30"
    if seconds < 60 * 60:
        return "30_to_60"
    if seconds < 2 * 60 * 60:
        return "1_to_2"
    if seconds < 4 * 60 * 60:
        return "2_to_4"
    return "over_4"


def completed_seconds(visit) -> int | None:
    if visit.check_out_at is None:
        return None
    return int((visit.check_out_at - visit.check_in_at).total_seconds())


def hours_from_seconds(seconds: int) -> float:
    return round(seconds / 3600, 2)


def _median(values: list[int]) -> int | float:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def summarize_visits(
    visits,
    *,
    as_of: datetime,
    stale_after_hours: int,
) -> dict:
    del as_of, stale_after_hours

    total_visits = len(visits)
    unique_visitors = len({v.koha_patron_id for v in visits})

    durations: list[int] = []
    completed_total = 0
    for visit in visits:
        seconds = completed_seconds(visit)
        if seconds is not None:
            durations.append(seconds)
            completed_total += seconds

    if not durations:
        return {
            "total_visits": total_visits,
            "unique_visitors": unique_visitors,
            "completed_seconds": completed_total,
            "average_seconds": None,
            "median_seconds": None,
        }

    return {
        "total_visits": total_visits,
        "unique_visitors": unique_visitors,
        "completed_seconds": completed_total,
        "average_seconds": completed_total / len(durations),
        "median_seconds": _median(durations),
    }