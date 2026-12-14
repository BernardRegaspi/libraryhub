from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db_session
from app.integrations.koha.client import KohaClient
from app.models.attendance import (
    AttendanceCorrection,
    AttendanceDevice,
    AttendanceEvent,
    AttendanceKioskSession,
    AttendanceScanReceipt,
    AttendanceVisit,
)
from app.models.identity import AuditLog, LibraryDepartment, UserSession
from app.schemas.attendance import (
    ActivateIn,
    CorrectionIn,
    DeviceIn,
    ScanIn,
    ScanOut,
    SessionLimitsIn,
    UnlockIn,
    VisitExportIn,
)
from app.schemas.auth import CurrentUserOut
from app.services.attendance_admin import (
    AdminError,
    correct_visit,
    exception_view,
    export_csv,
    list_active,
    list_visits,
    register_device,
    revoke_device,
)
from app.services.attendance_close import close_due_visits
from app.services.attendance_kiosk import (
    KioskError,
    activate_kiosk,
    heartbeat,
    load_kiosk,
    unlock_kiosk,
)
from app.services.attendance_limits import LimitError, read_limits, write_limits
from app.services.attendance_scans import (
    AttendanceUnavailable,
    ScanRateLimited,
    submit_scan,
)
from app.services.auth import (
    SESSION_MAX_AGE_SECONDS,
    AuthError,
    assert_csrf,
    load_session,
    manila_today,
)

router = APIRouter(prefix="/attendance", tags=["attendance"])
logger = logging.getLogger(__name__)

DbSession = Annotated[Session, Depends(get_db_session)]

_UNABLE = "Unable to record attendance. Try again."
_VISIT_STATUSES = {"active", "completed", "needs_review", "corrected"}
_NOT_FOUND = "That visit was not found."


def get_koha_client() -> KohaClient:
    return KohaClient(get_settings())


def _permission_denied() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail={
            "code": "permission_denied",
            "message": "You do not have permission for this action.",
        },
    )


def _department_forbidden() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail={
            "code": "department_forbidden",
            "message": "That department is outside your assignment.",
        },
    )


def _invalid_search() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "invalid_search", "message": "That search is not valid."},
    )


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "not_found", "message": _NOT_FOUND},
    )


