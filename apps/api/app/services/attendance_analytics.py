import csv
import io
import json
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from openpyxl import Workbook
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.koha.exceptions import KohaError
from app.models.attendance import AttendanceVisit
from app.models.identity import LibraryDepartment
from app.services.attendance_clock import attendance_now
from app.services.attendance_groups import patron_group_for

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

_RECORDS_PER_PAGE = 20
_VISIT_STATUSES = frozenset({"active", "completed", "needs_review", "corrected"})
_STUDENT_NOT_FOUND = "That student was not found."
_REPORT_NOT_FOUND = "That report was not found."
_INCLUSION_IN_RANGE = (
    "Visits whose Manila check-in date is in the selected range."
)
_INCLUSION_OPEN_NOW = (
    "Visits that are open now in the current scope. "
    "The selected date range is ignored."
)

REPORTS: dict[str, str] = {
    "daily": "Daily attendance",
    "monthly": "Monthly attendance",
    "peak_hours": "Peak visiting hours",
    "breakdown": "Department or location attendance",
    "active": "Active visits",
    "stale": "Stale and unclosed visits",
    "student_history": "Student attendance history",
    "library_hours": "Total library hours",
    "duration": "Average and median duration",
}

REPORTS_WITH_NAMES = frozenset(
    {"active", "stale", "student_history"},
)


class AnalyticsError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _invalid_range() -> AnalyticsError:
    return AnalyticsError(422, "invalid_range", _INVALID_RANGE)


def _invalid_search() -> AnalyticsError:
    return AnalyticsError(422, "invalid_search", "That search is not valid.")


def _student_not_found() -> AnalyticsError:
    return AnalyticsError(404, "not_found", _STUDENT_NOT_FOUND)


def _report_not_found() -> AnalyticsError:
    return AnalyticsError(404, "not_found", _REPORT_NOT_FOUND)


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


def _format_instant(value: datetime) -> str:
    return value.astimezone(MANILA).isoformat(timespec="seconds")


def _is_stale(visit: AttendanceVisit, now: datetime, stale_after_hours: int) -> bool:
    if visit.visit_status not in ("active", "needs_review"):
        return False
    return visit.check_in_at <= now - timedelta(hours=stale_after_hours)


def _duration_kind(visit: AttendanceVisit) -> str:
    if visit.check_out_at is not None:
        return "completed"
    if visit.visit_status in ("active", "needs_review"):
        return "open"
    return "none"


def _duration_seconds(visit: AttendanceVisit, now: datetime) -> int | None:
    kind = _duration_kind(visit)
    if kind == "completed":
        return completed_seconds(visit)
    if kind == "open":
        return int((now - visit.check_in_at).total_seconds())
    return None


def _patron_period_stats(visits: list[AttendanceVisit]) -> dict[str, dict]:
    aggregates: dict[str, dict] = {}
    for visit in visits:
        patron_id = visit.koha_patron_id
        row = aggregates.get(patron_id)
        if row is None:
            row = {"visit_count": 0, "completed_seconds": 0}
            aggregates[patron_id] = row
        row["visit_count"] += 1
        seconds = completed_seconds(visit)
        if seconds is not None:
            row["completed_seconds"] += seconds
    return aggregates


def _apply_status(query, status: str | None):
    if status is not None:
        return query.filter(AttendanceVisit.visit_status == status)
    return query


def _apply_search(query, q: str | None):
    if not q:
        return query
    pattern = f"%{q}%"
    return query.filter(
        or_(
            AttendanceVisit.patron_label.ilike(pattern),
            AttendanceVisit.koha_patron_id.ilike(pattern),
        ),
    )


def _validate_records_page(page: int) -> None:
    if page < 1:
        raise _invalid_search()


def _validate_visit_status(status: str | None) -> None:
    if status is not None and status not in _VISIT_STATUSES:
        raise _invalid_search()


def _format_record_item(
    visit: AttendanceVisit,
    *,
    now: datetime,
    stale_after_hours: int,
    patron_stats: dict[str, dict],
) -> dict:
    stats = patron_stats[visit.koha_patron_id]
    check_out = visit.check_out_at
    return {
        "visit_id": str(visit.id),
        "patron_label": visit.patron_label,
        "koha_patron_id": visit.koha_patron_id,
        "location": visit.location,
        "check_in_at": _format_instant(visit.check_in_at),
        "check_out_at": _format_instant(check_out) if check_out else None,
        "duration_seconds": _duration_seconds(visit, now),
        "duration_kind": _duration_kind(visit),
        "visit_status": visit.visit_status,
        "stale": _is_stale(visit, now, stale_after_hours),
        "period_visit_count": stats["visit_count"],
        "period_completed_hours": hours_from_seconds(stats["completed_seconds"]),
    }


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


