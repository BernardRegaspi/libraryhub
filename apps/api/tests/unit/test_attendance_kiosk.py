from datetime import UTC, datetime, timedelta

import pytest

from app.models.attendance import AttendanceDevice
from app.models.identity import AuditLog, LibraryDepartment, UserSession
from app.services.attendance_kiosk import (
    KioskError,
    activate_kiosk,
    heartbeat,
    load_kiosk,
    unlock_kiosk,
)
from app.services.tokens import hash_secret
from tests.api.test_auth import add_user


def _device(db, user, code="COLLEGE"):
    department = db.query(LibraryDepartment).filter_by(code=code).one()
    device = AttendanceDevice(
        name="Front desk",
        device_code="college-front",
        department_id=department.id,
        location="Entrance",
        status="active",
        registered_by=user.id,
    )
    db.add(device)
    db.commit()
    return device


def _activated(db):
    user = add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    device = _device(db, user)
    token, _csrf, session = activate_kiosk(
        db,
        user_id=user.id,
        device_id=device.id,
        active_department_id=device.department_id,
    )
    return user, device, token, session


def test_activate_replaces_the_previous_session_and_stores_a_hash(db):
    user = add_user(db, username="ada", email="ada@usant.edu.ph", display_name="Ada",
                    password="local-secret", role_name="Librarian", department_code="COLLEGE")
    db.query(UserSession).delete()
    device = _device(db, user)
    _first_token, _csrf, first = activate_kiosk(db, user_id=user.id, device_id=device.id, active_department_id=device.department_id)
    second_token, _csrf2, second = activate_kiosk(db, user_id=user.id, device_id=device.id, active_department_id=device.department_id)
    db.refresh(first)
    assert first.status == "revoked"
    assert second.status == "active"
    assert second.token_hash == hash_secret(second_token)
    assert second.token_hash != second_token
    assert load_kiosk(db, second_token).id == second.id


def test_expired_session_cannot_load(db):
    _user, _device_row, token, session = _activated(db)
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    with pytest.raises(KioskError) as exc:
        load_kiosk(db, token)
    assert exc.value.code == "kiosk_inactive"
    db.refresh(session)
    assert session.status == "expired"


def test_wrong_password_keeps_the_session(db):
    _user, _device_row, _token, session = _activated(db)
    with pytest.raises(KioskError) as exc:
        unlock_kiosk(db, session=session, username="ada", password="wrong", ip_address=None)
    assert exc.value.status_code == 401
    assert exc.value.message == "Those credentials are not valid."
    db.refresh(session)
    assert session.status == "active"
    assert db.query(AuditLog).filter_by(action="attendance.kiosk.unlock_failed").count() == 1


def test_librarian_without_the_device_department_cannot_unlock(db):
    _user, _device_row, _token, session = _activated(db)
    add_user(db, username="bob", email="bob@usant.edu.ph", display_name="Bob",
             password="local-secret", role_name="Librarian", department_code="GRADUATE")
    with pytest.raises(KioskError) as exc:
        unlock_kiosk(db, session=session, username="bob", password="local-secret", ip_address=None)
    assert exc.value.status_code == 403
    db.refresh(session)
    assert session.status == "active"


def test_heartbeat_does_not_extend_the_session(db):
    _user, device, _token, session = _activated(db)
    expires = session.expires_at
    heartbeat(db, session)
    db.refresh(device)
    db.refresh(session)
    assert device.last_seen_at is not None
    assert session.expires_at == expires


def test_sixth_failed_unlock_is_rate_limited(db):
    _user, _device_row, _token, session = _activated(db)
    for _ in range(5):
        with pytest.raises(KioskError) as exc:
            unlock_kiosk(db, session=session, username="ada", password="wrong", ip_address=None)
        assert exc.value.status_code == 401
    with pytest.raises(KioskError) as limited:
        unlock_kiosk(db, session=session, username="ada", password="wrong", ip_address=None)
    assert limited.value.status_code == 429


def test_unlock_without_permission_is_audited_and_stays_active(db):
    _user, device, _token, session = _activated(db)
    auditor = add_user(
        db,
        username="auditor",
        email="auditor@usant.edu.ph",
        display_name="Audit User",
        password="local-secret",
        role_name="Auditor",
        department_code="COLLEGE",
    )
    before = db.query(AuditLog).filter_by(action="attendance.permission.denied").count()
    with pytest.raises(KioskError) as exc:
        unlock_kiosk(
            db,
            session=session,
            username="auditor",
            password="local-secret",
            ip_address="127.0.0.1",
        )
    assert exc.value.status_code == 403
    assert exc.value.code == "permission_denied"
    db.refresh(session)
    assert session.status == "active"
    assert db.query(AuditLog).filter_by(action="attendance.permission.denied").count() == before + 1
    row = db.query(AuditLog).filter_by(
        action="attendance.permission.denied",
        user_id=auditor.id,
    ).one()
    assert row.details["reason_code"] == "permission_denied"
    assert row.details["device_id"] == str(device.id)
    assert row.details["department_id"] == str(device.department_id)
    assert "local-secret" not in str(row.details)


def test_unlock_outside_department_is_audited_and_stays_active(db):
    _user, device, _token, session = _activated(db)
    outsider = add_user(
        db,
        username="bob",
        email="bob@usant.edu.ph",
        display_name="Bob",
        password="local-secret",
        role_name="Librarian",
        department_code="GRADUATE",
    )
    before = db.query(AuditLog).filter_by(action="attendance.permission.denied").count()
    with pytest.raises(KioskError) as exc:
        unlock_kiosk(
            db,
            session=session,
            username="bob",
            password="local-secret",
            ip_address="127.0.0.1",
        )
    assert exc.value.status_code == 403
    assert exc.value.code == "permission_denied"
    db.refresh(session)
    assert session.status == "active"
    assert db.query(AuditLog).filter_by(action="attendance.permission.denied").count() == before + 1
    row = db.query(AuditLog).filter_by(
        action="attendance.permission.denied",
        user_id=outsider.id,
    ).one()
    assert row.details["reason_code"] == "department_forbidden"
    assert row.details["device_id"] == str(device.id)
    assert row.details["department_id"] == str(device.department_id)
    assert "local-secret" not in str(row.details)


def test_unlock_issues_a_staff_secret_and_closes_the_kiosk(db):
    user, _device_row, _token, session = _activated(db)
    raw_token, raw_csrf = unlock_kiosk(db, session=session, username="ada", password="local-secret", ip_address=None)
    db.refresh(session)
    assert session.status == "unlocked"
    assert session.unlocked_by == user.id
    staff = db.query(UserSession).filter_by(token_hash=hash_secret(raw_token)).one()
    assert staff.user_id == user.id
    assert raw_csrf
