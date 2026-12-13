from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.routes.attendance import (
    _assert_staff_csrf,
    get_koha_client,
    require_attendance_permission,
)
from app.database.session import get_db_session
from app.models.identity import AuditLog, UserSession
from app.schemas.attendance_analytics import AnalyticsExportIn
from app.schemas.auth import CurrentUserOut
from app.services.attendance_analytics import (
    REPORTS,
    AnalyticsError,
    export_report,
    load_charts,
    load_rankings,
    load_records,
    load_report,
    load_student,
    load_summary,
    report_requires_names,
    scope_department_ids,
)

router = APIRouter(prefix="/attendance/analytics", tags=["attendance"])
DbSession = Annotated[Session, Depends(get_db_session)]
AnalyticsUser = Annotated[
    tuple[CurrentUserOut, UserSession],
    Depends(require_attendance_permission("attendance.analytics.view")),
]


def _raise_analytics(exc: AnalyticsError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


def _permission_denied() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail={
            "code": "permission_denied",
            "message": "You do not have permission for this action.",
        },
    )


def _require_records_view(
    payload: CurrentUserOut,
    db: Session,
) -> None:
    if "attendance.records.view" in payload.permissions:
        return
    details: dict[str, str] = {
        "reason_code": "permission_denied",
        "code": "attendance.records.view",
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


def _unavailable() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={
            "code": "attendance_unavailable",
            "message": "Attendance is unavailable. Try again.",
        },
    )


@router.get("/summary")
def summary_route(
    user: AnalyticsUser,
    db: DbSession,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    try:
        return load_summary(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


@router.get("/charts")
def charts_route(
    user: AnalyticsUser,
    db: DbSession,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    try:
        return load_charts(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
            breakdown_by_department=payload.active_department_id is None,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


@router.get("/records")
def records_route(
    user: AnalyticsUser,
    db: DbSession,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    page: Annotated[int, Query()] = 1,
) -> dict:
    payload, _session_row = user
    _require_records_view(payload, db)
    try:
        return load_records(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
            status=status,
            q=q,
            page=page,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


@router.get("/students/{koha_patron_id}")
def student_route(
    user: AnalyticsUser,
    db: DbSession,
    koha_patron_id: str,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    _require_records_view(payload, db)
    try:
        return load_student(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
            status=status,
            koha_patron_id=koha_patron_id,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


@router.get("/rankings")
def rankings_route(
    user: AnalyticsUser,
    db: DbSession,
    group: Annotated[str, Query()],
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    _require_records_view(payload, db)
    try:
        return load_rankings(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
            group=group,
            client=get_koha_client(),
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


@router.get("/reports/{report_id}")
def report_route(
    user: AnalyticsUser,
    db: DbSession,
    report_id: str,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    if report_id not in REPORTS:
        _raise_analytics(
            AnalyticsError(404, "not_found", "That report was not found."),
        )
    if report_requires_names(report_id):
        _require_records_view(payload, db)
    try:
        return load_report(
            db,
            report_id=report_id,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
            breakdown_by_department=payload.active_department_id is None,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


ExportUser = Annotated[
    tuple[CurrentUserOut, UserSession],
    Depends(require_attendance_permission("attendance.records.export")),
]


@router.post("/exports")
def export_route(
    request: Request,
    user: ExportUser,
    db: DbSession,
    body: AnalyticsExportIn,
) -> Response:
    payload, session_row = user
    if "attendance.analytics.view" not in payload.permissions:
        raise _permission_denied()
    _assert_staff_csrf(request, session_row)
    if report_requires_names(body.report_id):
        _require_records_view(payload, db)
    try:
        report = load_report(
            db,
            report_id=body.report_id,
            department_ids=scope_department_ids(payload),
            location=body.location,
            preset=body.preset,
            start=body.start,
            end=body.end,
            breakdown_by_department=payload.active_department_id is None,
        )
        content, media_type, filename = export_report(report, format=body.format)
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc

    db.add(
        AuditLog(
            user_id=payload.user.id,
            action="attendance.export",
            module="attendance",
            details={
                "report_id": body.report_id,
                "format": body.format,
                "preset": body.preset,
                "start": body.start,
                "end": body.end,
                "location": body.location,
                "row_count": len(report["rows"]),
            },
        ),
    )
    db.commit()
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )