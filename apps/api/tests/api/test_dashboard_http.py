import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from app.models.circulation import CirculationRequest
from app.models.identity import AppUser, LibraryDepartment
from app.services.dashboard import clear_dashboard_cache
from tests.api.test_auth import add_user, establish_session

pytestmark = pytest.mark.usefixtures("_clear_cache")


@pytest.fixture
def _clear_cache():
    clear_dashboard_cache()
    yield
    clear_dashboard_cache()


class FakeKoha:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get_json(self, path, params=None, **kwargs):
        params = params or {}
        self.calls.append((path, params))
        return self.handler(path, params)


def _count(total="4"):
    return [], httpx.Headers({"X-Total-Count": total})


def _ok_handler(path, params):
    return _count("4")


def _install(monkeypatch, handler):
    client = FakeKoha(handler)
    monkeypatch.setattr(
        "app.api.routes.dashboard.KohaClient",
        lambda settings: client,
    )
    return client


def _librarian(db, auth_client, username="ada"):
    user = add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, username)
    return user


def _super_administrator(db, auth_client):
    username = "m.reyes"
    exists = (
        db.query(AppUser)
        .filter(func.lower(AppUser.username) == username.lower())
        .one_or_none()
    )
    if exists is None:
        add_user(
            db,
            username=username,
            email="m.reyes@usant.edu.ph",
            display_name="Maria Reyes",
            password="local-secret",
            role_name="Super Administrator",
            department_code=None,
        )
    establish_session(auth_client, db, username)


def test_dashboard_requires_permission(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    add_user(
        db,
        username="student",
        email="student@usant.edu.ph",
        display_name="Student User",
        password="local-secret",
        role_name="Student",
        department_code=None,
    )
    establish_session(auth_client, db, "student")
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_librarian_without_a_department_is_told_to_select_one(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code=None,
    )
    establish_session(auth_client, db, "ada")
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 403
    assert response.json()["detail"] == {
        "code": "department_required",
        "message": "Select a department to view this dashboard.",
    }


def test_invalid_range_is_422(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)
    response = auth_client.get("/api/v1/dashboard", params={"range": "90d"})
    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "Choose today, 7 days, 14 days, or 30 days."


def test_department_dashboard_hides_patron_ids_and_limits_activity(auth_client, db, monkeypatch):
    client = _install(monkeypatch, _ok_handler)
    user = _librarian(db, auth_client)
    other = add_user(
        db,
        username="ben",
        email="ben@usant.edu.ph",
        display_name="Ben Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="JHS",
    )
    now = datetime.now(UTC)
    for index in range(7):
        db.add(
            CirculationRequest(
                id=uuid.uuid4(),
                user_id=user.id,
                action="checkout",
                status="completed",
                patron_id=1000 + index,
                result={"cardnumber": "S-SECRET"},
                created_at=now - timedelta(minutes=index),
                updated_at=now - timedelta(minutes=index),
            )
        )
    db.add(
        CirculationRequest(
            id=uuid.uuid4(),
            user_id=other.id,
            action="checkin",
            status="completed",
            patron_id=42,
            result={"cardnumber": "S-OTHER"},
            created_at=now,
            updated_at=now,
        )
    )
    db.commit()
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["range"] == "14d"
    assert body["timezone"] == "Asia/Manila"
    assert body["department"]["name"] == "College Library"
    assert body["department"]["branch_mapped"] is True
    assert body["postgres"]["status"] == "healthy"
    assert body["koha"]["status"] == "connected"
    assert len(body["activity"]) == 6
    assert {item["action"] for item in body["activity"]} == {"checkout"}
    assert body["activity"][0]["actor_name"] == "Ada Cruz"
    encoded = response.text
    assert "S-SECRET" not in encoded
    assert "patron_id" not in encoded
    assert "attendance" not in body
    assert "visits" not in body
    assert set(body["activity"][0]) == {"id", "action", "occurred_at", "actor_name"}
    assert "library_id" in client.calls[2][1]["q"]
    assert "_per_page" in client.calls[0][1]


def test_blank_branch_skips_koha(auth_client, db, monkeypatch):
    client = _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)
    department = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    department.koha_branchcode = None
    db.commit()
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["koha"]["status"] == "not_checked"
    assert body["koha"]["checked_at"] is None
    assert body["department"]["branch_mapped"] is False
    assert all(value is None for value in body["snapshots"].values())
    assert client.calls == []


def test_unreachable_koha_keeps_activity(auth_client, db, monkeypatch):
    from app.integrations.koha.exceptions import KohaConnectionError

    def handler(path, params):
        raise KohaConnectionError()

    _install(monkeypatch, handler)
    user = _librarian(db, auth_client)
    now = datetime.now(UTC)
    db.add(
        CirculationRequest(
            id=uuid.uuid4(),
            user_id=user.id,
            action="renew",
            status="completed",
            patron_id=1,
            result={},
            created_at=now,
            updated_at=now,
        )
    )
    db.commit()
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["koha"]["status"] == "unavailable"
    assert body["circulation"] is None
    assert body["comparison"] is None
    assert body["activity"][0]["action"] == "renew"
    assert body["activity"][0]["actor_name"] == "Ada Cruz"


def test_cache_skips_a_second_koha_round_until_refresh(auth_client, db, monkeypatch):
    client = _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)
    first = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert first.status_code == 200
    called = len(client.calls)
    second = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert second.status_code == 200
    assert len(client.calls) == called
    refreshed = auth_client.get("/api/v1/dashboard", params={"range": "today", "refresh": "true"})
    assert refreshed.status_code == 200
    assert len(client.calls) > called


def test_unavailable_koha_is_not_cached(auth_client, db, monkeypatch):
    from app.integrations.koha.exceptions import KohaConnectionError

    def handler(path, params):
        raise KohaConnectionError()

    client = _install(monkeypatch, handler)
    _librarian(db, auth_client)
    auth_client.get("/api/v1/dashboard", params={"range": "today"})
    called = len(client.calls)
    auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert len(client.calls) > called


def test_super_administrator_receives_comparison(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    _super_administrator(db, auth_client)
    response = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert response.status_code == 200
    body = response.json()
    assert body["department"] == {
        "id": None,
        "name": "All departments",
        "branch_mapped": True,
    }
    expected_names = [
        row.name
        for row in db.query(LibraryDepartment)
        .filter_by(is_active=True)
        .order_by(LibraryDepartment.name)
        .all()
    ]
    assert [row["name"] for row in body["comparison"]] == expected_names
    assert all(row["branch_mapped"] is True for row in body["comparison"])
    assert all(row["active_loans"] == 4 for row in body["comparison"])


def test_database_failure_is_503(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)

    def explode(*args, **kwargs):
        raise SQLAlchemyError("down")

    monkeypatch.setattr("app.services.dashboard.recent_activity", explode)
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 503
    assert response.json()["detail"]["message"] == "The dashboard is unavailable. Try again."


def test_active_departments_load_failure_is_503(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    _super_administrator(db, auth_client)

    def explode(_db):
        raise SQLAlchemyError("down")

    monkeypatch.setattr("app.services.dashboard._active_departments", explode)
    response = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert response.status_code == 503
    assert response.json()["detail"]["message"] == "The dashboard is unavailable. Try again."