from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.attendance import (
    AttendanceCorrection,
    AttendanceDevice,
    AttendanceException,
    AttendanceKioskSession,
    AttendanceVisit,
)
from app.models.identity import AuditLog, LibraryDepartment
from app.services.attendance_scans import lock_patron

_INVALID_SEARCH = "That search is not valid."
_REASON_REQUIRED = "A reason is required."
_VISIT_CLOSED = "That visit can no longer be corrected."
_NOT_FOUND = "That visit was not found."
_INVALID_CHECKOUT = "Check-out time is not valid."
_DEVICE_CODE_KEY = "attendance_devices_device_code_key"


def _is_device_code_taken(exc: IntegrityError) -> bool:
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    name = getattr(diag, "constraint_name", None) if diag is not None else None
    return name == _DEVICE_CODE_KEY


class AdminError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _clock(db: Session) -> datetime:
    return db.execute(text("SELECT clock_timestamp()")).scalar_one()


def _invalid_search() -> AdminError:
    return AdminError(422, "invalid_search", _INVALID_SEARCH)


def _validate_pagination(page: int, per_page: int) -> None:
    if page < 1 or page > 10000 or per_page < 1 or per_page > 20:
        raise _invalid_search()


def _visit_snapshot(visit: AttendanceVisit) -> dict[str, Any]:
    return {
        "visit_status": visit.visit_status,
        "check_in_at": visit.check_in_at.isoformat(),
        "check_out_at": visit.check_out_at.isoformat() if visit.check_out_at else None,
    }


def register_device(
    db: Session,
    *,
    user_id: uuid.UUID,
    department_id: uuid.UUID,
    name: str,
    device_code: str,
    location: str,
) -> AttendanceDevice:
    now = _clock(db)
    row = AttendanceDevice(
        name=name,
        device_code=device_code,
        department_id=department_id,
        location=location,
        status="active",
        registered_by=user_id,
        registered_at=now,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        taken = _is_device_code_taken(exc)
        db.rollback()
        if not taken:
            raise
        raise AdminError(
            409,
            "device_code_taken",
            "That station code is already in use.",
        ) from exc
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.device.register",
            module="attendance",
            entity_type="attendance_device",
            entity_id=str(row.id),
            details={
                "device_id": str(row.id),
                "department_id": str(department_id),
                "device_code": device_code,
            },
        )
    )
    db.commit()
    db.refresh(row)
    return row


def revoke_device(
    db: Session,
    *,
    user_id: uuid.UUID,
    device_id: uuid.UUID,
    department_id: uuid.UUID,
) -> None:
    device = db.query(AttendanceDevice).filter_by(id=device_id).one_or_none()
    if device is None or device.department_id != department_id:
        raise AdminError(404, "not_found", _NOT_FOUND)
    now = _clock(db)
    device.status = "revoked"
    device.revoked_at = now
    (
        db.query(AttendanceKioskSession)
        .filter(
            AttendanceKioskSession.device_id == device.id,
            AttendanceKioskSession.status == "active",
        )
        .update(
            {"status": "revoked", "revoked_at": now},
            synchronize_session="fetch",
        )
    )
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.device.revoke",
            module="attendance",
            entity_type="attendance_device",
            entity_id=str(device.id),
            details={
                "device_id": str(device.id),
                "department_id": str(department_id),
            },
        )
    )
    db.commit()


def _visits_query(
    db: Session,
    *,
    department_id: uuid.UUID | None,
    status: str | None,
    device_id: uuid.UUID | None,
    patron_id: str | None,
    check_in_from: datetime | None,
    check_in_to: datetime | None,
):
    query = db.query(AttendanceVisit)
    if department_id is not None:
        query = query.filter(AttendanceVisit.department_id == department_id)
    if status is not None:
        query = query.filter(AttendanceVisit.visit_status == status)
    if device_id is not None:
        query = query.filter(AttendanceVisit.check_in_device_id == device_id)
    if patron_id is not None:
        query = query.filter(AttendanceVisit.koha_patron_id == patron_id)
    if check_in_from is not None:
        query = query.filter(AttendanceVisit.check_in_at >= check_in_from)
    if check_in_to is not None:
        query = query.filter(AttendanceVisit.check_in_at <= check_in_to)
    return query.order_by(AttendanceVisit.check_in_at.desc())


