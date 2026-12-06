import json
from datetime import UTC, date, datetime, timedelta

import pytest

from app.integrations.koha.exceptions import KohaConnectionError
from app.models.attendance import AttendanceDevice
from app.models.identity import AppUser, AuditLog, AuthIdentity, LibraryDepartment, UserSession
from app.services.attendance_kiosk import (
    KioskError,
    activate_kiosk,
    heartbeat,
    load_kiosk,
    unlock_kiosk,
)
from app.services.auth import SESSION_MAX_AGE_SECONDS
from app.services.tokens import hash_secret
from tests.api.test_auth import add_user

TODAY = date(2026, 12, 6)
KOHA_SECRET = "koha-secret"

PATRON_ADA = {
    "patron_id": 8,
    "userid": "ada",
    "cardnumber": "S-100",
    "expiry_date": "2099-01-01",
    "debarred": None,
}

PATRON_BOB = {
    "patron_id": 10,
    "userid": "bob",
    "expiry_date": "2099-01-01",
    "debarred": None,
}

PATRON_AUDITOR = {
    "patron_id": 11,
    "userid": "auditor",
    "expiry_date": "2099-01-01",
    "debarred": None,
}


class UnlockKohaFake:
    def __init__(self, search_rows: dict[tuple[str, str], list[dict]] | None = None) -> None:
        self._search_rows = search_rows or {("userid", "ada"): [PATRON_ADA]}

    def validate_patron_password(self, identifier: str, password: str) -> str:
        del identifier
        return "valid" if password == KOHA_SECRET else "invalid"

    def password_grant(self, identifier: str, password: str) -> str:
        del identifier, password
        return "invalid"

    def search_patrons(self, params, embed=None):
        del embed
        q = json.loads(params["q"])
        if "userid" in q:
            key = ("userid", q["userid"])
        elif "cardnumber" in q:
            key = ("cardnumber", q["cardnumber"])
        else:
            return []
        return self._search_rows.get(key, [])


class UnavailableUnlockKohaFake(UnlockKohaFake):
    def validate_patron_password(self, identifier: str, password: str) -> str:
        del identifier, password
        raise KohaConnectionError()


def _default_koha_fake() -> UnlockKohaFake:
    return UnlockKohaFake(
        {
            ("userid", "ada"): [PATRON_ADA],
            ("userid", "bob"): [PATRON_BOB],
            ("userid", "auditor"): [PATRON_AUDITOR],
        }
    )


def _unlock(db, *, session, username, password, ip_address=None, koha_client=None):
    return unlock_kiosk(
        db,
        session=session,
        username=username,
        password=password,
        ip_address=ip_address,
        koha_client=koha_client or _default_koha_fake(),
        today=TODAY,
    )


def _link_koha(db, user: AppUser, patron_id: str) -> None:
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="koha",
            provider_subject=patron_id,
            koha_borrowernumber=patron_id,
        )
    )
    db.commit()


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
    _link_koha(db, user, "8")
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
        _unlock(db, session=session, username="ada", password="wrong")
    assert exc.value.status_code == 401
    assert exc.value.message == "Those credentials are not valid."
    db.refresh(session)
    assert session.status == "active"
    row = db.query(AuditLog).filter_by(action="attendance.kiosk.unlock_failed").one()
    assert row.details["reason"] == "invalid_password"
    assert KOHA_SECRET not in str(row.details)


def test_koha_unavailable_during_unlock_does_not_count_failure(db):
    _user, _device_row, _token, session = _activated(db)
    before = db.query(AuditLog).filter_by(action="attendance.kiosk.unlock_failed").count()
    with pytest.raises(KioskError) as exc:
        _unlock(
            db,
            session=session,
            username="ada",
            password=KOHA_SECRET,
            koha_client=UnavailableUnlockKohaFake(),
        )
    assert exc.value.status_code == 503
    assert exc.value.code == "koha_unavailable"
    assert exc.value.message == "The sign-in service is unavailable."
    db.refresh(session)
    assert session.status == "active"
    assert db.query(AuditLog).filter_by(action="attendance.kiosk.unlock_failed").count() == before
    for row in db.query(AuditLog).all():
        assert KOHA_SECRET not in str(row.details)


def test_librarian_without_the_device_department_cannot_unlock(db):
    _user, _device_row, _token, session = _activated(db)
    bob = add_user(db, username="bob", email="bob@usant.edu.ph", display_name="Bob",
             password="local-secret", role_name="Librarian", department_code="GRADUATE")
    _link_koha(db, bob, "10")
    with pytest.raises(KioskError) as exc:
        _unlock(db, session=session, username="bob", password=KOHA_SECRET)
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
            _unlock(db, session=session, username="ada", password="wrong")
        assert exc.value.status_code == 401
    with pytest.raises(KioskError) as limited:
        _unlock(db, session=session, username="ada", password="wrong")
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
    _link_koha(db, auditor, "11")
    before = db.query(AuditLog).filter_by(action="attendance.permission.denied").count()
    with pytest.raises(KioskError) as exc:
        _unlock(
            db,
            session=session,
            username="auditor",
            password=KOHA_SECRET,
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
    assert KOHA_SECRET not in str(row.details)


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
    _link_koha(db, outsider, "10")
    before = db.query(AuditLog).filter_by(action="attendance.permission.denied").count()
    with pytest.raises(KioskError) as exc:
        _unlock(
            db,
            session=session,
            username="bob",
            password=KOHA_SECRET,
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
    assert KOHA_SECRET not in str(row.details)


def test_patron_without_hub_identity_cannot_unlock(db):
    patron_nine = {
        "patron_id": 9,
        "userid": "noid",
        "expiry_date": "2099-01-01",
        "debarred": None,
    }
    fake = UnlockKohaFake(
        {
            ("userid", "ada"): [PATRON_ADA],
            ("userid", "noid"): [patron_nine],
        }
    )
    _user, _device_row, _token, session = _activated(db)
    before_users = db.query(AppUser).count()
    with pytest.raises(KioskError) as exc:
        _unlock(db, session=session, username="noid", password=KOHA_SECRET, koha_client=fake)
    assert exc.value.status_code == 401
    assert db.query(AppUser).count() == before_users
    row = db.query(AuditLog).filter_by(action="attendance.kiosk.unlock_failed").one()
    assert row.details["reason"] == "unknown_patron"
    assert KOHA_SECRET not in str(row.details)


def test_unlock_issues_a_staff_secret_and_closes_the_kiosk(db):
    user, _device_row, _token, session = _activated(db)
    raw_token, raw_csrf = _unlock(db, session=session, username="ada", password=KOHA_SECRET)
    db.refresh(session)
    assert session.status == "unlocked"
    assert session.unlocked_by == user.id
    staff = db.query(UserSession).filter_by(token_hash=hash_secret(raw_token)).one()
    assert staff.user_id == user.id
    assert raw_csrf
    assert staff.patron_checked_at is not None
    age = staff.expires_at - staff.last_seen_at
    assert age == timedelta(seconds=SESSION_MAX_AGE_SECONDS)
    assert staff.idle_expires_at == staff.expires_at