_CHART_DEPARTMENT_ORDER = ("COLLEGE", "SHS", "JHS", "GRADUATE", "GRADE")
_CHART_DEPARTMENT_SHORT = {
    "COLLEGE": "College",
    "SHS": "Senior High",
    "JHS": "Junior High",
    "GRADUATE": "Graduate",
    "GRADE": "Grade School",
}
_MONTH_SHORT = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
_PEAK_HOURS = tuple(range(7, 19))


def hour_label(hour: int) -> str:
    if hour == 0:
        return "12AM"
    if hour < 12:
        return f"{hour}AM"
    if hour == 12:
        return "12PM"
    return f"{hour - 12}PM"


def share_percents(counts: list[int]) -> list[int]:
    total = sum(counts)
    if total <= 0:
        return [0 for _ in counts]
    shares = [round(count * 100 / total) for count in counts]
    drift = 100 - sum(shares)
    if drift != 0 and shares:
        index = max(range(len(counts)), key=lambda item: (counts[item], -item))
        shares[index] += drift
    return shares


def _month_starts(as_of: date) -> list[date]:
    months: list[date] = []
    year = as_of.year
    month = as_of.month
    for offset in range(11, -1, -1):
        shifted = month - offset
        shifted_year = year
        while shifted <= 0:
            shifted += 12
            shifted_year -= 1
        months.append(date(shifted_year, shifted, 1))
    return months


def visitor_chart_payload(
    visits,
    departments,
    as_of: date,
    patron_departments: dict[str, uuid.UUID] | None = None,
) -> dict:
    daily_start = as_of - timedelta(days=29)
    month_starts = _month_starts(as_of)

    daily_counts = {
        daily_start + timedelta(days=offset): 0 for offset in range(30)
    }
    monthly_counts = {month: 0 for month in month_starts}
    peak_counts = {hour: 0 for hour in _PEAK_HOURS}
    department_counts = {department.id: 0 for department in departments}

    for visit in visits:
        check_in = visit.check_in_at.astimezone(MANILA)
        visit_date = check_in.date()
        if visit_date in daily_counts:
            daily_counts[visit_date] += 1
        month_key = visit_date.replace(day=1)
        if month_key in monthly_counts:
            monthly_counts[month_key] += 1
        if (
            daily_start <= visit_date <= as_of
            and check_in.weekday() < 5
            and check_in.hour in peak_counts
        ):
            peak_counts[check_in.hour] += 1
        if daily_start <= visit_date <= as_of:
            department_id = visit.department_id
            if patron_departments is not None:
                department_id = patron_departments.get(
                    visit.koha_patron_id,
                    visit.department_id,
                )
            if department_id in department_counts:
                department_counts[department_id] += 1

    ordered = sorted(
        departments,
        key=lambda department: (
            _CHART_DEPARTMENT_ORDER.index(department.code)
            if department.code in _CHART_DEPARTMENT_ORDER
            else len(_CHART_DEPARTMENT_ORDER),
            department.name,
        ),
    )
    visible = [
        department
        for department in ordered
        if department_counts.get(department.id, 0) > 0
    ]
    shares = share_percents(
        [department_counts[department.id] for department in visible],
    )

    daily = [
        {
            "date": day.isoformat(),
            "label": day.strftime("%m-%d"),
            "visits": daily_counts[day],
        }
        for day in daily_counts
    ]
    monthly = [
        {
            "month": month.isoformat(),
            "label": _MONTH_SHORT[month.month - 1],
            "visits": monthly_counts[month],
        }
        for month in month_starts
    ]
    peak_hours = [
        {
            "hour": hour,
            "label": hour_label(hour),
            "visits": peak_counts[hour],
        }
        for hour in _PEAK_HOURS
    ]
    department_rows = [
        {
            "code": department.code,
            "short_label": _CHART_DEPARTMENT_SHORT.get(
                department.code,
                department.name,
            ),
            "label": department.name,
            "visits": department_counts[department.id],
            "share": shares[index],
        }
        for index, department in enumerate(visible)
    ]
    recent_visits = sum(row["visits"] for row in daily)
    return {
        "empty": recent_visits == 0 and sum(row["visits"] for row in monthly) == 0,
        "daily": daily,
        "monthly": monthly,
        "peak_hours": peak_hours,
        "departments": department_rows,
    }