def list_visits(
    db: Session,
    *,
    department_id: uuid.UUID | None,
    status: str | None,
    device_id: uuid.UUID | None,
    patron_id: str | None,
    check_in_from: datetime | None,
    check_in_to: datetime | None,
    page: int,
    per_page: int,
) -> tuple[list[AttendanceVisit], int]:
    _validate_pagination(page, per_page)
    base = _visits_query(
        db,
        department_id=department_id,
        status=status,
        device_id=device_id,
        patron_id=patron_id,
        check_in_from=check_in_from,
        check_in_to=check_in_to,
    )
    total = base.count()
    offset = (page - 1) * per_page
    rows = base.offset(offset).limit(per_page).all()
    return rows, total


def list_active(db: Session, *, department_id: uuid.UUID | None) -> list[AttendanceVisit]:
    query = db.query(AttendanceVisit).filter(
        AttendanceVisit.visit_status.in_(("active", "needs_review")),
    )
    if department_id is not None:
        query = query.filter(AttendanceVisit.department_id == department_id)
    return query.order_by(AttendanceVisit.check_in_at.desc()).all()


def _serialize_exception(row: AttendanceException) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "visit_id": str(row.visit_id),
        "koha_patron_id": row.koha_patron_id,
        "open_department_id": str(row.open_department_id),
        "device_id": str(row.device_id),
        "department_id": str(row.department_id),
        "created_at": row.created_at.isoformat(),
    }


def exception_view(db: Session, *, department_id: uuid.UUID | None) -> dict[str, Any]:
    now = _clock(db)
    stale_hours = get_settings().attendance_stale_after_hours
    stale_cutoff = now - timedelta(hours=stale_hours)

    open_query = db.query(AttendanceVisit).filter(
        AttendanceVisit.visit_status.in_(("active", "needs_review")),
    )
    if department_id is not None:
        open_query = open_query.filter(AttendanceVisit.department_id == department_id)
    open_rows = open_query.order_by(AttendanceVisit.check_in_at.asc()).all()

    visits: list[dict[str, Any]] = []
    for visit in open_rows:
        is_needs_review = visit.visit_status == "needs_review"
        is_old = visit.check_in_at <= stale_cutoff
        if not is_needs_review and not is_old:
            continue
        visits.append(
            {
                "id": str(visit.id),
                "koha_patron_id": visit.koha_patron_id,
                "patron_label": visit.patron_label,
                "visit_status": visit.visit_status,
                "check_in_at": visit.check_in_at.isoformat(),
                "check_out_at": visit.check_out_at.isoformat() if visit.check_out_at else None,
                "location": visit.location,
                "check_in_device_id": str(visit.check_in_device_id),
                "stale": is_old,
            }
        )

    exception_query = db.query(AttendanceException)
    if department_id is not None:
        exception_query = exception_query.filter(
            or_(
                AttendanceException.department_id == department_id,
                AttendanceException.open_department_id == department_id,
            )
        )
    exception_rows = exception_query.order_by(AttendanceException.created_at.desc()).all()

    return {
        "visits": visits,
        "cross_department": [_serialize_exception(row) for row in exception_rows],
    }


