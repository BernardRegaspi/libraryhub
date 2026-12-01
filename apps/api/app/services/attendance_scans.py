from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.attendance import (
    AttendanceDevice,
    AttendanceEvent,
    AttendanceScanReceipt,
    AttendanceVisit,
)
from app.models.identity import AuditLog
from app.services.attendance_lookup import AttendanceLookupError, resolve_cardnumber


class AttendanceUnavailable(Exception):
    pass


class ScanRateLimited(Exception):
    pass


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


def submit_scan(
    db: Session,
    *,
    device: AttendanceDevice,
    cardnumber: str,
    idempotency_key: uuid.UUID,
    client,
) -> str:
    existing = _receipt_for(db, idempotency_key)
    if existing is not None:
        return existing.result

    now = db.execute(text("SELECT clock_timestamp()")).scalar_one()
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

    _lock(db, f"patron:{patron.koha_patron_id}")
    if patron.status != "active":
        _commit_unable(
            db,
            device=device,
            idempotency_key=idempotency_key,
            now=now,
            reason="inactive",
            koha_patron_id=patron.koha_patron_id,
        )
        return "unable"

    visit = AttendanceVisit(
        koha_patron_id=patron.koha_patron_id,
        patron_label=patron.patron_label,
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=now,
        visit_status="active",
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
    return "checked_in"