def _patron_library_departments(visits, departments, client) -> dict[str, uuid.UUID]:
    by_code = {department.code: department for department in departments}
    resolved: dict[str, uuid.UUID] = {}
    for visit in visits:
        patron_id = visit.koha_patron_id
        if patron_id in resolved:
            continue
        department_id = visit.department_id
        if client is not None:
            try:
                patron = client.get_patron(int(patron_id))
            except _KOHA_CANNOT_ANSWER:
                patron = None
            if isinstance(patron, dict):
                library_id = str(patron.get("library_id") or "").strip()
                matched = by_code.get(library_id)
                if matched is not None:
                    department_id = matched.id
        resolved[patron_id] = department_id
    return resolved


def load_charts(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
    client=None,
) -> dict:
    del preset, start, end
    now = attendance_now(db)
    as_of = now.astimezone(MANILA).date()
    departments = db.query(LibraryDepartment).all()
    visits = []
    if department_ids:
        month_starts = _month_starts(as_of)
        visits = _visit_rows(
            db,
            department_ids=department_ids,
            location=location,
            range_start=_manila_midnight(month_starts[0]),
            range_end=_end_after_date(as_of),
        ).all()
    patron_departments = _patron_library_departments(visits, departments, client)
    return visitor_chart_payload(visits, departments, as_of, patron_departments)


class KohaRankingsError(Exception):
    pass


_KOHA_CANNOT_ANSWER: tuple[type[BaseException], ...] = (
    KohaError,
    httpx.RequestError,
    json.JSONDecodeError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
)


class _CachedPatronCategoriesClient:
    def __init__(self, categories: list):
        self._categories = categories

    def list_patron_categories(self):
        return self._categories


def classify_visit_group(visit, client, categories: list | None) -> str | None:
    if visit.patron_group in ("student", "faculty_staff"):
        return visit.patron_group
    if visit.patron_group is not None:
        return None
    if categories is None:
        return None
    try:
        patron_id = int(visit.koha_patron_id)
    except (TypeError, ValueError):
        return None
    try:
        patron = client.get_patron(patron_id)
    except Exception as exc:
        raise KohaRankingsError() from exc
    category_id = patron.get("category_id")
    category_client = _CachedPatronCategoriesClient(categories)
    if category_id is None:
        return patron_group_for(category_client, None)
    return patron_group_for(category_client, str(category_id))


def _invalid_group() -> AnalyticsError:
    return AnalyticsError(
        422,
        "invalid_group",
        "Choose students or faculty and staff.",
    )


def _aggregate_patrons(visits) -> dict[str, dict]:
    aggregates: dict[str, dict] = {}
    for visit in visits:
        patron_id = visit.koha_patron_id
        row = aggregates.get(patron_id)
        if row is None:
            row = {
                "koha_patron_id": patron_id,
                "patron_label": visit.patron_label,
                "visit_count": 0,
                "completed_seconds": 0,
            }
            aggregates[patron_id] = row
        row["visit_count"] += 1
        seconds = completed_seconds(visit)
        if seconds is not None:
            row["completed_seconds"] += seconds
    return aggregates


def _format_ranking_rows(
    aggregates: dict[str, dict],
    *,
    primary: str,
) -> list[dict]:
    rows = list(aggregates.values())

    def sort_key(row: dict) -> tuple:
        visits = row["visit_count"]
        seconds = row["completed_seconds"]
        patron_id = row["koha_patron_id"]
        if primary == "visits":
            return (-visits, -seconds, patron_id)
        return (-seconds, -visits, patron_id)

    rows.sort(key=sort_key)
    limited = rows[:10]
    return [
        {
            "rank": index + 1,
            "patron_label": row["patron_label"],
            "koha_patron_id": row["koha_patron_id"],
            "visit_count": row["visit_count"],
            "completed_hours": hours_from_seconds(row["completed_seconds"]),
        }
        for index, row in enumerate(limited)
    ]


