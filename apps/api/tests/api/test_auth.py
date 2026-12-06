import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import func

from app.models.identity import (
    AppUser,
    AuditLog,
    AuthIdentity,
    LibraryDepartment,
    Role,
    UserCredential,
    UserRoleAssignment,
    UserSession,
)
from app.services.auth import _initial_active_department_id, _user_assignments
from app.services.passwords import hash_password
from app.services.tokens import hash_secret, new_secret


def add_user(
    db,
    *,
    username,
    email,
    display_name,
    password,
    role_name,
    department_code,
    status="active",
) -> AppUser:
    user = AppUser(
        username=username,
        email=email,
        display_name=display_name,
        status=status,
    )
    db.add(user)
    db.flush()
    db.add(UserCredential(user_id=user.id, password_hash=hash_password(password)))
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="local",
            provider_subject=str(user.id),
        )
    )
    role = db.query(Role).filter_by(name=role_name).one()
    department_id = None
    if department_code is not None:
        department_id = db.query(LibraryDepartment).filter_by(code=department_code).one().id
    db.add(
        UserRoleAssignment(
            user_id=user.id,
            role_id=role.id,
            department_id=department_id,
        )
    )
    db.commit()
    return user


def establish_session(client, db, username: str) -> None:
    user = db.query(AppUser).filter(func.lower(AppUser.username) == username.lower()).one()
    assignments = _user_assignments(db, user.id)
    now = datetime.now(UTC)
    raw_token = new_secret()
    raw_csrf = new_secret()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_secret(raw_token),
            csrf_token_hash=hash_secret(raw_csrf),
            active_department_id=_initial_active_department_id(db, assignments),
            expires_at=now + timedelta(days=400),
            idle_expires_at=now + timedelta(days=400),
            last_seen_at=now,
            patron_checked_at=now,
        )
    )
    db.commit()
    cookie_domain = "testserver.local"
    client.cookies.set(
        "libraryhub_session", raw_token, path="/", domain=cookie_domain
    )
    client.cookies.set(
        "libraryhub_csrf", raw_csrf, path="/", domain=cookie_domain
    )


def test_me_requires_a_live_session(auth_client, db):
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    missing = auth_client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["detail"]["code"] == "unauthenticated"

    establish_session(auth_client, db, "ada")
    ok = auth_client.get("/api/v1/auth/me")
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "ada"
    assert ok.json()["active_department_id"] is not None


def test_suspended_user_session_is_revoked_on_next_request(auth_client, db):
    user = add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "ada")
    user.status = "suspended"
    db.commit()
    denied = auth_client.get("/api/v1/auth/me")
    assert denied.status_code == 401
    session_row = db.query(UserSession).filter_by(user_id=user.id).one()
    assert session_row.revoked_at is not None


def csrf_headers(client):
    return {"X-CSRF-Token": client.cookies["libraryhub_csrf"]}


def _max_age_for_cookie(set_cookie_headers: list[str], name: str) -> int | None:
    prefix = f"{name}="
    for header in set_cookie_headers:
        if not header.startswith(prefix):
            continue
        match = re.search(r"Max-Age=(\d+)", header, re.IGNORECASE)
        if match is None:
            return None
        return int(match.group(1))
    return None


def _cookie_value_from_set_cookie(set_cookie_headers: list[str], name: str) -> str | None:
    prefix = f"{name}="
    for header in set_cookie_headers:
        if not header.startswith(prefix):
            continue
        rest = header[len(prefix) :]
        semicolon = rest.find(";")
        if semicolon >= 0:
            return rest[:semicolon]
        return rest
    return None


