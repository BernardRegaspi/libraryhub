import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.config import get_settings
from app.integrations.koha.exceptions import KohaError
from app.models.attendance import AttendanceDevice, AttendanceVisit
from app.models.identity import AppUser, AuditLog, LibraryDepartment
from app.services.attendance_admin import register_device
from app.services.attendance_scans import submit_scan
from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"
MANILA = ZoneInfo("Asia/Manila")
OPEN_AT = datetime(2026, 12, 12, 10, 0, tzinfo=MANILA)


class _MorningClock:
    def __init__(self, start):
        self._start = start
        self._wall = datetime.now(MANILA)

    def __call__(self, _db):
        return self._start + (datetime.now(MANILA) - self._wall)


@pytest.fixture(autouse=True)
def _open_library_clock(monkeypatch):
    clock = _MorningClock(OPEN_AT)
    monkeypatch.setattr("app.services.attendance_scans.attendance_now", clock)
    monkeypatch.setattr("app.services.attendance_close.attendance_now", clock)


class FakeKoha:
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    def search_patrons(self, params, embed=None):
        if self._error:
            raise self._error
        return self._rows


class SequenceKoha:
    def __init__(self, responses):
        self._responses = list(responses)

    def search_patrons(self, params, embed=None):
        return self._responses.pop(0)


def _login_librarian(auth_client, db):
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "ada")


def _register_device(auth_client, db):
    del auth_client
    user = db.query(AppUser).filter_by(username="ada").one()
    department = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    device = register_device(
        db,
        user_id=user.id,
        department_id=department.id,
        name="Front desk",
        device_code=f"college-{uuid.uuid4().hex[:8]}",
        location="Entrance",
    )
    return str(device.id)