def _filtered_in_range_visits(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    range_start: datetime,
    range_end: datetime,
    status: str | None,
    q: str | None,
    koha_patron_id: str | None = None,
) -> list[AttendanceVisit]:
    query = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
    )
    query = _apply_status(query, status)
    query = _apply_search(query, q)
    if koha_patron_id is not None:
        query = query.filter(AttendanceVisit.koha_patron_id == koha_patron_id)
    return query.order_by(
        AttendanceVisit.check_in_at.desc(),
        AttendanceVisit.koha_patron_id.asc(),
    ).all()


def _open_and_stale_counts(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    now: datetime,
    stale_after_hours: int,
) -> tuple[int, int]:
    if not department_ids:
        return 0, 0
    open_visits = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        open_only=True,
    ).all()
    open_count = len(open_visits)
    stale_count = sum(
        1 for visit in open_visits if _is_stale(visit, now, stale_after_hours)
    )
    return open_count, stale_count


def load_records(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
    status: str | None,
    q: str | None,
    page: int,
) -> dict:
    _validate_records_page(page)
    _validate_visit_status(status)

    now = attendance_now(db)
    as_of = _format_as_of(now)
    stale_after_hours = get_settings().attendance_stale_after_hours
    open_count, stale_count = _open_and_stale_counts(
        db,
        department_ids=department_ids,
        location=location,
        now=now,
        stale_after_hours=stale_after_hours,
    )

    if not department_ids:
        return {
            "items": [],
            "page": page,
            "per_page": _RECORDS_PER_PAGE,
            "total": 0,
            "open_count": open_count,
            "stale_count": stale_count,
            "as_of": as_of,
        }

    range_start, range_end = resolve_range(preset, start, end, now)
    visits = _filtered_in_range_visits(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
        status=status,
        q=q,
    )
    patron_stats = _patron_period_stats(visits)
    total = len(visits)
    offset = (page - 1) * _RECORDS_PER_PAGE
    page_rows = visits[offset : offset + _RECORDS_PER_PAGE]
    items = [
        _format_record_item(
            visit,
            now=now,
            stale_after_hours=stale_after_hours,
            patron_stats=patron_stats,
        )
        for visit in page_rows
    ]
    return {
        "items": items,
        "page": page,
        "per_page": _RECORDS_PER_PAGE,
        "total": total,
        "open_count": open_count,
        "stale_count": stale_count,
        "as_of": as_of,
    }


def load_student(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
    status: str | None,
    koha_patron_id: str,
) -> dict:
    _validate_visit_status(status)

    now = attendance_now(db)
    as_of = _format_as_of(now)
    stale_after_hours = get_settings().attendance_stale_after_hours

    if not department_ids:
        raise _student_not_found()

    in_scope = (
        db.query(AttendanceVisit)
        .filter(
            AttendanceVisit.department_id.in_(department_ids),
            AttendanceVisit.koha_patron_id == koha_patron_id,
        )
        .count()
    )
    if in_scope == 0:
        raise _student_not_found()

    range_start, range_end = resolve_range(preset, start, end, now)
    visits = _filtered_in_range_visits(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
        status=status,
        q=None,
        koha_patron_id=koha_patron_id,
    )
    patron_stats = _patron_period_stats(visits)
    stats = patron_stats.get(
        koha_patron_id,
        {"visit_count": 0, "completed_seconds": 0},
    )
    patron_label = visits[0].patron_label if visits else (
        db.query(AttendanceVisit.patron_label)
        .filter(
            AttendanceVisit.department_id.in_(department_ids),
            AttendanceVisit.koha_patron_id == koha_patron_id,
        )
        .order_by(AttendanceVisit.check_in_at.desc())
        .limit(1)
        .scalar()
    )
    return {
        "koha_patron_id": koha_patron_id,
        "patron_label": patron_label,
        "period_visit_count": stats["visit_count"],
        "period_completed_hours": hours_from_seconds(stats["completed_seconds"]),
        "as_of": as_of,
        "visits": [
            _format_record_item(
                visit,
                now=now,
                stale_after_hours=stale_after_hours,
                patron_stats=patron_stats,
            )
            for visit in visits
        ],
    }