def _auth_error(exc: AuthError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


def _raise_admin(exc: AdminError) -> NoReturn:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


def _raise_kiosk(exc: KioskError) -> NoReturn:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


def require_attendance_permission(
    code: str,
) -> Callable[..., tuple[CurrentUserOut, UserSession]]:
    def _dependency(
        request: Request,
        db: DbSession,
    ) -> tuple[CurrentUserOut, UserSession]:
        raw_token = request.cookies.get("libraryhub_session")
        try:
            payload, session_row = load_session(db, raw_token, request=request)
        except AuthError as exc:
            raise _auth_error(exc) from exc
        if code not in payload.permissions:
            details: dict[str, str] = {
                "reason_code": "permission_denied",
                "code": code,
            }
            if payload.active_department_id is not None:
                details["department_id"] = str(payload.active_department_id)
            db.add(
                AuditLog(
                    user_id=payload.user.id,
                    action="attendance.permission.denied",
                    module="attendance",
                    details=details,
                )
            )
            db.commit()
            raise _permission_denied()
        return payload, session_row

    return _dependency


def _department_id(payload: CurrentUserOut) -> uuid.UUID:
    department_id = payload.active_department_id
    if department_id is None:
        raise _department_forbidden()
    return department_id


def _department_scope(payload: CurrentUserOut) -> uuid.UUID | None:
    return payload.active_department_id


def _assert_staff_csrf(request: Request, session_row: UserSession) -> None:
    try:
        assert_csrf(
            session_row,
            request.headers.get("X-CSRF-Token"),
            request.cookies.get("libraryhub_csrf"),
        )
    except AuthError as exc:
        raise _auth_error(exc) from exc


def _assert_kiosk_csrf(request: Request, kiosk: AttendanceKioskSession) -> None:
    try:
        assert_csrf(
            kiosk,
            request.headers.get("X-CSRF-Token"),
            request.cookies.get("libraryhub_kiosk_csrf"),
        )
    except AuthError as exc:
        raise _auth_error(exc) from exc


def _load_kiosk_session(request: Request, db: Session) -> AttendanceKioskSession:
    try:
        return load_kiosk(db, request.cookies.get("libraryhub_kiosk"))
    except KioskError as exc:
        _raise_kiosk(exc)


def _cookie_secure() -> bool:
    return get_settings().environment != "development"


def _set_cookie_pair(
    response: Response,
    *,
    session_name: str,
    csrf_name: str,
    raw_token: str,
    raw_csrf: str,
    max_age: int,
) -> None:
    secure = _cookie_secure()
    base = {"max_age": max_age, "path": "/", "samesite": "lax", "secure": secure}
    response.set_cookie(session_name, raw_token, httponly=True, **base)
    response.set_cookie(csrf_name, raw_csrf, httponly=False, **base)


def _clear_cookie_pair(response: Response, session_name: str, csrf_name: str) -> None:
    secure = _cookie_secure()
    kwargs = {"path": "/", "samesite": "lax", "secure": secure}
    response.delete_cookie(session_name, **kwargs)
    response.delete_cookie(csrf_name, **kwargs)


def _set_kiosk_cookies(response: Response, raw_token: str, raw_csrf: str) -> None:
    hours = get_settings().attendance_kiosk_session_hours
    _set_cookie_pair(
        response,
        session_name="libraryhub_kiosk",
        csrf_name="libraryhub_kiosk_csrf",
        raw_token=raw_token,
        raw_csrf=raw_csrf,
        max_age=hours * 3600,
    )


def _set_staff_cookies(response: Response, raw_token: str, raw_csrf: str) -> None:
    _set_cookie_pair(
        response,
        session_name="libraryhub_session",
        csrf_name="libraryhub_csrf",
        raw_token=raw_token,
        raw_csrf=raw_csrf,
        max_age=SESSION_MAX_AGE_SECONDS,
    )


def _clock(db: Session) -> datetime:
    return db.execute(text("SELECT clock_timestamp()")).scalar_one()


def _is_stale(visit: AttendanceVisit, now: datetime) -> bool:
    if visit.visit_status not in {"active", "needs_review"}:
        return False
    hours = get_settings().attendance_stale_after_hours
    return visit.check_in_at <= now - timedelta(hours=hours)


def _device_names(db: Session, visits: list[AttendanceVisit]) -> dict[uuid.UUID, str]:
    ids: set[uuid.UUID] = set()
    for visit in visits:
        ids.add(visit.check_in_device_id)
        if visit.check_out_device_id is not None:
            ids.add(visit.check_out_device_id)
    if not ids:
        return {}
    rows = db.query(AttendanceDevice).filter(AttendanceDevice.id.in_(ids)).all()
    return {row.id: row.name for row in rows}


def _visit_out(
    visit: AttendanceVisit,
    *,
    names: dict[uuid.UUID, str],
    now: datetime,
) -> dict:
    check_out_device_id = visit.check_out_device_id
    return {
        "id": str(visit.id),
        "koha_patron_id": visit.koha_patron_id,
        "patron_label": visit.patron_label,
        "department_id": str(visit.department_id),
        "location": visit.location,
        "check_in_device_id": str(visit.check_in_device_id),
        "check_in_device": names.get(visit.check_in_device_id, ""),
        "check_out_device_id": str(check_out_device_id) if check_out_device_id else None,
        "check_out_device": names.get(check_out_device_id, "") if check_out_device_id else "",
        "check_in_at": visit.check_in_at.isoformat(),
        "check_out_at": visit.check_out_at.isoformat() if visit.check_out_at else None,
        "visit_status": visit.visit_status,
        "stale": _is_stale(visit, now),
    }


def _device_out(device: AttendanceDevice, *, active_ids: set[uuid.UUID]) -> dict:
    last_seen = device.last_seen_at.isoformat() if device.last_seen_at else None
    return {
        "id": str(device.id),
        "name": device.name,
        "device_code": device.device_code,
        "location": device.location,
        "status": device.status,
        "last_seen_at": last_seen,
        "department_id": str(device.department_id),
        "has_active_session": device.id in active_ids,
    }


def _active_device_ids(db: Session, device_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not device_ids:
        return set()
    rows = (
        db.query(AttendanceKioskSession.device_id)
        .filter(
            AttendanceKioskSession.device_id.in_(device_ids),
            AttendanceKioskSession.status == "active",
        )
        .all()
    )
    return {row[0] for row in rows}


def _check_status(status: str | None) -> None:
    if status is not None and status not in _VISIT_STATUSES:
        raise _invalid_search()


def _page_body(items: list[dict], *, page: int, per_page: int, total: int) -> dict:
    return {
        "items": items,
        "page": page,
        "per_page": per_page,
        "total": total,
        "has_next": page * per_page < total,
    }


def _load_visit(
    db: Session,
    visit_id: uuid.UUID,
    department_id: uuid.UUID | None,
) -> AttendanceVisit:
    visit = db.query(AttendanceVisit).filter_by(id=visit_id).one_or_none()
    if visit is None or (
        department_id is not None and visit.department_id != department_id
    ):
        raise _not_found()
    return visit


@router.get("/kiosk/session")
def kiosk_session_route(request: Request, db: DbSession) -> dict:
    kiosk = _load_kiosk_session(request, db)
    device = db.query(AttendanceDevice).filter_by(id=kiosk.device_id).one()
    department = db.query(LibraryDepartment).filter_by(id=kiosk.department_id).one()
    return {
        "active": True,
        "library_name": "USANT Library",
        "department_name": department.name,
        "location": device.location,
        "device_name": device.name,
        "expires_at": kiosk.expires_at.isoformat(),
        "can_submit": True,
    }


@router.post("/kiosk/heartbeat", status_code=204)
def kiosk_heartbeat_route(request: Request, db: DbSession) -> None:
    kiosk = _load_kiosk_session(request, db)
    try:
        close_due_visits(db)
    except Exception:
        logger.exception("attendance closer failed during heartbeat")
        db.rollback()
    heartbeat(db, kiosk)


@router.post("/kiosk/activate")
def activate_kiosk_route(
    body: ActivateIn,
    request: Request,
    response: Response,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.kiosk.activate")),
    ],
    db: DbSession,
) -> dict:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    try:
        raw_token, raw_csrf, row = activate_kiosk(
            db,
            user_id=payload.user.id,
            device_id=body.device_id,
            active_department_id=_department_id(payload),
        )
    except KioskError as exc:
        _raise_kiosk(exc)
    _set_kiosk_cookies(response, raw_token, raw_csrf)
    _clear_cookie_pair(response, "libraryhub_session", "libraryhub_csrf")
    return {"device_id": str(row.device_id), "expires_at": row.expires_at.isoformat()}


@router.post("/kiosk/unlock", response_model=CurrentUserOut)
def unlock_kiosk_route(
    body: UnlockIn,
    request: Request,
    response: Response,
    db: DbSession,
) -> CurrentUserOut:
    kiosk = _load_kiosk_session(request, db)
    _assert_kiosk_csrf(request, kiosk)
    ip_address = request.client.host if request.client else None
    try:
        raw_token, raw_csrf = unlock_kiosk(
            db,
            session=kiosk,
            username=body.username,
            password=body.password,
            ip_address=ip_address,
            koha_client=get_koha_client(),
            today=manila_today(),
        )
    except KioskError as exc:
        _raise_kiosk(exc)
    _clear_cookie_pair(response, "libraryhub_kiosk", "libraryhub_kiosk_csrf")
    _set_staff_cookies(response, raw_token, raw_csrf)
    payload, _session_row = load_session(db, raw_token, request=request)
    return payload


def _scan_response(db: Session, *, idempotency_key: uuid.UUID, result: str) -> ScanOut:
    label: str | None = None
    if result in ("checked_in", "checked_out"):
        receipt = (
            db.query(AttendanceScanReceipt)
            .filter_by(idempotency_key=idempotency_key)
            .one()
        )
        if receipt.visit_id is not None:
            visit = db.query(AttendanceVisit).filter_by(id=receipt.visit_id).one()
            if isinstance(visit.patron_label, str) and visit.patron_label.strip():
                label = visit.patron_label
    return ScanOut(result=result, patron_label=label)


@router.post("/scans", response_model=ScanOut, response_model_exclude_none=True)
def scan_route(body: ScanIn, request: Request, db: DbSession) -> ScanOut:
    kiosk = _load_kiosk_session(request, db)
    _assert_kiosk_csrf(request, kiosk)
    device = db.query(AttendanceDevice).filter_by(id=kiosk.device_id).one()
    try:
        close_due_visits(db)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "attendance_unavailable", "message": _UNABLE},
        ) from exc
    try:
        result = submit_scan(
            db,
            device=device,
            cardnumber=body.cardnumber,
            idempotency_key=body.idempotency_key,
            client=get_koha_client(),
        )
    except ScanRateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "rate_limited", "message": _UNABLE},
        ) from exc
    except AttendanceUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "attendance_unavailable", "message": _UNABLE},
        ) from exc
    return _scan_response(db, idempotency_key=body.idempotency_key, result=result)


