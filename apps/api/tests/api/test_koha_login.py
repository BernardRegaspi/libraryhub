import json
import re
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.config import get_settings
from app.integrations.koha.exceptions import KohaConnectionError
from app.models.identity import UserSession
from app.services.tokens import hash_secret
from app.models.identity import (
    AppUser,
    AuditLog,
    AuthIdentity,
    Role,
    UserCredential,
    UserRoleAssignment,
)
from app.services.passwords import hash_password
import importlib.util
from pathlib import Path

_auth_spec = importlib.util.spec_from_file_location(
    "libraryhub_test_auth",
    Path(__file__).with_name("test_auth.py"),
)
assert _auth_spec and _auth_spec.loader
_auth_module = importlib.util.module_from_spec(_auth_spec)
_auth_spec.loader.exec_module(_auth_module)
add_user = _auth_module.add_user

KOHA_PASSWORD = "koha-secret"
FIXED_TODAY = date(2026, 12, 6)

BASE_PATRON = {
    "patron_id": 8,
    "userid": "student8",
    "cardnumber": "C-8",
    "firstname": "Test",
    "surname": "Patron",
    "preferred_name": "",
    "email": "student8@usant.edu.ph",
    "category_id": "XX",
    "expiry_date": "2099-01-01",
    "debarred": None,
}

ACCOUNT_BLOCKED = {
    "code": "account_blocked",
    "message": "This library account cannot sign in. Ask the library for help.",
}
INVALID_CREDENTIALS = {
    "code": "invalid_credentials",
    "message": "Those credentials are not valid.",
}


class FakeKohaState:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.patron = dict(BASE_PATRON)
        self.accept_password = KOHA_PASSWORD
        self.validate_outcome: str | None = None
        self.search_rows: dict[tuple[str, str], list[dict]] | None = None
        self.validate_error: Exception | None = None
        self.get_patron_error: Exception | None = None

    def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
        q = json.loads(params["q"])
        if self.search_rows is not None:
            if "userid" in q:
                key = ("userid", q["userid"])
            elif "cardnumber" in q:
                key = ("cardnumber", q["cardnumber"])
            else:
                raise AssertionError(q)
            return [dict(row) for row in self.search_rows.get(key, [])]
        identifier = q.get("userid") or q.get("cardnumber")
        return [dict(self.patron)] if identifier else []

    def validate_patron_password(self, identifier: str, password: str) -> str:
        if self.validate_error is not None:
            raise self.validate_error
        if self.validate_outcome is not None:
            return self.validate_outcome
        if password != self.accept_password:
            return "invalid"
        return "valid"

    def password_grant(self, identifier: str, password: str) -> str:
        if password != self.accept_password:
            return "invalid"
        return "valid"


@pytest.fixture
def koha_fake(monkeypatch: pytest.MonkeyPatch):
    state = FakeKohaState()

    class FakeKohaClient:
        def __init__(self, settings=None) -> None:
            self._state = state

        def validate_patron_password(self, identifier: str, password: str) -> str:
            return self._state.validate_patron_password(identifier, password)

        def password_grant(self, identifier: str, password: str) -> str:
            return self._state.password_grant(identifier, password)

        def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
            return self._state.search_patrons(params, embed=embed)

        def get_patron(self, patron_id: int, *, embed: str | None = None) -> dict:
            if self._state.get_patron_error is not None:
                raise self._state.get_patron_error
            assert patron_id == self._state.patron["patron_id"]
            return dict(self._state.patron)

    monkeypatch.setattr("app.api.routes.auth.KohaClient", FakeKohaClient)
    monkeypatch.setattr("app.integrations.koha.client.KohaClient", FakeKohaClient)
    monkeypatch.setattr("app.services.auth.KohaClient", FakeKohaClient)
    monkeypatch.setattr("app.api.routes.auth.manila_today", lambda: FIXED_TODAY)
    monkeypatch.setattr("app.services.auth.manila_today", lambda: FIXED_TODAY)
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    get_settings.cache_clear()
    yield state
    get_settings.cache_clear()


