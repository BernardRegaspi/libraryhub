from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.attendance import (
    AttendanceDevice,
    AttendanceEvent,
    AttendanceException,
    AttendanceScanReceipt,
    AttendanceVisit,
)
from app.models.identity import AuditLog
from app.services.attendance_clock import attendance_now, library_is_closed
from app.services.attendance_groups import limit_hours_for, patron_group_for
from app.services.attendance_lookup import (
    AttendanceLookupError,
    ResolvedPatron,
    resolve_cardnumber,
)


class AttendanceUnavailable(Exception):
    pass


class ScanRateLimited(Exception):
    pass


_OPEN_VISIT_INDEX = "uq_attendance_visits_one_open"


def _is_open_visit_conflict(exc: IntegrityError) -> bool:
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    name = getattr(diag, "constraint_name", None) if diag is not None else None
    return name == _OPEN_VISIT_INDEX


def _lock_key(value: str) -> int:
    digest = hashlib.sha256(value.encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _receipt_for(db: Session, idempotency_key: uuid.UUID) -> AttendanceScanReceipt | None:
    return (
        db.query(AttendanceScanReceipt)
        .filter_by(idempotency_key=idempotency_key)
        .one_or_none()
    )


def _lock(db: Session, name: str) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _lock_key(name)})


def lock_patron(db: Session, koha_patron_id: str) -> None:
    _lock(db, f"patron:{koha_patron_id}")


def _commit_unable(
    db: Session,
    *,
    device: AttendanceDevice,
    idempotency_key: uuid.UUID,
    now: datetime,
    reason: str,
    koha_patron_id: str | None,
) -> None:
    details: dict[str, str] = {"reason_code": reason}
    if koha_patron_id is not None:
        details["koha_patron_id"] = koha_patron_id
    db.add(
        AttendanceScanReceipt(
            idempotency_key=idempotency_key,
            device_id=device.id,
            result="unable",
            koha_patron_id=koha_patron_id,
            created_at=now,
        )
    )
    db.add(
        AuditLog(
            action="attendance.scan.rejected",
            module="attendance",
            entity_type="attendance_device",
            entity_id=str(device.id),
            details=details,
        )
    )
    db.commit()


def _debounced_receipt(
    db: Session,
    *,
    koha_patron_id: str,
    now: datetime,
) -> AttendanceScanReceipt | None:
    window = timedelta(seconds=get_settings().attendance_debounce_seconds)
    return (
        db.query(AttendanceScanReceipt)
        .filter(
            AttendanceScanReceipt.koha_patron_id == koha_patron_id,
            AttendanceScanReceipt.result.in_(
                ("checked_in", "checked_out", "library_closed")
            ),
            AttendanceScanReceipt.created_at >= now - window,
        )
        .order_by(AttendanceScanReceipt.created_at.desc())
        .first()
    )


def _open_visit(db: Session, koha_patron_id: str) -> AttendanceVisit | None:
    return (
        db.query(AttendanceVisit)
        .filter(
            AttendanceVisit.koha_patron_id == koha_patron_id,
            AttendanceVisit.visit_status.in_(("active", "needs_review")),
        )
        .one_or_none()
    )


def _copy_receipt(
    db: Session,
    *,
    device: AttendanceDevice,
    idempotency_key: uuid.UUID,
    prior: AttendanceScanReceipt,
    koha_patron_id: str,
    now: datetime,
) -> str:
    db.add(
        AttendanceScanReceipt(
            idempotency_key=idempotency_key,
            device_id=device.id,
            result=prior.result,
            visit_id=prior.visit_id,
            koha_patron_id=koha_patron_id,
            created_at=now,
        )
    )
    db.commit()
    return prior.result


def _close_due_visits(db: Session) -> None:
    from app.services.attendance_close import close_due_visits

    try:
        close_due_visits(db)
    except Exception as exc:
        raise AttendanceUnavailable() from exc


def _check_in(
    db: Session,
    *,
    device: AttendanceDevice,
    patron: ResolvedPatron,
    idempotency_key: uuid.UUID,
    now: datetime,
    client,
) -> None:
    group = patron_group_for(client, patron.category_id)
    limit = limit_hours_for(db, group)
    visit = AttendanceVisit(
        koha_patron_id=patron.koha_patron_id,
        patron_label=patron.patron_label,
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=now,
        visit_status="active",
        patron_group=group,
        session_limit_hours=limit,
    )
    db.add(visit)
    db.flush()
    db.add(
        AttendanceEvent(
            visit_id=visit.id,
            koha_patron_id=patron.koha_patron_id,
            device_id=device.id,
            department_id=device.department_id,
            event_type="check_in",
            event_at=now,
        )
    )
    db.add(
        AttendanceScanReceipt(
            idempotency_key=idempotency_key,
            device_id=device.id,
            result="checked_in",
            visit_id=visit.id,
            koha_patron_id=patron.koha_patron_id,
            created_at=now,
        )
    )
    db.add(
        AuditLog(
            action="attendance.scan.checked_in",
            module="attendance",
            entity_type="attendance_visit",
            entity_id=str(visit.id),
            details={
                "visit_id": str(visit.id),
                "koha_patron_id": patron.koha_patron_id,
            },
        )
    )
    db.commit()


