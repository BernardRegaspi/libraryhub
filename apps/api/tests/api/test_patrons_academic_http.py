import json

import httpx
import pytest

from app.integrations.koha.client import KohaClient
from app.models.academic import PatronAcademicRecord
from app.schemas.academic import AcademicWrite
from app.services.patron_academics import save_overlay
from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"


def _login(client, db, username: str) -> None:
    establish_session(client, db, username)


def _patch_koha(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    monkeypatch.setattr(
        "app.api.routes.patrons.KohaClient",
        lambda settings: KohaClient(settings, transport=httpx.MockTransport(handler)),
    )


def test_librarian_search_program_code_returns_overlay_without_email(
    auth_client, db, monkeypatch
):
    db.query(PatronAcademicRecord).delete()
    db.flush()
    save_overlay(
        db,
        patron_id=4,
        student_number="1004",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CHE",
            course_code="BSN",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()

    rows = {
        4: {
            "patron_id": 4,
            "firstname": "Ada",
            "surname": "Cruz",
            "cardnumber": "1004",
            "category_id": "ST",
            "library_id": "CPL",
            "email": "ada@usant.edu.ph",
            "expiry_date": "2027-01-02",
            "expired": 0,
            "restricted": 0,
        }
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        if request.url.path.rstrip("/").endswith("/patrons"):
            q = request.url.params.get("q")
            if q:
                query = json.loads(q)
                patron_ids: list[int] = []
                if query.get("patron_id") is not None:
                    patron_ids.append(int(query["patron_id"]))
                for part in query.get("-or") or []:
                    if isinstance(part, dict) and part.get("patron_id") is not None:
                        patron_ids.append(int(part["patron_id"]))
                matched = [rows[patron_id] for patron_id in patron_ids if patron_id in rows]
                return httpx.Response(
                    200,
                    json=matched,
                    headers={"X-Total-Count": str(len(matched))},
                )
        if request.url.path.endswith("/patron_categories"):
            return httpx.Response(200, json=[{"patron_category_id": "ST", "name": "Student"}])
        if request.url.path.endswith("/libraries"):
            return httpx.Response(200, json=[{"library_id": "CPL", "name": "College Library"}])
        return httpx.Response(404)

    add_user(
        db,
        username="patron-academic-lib",
        email="patron-academic-lib@usant.edu.ph",
        display_name="Pat Academic Lib",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "patron-academic-lib")
    response = auth_client.get("/api/v1/patrons", params={"program_code": "BSN"})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["academic"]["course_code"] == "BSN"
    assert item["cardnumber"] == "1004"
    assert "email" not in item


def test_unknown_program_code_returns_invalid_search(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        return httpx.Response(404)

    add_user(
        db,
        username="patron-academic-invalid",
        email="patron-academic-invalid@usant.edu.ph",
        display_name="Pat Academic Invalid",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "patron-academic-invalid")
    response = auth_client.get(
        "/api/v1/patrons",
        params={"program_code": "UNKNOWN-PROGRAM"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_search"


def test_admin_put_academic_updates_overlay_koha_gets_allowlisted_only(
    auth_client, db, monkeypatch
):
    updated_body: dict | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal updated_body
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        if request.method == "GET" and request.url.path.endswith("/patrons/4"):
            return httpx.Response(
                200,
                json={
                    "patron_id": 4,
                    "firstname": "Ada",
                    "surname": "Cruz",
                    "cardnumber": "1004",
                    "library_id": "CPL",
                    "category_id": "ST",
                    "email": "ada@usant.edu.ph",
                },
            )
        if request.method == "PUT" and request.url.path.endswith("/patrons/4"):
            updated_body = request.read().decode("utf-8")
            import json

            body = json.loads(updated_body)
            return httpx.Response(200, json=body)
        if request.url.path.endswith("/patron_categories"):
            return httpx.Response(200, json=[{"patron_category_id": "ST", "name": "Student"}])
        if request.url.path.endswith("/libraries"):
            return httpx.Response(200, json=[{"library_id": "CPL", "name": "College Library"}])
        return httpx.Response(404)

    add_user(
        db,
        username="patron-academic-admin",
        email="patron-academic-admin@usant.edu.ph",
        display_name="Pat Academic Admin",
        password=PASSWORD,
        role_name="Library Administrator",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "patron-academic-admin")
    response = auth_client.put(
        "/api/v1/patrons/4",
        json={
            "firstname": "Ada",
            "educational_level": "COLLEGE",
            "department": "CHE",
            "course_code": "BSN",
            "year_level": 1,
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 200
    academic = response.json()["academic"]
    assert academic["course_code"] == "BSN"
    assert academic["year_level"] == 1
    assert updated_body is not None
    import json

    sent = json.loads(updated_body)
    allowlisted = {
        "surname",
        "firstname",
        "preferred_name",
        "cardnumber",
        "userid",
        "email",
        "phone",
        "mobile",
        "library_id",
        "category_id",
        "expiry_date",
        "date_of_birth",
        "address",
        "address2",
        "city",
        "state",
        "postal_code",
        "country",
        "staff_notes",
    }
    extra = set(sent.keys()) - allowlisted - {"patron_id"}
    assert not extra
    assert "educational_level" not in sent
    assert "course_code" not in sent


def test_overlay_failure_after_koha_update_still_records_koha(auth_client, db, monkeypatch):
    save_overlay(
        db,
        patron_id=99,
        student_number="1004",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()

    update_recorded = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal update_recorded
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})
        if request.method == "GET" and request.url.path.endswith("/patrons/4"):
            return httpx.Response(
                200,
                json={
                    "patron_id": 4,
                    "surname": "Cruz",
                    "firstname": "Ada",
                    "cardnumber": "1004",
                    "library_id": "CPL",
                    "category_id": "ST",
                },
            )
        if request.method == "PUT" and request.url.path.endswith("/patrons/4"):
            update_recorded = True
            import json

            body = json.loads(request.read().decode("utf-8"))
            return httpx.Response(200, json=body)
        if request.url.path.endswith("/patron_categories"):
            return httpx.Response(200, json=[{"patron_category_id": "ST", "name": "Student"}])
        if request.url.path.endswith("/libraries"):
            return httpx.Response(200, json=[{"library_id": "CPL", "name": "College Library"}])
        return httpx.Response(404)

    add_user(
        db,
        username="patron-academic-conflict",
        email="patron-academic-conflict@usant.edu.ph",
        display_name="Pat Academic Conflict",
        password=PASSWORD,
        role_name="Library Administrator",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "patron-academic-conflict")
    response = auth_client.put(
        "/api/v1/patrons/4",
        json={
            "educational_level": "COLLEGE",
            "department": "CHE",
            "course_code": "BSN",
            "year_level": 1,
        },
        headers=csrf_headers(auth_client),
    )
    assert update_recorded is True
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "academic_conflict"