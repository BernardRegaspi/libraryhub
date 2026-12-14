from app.models.identity import AuditLog
from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"


def _login(auth_client, db, *, username, role_name):
    add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name=username,
        password=PASSWORD,
        role_name=role_name,
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, username)


def test_admin_reads_default_limits(auth_client, db):
    _login(auth_client, db, username="libadmin", role_name="Library Administrator")
    response = auth_client.get("/api/v1/attendance/session-limits")
    assert response.status_code == 200
    assert response.json() == {
        "student_limit_hours": None,
        "faculty_limit_hours": None,
        "updated_at": None,
        "updated_by": None,
    }


def test_admin_saves_both_limits(auth_client, db):
    _login(auth_client, db, username="libadmin", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/attendance/session-limits",
        json={"student_limit_hours": 4, "faculty_limit_hours": 5},
        headers=csrf_headers(auth_client),
    )
    body = response.json()
    assert response.status_code == 200
    assert body["student_limit_hours"] == 4
    assert body["faculty_limit_hours"] == 5
    assert body["updated_at"] is not None
    assert body["updated_by"] is not None
    audit = db.query(AuditLog).filter_by(action="attendance.session_limits.update").one()
    assert audit.details["student_limit_hours"] == 4
    assert "cardnumber" not in (audit.details or {})


def test_librarian_and_head_cannot_manage_limits(auth_client, db):
    _login(auth_client, db, username="ada", role_name="Librarian")
    assert auth_client.get("/api/v1/attendance/session-limits").status_code == 403
    auth_client.cookies.clear()
    _login(auth_client, db, username="head", role_name="Department Head")
    assert auth_client.get("/api/v1/attendance/session-limits").status_code == 403
    put = auth_client.put(
        "/api/v1/attendance/session-limits",
        json={"student_limit_hours": 4, "faculty_limit_hours": None},
        headers=csrf_headers(auth_client),
    )
    assert put.status_code == 403


def test_invalid_limit_is_rejected(auth_client, db):
    _login(auth_client, db, username="libadmin", role_name="Library Administrator")
    for value in (3, 6):
        response = auth_client.put(
            "/api/v1/attendance/session-limits",
            json={"student_limit_hours": value, "faculty_limit_hours": None},
            headers=csrf_headers(auth_client),
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "invalid_limit"
        assert response.json()["detail"]["message"] == "Choose no limit, 4 hours, or 5 hours."