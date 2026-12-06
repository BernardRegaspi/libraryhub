from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.attendance import AttendanceDevice, AttendanceKioskSession
from app.integrations.koha.authentication import PatronAuthError, authenticate_patron
from app.models.identity import AppUser, AuditLog, AuthIdentity, UserSession
from app.services.auth import (
    SESSION_MAX_AGE_SECONDS,
    _departments_for_user,
    _initial_active_department_id,
    _permission_codes,
    _user_assignments,
)
from app.services.tokens import hash_secret, new_secret

_INACTIVE = "This station is not active. Please contact library staff."
_DEPARTMENT_FORBIDDEN = "That department is outside your assignment."
_INVALID_CREDENTIALS = "Those credentials are not valid."
_RATE_LIMITED = "Sign-in is temporarily paused. Try again later."
_PERMISSION_DENIED = "You do not have permission for this action."


class KioskError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _clock(db: Session) -> datetime:
    return db.execute(text("SELECT clock_timestamp()")).scalar_one()


def _inactive() -> KioskError:
    return KioskError(401, "kiosk_inactive", _INACTIVE)


def activate_kiosk(
    db: Session,
    *,
    user_id: uuid.UUID,
    device_id: uuid.UUID,
    active_department_id: uuid.UUID,
) -> tuple[str, str, AttendanceKioskSession]:
    device = db.query(AttendanceDevice).filter_by(id=device_id).one_or_none()
    if (
        device is None
        or device.status != "active"
        or device.department_id != active_department_id
    ):
        raise KioskError(403, "department_forbidden", _DEPARTMENT_FORBIDDEN)

    now = _clock(db)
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

    raw_token = new_secret()
    raw_csrf = new_secret()
    hours = get_settings().attendance_kiosk_session_hours
    row = AttendanceKioskSession(
        device_id=device.id,
        department_id=device.department_id,
        token_hash=hash_secret(raw_token),
        csrf_token_hash=hash_secret(raw_csrf),
        status="active",
        activated_by=user_id,
        activated_at=now,
        expires_at=now + timedelta(hours=hours),
    )
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.kiosk.activate",
            module="attendance",
            entity_type="attendance_kiosk_session",
            entity_id=str(row.id),
            details={
                "device_id": str(device.id),
                "department_id": str(device.department_id),
            },
        )
    )
    db.commit()
    db.refresh(row)
    return raw_token, raw_csrf, row


def load_kiosk(db: Session, raw_token: str | None) -> AttendanceKioskSession:
    if not raw_token:
        raise _inactive()

    row = (
        db.query(AttendanceKioskSession)
        .filter_by(token_hash=hash_secret(raw_token))
        .one_or_none()
    )
    if row is None or row.status in {"revoked", "unlocked", "expired"}:
        raise _inactive()

    now = _clock(db)
    if row.expires_at <= now:
        row.status = "expired"
        db.commit()
        raise _inactive()

    device = db.query(AttendanceDevice).filter_by(id=row.device_id).one_or_none()
    if device is None or device.status != "active":
        raise _inactive()
    return row


def heartbeat(db: Session, session: AttendanceKioskSession) -> None:
    device = db.query(AttendanceDevice).filter_by(id=session.device_id).one()
    device.last_seen_at = _clock(db)
    db.commit()


def _unlock_failure_count(db: Session, username: str) -> int:
    since = datetime.now(UTC) - timedelta(minutes=15)
    return (
        db.query(AuditLog)
        .filter(
            AuditLog.action == "attendance.kiosk.unlock_failed",
            AuditLog.created_at >= since,
            AuditLog.details["username"].astext == username,
        )
        .count()
    )


def _record_permission_denial(
    db: Session,
    *,
    user_id: uuid.UUID,
    ip_address: str | None,
    reason_code: str,
    session: AttendanceKioskSession | None,
) -> None:
    details: dict[str, str] = {"reason_code": reason_code}
    if session is not None:
        details["department_id"] = str(session.department_id)
        details["device_id"] = str(session.device_id)
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.permission.denied",
            module="attendance",
            ip_address=ip_address,
            details=details,
        )
    )
    db.commit()