def correct_visit(
    db: Session,
    *,
    user_id: uuid.UUID,
    visit_id: uuid.UUID,
    department_id: uuid.UUID,
    correction_type: str,
    reason: str,
    check_out_at: datetime | None,
) -> AttendanceVisit:
    visit = db.query(AttendanceVisit).filter_by(id=visit_id).one_or_none()
    if visit is None or visit.department_id != department_id:
        raise AdminError(404, "not_found", _NOT_FOUND)

    stripped = reason.strip()
    if not stripped:
        raise AdminError(422, "reason_required", _REASON_REQUIRED)

    lock_patron(db, visit.koha_patron_id)
    db.refresh(visit)
    if visit.visit_status not in ("active", "needs_review"):
        raise AdminError(409, "visit_closed", _VISIT_CLOSED)

    original = _visit_snapshot(visit)

    if correction_type == "flag_review":
        visit.visit_status = "needs_review"
    elif correction_type == "close":
        visit.visit_status = "corrected"
    elif correction_type == "adjust_time":
        if check_out_at is None:
            raise AdminError(422, "invalid_checkout", _INVALID_CHECKOUT)
        now = _clock(db)
        if check_out_at <= visit.check_in_at or check_out_at > now:
            raise AdminError(422, "invalid_checkout", _INVALID_CHECKOUT)
        visit.check_out_at = check_out_at
        visit.visit_status = "corrected"
    else:
        raise AdminError(422, "invalid_correction", "That correction is not valid.")

    corrected = _visit_snapshot(visit)
    db.add(
        AttendanceCorrection(
            visit_id=visit.id,
            corrected_by=user_id,
            correction_type=correction_type,
            reason=stripped,
            original_values=original,
            corrected_values=corrected,
        )
    )
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.correction",
            module="attendance",
            entity_type="attendance_visit",
            entity_id=str(visit.id),
            details={
                "visit_id": str(visit.id),
                "correction_type": correction_type,
                "department_id": str(department_id),
            },
        )
    )
    db.commit()
    db.refresh(visit)
    return visit


def _department_name(db: Session, department_id: uuid.UUID) -> str:
    row = db.query(LibraryDepartment).filter_by(id=department_id).one()
    return row.name


def _device_name(db: Session, device_id: uuid.UUID | None) -> str:
    if device_id is None:
        return ""
    row = db.query(AttendanceDevice).filter_by(id=device_id).one_or_none()
    return row.name if row is not None else ""


def export_csv(
    db: Session,
    *,
    user_id: uuid.UUID,
    department_id: uuid.UUID | None,
    filters: dict,
) -> str:
    status = filters.get("status")
    device_id = filters.get("device_id")
    patron_id = filters.get("patron_id")
    check_in_from = filters.get("check_in_from")
    check_in_to = filters.get("check_in_to")

    if device_id is not None and not isinstance(device_id, uuid.UUID):
        device_id = uuid.UUID(str(device_id))

    rows = _visits_query(
        db,
        department_id=department_id,
        status=status,
        device_id=device_id,
        patron_id=patron_id,
        check_in_from=check_in_from,
        check_in_to=check_in_to,
    ).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "patron_label",
            "koha_patron_id",
            "department",
            "location",
            "check_in_at",
            "check_out_at",
            "duration_seconds",
            "status",
            "check_in_device",
            "check_out_device",
        ]
    )

    dept_name = _department_name(db, department_id)
    for visit in rows:
        duration = ""
        if visit.check_out_at is not None:
            duration = str(int((visit.check_out_at - visit.check_in_at).total_seconds()))
        writer.writerow(
            [
                visit.patron_label or "",
                visit.koha_patron_id,
                dept_name,
                visit.location,
                visit.check_in_at.isoformat(),
                visit.check_out_at.isoformat() if visit.check_out_at else "",
                duration,
                visit.visit_status,
                _device_name(db, visit.check_in_device_id),
                _device_name(db, visit.check_out_device_id),
            ]
        )

    audit_filters = {key: str(value) for key, value in filters.items()}
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.export",
            module="attendance",
            entity_type="attendance_department",
            entity_id=str(department_id),
            details={**audit_filters, "row_count": len(rows)},
        )
    )
    db.commit()
    return buffer.getvalue()