@router.get("/devices")
def devices_route(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.devices.view")),
    ],
    db: DbSession,
) -> dict:
    payload, _session_row = user
    department_id = _department_scope(payload)
    devices_query = db.query(AttendanceDevice)
    if department_id is not None:
        devices_query = devices_query.filter_by(department_id=department_id)
    devices = devices_query.order_by(AttendanceDevice.name).all()
    active_ids = _active_device_ids(db, {device.id for device in devices})
    items = [_device_out(device, active_ids=active_ids) for device in devices]
    return {"items": items}


@router.post("/devices", status_code=201)
def register_device_route(
    body: DeviceIn,
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.devices.manage")),
    ],
    db: DbSession,
) -> dict:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    try:
        device = register_device(
            db,
            user_id=payload.user.id,
            department_id=_department_id(payload),
            name=body.name,
            device_code=body.device_code,
            location=body.location,
        )
    except AdminError as exc:
        _raise_admin(exc)
    return _device_out(device, active_ids=set())


@router.post("/devices/{device_id}/revoke", status_code=204)
def revoke_device_route(
    device_id: uuid.UUID,
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.devices.manage")),
    ],
    db: DbSession,
) -> None:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    try:
        revoke_device(
            db,
            user_id=payload.user.id,
            device_id=device_id,
            department_id=_department_id(payload),
        )
    except AdminError as exc:
        _raise_admin(exc)