def _activate(auth_client, db):
    _login_librarian(auth_client, db)
    device_id = _register_device(auth_client, db)
    response = auth_client.post(
        "/api/v1/attendance/kiosk/activate",
        json={"device_id": device_id},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    return response.cookies.get("libraryhub_kiosk"), response.cookies.get("libraryhub_kiosk_csrf")


def _open_visit(db, *, username, email, department_code):
    user = add_user(
        db,
        username=username,
        email=email,
        display_name="Ada Cruz",
        password=PASSWORD,
        role_name="Department Head",
        department_code=department_code,
    )
    department = db.query(LibraryDepartment).filter_by(code=department_code).one()
    device = register_device(
        db,
        user_id=user.id,
        department_id=department.id,
        name="Front desk",
        device_code=f"{department_code.lower()}-{uuid.uuid4().hex[:8]}",
        location="Entrance",
    )
    submit_scan(
        db,
        device=device,
        cardnumber="S-200",
        idempotency_key=uuid.uuid4(),
        client=FakeKoha([{"patron_id": 9, "firstname": "Bea", "surname": "Santos"}]),
    )
    return db.query(AttendanceVisit).filter_by(department_id=department.id).one()


def test_kiosk_cookie_cannot_list_patrons(auth_client, db):
    token, _csrf = _activate(auth_client, db)
    auth_client.cookies.clear()
    auth_client.cookies.set("libraryhub_kiosk", token)
    response = auth_client.get("/api/v1/patrons")
    assert response.status_code == 401


def test_staff_cookie_cannot_scan(auth_client, db):
    _login_librarian(auth_client, db)
    response = auth_client.post(
        "/api/v1/attendance/scans",
        json={"cardnumber": "S-100", "idempotency_key": str(uuid.uuid4())},
    )
    assert response.status_code == 401


def _kiosk(auth_client, db):
    token, csrf = _activate(auth_client, db)
    auth_client.cookies.clear()
    auth_client.cookies.set("libraryhub_kiosk", token)
    auth_client.cookies.set("libraryhub_kiosk_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def _scan(auth_client, headers, cardnumber, key):
    return auth_client.post(
        "/api/v1/attendance/scans",
        json={"cardnumber": cardnumber, "idempotency_key": str(key)},
        headers=headers,
    )


def test_scan_checked_in_returns_patron_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    response = _scan(auth_client, headers, "S-100", uuid.uuid4())
    assert response.status_code == 200
    assert response.json() == {"result": "checked_in", "patron_label": "Ada Cruz"}
    assert "S-100" not in response.text
    assert '"8"' not in response.text


def test_checkout_returns_the_label_stored_on_the_visit(auth_client, db, monkeypatch):
    monkeypatch.setenv("ATTENDANCE_DEBOUNCE_SECONDS", "0")
    get_settings.cache_clear()
    headers = _kiosk(auth_client, db)
    client = SequenceKoha(
        [
            [{"patron_id": 8, "preferred_name": "Alex"}],
            [{"patron_id": 8, "preferred_name": "Alexandra", "surname": "Cruz"}],
        ]
    )
    monkeypatch.setattr("app.api.routes.attendance.get_koha_client", lambda: client)
    try:
        opened = _scan(auth_client, headers, "S-100", uuid.uuid4())
        closed = _scan(auth_client, headers, "S-100", uuid.uuid4())
    finally:
        get_settings.cache_clear()
    assert opened.json() == {"result": "checked_in", "patron_label": "Alex"}
    assert closed.json() == {"result": "checked_out", "patron_label": "Alex"}


def test_debounce_returns_the_original_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    first = _scan(auth_client, headers, "S-100", uuid.uuid4())
    second = _scan(auth_client, headers, "S-100", uuid.uuid4())
    assert first.json() == second.json() == {
        "result": "checked_in",
        "patron_label": "Ada Cruz",
    }
    assert db.query(AttendanceVisit).filter_by(koha_patron_id="8").count() == 1


def test_replay_returns_the_stored_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    key = uuid.uuid4()
    first = _scan(auth_client, headers, "S-100", key)
    second = _scan(auth_client, headers, "S-100", key)
    assert first.json() == second.json() == {
        "result": "checked_in",
        "patron_label": "Ada Cruz",
    }
    assert db.query(AttendanceVisit).filter_by(koha_patron_id="8").count() == 1


def test_unable_scan_omits_patron_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([]),
    )
    response = _scan(auth_client, headers, "NOPE", uuid.uuid4())
    assert response.status_code == 200
    assert response.json() == {"result": "unable"}


def test_scan_at_five_pm_returns_library_closed_and_keeps_kiosk(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    now = datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    monkeypatch.setattr("app.services.attendance_scans.attendance_now", lambda _db: now)
    monkeypatch.setattr("app.services.attendance_close.attendance_now", lambda _db: now)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    response = _scan(auth_client, headers, "S-100", uuid.uuid4())
    assert response.status_code == 200
    assert response.json() == {"result": "library_closed"}
    assert "patron_label" not in response.json()
    session = auth_client.get("/api/v1/attendance/kiosk/session")
    assert session.status_code == 200
    assert session.json()["active"] is True


def test_activate_clears_the_staff_cookie(auth_client, db):
    _login_librarian(auth_client, db)
    device_id = _register_device(auth_client, db)
    response = auth_client.post(
        "/api/v1/attendance/kiosk/activate",
        json={"device_id": device_id},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    assert response.cookies.get("libraryhub_kiosk")
    assert response.cookies.get("libraryhub_session") in (None, "")


def test_other_department_visits_are_hidden_from_college(auth_client, db):
    _open_visit(
        db,
        username="shs.head",
        email="shs.head@usant.edu.ph",
        department_code="SHS",
    )
    _login_librarian(auth_client, db)
    response = auth_client.get("/api/v1/attendance/visits")
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_correction_without_a_reason_returns_422(auth_client, db):
    visit = _open_visit(
        db,
        username="college.head",
        email="college.head@usant.edu.ph",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "college.head")
    response = auth_client.post(
        f"/api/v1/attendance/visits/{visit.id}/corrections",
        json={"correction_type": "close", "reason": "   "},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "reason_required"


def test_koha_failure_returns_attendance_unavailable(auth_client, db, monkeypatch):
    token, csrf = _activate(auth_client, db)
    auth_client.cookies.clear()
    auth_client.cookies.set("libraryhub_kiosk", token)
    auth_client.cookies.set("libraryhub_kiosk_csrf", csrf)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha(error=KohaError()),
    )
    response = auth_client.post(
        "/api/v1/attendance/scans",
        json={"cardnumber": "S-100", "idempotency_key": str(uuid.uuid4())},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "attendance_unavailable"
    assert response.json()["detail"]["message"] == "Unable to record attendance. Try again."


def test_missing_attendance_permission_is_audited(auth_client, db):
    add_user(
        db,
        username="auditor",
        email="auditor@usant.edu.ph",
        display_name="Audit User",
        password=PASSWORD,
        role_name="Auditor",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "auditor")
    token = auth_client.cookies["libraryhub_session"]
    csrf = auth_client.cookies["libraryhub_csrf"]
    user = db.query(AppUser).filter_by(username="auditor").one()
    before = db.query(AuditLog).filter_by(action="attendance.permission.denied").count()
    response = auth_client.get("/api/v1/attendance/devices")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"
    assert db.query(AuditLog).filter_by(action="attendance.permission.denied").count() == before + 1
    row = db.query(AuditLog).filter_by(
        action="attendance.permission.denied",
        user_id=user.id,
    ).one()
    assert row.details["reason_code"] == "permission_denied"
    assert row.details["code"] == "attendance.devices.view"
    rendered = str(row.details)
    assert token not in rendered
    assert csrf not in rendered


def test_duplicate_device_code_returns_409(auth_client, db):
    add_user(
        db,
        username="station.head",
        email="station.head@usant.edu.ph",
        display_name="Station Head",
        password=PASSWORD,
        role_name="Department Head",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "station.head")
    code = f"station-{uuid.uuid4().hex[:8]}"
    body = {"name": "Front desk", "device_code": code, "location": "Entrance"}
    created = auth_client.post(
        "/api/v1/attendance/devices",
        json=body,
        headers=csrf_headers(auth_client),
    )
    assert created.status_code == 201
    duplicate = auth_client.post(
        "/api/v1/attendance/devices",
        json=body,
        headers=csrf_headers(auth_client),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "device_code_taken"
    assert db.query(AttendanceDevice).filter_by(device_code=code).count() == 1


def test_heartbeat_closes_a_due_visit(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    device = db.query(AttendanceDevice).one()
    visit = AttendanceVisit(
        koha_patron_id="8",
        patron_label="Ada Cruz",
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        visit_status="active",
    )
    db.add(visit)
    db.commit()
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 1, tzinfo=MANILA),
    )
    response = auth_client.post("/api/v1/attendance/kiosk/heartbeat", headers=headers)
    db.refresh(visit)
    assert response.status_code == 204
    assert visit.visit_status == "completed"
    assert visit.check_out_at == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)


def test_heartbeat_returns_204_when_closer_fails(auth_client, db, monkeypatch):
    from sqlalchemy import text

    headers = _kiosk(auth_client, db)

    def failing_closer(session):
        session.execute(text("SELECT * FROM __attendance_closer_heartbeat_break__"))

    monkeypatch.setattr(
        "app.api.routes.attendance.close_due_visits",
        failing_closer,
    )
    response = auth_client.post("/api/v1/attendance/kiosk/heartbeat", headers=headers)
    assert response.status_code == 204
