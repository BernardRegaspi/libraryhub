from app.models.identity import AppUser, AuditLog, LibraryDepartment, Role, UserRoleAssignment
from tests.api.test_auth import add_user, csrf_headers, establish_session


def _super_admin(db, auth_client):
    add_user(
        db,
        username="m.reyes",
        email="m.reyes@usant.edu.ph",
        display_name="Maria Reyes",
        password="unused",
        role_name="Super Administrator",
        department_code=None,
    )
    establish_session(auth_client, db, "m.reyes")
    return db.query(AppUser).filter_by(username="m.reyes").one()


def _library_administrator(db, auth_client):
    add_user(
        db,
        username="libadmin",
        email="libadmin@usant.edu.ph",
        display_name="Lib Admin",
        password="unused",
        role_name="Library Administrator",
        department_code=None,
    )
    establish_session(auth_client, db, "libadmin")


def _seed_list_users(db):
    add_user(
        db,
        username="m.reyes",
        email="m.reyes@usant.edu.ph",
        display_name="Maria Reyes",
        password="unused",
        role_name="Super Administrator",
        department_code=None,
    )
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="unused",
        role_name="Student",
        department_code=None,
    )


def test_library_administrator_cannot_list_or_assign(auth_client, db):
    _library_administrator(db, auth_client)
    listed = auth_client.get("/api/v1/staff/users")
    assert listed.status_code == 403
    assert listed.json()["detail"]["code"] == "permission_denied"
    assert listed.json()["detail"]["message"] == "You do not have permission for this action."

    user_id = db.query(AppUser).filter_by(username="ada").one_or_none()
    if user_id is None:
        add_user(
            db,
            username="ada",
            email="ada@usant.edu.ph",
            display_name="Ada Cruz",
            password="unused",
            role_name="Student",
            department_code=None,
        )
        user_id = db.query(AppUser).filter_by(username="ada").one()
    role = db.query(Role).filter_by(name="Librarian").one()
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    put = auth_client.put(
        f"/api/v1/staff/users/{user_id.id}/role",
        json={"role_id": str(role.id), "department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert put.status_code == 403
    assert put.json()["detail"]["code"] == "permission_denied"


def test_super_administrator_lists_users(auth_client, db):
    _seed_list_users(db)
    establish_session(auth_client, db, "m.reyes")
    response = auth_client.get("/api/v1/staff/users", params={"q": "ada"})
    assert response.status_code == 200
    payload = response.json()
    usernames = {item["username"] for item in payload["items"]}
    assert usernames == {"ada"}
    assert payload["total"] == 1
    ada = payload["items"][0]
    assert ada["display_name"] == "Ada Cruz"
    assert ada["status"] == "active"
    assert len(ada["assignments"]) == 1
    assert ada["assignments"][0]["role_name"] == "Student"
    assert ada["assignments"][0]["department_id"] is None
    role_names = {role["name"] for role in payload["roles"]}
    department_codes = {dept["code"] for dept in payload["departments"]}
    assert "Librarian" in role_names
    assert "COLLEGE" in department_codes


def test_list_rejects_invalid_paging(auth_client, db):
    _super_admin(db, auth_client)
    for limit in (0, 101):
        response = auth_client.get("/api/v1/staff/users", params={"limit": limit})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "invalid_query"
        assert response.json()["detail"]["message"] == "Those list settings are not valid."


def test_list_rejects_negative_offset(auth_client, db):
    _super_admin(db, auth_client)
    response = auth_client.get(
        "/api/v1/staff/users",
        params={"limit": 25, "offset": -1},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_query"
    assert response.json()["detail"]["message"] == "Those list settings are not valid."


def test_list_default_order_by_display_name(auth_client, db):
    add_user(
        db,
        username="m.reyes",
        email="m.reyes@usant.edu.ph",
        display_name="Maria Reyes",
        password="unused",
        role_name="Super Administrator",
        department_code=None,
    )
    add_user(
        db,
        username="zoe",
        email="zoe@usant.edu.ph",
        display_name="Zoe Alpha",
        password="unused",
        role_name="Student",
        department_code=None,
    )
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="unused",
        role_name="Student",
        department_code=None,
    )
    establish_session(auth_client, db, "m.reyes")
    response = auth_client.get("/api/v1/staff/users", params={"limit": 100})
    names = [item["display_name"] for item in response.json()["items"]]
    assert names == sorted(names, key=lambda n: (n.lower(), n))


def test_super_administrator_assigns_librarian(auth_client, db):
    actor = _super_admin(db, auth_client)
    ada = add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="unused",
        role_name="Department Head",
        department_code="JHS",
    )
    librarian = db.query(Role).filter_by(name="Librarian").one()
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    response = auth_client.put(
        f"/api/v1/staff/users/{ada.id}/role",
        json={"role_id": str(librarian.id), "department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 204
    rows = db.query(UserRoleAssignment).filter_by(user_id=ada.id).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.role_id == librarian.id
    assert row.department_id == college.id
    assert row.assigned_by == actor.id
    audit = (
        db.query(AuditLog)
        .filter_by(action="auth.role_change", user_id=actor.id)
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.module == "auth"
    assert audit.entity_id == str(ada.id)
    assert audit.details["role_name"] == "Librarian"
    assert audit.details["department_id"] == str(college.id)
    assert "password" not in audit.details


def test_assign_rejects_invalid_department_pairing(auth_client, db):
    _super_admin(db, auth_client)
    ada = add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="unused",
        role_name="Student",
        department_code=None,
    )
    student = db.query(Role).filter_by(name="Student").one()
    librarian = db.query(Role).filter_by(name="Librarian").one()
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()

    with_department = auth_client.put(
        f"/api/v1/staff/users/{ada.id}/role",
        json={"role_id": str(student.id), "department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert with_department.status_code == 422

    without_department = auth_client.put(
        f"/api/v1/staff/users/{ada.id}/role",
        json={"role_id": str(librarian.id), "department_id": None},
        headers=csrf_headers(auth_client),
    )
    assert without_department.status_code == 422
    assert db.query(UserRoleAssignment).filter_by(user_id=ada.id).count() == 1


def test_assign_rejects_inactive_department(auth_client, db):
    _super_admin(db, auth_client)
    ada = add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="unused",
        role_name="Student",
        department_code=None,
    )
    before = db.query(UserRoleAssignment).filter_by(user_id=ada.id).all()
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    college.is_active = False
    db.commit()
    librarian = db.query(Role).filter_by(name="Librarian").one()
    response = auth_client.put(
        f"/api/v1/staff/users/{ada.id}/role",
        json={"role_id": str(librarian.id), "department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    after = db.query(UserRoleAssignment).filter_by(user_id=ada.id).all()
    assert len(after) == len(before)
    assert after[0].role_id == before[0].role_id
    assert after[0].department_id == before[0].department_id


def test_super_administrator_cannot_change_own_role(auth_client, db):
    actor = _super_admin(db, auth_client)
    before = db.query(UserRoleAssignment).filter_by(user_id=actor.id).all()
    librarian = db.query(Role).filter_by(name="Librarian").one()
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    response = auth_client.put(
        f"/api/v1/staff/users/{actor.id}/role",
        json={"role_id": str(librarian.id), "department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["message"] == "You cannot change your own role."
    after = db.query(UserRoleAssignment).filter_by(user_id=actor.id).all()
    assert len(after) == len(before)
    assert after[0].role_id == before[0].role_id
    assert after[0].department_id == before[0].department_id


def test_assign_requires_csrf(auth_client, db):
    _super_admin(db, auth_client)
    ada = add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="unused",
        role_name="Student",
        department_code=None,
    )
    librarian = db.query(Role).filter_by(name="Librarian").one()
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    response = auth_client.put(
        f"/api/v1/staff/users/{ada.id}/role",
        json={"role_id": str(librarian.id), "department_id": str(college.id)},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"