@router.get("/visits")
def visits_route(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.records.view")),
    ],
    db: DbSession,
    status: Annotated[str | None, Query()] = None,
    device_id: Annotated[uuid.UUID | None, Query()] = None,
    patron_id: Annotated[str | None, Query()] = None,
    check_in_from: Annotated[datetime | None, Query()] = None,
    check_in_to: Annotated[datetime | None, Query()] = None,
    page: Annotated[int, Query()] = 1,
    per_page: Annotated[int, Query()] = 20,
) -> dict:
    payload, _session_row = user
    _check_status(status)
    try:
        rows, total = list_visits(
            db,
            department_id=_department_scope(payload),
            status=status,
            device_id=device_id,
            patron_id=patron_id,
            check_in_from=check_in_from,
            check_in_to=check_in_to,
            page=page,
            per_page=per_page,
        )
    except AdminError as exc:
        _raise_admin(exc)
    now = _clock(db)
    names = _device_names(db, rows)
    items = [_visit_out(visit, names=names, now=now) for visit in rows]
    return _page_body(items, page=page, per_page=per_page, total=total)


@router.get("/visits/active")
def active_visits_route(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.records.view")),
    ],
    db: DbSession,
) -> dict:
    payload, _session_row = user
    rows = list_active(db, department_id=_department_scope(payload))
    now = _clock(db)
    names = _device_names(db, rows)
    return {"items": [_visit_out(visit, names=names, now=now) for visit in rows]}


