from sqlalchemy import text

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

    row = db.execute(
        text(
            """
            SELECT d.code AS department_code
            FROM libraryhub.academic_programs p
            LEFT JOIN libraryhub.academic_departments d ON d.id = p.department_id
            WHERE p.code = 'CAREGIVING-II'
            """
        ),
    ).one()
    assert row.department_code == "CHE"