def load_rankings(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
    group: str,
    client,
) -> dict:
    if group not in ("student", "faculty_staff"):
        raise _invalid_group()

    if not department_ids:
        return {
            "group": group,
            "omitted_older_visits": False,
            "most_visits": [],
            "most_hours": [],
        }

    now = attendance_now(db)
    range_start, range_end = resolve_range(preset, start, end, now)
    visits = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        range_start=range_start,
        range_end=range_end,
    ).all()

    omitted = False
    needs_koha = any(visit.patron_group is None for visit in visits)
    categories: list | None = []
    if needs_koha:
        try:
            categories = client.list_patron_categories()
        except _KOHA_CANNOT_ANSWER:
            omitted = True
            categories = None

    grouped_visits = []
    for visit in visits:
        if visit.patron_group in ("student", "faculty_staff"):
            visit_group = visit.patron_group
        elif visit.patron_group is None:
            if categories is None:
                continue
            try:
                visit_group = classify_visit_group(visit, client, categories)
            except KohaRankingsError:
                omitted = True
                continue
        else:
            continue
        if visit_group != group:
            continue
        grouped_visits.append(visit)

    aggregates = _aggregate_patrons(grouped_visits)
    return {
        "group": group,
        "omitted_older_visits": omitted,
        "most_visits": _format_ranking_rows(aggregates, primary="visits"),
        "most_hours": _format_ranking_rows(aggregates, primary="hours"),
    }


def report_requires_names(report_id: str) -> bool:
    return report_id in REPORTS_WITH_NAMES


def _report_filters(
    preset: str,
    start: str | None,
    end: str | None,
    location: str | None,
) -> dict:
    filters: dict = {"preset": preset, "location": location}
    if start is not None:
        filters["start"] = start
    if end is not None:
        filters["end"] = end
    return filters


def _report_shell(
    *,
    report_id: str,
    title: str,
    inclusion: str,
    preset: str,
    start: str | None,
    end: str | None,
    location: str | None,
    columns: list[str],
    rows: list[dict],
    summary: dict,
    generated_at: str,
) -> dict:
    return {
        "report_id": report_id,
        "title": title,
        "source": "attendance_visits",
        "generated_at": generated_at,
        "timezone": "Asia/Manila",
        "filters": _report_filters(preset, start, end, location),
        "inclusion": inclusion,
        "freshness": "computed_at_generation",
        "columns": columns,
        "rows": rows,
        "summary": summary,
    }


def _manila_check_in_date(visit: AttendanceVisit) -> date:
    return visit.check_in_at.astimezone(MANILA).date()


def _inclusive_end_date(range_end: datetime) -> date:
    return (range_end - timedelta(seconds=1)).astimezone(MANILA).date()


def _date_span(range_start: datetime, range_end: datetime) -> list[date]:
    start_date = range_start.astimezone(MANILA).date()
    end_date = _inclusive_end_date(range_end)
    days: list[date] = []
    current = start_date
    while current <= end_date:
        days.append(current)
        current += timedelta(days=1)
    return days


def _visits_for_day(visits: list[AttendanceVisit], day: date) -> list[AttendanceVisit]:
    return [visit for visit in visits if _manila_check_in_date(visit) == day]


def _day_metrics(visits: list[AttendanceVisit], *, now: datetime) -> dict:
    summary = summarize_visits(visits, as_of=now, stale_after_hours=12)
    return {
        "visits": summary["total_visits"],
        "unique_visitors": summary["unique_visitors"],
        "completed_hours": hours_from_seconds(summary["completed_seconds"]),
    }


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _month_span(range_start: datetime, range_end: datetime) -> list[str]:
    months: list[str] = []
    for day in _date_span(range_start, range_end):
        key = _month_key(day)
        if not months or months[-1] != key:
            months.append(key)
    return months


def _peak_hour(hour_counts: list[int]) -> int | None:
    if not hour_counts or sum(hour_counts) == 0:
        return None
    peak = max(hour_counts)
    for hour, count in enumerate(hour_counts):
        if count == peak:
            return hour
    return None


def _peak_date(visits: list[AttendanceVisit]) -> str | None:
    counts: defaultdict[date, int] = defaultdict(int)
    for visit in visits:
        counts[_manila_check_in_date(visit)] += 1
    if not counts:
        return None
    peak = max(counts.values())
    earliest = min(day for day, count in counts.items() if count == peak)
    return earliest.isoformat()


