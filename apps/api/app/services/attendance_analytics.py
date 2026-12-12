import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceVisit
from app.models.identity import LibraryDepartment
from app.services.attendance_clock import attendance_now

MANILA = ZoneInfo("Asia/Manila")
_INVALID_RANGE = "Choose a start date and an end date within 366 days."

_WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

_DURATION_BANDS: tuple[tuple[str, str], ...] = (
    ("under_30", "Under 30 minutes"),
    ("30_to_60", "30 to 60 minutes"),
    ("1_to_2", "1 to 2 hours"),
    ("2_to_4", "2 to 4 hours"),
    ("over_4", "Over 4 hours"),
)

_PRESET_LABELS = {
    "today": "Today",
    "yesterday": "Yesterday",
    "this_week": "This Week",
    "this_month": "This Month",
}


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


def scope_department_ids(payload) -> list[uuid.UUID]:
    if payload.active_department_id is not None:
        return [payload.active_department_id]
    return [department.id for department in payload.departments]


def _format_as_of(now: datetime) -> str:
    return now.astimezone(MANILA).isoformat(timespec="seconds")


def _range_label(preset: str, start: str | None, end: str | None) -> str:
    if preset in _PRESET_LABELS:
        return _PRESET_LABELS[preset]
    if preset == "custom" and start and end:
        return f"{start} to {end}"
    return preset


def _distinct_locations(db: Session, department_ids: list[uuid.UUID]) -> list[str]:
    rows = (
        db.query(AttendanceVisit.location)
        .filter(AttendanceVisit.department_id.in_(department_ids))
        .distinct()
        .order_by(AttendanceVisit.location)
        .all()
    )
    return [row[0] for row in rows]


def _apply_location(query, location: str | None):
    if location:
        return query.filter(AttendanceVisit.location == location)
    return query


def _empty_charts_payload(range_label: str, breakdown_grouping: str) -> dict:
    return {
        "empty": True,
        "range_label": range_label,
        "hours": [],
        "weekdays": [],
        "duration_bands": [],
        "breakdown_grouping": breakdown_grouping,
        "breakdown": [],
    }


def _visit_rows(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    range_start: datetime | None = None,
    range_end: datetime | None = None,
    open_only: bool = False,
):
    query = db.query(AttendanceVisit).filter(
        AttendanceVisit.department_id.in_(department_ids),
    )
    query = _apply_location(query, location)
    if open_only:
        return query.filter(
            AttendanceVisit.visit_status.in_(("active", "needs_review")),
        )
    if range_start is not None and range_end is not None:
        query = query.filter(
            AttendanceVisit.check_in_at >= range_start,
            AttendanceVisit.check_in_at < range_end,
        )
    return query


def _breakdown_rows(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    range_start: datetime,
    range_end: datetime,
    breakdown_grouping: str,
) -> list[dict]:
    in_range = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
    ).all()
    open_visits = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        open_only=True,
    ).all()

    visit_counts: defaultdict[str, int] = defaultdict(int)
    open_counts: defaultdict[str, int] = defaultdict(int)

    if breakdown_grouping == "department":
        departments = {
            row.id: row.name
            for row in db.query(LibraryDepartment)
            .filter(LibraryDepartment.id.in_(department_ids))
            .all()
        }

        def group_key(visit) -> str:
            return departments.get(visit.department_id, str(visit.department_id))

        for visit in in_range:
            visit_counts[group_key(visit)] += 1
        for visit in open_visits:
            open_counts[group_key(visit)] += 1
    else:
        for visit in in_range:
            visit_counts[visit.location] += 1
        for visit in open_visits:
            open_counts[visit.location] += 1

    keys = sorted(set(visit_counts) | set(open_counts))
    return [
        {
            "key": key,
            "label": key,
            "visits": visit_counts[key],
            "active_open": open_counts[key],
        }
        for key in keys
    ]


def load_summary(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
) -> dict:
    now = attendance_now(db)
    as_of = _format_as_of(now)

    if not department_ids:
        return {
            "as_of": as_of,
            "active_students": 0,
            "total_visits": 0,
            "unique_visitors": 0,
            "completed_hours": hours_from_seconds(0),
            "locations": [],
        }

    range_start, range_end = resolve_range(preset, start, end, now)
    active_students = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        open_only=True,
    ).count()
    visits = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
    ).all()
    summary = summarize_visits(visits, as_of=now, stale_after_hours=12)

    return {
        "as_of": as_of,
        "active_students": active_students,
        "total_visits": summary["total_visits"],
        "unique_visitors": summary["unique_visitors"],
        "completed_hours": hours_from_seconds(summary["completed_seconds"]),
        "locations": _distinct_locations(db, department_ids),
    }


def load_charts(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
    breakdown_by_department: bool = False,
) -> dict:
    now = attendance_now(db)
    range_label = _range_label(preset, start, end)
    breakdown_grouping = "department" if breakdown_by_department else "location"

    if not department_ids:
        return _empty_charts_payload(range_label, breakdown_grouping)

    range_start, range_end = resolve_range(preset, start, end, now)
    visits = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
    ).all()

    if not visits:
        return _empty_charts_payload(range_label, breakdown_grouping)

    hour_counts = [0] * 24
    weekday_counts = [0] * 7
    band_counts = {band: 0 for band, _label in _DURATION_BANDS}

    for visit in visits:
        check_in = visit.check_in_at.astimezone(MANILA)
        hour_counts[check_in.hour] += 1
        weekday_counts[check_in.weekday()] += 1
        seconds = completed_seconds(visit)
        if seconds is not None:
            band_counts[duration_band(seconds)] += 1

    return {
        "empty": False,
        "range_label": range_label,
        "hours": [{"hour": hour, "check_ins": hour_counts[hour]} for hour in range(24)],
        "weekdays": [
            {"weekday": _WEEKDAYS[index], "visits": weekday_counts[index]}
            for index in range(7)
        ],
        "duration_bands": [
            {"band": band, "label": label, "visits": band_counts[band]}
            for band, label in _DURATION_BANDS
        ],
        "breakdown_grouping": breakdown_grouping,
        "breakdown": _breakdown_rows(
            db,
            department_ids=department_ids,
            location=location,
            range_start=range_start,
            range_end=range_end,
            breakdown_grouping=breakdown_grouping,
        ),
    }