def _record_unlock_failure(
    db: Session,
    *,
    username: str,
    reason: str,
    user_id: uuid.UUID | None,
    ip_address: str | None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.kiosk.unlock_failed",
            module="attendance",
            ip_address=ip_address,
            details={"username": username, "reason": reason},
        )
    )
    db.commit()


def unlock_kiosk(
    db: Session,
    *,
    session: AttendanceKioskSession | None,
    username: str,
    password: str,
    ip_address: str | None,
    koha_client,
    today: date,
) -> tuple[str, str]:
    identifier = username.strip().lower()
    if _unlock_failure_count(db, identifier) >= 5:
        raise KioskError(429, "rate_limited", _RATE_LIMITED)

    try:
        patron = authenticate_patron(koha_client, username, password, today)
    except PatronAuthError as exc:
        reason = exc.reason
        if reason == "unavailable":
            raise KioskError(
                503,
                "koha_unavailable",
                "The sign-in service is unavailable.",
            ) from exc
        if reason in ("invalid_password", "unknown_patron", "ambiguous_patron"):
            _record_unlock_failure(
                db,
                username=identifier,
                reason=reason,
                user_id=None,
                ip_address=ip_address,
            )
            raise KioskError(401, "invalid_credentials", _INVALID_CREDENTIALS) from exc
        if reason in ("expired", "restricted"):
            _record_unlock_failure(
                db,
                username=identifier,
                reason=reason,
                user_id=None,
                ip_address=ip_address,
            )
            raise KioskError(401, "invalid_credentials", _INVALID_CREDENTIALS) from exc
        raise

    provider_subject = str(patron["patron_id"])
    identity = (
        db.query(AuthIdentity)
        .filter_by(provider="koha", provider_subject=provider_subject)
        .one_or_none()
    )
    if identity is None:
        _record_unlock_failure(
            db,
            username=identifier,
            reason="unknown_patron",
            user_id=None,
            ip_address=ip_address,
        )
        raise KioskError(401, "invalid_credentials", _INVALID_CREDENTIALS)

    user = db.query(AppUser).filter_by(id=identity.user_id).one()

    if user.status != "active":
        _record_unlock_failure(
            db,
            username=identifier,
            reason="suspended",
            user_id=user.id,
            ip_address=ip_address,
        )
        raise KioskError(401, "invalid_credentials", _INVALID_CREDENTIALS)

    if session is None or session.status != "active":
        raise _inactive()

    if "attendance.kiosk.unlock" not in _permission_codes(db, user.id):
        _record_permission_denial(
            db,
            user_id=user.id,
            ip_address=ip_address,
            reason_code="permission_denied",
            session=session,
        )
        raise KioskError(403, "permission_denied", _PERMISSION_DENIED)

    assignments = _user_assignments(db, user.id)
    departments = _departments_for_user(db, assignments)
    if session.department_id not in {department.id for department in departments}:
        _record_permission_denial(
            db,
            user_id=user.id,
            ip_address=ip_address,
            reason_code="department_forbidden",
            session=session,
        )
        raise KioskError(403, "permission_denied", _PERMISSION_DENIED)

    now = _clock(db)
    raw_token = new_secret()
    raw_csrf = new_secret()
    staff = UserSession(
        user_id=user.id,
        token_hash=hash_secret(raw_token),
        csrf_token_hash=hash_secret(raw_csrf),
        active_department_id=_initial_active_department_id(db, assignments),
        expires_at=now + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
        idle_expires_at=now + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
        last_seen_at=now,
        patron_checked_at=now,
    )
    session.status = "unlocked"
    session.unlocked_by = user.id
    session.unlocked_at = now
    db.add(staff)
    db.flush()
    db.add(
        AuditLog(
            user_id=user.id,
            action="attendance.kiosk.unlock",
            module="attendance",
            entity_type="attendance_kiosk_session",
            entity_id=str(session.id),
            ip_address=ip_address,
            details={
                "device_id": str(session.device_id),
                "department_id": str(session.department_id),
            },
        )
    )
    db.add(
        AuditLog(
            user_id=user.id,
            action="auth.login.success",
            module="auth",
            entity_type="user_session",
            entity_id=str(staff.id),
            ip_address=ip_address,
        )
    )
    db.commit()
    return raw_token, raw_csrf