def _peak_weekday(visits: list[AttendanceVisit]) -> str | None:
    counts = [0] * 7
    for visit in visits:
        counts[visit.check_in_at.astimezone(MANILA).weekday()] += 1
    if sum(counts) == 0:
        return None
    peak = max(counts)
    for index, count in enumerate(counts):
        if count == peak:
            return _WEEKDAYS[index]
    return None


def _open_visit_rows(
    db: Session,
    *,
    department_ids: list[uuid.UUID],
    location: str | None,
    stale_only: bool,
) -> list[dict]:
    now = attendance_now(db)
    stale_after_hours = get_settings().attendance_stale_after_hours
    open_visits = _visit_rows(
        db,
        department_ids=department_ids,
        location=location,
        open_only=True,
    ).order_by(
        AttendanceVisit.check_in_at.desc(),
        AttendanceVisit.koha_patron_id.asc(),
    ).all()
    rows: list[dict] = []
    for visit in open_visits:
        stale = _is_stale(visit, now, stale_after_hours)
        if stale_only and not stale:
            continue
        rows.append(
            {
                "patron_label": visit.patron_label,
                "koha_patron_id": visit.koha_patron_id,
                "location": visit.location,
                "check_in_at": _format_instant(visit.check_in_at),
                "elapsed_seconds": _duration_seconds(visit, now),
                "visit_status": visit.visit_status,
                "stale": stale,
            },
        )
    return rows


def _student_history_rows(
    visits: list[AttendanceVisit],
) -> list[dict]:
    return [
        {
            "patron_label": visit.patron_label,
            "koha_patron_id": visit.koha_patron_id,
            "location": visit.location,
            "check_in_at": _format_instant(visit.check_in_at),
            "check_out_at": (
                _format_instant(visit.check_out_at)
                if visit.check_out_at
                else None
            ),
            "duration_seconds": completed_seconds(visit),
            "visit_status": visit.visit_status,
        }
        for visit in visits
    ]


def _export_cell(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def export_report(report: dict, *, format: str) -> tuple[bytes, str, str]:
    report_id = report["report_id"]
    columns: list[str] = report["columns"]
    rows: list[dict] = report["rows"]
    extension = "csv" if format == "csv" else "xlsx"
    filename = f"attendance-{report_id}.{extension}"

    if format == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_export_cell(row.get(column)) for column in columns])
        return buffer.getvalue().encode("utf-8"), "text/csv", filename

    if format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        if sheet is None:
            sheet = workbook.create_sheet("Attendance")
        else:
            sheet.title = "Attendance"
        sheet.append(columns)
        for row in rows:
            sheet.append([_export_cell(row.get(column)) for column in columns])
        out = io.BytesIO()
        workbook.save(out)
        media_type = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return out.getvalue(), media_type, filename

    raise AnalyticsError(422, "invalid_format", "Choose CSV or Excel.")