def test_logout_and_department_change_require_csrf(auth_client, db):
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "ada")
    rejected = auth_client.post("/api/v1/auth/logout")
    assert rejected.status_code == 403
    assert rejected.json()["detail"]["code"] == "csrf_failed"
    college_id = auth_client.get("/api/v1/auth/me").json()["active_department_id"]
    forbidden = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": None},
        headers=csrf_headers(auth_client),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["code"] == "department_forbidden"
    assert auth_client.get("/api/v1/auth/me").json()["active_department_id"] == college_id
    signed_out = auth_client.post("/api/v1/auth/logout", headers=csrf_headers(auth_client))
    assert signed_out.status_code == 204
    assert auth_client.get("/api/v1/auth/me").status_code == 401


def test_department_change_renews_session_cookie(auth_client, db):
    add_user(
        db,
        username="maria",
        email="maria@usant.edu.ph",
        display_name="Maria Reyes",
        password="local-secret",
        role_name="Super Administrator",
        department_code=None,
    )
    establish_session(auth_client, db, "maria")
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    response = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    max_age = _max_age_for_cookie(
        response.headers.get_list("set-cookie"),
        "libraryhub_session",
    )
    assert max_age is not None
    assert max_age > 0


def test_me_rotates_mismatched_csrf_without_restoring_stale_value(auth_client, db):
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "ada")
    stale_csrf = new_secret()
    cookie_domain = "testserver.local"
    auth_client.cookies.set(
        "libraryhub_csrf", stale_csrf, path="/", domain=cookie_domain
    )
    me = auth_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    rotated = _cookie_value_from_set_cookie(
        me.headers.get_list("set-cookie"),
        "libraryhub_csrf",
    )
    assert rotated is not None
    assert rotated != stale_csrf


def test_super_administrator_can_select_all_departments(auth_client, db):
    maria = add_user(
        db,
        username="maria",
        email="maria@usant.edu.ph",
        display_name="Maria Reyes",
        password="local-secret",
        role_name="Super Administrator",
        department_code=None,
    )
    establish_session(auth_client, db, "maria")
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    chosen = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert chosen.status_code == 200
    assert chosen.json()["active_department_id"] == str(college.id)
    cleared = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": None},
        headers=csrf_headers(auth_client),
    )
    assert cleared.status_code == 200
    assert cleared.json()["active_department_id"] is None
    change = (
        db.query(AuditLog)
        .filter_by(action="auth.department_change", user_id=maria.id)
        .all()
    )
    assert len(change) == 2


def test_librarian_cannot_select_another_department(auth_client, db):
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, "ada")
    college_id = auth_client.get("/api/v1/auth/me").json()["active_department_id"]
    junior = db.query(LibraryDepartment).filter_by(code="JHS").one()
    rejected = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": str(junior.id)},
        headers=csrf_headers(auth_client),
    )
    assert rejected.status_code == 403
    assert rejected.json()["detail"]["code"] == "department_forbidden"
    assert auth_client.get("/api/v1/auth/me").json()["active_department_id"] == college_id


def test_library_administrator_can_clear_active_department(auth_client, db):
    add_user(
        db,
        username="libadmin",
        email="libadmin@usant.edu.ph",
        display_name="Lib Admin",
        password="local-secret",
        role_name="Library Administrator",
        department_code=None,
    )
    establish_session(auth_client, db, "libadmin")
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    chosen = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert chosen.status_code == 200
    cleared = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": None},
        headers=csrf_headers(auth_client),
    )
    assert cleared.status_code == 200
    assert cleared.json()["active_department_id"] is None


def test_auditor_can_clear_active_department(auth_client, db):
    add_user(
        db,
        username="auditor",
        email="auditor@usant.edu.ph",
        display_name="Campus Auditor",
        password="local-secret",
        role_name="Auditor",
        department_code=None,
    )
    establish_session(auth_client, db, "auditor")
    college = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    chosen = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": str(college.id)},
        headers=csrf_headers(auth_client),
    )
    assert chosen.status_code == 200
    cleared = auth_client.patch(
        "/api/v1/auth/session",
        json={"active_department_id": None},
        headers=csrf_headers(auth_client),
    )
    assert cleared.status_code == 200
    assert cleared.json()["active_department_id"] is None