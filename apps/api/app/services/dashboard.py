import uuid
from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.circulation import CirculationRequest
from app.models.identity import AppUser, LibraryDepartment, UserRoleAssignment
from app.services.dashboard_counts import build_koha_metrics
from app.services.dashboard_range import MANILA, parse_range, window_dates

_TTL_SECONDS = 60.0
_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}


class DashboardError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def clear_dashboard_cache() -> None:
    _CACHE.clear()


def _raise_dashboard_unavailable(exc: SQLAlchemyError) -> None:
    raise DashboardError(
        503,
        "dashboard_unavailable",
        "The dashboard is unavailable. Try again.",
    ) from exc


def _cache_get(key: tuple[str, str, str], now_seconds: float) -> dict | None:
    hit = _CACHE.get(key)
    if hit is None:
        return None
    stored, payload = hit
    if now_seconds - stored > _TTL_SECONDS:
        del _CACHE[key]
        return None
    return payload


def _cache_put(key: tuple[str, str, str], payload: dict, now_seconds: float) -> None:
    if payload["koha"]["status"] == "unavailable":
        return
    _CACHE[key] = (now_seconds, payload)


def recent_activity(db: Session, department_id: uuid.UUID | None) -> list[dict]:
    query = (
        db.query(CirculationRequest, AppUser)
        .outerjoin(AppUser, CirculationRequest.user_id == AppUser.id)
        .filter(CirculationRequest.status == "completed")
    )
    if department_id is not None:
        assigned = db.query(UserRoleAssignment.user_id).filter(
            UserRoleAssignment.department_id == department_id
        )
        query = query.filter(CirculationRequest.user_id.in_(assigned))
    rows = query.order_by(CirculationRequest.updated_at.desc()).limit(6).all()
    activity = []
    for request, user in rows:
        activity.append(
            {
                "id": str(request.id),
                "action": request.action,
                "occurred_at": request.updated_at,
                "actor_name": user.display_name if user is not None else "Staff",
            }
        )
    return activity


def _active_departments(db: Session) -> list[dict]:
    rows = (
        db.query(LibraryDepartment)
        .filter(LibraryDepartment.is_active.is_(True))
        .order_by(LibraryDepartment.name)
        .all()
    )
    departments = []
    for row in rows:
        branch = (row.koha_branchcode or "").strip() or None
        departments.append(
            {
                "id": str(row.id),
                "name": row.name,
                "code": row.code,
                "branch": branch,
            }
        )
    return departments


def get_dashboard(
    db: Session,
    client,
    *,
    active_department_id: uuid.UUID | None,
    can_select_all: bool,
    range_raw: str | None,
    refresh: bool,
    now: datetime,
    clock,
) -> dict:
    try:
        range_key = parse_range(range_raw)
    except ValueError as exc:
        raise DashboardError(
            422,
            "invalid_range",
            "Choose today, 7 days, 14 days, or 30 days.",
        ) from exc
    today = now.astimezone(MANILA).date()
    if active_department_id is None:
        if not can_select_all:
            raise DashboardError(
                403,
                "department_required",
                "Select a department to view this dashboard.",
            )
        scope = "all"
        scope_key = "all"
        department = {"id": None, "name": "All departments", "branch_mapped": True}
        branch = None
        activity_department = None
        departments: list[dict] = []
    else:
        try:
            row = db.get(LibraryDepartment, active_department_id)
        except SQLAlchemyError as exc:
            _raise_dashboard_unavailable(exc)
        if row is None:
            raise DashboardError(
                403,
                "department_required",
                "Select a department to view this dashboard.",
            )
        branch = (row.koha_branchcode or "").strip() or None
        scope = "department"
        scope_key = str(row.id)
        department = {
            "id": str(row.id),
            "name": row.name,
            "branch_mapped": branch is not None,
        }
        activity_department = row.id
        departments = []
    key = (scope_key, range_key, today.isoformat())
    if not refresh:
        cached = _cache_get(key, clock())
        if cached is not None:
            return cached
    try:
        if scope == "all":
            departments = _active_departments(db)
        activity = recent_activity(db, activity_department)
    except SQLAlchemyError as exc:
        _raise_dashboard_unavailable(exc)
    metrics = build_koha_metrics(
        client,
        scope=scope,
        branch=branch,
        departments=departments,
        range_key=range_key,
        today=today,
    )
    dates = window_dates(range_key, today)
    payload = {
        "generated_at": now,
        "timezone": "Asia/Manila",
        "range": range_key,
        "range_start": dates[0].isoformat(),
        "range_end": dates[-1].isoformat(),
        "department": department,
        "koha": {
            "status": metrics["status"],
            "checked_at": None if metrics["status"] == "not_checked" else now,
        },
        "postgres": {"status": "healthy", "checked_at": now},
        "snapshots": metrics["snapshots"],
        "circulation": metrics["circulation"],
        "comparison": metrics["comparison"],
        "activity": activity,
    }
    _cache_put(key, payload, clock())
    return payload