def load_report(
    db: Session,
    *,
    report_id: str,
    department_ids: list[uuid.UUID],
    location: str | None,
    preset: str,
    start: str | None,
    end: str | None,
    breakdown_by_department: bool = False,
) -> dict:
    title = REPORTS.get(report_id)
    if title is None:
        raise _report_not_found()

    now = attendance_now(db)
    generated_at = _format_as_of(now)
    columns: list[str]
    rows: list[dict]
    summary: dict
    inclusion = _INCLUSION_IN_RANGE

    range_start, range_end = resolve_range(preset, start, end, now)

    if report_id in {"active", "stale"}:
        inclusion = _INCLUSION_OPEN_NOW
        columns = [
            "patron_label",
            "koha_patron_id",
            "location",
            "check_in_at",
            "elapsed_seconds",
            "visit_status",
            "stale",
        ]
        rows = _open_visit_rows(
            db,
            department_ids=department_ids,
            location=location,
            stale_only=report_id == "stale",
        )
        summary = {"open_count": len(rows)}
        return _report_shell(
            report_id=report_id,
            title=title,
            inclusion=inclusion,
            preset=preset,
            start=start,
            end=end,
            location=location,
            columns=columns,
            rows=rows,
            summary=summary,
            generated_at=generated_at,
        )
    visits = []
    if department_ids:
        visits = _visit_rows(
            db,
            department_ids=department_ids,
            location=location,
            range_start=range_start,
            range_end=range_end,
        ).all()

    if report_id == "daily":
        columns = ["date", "visits", "unique_visitors", "completed_hours"]
        rows = []
        for day in _date_span(range_start, range_end):
            day_visits = _visits_for_day(visits, day)
            metrics = _day_metrics(day_visits, now=now)
            rows.append(
                {
                    "date": day.isoformat(),
                    "visits": metrics["visits"],
                    "unique_visitors": metrics["unique_visitors"],
                    "completed_hours": metrics["completed_hours"],
                },
            )
        summary = {}

    elif report_id == "monthly":
        columns = ["month", "visits", "unique_visitors", "completed_hours"]
        by_month: dict[str, list[AttendanceVisit]] = defaultdict(list)
        for visit in visits:
            by_month[_month_key(_manila_check_in_date(visit))].append(visit)
        rows = []
        for month in _month_span(range_start, range_end):
            month_visits = by_month.get(month, [])
            metrics = _day_metrics(month_visits, now=now)
            rows.append(
                {
                    "month": month,
                    "visits": metrics["visits"],
                    "unique_visitors": metrics["unique_visitors"],
                    "completed_hours": metrics["completed_hours"],
                },
            )
        summary = {}

    elif report_id == "peak_hours":
        columns = ["hour", "check_ins"]
        hour_counts = [0] * 24
        for visit in visits:
            hour_counts[visit.check_in_at.astimezone(MANILA).hour] += 1
        rows = [
            {"hour": hour, "check_ins": hour_counts[hour]}
            for hour in range(24)
        ]
        summary = {
            "peak_hour": _peak_hour(hour_counts),
            "peak_date": _peak_date(visits),
            "peak_weekday": _peak_weekday(visits),
        }

    elif report_id == "breakdown":
        columns = ["label", "visits", "active_open"]
        breakdown_grouping = "department" if breakdown_by_department else "location"
        breakdown = _breakdown_rows(
            db,
            department_ids=department_ids,
            location=location,
            range_start=range_start,
            range_end=range_end,
            breakdown_grouping=breakdown_grouping,
        )
        rows = [
            {
                "label": row["label"],
                "visits": row["visits"],
                "active_open": row["active_open"],
            }
            for row in breakdown
        ]
        summary = {"breakdown_grouping": breakdown_grouping}

    elif report_id == "student_history":
        columns = [
            "patron_label",
            "koha_patron_id",
            "location",
            "check_in_at",
            "check_out_at",
            "duration_seconds",
            "visit_status",
        ]
        ordered = _filtered_in_range_visits(
            db,
            department_ids=department_ids,
            location=location,
            range_start=range_start,
            range_end=range_end,
            status=None,
            q=None,
        )
        rows = _student_history_rows(ordered)
        summary = {}

    elif report_id == "library_hours":
        columns = ["date", "completed_hours"]
        rows = []
        total_seconds = 0
        for day in _date_span(range_start, range_end):
            day_visits = _visits_for_day(visits, day)
            metrics = _day_metrics(day_visits, now=now)
            day_seconds = sum(
                completed_seconds(visit) or 0 for visit in day_visits
            )
            total_seconds += day_seconds
            rows.append(
                {
                    "date": day.isoformat(),
                    "completed_hours": metrics["completed_hours"],
                },
            )
        summary = {"completed_hours": hours_from_seconds(total_seconds)}

    elif report_id == "duration":
        columns = ["band", "label", "visits"]
        band_counts = {band: 0 for band, _label in _DURATION_BANDS}
        for visit in visits:
            seconds = completed_seconds(visit)
            if seconds is not None:
                band_counts[duration_band(seconds)] += 1
        rows = [
            {"band": band, "label": label, "visits": band_counts[band]}
            for band, label in _DURATION_BANDS
        ]
        visit_summary = summarize_visits(
            visits,
            as_of=now,
            stale_after_hours=get_settings().attendance_stale_after_hours,
        )
        if visit_summary["average_seconds"] is None:
            summary = {"average_hours": None, "median_hours": None}
        else:
            summary = {
                "average_hours": round(
                    visit_summary["average_seconds"] / 3600,
                    2,
                ),
                "median_hours": round(
                    float(visit_summary["median_seconds"]) / 3600,
                    2,
                ),
            }

    else:
        raise _report_not_found()

    return _report_shell(
        report_id=report_id,
        title=title,
        inclusion=inclusion,
        preset=preset,
        start=start,
        end=end,
        location=location,
        columns=columns,
        rows=rows,
        summary=summary,
        generated_at=generated_at,
    )