def login(auth_client, username: str, password: str = KOHA_PASSWORD):
    return auth_client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )


def _session_row(db, auth_client) -> UserSession:
    raw = auth_client.cookies["libraryhub_session"]
    return db.query(UserSession).filter_by(token_hash=hash_secret(raw)).one()


def _max_age_for_session_cookie(set_cookie_headers: list[str], name: str) -> int | None:
    prefix = f"{name}="
    for header in set_cookie_headers:
        if not header.startswith(prefix):
            continue
        match = re.search(r"Max-Age=(\d+)", header, re.IGNORECASE)
        if match is None:
            return None
        return int(match.group(1))
    return None


def _login_failures(db, identifier: str):
    return (
        db.query(AuditLog)
        .filter_by(action="auth.login.failure")
        .filter(AuditLog.details["identifier"].astext == identifier.strip().lower())
    )


def _koha_user_count(db) -> int:
    return (
        db.query(AppUser)
        .join(AuthIdentity, AuthIdentity.user_id == AppUser.id)
        .filter(AuthIdentity.provider == "koha")
        .count()
    )


def test_koha_login_creates_user_identity_and_session(auth_client, db, koha_fake):
    response = login(auth_client, "student8")
    assert response.status_code == 200
    assert "libraryhub_session" in response.cookies
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    permissions = body["permissions"]
    assert "dashboard.view" in permissions
    assert "student.view" not in permissions
    assert _koha_user_count(db) == 1
    identity = db.query(AuthIdentity).filter_by(provider="koha", provider_subject="8").one()
    assert db.query(UserCredential).filter_by(user_id=identity.user_id).count() == 0
    assert identity.provider_subject == "8"
    assert identity.koha_borrowernumber == "8"
    assignment = db.query(UserRoleAssignment).filter_by(user_id=identity.user_id).one()
    assert assignment.department_id is None
    assert assignment.assigned_by is None


def test_second_koha_login_reuses_same_user(auth_client, db, koha_fake):
    first = login(auth_client, "student8")
    user_id = first.json()["user"]["id"]
    second = login(auth_client, "student8")
    assert second.status_code == 200
    assert second.json()["user"]["id"] == user_id
    assert _koha_user_count(db) == 1
    assert db.query(UserRoleAssignment).filter_by(user_id=user_id).count() == 1


def test_invalid_password_does_not_leak_secret(auth_client, db, koha_fake):
    koha_fake.validate_outcome = "invalid"
    response = login(auth_client, "student8", password="koha-secret")
    assert response.status_code == 401
    assert response.json()["detail"] == INVALID_CREDENTIALS
    assert KOHA_PASSWORD not in response.text
    audit = _login_failures(db, "student8").one()
    assert audit.details["reason"] == "invalid_password"
    assert KOHA_PASSWORD not in str(audit.details)


def test_expired_patron_is_blocked(auth_client, db, koha_fake):
    koha_fake.patron["expiry_date"] = "2000-01-01"
    response = login(auth_client, "student8")
    assert response.status_code == 401
    assert response.json()["detail"] == ACCOUNT_BLOCKED
    assert _login_failures(db, "student8").one().details["reason"] == "expired"


def test_restricted_patron_is_blocked(auth_client, db, koha_fake):
    koha_fake.patron["debarred"] = "2099-01-01"
    response = login(auth_client, "student8")
    assert response.status_code == 401
    assert response.json()["detail"] == ACCOUNT_BLOCKED
    assert _login_failures(db, "student8").one().details["reason"] == "restricted"


def test_suspended_linked_user_is_blocked(auth_client, db, koha_fake):
    user = AppUser(
        username="student8",
        email="student8@usant.edu.ph",
        display_name="Test Patron",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="koha",
            provider_subject="8",
            koha_borrowernumber="8",
        )
    )
    db.commit()
    user.status = "suspended"
    db.commit()
    response = login(auth_client, "student8")
    assert response.status_code == 401
    assert response.json()["detail"] == ACCOUNT_BLOCKED
    assert _login_failures(db, "student8").one().details["reason"] == "suspended"