@router.get("/visits/{visit_id}")
def visit_detail_route(
    visit_id: uuid.UUID,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.records.view")),
    ],
    db: DbSession,
) -> dict:
    payload, _session_row = user
    visit = _load_visit(db, visit_id, _department_scope(payload))
    now = _clock(db)
    names = _device_names(db, [visit])
    events = (
        db.query(AttendanceEvent)
        .filter_by(visit_id=visit.id)
        .order_by(AttendanceEvent.event_at)
        .all()
    )
    corrections = (
        db.query(AttendanceCorrection)
        .filter_by(visit_id=visit.id)
        .order_by(AttendanceCorrection.created_at)
        .all()
    )
    return {
        "visit": _visit_out(visit, names=names, now=now),
        "events": [
            {
                "id": str(event.id),
                "event_type": event.event_type,
                "event_at": event.event_at.isoformat(),
                "device_id": str(event.device_id),
                "department_id": str(event.department_id),
                "koha_patron_id": event.koha_patron_id,
            }
            for event in events
        ],
        "corrections": [
            {
                "id": str(row.id),
                "correction_type": row.correction_type,
                "reason": row.reason,
                "original_values": row.original_values,
                "corrected_values": row.corrected_values,
                "created_at": row.created_at.isoformat(),
                "corrected_by": str(row.corrected_by) if row.corrected_by else None,
            }
            for row in corrections
        ],
    }


@router.post("/visits/{visit_id}/corrections")
def correct_visit_route(
    visit_id: uuid.UUID,
    body: CorrectionIn,
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.records.correct")),
    ],
    db: DbSession,
) -> dict:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    try:
        visit = correct_visit(
            db,
            user_id=payload.user.id,
            visit_id=visit_id,
            department_id=_department_id(payload),
            correction_type=body.correction_type,
            reason=body.reason,
            check_out_at=body.check_out_at,
        )
    except AdminError as exc:
        _raise_admin(exc)
    now = _clock(db)
    names = _device_names(db, [visit])
    return _visit_out(visit, names=names, now=now)


@router.get("/exceptions")
def exceptions_route(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.records.view")),
    ],
    db: DbSession,
) -> dict:
    payload, _session_row = user
    return exception_view(db, department_id=_department_scope(payload))


@router.get("/session-limits")
def get_session_limits_route(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.session_limits.manage")),
    ],
    db: DbSession,
) -> dict:
    del user
    return read_limits(db)


@router.put("/session-limits")
def put_session_limits_route(
    body: SessionLimitsIn,
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.session_limits.manage")),
    ],
    db: DbSession,
) -> dict:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    try:
        return write_limits(
            db,
            user_id=payload.user.id,
            student_limit_hours=body.student_limit_hours,
            faculty_limit_hours=body.faculty_limit_hours,
        )
    except LimitError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "attendance_unavailable",
                "message": "Attendance is unavailable. Try again.",
            },
        ) from exc


@router.post("/visits/export")
def export_visits_route(
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.records.export")),
    ],
    db: DbSession,
    body: VisitExportIn | None = None,
) -> Response:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    filters = {} if body is None else body.model_dump(exclude_none=True)
    _check_status(filters.get("status"))
    csv_text = export_csv(
        db,
        user_id=payload.user.id,
        department_id=_department_scope(payload),
        filters=filters,
    )
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="attendance-visits.csv"'},
    )
