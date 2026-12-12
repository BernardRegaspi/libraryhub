import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.models.attendance import AttendanceDevice, AttendanceVisit
from app.models.identity import LibraryDepartment
from tests.api.test_auth import add_user, establish_session

PASSWORD = "local-secret"
MANILA = ZoneInfo("Asia/Manila")
FROZEN_NOW = datetime(2026, 12, 12, 15, 0, tzinfo=MANILA)


@pytest.fixture(autouse=True)
def _freeze_analytics_clock(monkeypatch):
    monkeypatch.setattr(
        "app.services.attendance_analytics.attendance_now",
        lambda _db: FROZEN_NOW,
    )


def _login(auth_client, db, *, username, role_name, department_code):
    add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name=username,
        password=PASSWORD,
        role_name=role_name,
        department_code=department_code,
    )
    establish_session(auth_client, db, username)


def _device(db, department_code, location):
    department = db.query(LibraryDepartment).filter_by(code=department_code).one()
    device = AttendanceDevice(
        name=f"{department_code} desk",
        device_code=f"{department_code.lower()}-{uuid.uuid4().hex[:8]}",
        department_id=department.id,
        location=location,
        status="active",
        registered_at=datetime(2026, 12, 12, 8, 0, tzinfo=MANILA),
    )
    db.add(device)
    db.flush()
    return device


def _visit(db, device, **overrides):
    values = {
        "koha_patron_id": "9",
        "patron_label": "Bea Santos",
        "department_id": device.department_id,
        "location": device.location,
        "check_in_device_id": device.id,
        "check_in_at": datetime(2026, 12, 12, 9, 0, tzinfo=MANILA),
        "check_out_at": datetime(2026, 12, 12, 10, 30, tzinfo=MANILA),
        "visit_status": "completed",
        "patron_group": "student",
    }
    values.update(overrides)
    visit = AttendanceVisit(**values)
    db.add(visit)
    db.flush()
    return visit


def test_librarian_cannot_read_summary(auth_client, db):
    _login(auth_client, db, username="ada", role_name="Librarian", department_code="COLLEGE")
    response = auth_client.get("/api/v1/attendance/analytics/summary?preset=today")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_department_head_summary_ignores_department_query(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    shs = _device(db, "SHS", "Gate")
    _visit(db, college)
    _visit(db, shs, koha_patron_id="11", patron_label="Other")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today", "department_id": str(shs.department_id)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_visits"] == 1
    assert body["unique_visitors"] == 1
    assert body["completed_hours"] == 1.5


def test_active_students_ignore_the_selected_range(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        check_in_at=datetime(2026, 12, 1, 9, 0, tzinfo=MANILA),
        check_out_at=None,
        visit_status="needs_review",
    )
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    assert response.json()["active_students"] == 1
    assert response.json()["total_visits"] == 0


def test_invalid_custom_range_returns_422(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "custom", "start": "2026-12-12", "end": "2026-12-01"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_range"
    assert response.json()["detail"]["message"] == (
        "Choose a start date and an end date within 366 days."
    )


def test_empty_charts_do_not_draw_a_series(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/charts",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["empty"] is True
    assert body["hours"] == []
    assert body["weekdays"] == []
    assert body["duration_bands"] == []
    assert body["breakdown"] == []