def test_ambiguous_patron_does_not_create_user(auth_client, db, koha_fake):
    other = {**BASE_PATRON, "patron_id": 9, "cardnumber": "C-9"}
    koha_fake.search_rows = {("userid", "student8"): [BASE_PATRON, other]}
    response = login(auth_client, "student8")
    assert response.status_code == 401
    assert response.json()["detail"] == INVALID_CREDENTIALS
    assert _login_failures(db, "student8").one().details["reason"] == "ambiguous_patron"
    assert _koha_user_count(db) == 0


def test_email_conflict_uses_placeholder(auth_client, db, koha_fake):
    add_user(
        db,
        username="mreyes",
        email="m.reyes@usant.edu.ph",
        display_name="Maria Reyes",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    koha_fake.patron["email"] = "m.reyes@usant.edu.ph"
    response = login(auth_client, "student8")
    assert response.status_code == 200
    created = db.query(AppUser).filter(AppUser.username == "student8").one()
    assert created.email == "koha-8@users.libraryhub.invalid"
    assert db.query(AppUser).filter_by(email="m.reyes@usant.edu.ph").count() == 1


def test_student_category_grants_student_view_only(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "ST"
    response = login(auth_client, "student8")
    assert response.status_code == 200
    body = response.json()
    assert set(body["permissions"]) == {"catalog.view", "student.view"}
    assert body["departments"] == []
    assert body["can_select_all_departments"] is False


def _role_name(body: dict) -> str:
    return body["assignments"][0]["role"]["name"]


def test_admin_category_grants_library_administrator(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "ADMIN"
    koha_fake.patron["patron_id"] = 11
    koha_fake.patron["userid"] = "bernard"
    response = login(auth_client, "bernard")
    assert response.status_code == 200
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    assert body["assignments"][0]["department_id"] is None
    assert "dashboard.view" in body["permissions"]
    assert "student.view" not in body["permissions"]
    assert body["can_select_all_departments"] is True


def test_other_category_grants_library_administrator(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "FAC"
    koha_fake.patron["patron_id"] = 10
    koha_fake.patron["userid"] = "fac10"
    response = login(auth_client, "fac10")
    assert response.status_code == 200
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    assert "dashboard.view" in body["permissions"]
    assert "student.view" not in body["permissions"]


def test_blank_category_grants_library_administrator(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = ""
    koha_fake.patron["patron_id"] = 12
    koha_fake.patron["userid"] = "blank12"
    response = login(auth_client, "blank12")
    assert response.status_code == 200
    assert _role_name(response.json()) == "Library Administrator"


def test_existing_user_without_role_receives_library_administrator(
    auth_client, db, koha_fake, monkeypatch
):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    user = AppUser(
        username="bernard",
        email="bernard@usant.edu.ph",
        display_name="Bernard",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="koha",
            provider_subject="13",
            koha_borrowernumber="13",
        )
    )
    db.commit()
    koha_fake.patron["category_id"] = "ADMIN"
    koha_fake.patron["patron_id"] = 13
    koha_fake.patron["userid"] = "bernard"
    response = login(auth_client, "bernard")
    assert response.status_code == 200
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    assert body["assignments"][0]["department_id"] is None
    assignment = db.query(UserRoleAssignment).filter_by(user_id=user.id).one()
    assert assignment.department_id is None
    assert assignment.assigned_by is None


def test_empty_student_categories_grant_admin_category(
    auth_client, db, koha_fake, monkeypatch
):
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "ADMIN"
    koha_fake.patron["patron_id"] = 14
    koha_fake.patron["userid"] = "admin14"
    response = login(auth_client, "admin14")
    assert response.status_code == 200
    assert _role_name(response.json()) == "Library Administrator"


def test_librarian_does_not_gain_student_view_from_category(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    user = AppUser(
        username="student8",
        email="student8@usant.edu.ph",
        display_name="Test Patron",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="koha",
            provider_subject="8",
            koha_borrowernumber="8",
        )
    )
    role = db.query(Role).filter_by(name="Librarian").one()
    db.add(UserRoleAssignment(user_id=user.id, role_id=role.id, department_id=None))
    db.commit()
    koha_fake.patron["category_id"] = "ST"
    response = login(auth_client, "student8")
    assert response.status_code == 200
    perms = response.json()["permissions"]
    assert "dashboard.view" in perms
    assert "student.view" not in perms


def test_local_credential_does_not_authenticate_without_koha(auth_client, db, koha_fake):
    add_user(
        db,
        username="localonly",
        email="local@usant.edu.ph",
        display_name="Local Only",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    koha_fake.validate_outcome = "invalid"
    response = login(auth_client, "localonly", password="local-secret")
    assert response.status_code == 401
    assert response.json()["detail"] == INVALID_CREDENTIALS


def test_rate_limit_after_five_failures(auth_client, db, koha_fake):
    koha_fake.validate_outcome = "invalid"
    for _ in range(5):
        failed = login(auth_client, "student8", password="wrong")
        assert failed.status_code == 401
    blocked = login(auth_client, "student8", password=KOHA_PASSWORD)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "rate_limited"
    assert _login_failures(db, "student8").count() == 5


def test_koha_unavailable_does_not_count_failure(auth_client, db, koha_fake):
    koha_fake.validate_error = KohaConnectionError()
    response = login(auth_client, "student8")
    assert response.status_code == 503
    assert response.json()["detail"] == {
        "code": "koha_unavailable",
        "message": "The sign-in service is unavailable.",
    }
    assert _login_failures(db, "student8").count() == 0


def test_old_idle_deadline_stays_signed_in(auth_client, db, koha_fake):
    login(auth_client, "student8")
    session = _session_row(db, auth_client)
    yesterday = datetime.now(UTC) - timedelta(days=1)
    session.last_seen_at = yesterday
    session.idle_expires_at = yesterday
    db.commit()

    me = auth_client.get("/api/v1/auth/me")
    assert me.status_code == 200

    db.refresh(session)
    assert session.expires_at > datetime.now(UTC) + timedelta(days=399)


def test_absolute_expiry_revokes(auth_client, db, koha_fake):
    login(auth_client, "student8")
    session = _session_row(db, auth_client)
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    me = auth_client.get("/api/v1/auth/me")
    assert me.status_code == 401

    db.refresh(session)
    assert session.revoked_at is not None


def test_debarred_recheck_revokes(auth_client, db, koha_fake):
    login(auth_client, "student8")
    session = _session_row(db, auth_client)
    session.patron_checked_at = datetime.now(UTC) - timedelta(minutes=16)
    db.commit()
    koha_fake.patron["debarred"] = FIXED_TODAY.isoformat()

    me = auth_client.get("/api/v1/auth/me")
    assert me.status_code == 401
    assert me.json()["detail"] == ACCOUNT_BLOCKED


def test_unreachable_recheck_keeps_the_session(auth_client, db, koha_fake):
    login(auth_client, "student8")
    session = _session_row(db, auth_client)
    old_checked = datetime.now(UTC) - timedelta(minutes=16)
    session.patron_checked_at = old_checked
    db.commit()
    koha_fake.get_patron_error = KohaConnectionError()

    me = auth_client.get("/api/v1/auth/me")
    assert me.status_code == 200

    db.refresh(session)
    assert session.patron_checked_at == old_checked


def test_logout_does_not_renew_the_cookie(auth_client, db, koha_fake):
    login(auth_client, "student8")
    headers = {"X-CSRF-Token": auth_client.cookies["libraryhub_csrf"]}
    logout = auth_client.post("/api/v1/auth/logout", headers=headers)
    assert logout.status_code == 204
    assert auth_client.get("/api/v1/auth/me").status_code == 401

    set_cookies = logout.headers.get_list("set-cookie")
    max_age = _max_age_for_session_cookie(set_cookies, "libraryhub_session")
    assert max_age is None or max_age <= 0