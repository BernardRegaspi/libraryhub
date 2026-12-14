from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"


def _login(auth_client, db, *, username: str, role_name: str) -> None:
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


def test_librarian_can_read_options(auth_client, db):
    _login(auth_client, db, username="acad-lib", role_name="Librarian")
    response = auth_client.get("/api/v1/academic/options")
    assert response.status_code == 200
    body = response.json()
    assert any(level["code"] == "COLLEGE" for level in body["levels"])


def test_college_options_include_unmapped_caregiving(auth_client, db):
    _login(auth_client, db, username="acad-lib-cg", role_name="Librarian")
    without_department = auth_client.get(
        "/api/v1/academic/options",
        params={"level": "COLLEGE"},
    )
    assert without_department.status_code == 200
    programs = without_department.json()["programs"]
    assert any(row["code"] == "CAREGIVING-II" for row in programs)

    with_department = auth_client.get(
        "/api/v1/academic/options",
        params={"level": "COLLEGE", "department": "CHE"},
    )
    assert with_department.status_code == 200
    che_programs = with_department.json()["programs"]
    assert any(row["code"] == "CAREGIVING-II" for row in che_programs)
    assert any(row["code"] == "BSN" for row in che_programs)


def test_librarian_cannot_update_program(auth_client, db):
    _login(auth_client, db, username="acad-lib-write", role_name="Librarian")
    response = auth_client.put(
        "/api/v1/academic/programs/BSN",
        json={"department_code": "CHE", "years": [1, 2, 3, 4]},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_admin_assigns_caregiving_to_che(auth_client, db):
    _login(auth_client, db, username="acad-admin", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/academic/programs/CAREGIVING-II",
        json={"department_code": "CHE", "years": [1]},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "CAREGIVING-II"
    assert body["department_code"] == "CHE"
    assert body["years"] == [1]

    connection = db.connection()
    db.close()
    verify = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        row = verify.execute(
            text(
                """
                SELECT d.code AS department_code
                FROM libraryhub.academic_programs p
                LEFT JOIN libraryhub.academic_departments d ON d.id = p.department_id
                WHERE p.code = 'CAREGIVING-II'
                """
            ),
        ).one()
    finally:
        verify.close()
    assert row.department_code == "CHE"


def test_put_unknown_program_returns_not_found(auth_client, db):
    _login(auth_client, db, username="acad-404", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/academic/programs/UNKNOWN-PROGRAM",
        json={"department_code": "CHE", "years": [1]},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_found"


def test_put_invalid_years_returns_invalid_academic(auth_client, db):
    _login(auth_client, db, username="acad-years", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/academic/programs/CAREGIVING-II",
        json={"department_code": "CHE", "years": [1, 1]},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_academic"


def test_put_invalid_department_returns_invalid_academic(auth_client, db):
    _login(auth_client, db, username="acad-dept", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/academic/programs/BSN",
        json={"department_code": "COA", "years": [1, 2, 3, 4]},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_academic"


def test_put_requires_csrf(auth_client, db):
    _login(auth_client, db, username="acad-csrf", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/academic/programs/CAREGIVING-II",
        json={"department_code": "CHE", "years": [1]},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"