def _check_out(
    db: Session,
    *,
    device: AttendanceDevice,
    patron: ResolvedPatron,
    visit: AttendanceVisit,
    idempotency_key: uuid.UUID,
    now: datetime,
) -> None:
    visit.check_out_at = now
    visit.check_out_device_id = device.id
    visit.visit_status = "completed"
    db.add(
        AttendanceEvent(
            visit_id=visit.id,
            koha_patron_id=patron.koha_patron_id,
            device_id=device.id,
            department_id=device.department_id,
            event_type="check_out",
            event_at=now,
        )
    )
    db.add(
        AttendanceScanReceipt(
            idempotency_key=idempotency_key,
            device_id=device.id,
            result="checked_out",
            visit_id=visit.id,
            koha_patron_id=patron.koha_patron_id,
            created_at=now,
        )
    )
    db.add(
        AuditLog(
            action="attendance.scan.checked_out",
            module="attendance",
            entity_type="attendance_visit",
            entity_id=str(visit.id),
            details={
                "visit_id": str(visit.id),
                "koha_patron_id": patron.koha_patron_id,
            },
        )
    )
    db.commit()


def submit_scan(
    db: Session,
    *,
    device: AttendanceDevice,
    cardnumber: str,
    idempotency_key: uuid.UUID,
    client,
    _retry: bool = False,
) -> str:
    existing = _receipt_for(db, idempotency_key)
    if existing is not None:
        return existing.result

    now = attendance_now(db)
    recent = (
        db.query(AttendanceScanReceipt)
        .filter(
            AttendanceScanReceipt.device_id == device.id,
            AttendanceScanReceipt.created_at >= now - timedelta(seconds=60),
        )
        .count()
    )
    if recent >= 120:
        raise ScanRateLimited()

    _lock(db, f"scan:{idempotency_key}")
    existing = _receipt_for(db, idempotency_key)
    if existing is not None:
        return existing.result

    _close_due_visits(db)
    _lock(db, f"scan:{idempotency_key}")
    existing = _receipt_for(db, idempotency_key)
    if existing is not None:
        return existing.result
    now = attendance_now(db)

    try:
        patron = resolve_cardnumber(client, cardnumber)
    except AttendanceLookupError as exc:
        if exc.reason == "unavailable":
            raise AttendanceUnavailable() from exc
        _commit_unable(
            db,
            device=device,
            idempotency_key=idempotency_key,
            now=now,
            reason=exc.reason,
            koha_patron_id=None,
        )
        return "unable"

    lock_patron(db, patron.koha_patron_id)
    prior = _debounced_receipt(db, koha_patron_id=patron.koha_patron_id, now=now)
    if prior is not None:
        return _copy_receipt(
            db,
            device=device,
            idempotency_key=idempotency_key,
            prior=prior,
            koha_patron_id=patron.koha_patron_id,
            now=now,
        )

    if library_is_closed(now):
        _close_due_visits(db)
        _lock(db, f"scan:{idempotency_key}")
        lock_patron(db, patron.koha_patron_id)
        existing = _receipt_for(db, idempotency_key)
        if existing is not None:
            return existing.result
        now = attendance_now(db)
        prior = _debounced_receipt(db, koha_patron_id=patron.koha_patron_id, now=now)
        if prior is not None:
            return _copy_receipt(
                db,
                device=device,
                idempotency_key=idempotency_key,
                prior=prior,
                koha_patron_id=patron.koha_patron_id,
                now=now,
            )
        visit = _open_visit(db, patron.koha_patron_id)
        db.add(
            AttendanceScanReceipt(
                idempotency_key=idempotency_key,
                device_id=device.id,
                result="library_closed",
                visit_id=visit.id if visit is not None else None,
                koha_patron_id=patron.koha_patron_id,
                created_at=now,
            )
        )
        db.commit()
        return "library_closed"

    visit = _open_visit(db, patron.koha_patron_id)
    if visit is None and patron.status != "active":
        _commit_unable(
            db,
            device=device,
            idempotency_key=idempotency_key,
            now=now,
            reason="inactive",
            koha_patron_id=patron.koha_patron_id,
        )
        return "unable"
    if visit is None:
        try:
            _check_in(
                db,
                device=device,
                patron=patron,
                idempotency_key=idempotency_key,
                now=now,
                client=client,
            )
        except IntegrityError as exc:
            db.rollback()
            if _retry or not _is_open_visit_conflict(exc):
                raise
            return submit_scan(
                db,
                device=device,
                cardnumber=cardnumber,
                idempotency_key=idempotency_key,
                client=client,
                _retry=True,
            )
        return "checked_in"
    if visit.department_id == device.department_id:
        _check_out(
            db,
            device=device,
            patron=patron,
            visit=visit,
            idempotency_key=idempotency_key,
            now=now,
        )
        return "checked_out"

    db.add(
        AttendanceException(
            visit_id=visit.id,
            koha_patron_id=patron.koha_patron_id,
            open_department_id=visit.department_id,
            device_id=device.id,
            department_id=device.department_id,
        )
    )
    _commit_unable(
        db,
        device=device,
        idempotency_key=idempotency_key,
        now=now,
        reason="cross_department",
        koha_patron_id=patron.koha_patron_id,
    )
    return "unable"
