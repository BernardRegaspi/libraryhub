import json
import uuid

import httpx
import pytest

from app.integrations.koha.client import KohaClient
from app.integrations.koha.labels import ITEM_FILTER_FIELDS
from app.models.identity import (
    AppUser,
    AuditLog,
    LibraryDepartment,
    UserRoleAssignment,
    UserSession,
)
from app.services.label_config import legend_payload, template_payload
from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"


def _login(client, db, username: str) -> None:
    establish_session(client, db, username)


def _patch_koha(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    def factory(settings):
        return KohaClient(settings, transport=httpx.MockTransport(handler))

    monkeypatch.setattr("app.api.routes.labels.KohaClient", factory)


def _oauth_token_response() -> httpx.Response:
    return httpx.Response(200, json={"access_token": "token-1", "expires_in": 3600})


def test_labels_config_requires_session(auth_client):
    response = auth_client.get("/api/v1/labels/config")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "unauthenticated"


def test_labels_config_denied_for_student(auth_client, db):
    add_user(
        db,
        username="label-stud",
        email="label-stud@usant.edu.ph",
        display_name="Label Student",
        password=PASSWORD,
        role_name="Student",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-stud")
    response = auth_client.get("/api/v1/labels/config")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_labels_config_for_librarian_college(auth_client, db):
    add_user(
        db,
        username="label-lib",
        email="label-lib@usant.edu.ph",
        display_name="Label Librarian",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-lib")
    response = auth_client.get("/api/v1/labels/config")
    assert response.status_code == 200
    body = response.json()
    assert body["template"]["paper"] == "A4"
    assert "legend" in body
    assert body["fields"]["filters"] == sorted(ITEM_FILTER_FIELDS)


def test_labels_items_rejects_unknown_search_field(auth_client, db):
    add_user(
        db,
        username="label-items-bad",
        email="label-items-bad@usant.edu.ph",
        display_name="Label Items Bad",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-items-bad")
    response = auth_client.get(
        "/api/v1/labels/items",
        params={"field": "ccode", "q": "CIR"},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_query"
    assert detail["message"] == "That search is not available for items."


def test_labels_items_rejects_unknown_filter_param(auth_client, db, monkeypatch):
    koha_called: list[bool] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return _oauth_token_response()
        if request.url.path.endswith("/items") and request.method == "GET":
            koha_called.append(True)
            raise AssertionError("Koha should not be called")
        return httpx.Response(404)

    add_user(
        db,
        username="label-items-filter",
        email="label-items-filter@usant.edu.ph",
        display_name="Label Items Filter",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "label-items-filter")
    response = auth_client.get(
        "/api/v1/labels/items",
        params={"field": "barcode", "q": "COL", "ccode": "CIR"},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_query"
    assert detail["message"] == "That search is not available for items."
    assert koha_called == []


def test_labels_unmapped_active_department_skips_koha(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return _oauth_token_response()
        if request.url.path.endswith("/items") and request.method == "GET":
            raise AssertionError("Koha should not be called")
        return httpx.Response(404)

    suffix = uuid.uuid4().hex[:6]
    department = LibraryDepartment(
        code=f"lbl-unmap-{suffix}",
        name="Unmapped Label Dept",
        koha_branchcode=None,
    )
    db.add(department)
    db.flush()
    add_user(
        db,
        username="label-empty-branch",
        email="label-empty-branch@usant.edu.ph",
        display_name="Label Empty Branch",
        password=PASSWORD,
        role_name="Librarian",
        department_code=None,
    )
    librarian = db.query(AppUser).filter_by(username="label-empty-branch").one()
    assignment = (
        db.query(UserRoleAssignment).filter_by(user_id=librarian.id).one()
    )
    assignment.department_id = department.id
    db.commit()
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "label-empty-branch")

    items_response = auth_client.get(
        "/api/v1/labels/items",
        params={"field": "barcode", "q": "COL"},
    )
    assert items_response.status_code == 422
    detail = items_response.json()["detail"]
    assert detail["code"] == "branch_unmapped"
    assert detail["message"] == "This department has no Koha library."

    resolve_response = auth_client.post(
        "/api/v1/labels/items/resolve",
        json={"item_ids": [1, 2, 3]},
    )
    assert resolve_response.status_code == 422
    assert resolve_response.json()["detail"]["code"] == "branch_unmapped"


def test_labels_all_departments_empty_branches_skips_koha(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return _oauth_token_response()
        if request.url.path.endswith("/items") and request.method == "GET":
            raise AssertionError("Koha should not be called")
        return httpx.Response(404)

    add_user(
        db,
        username="label-all-empty",
        email="label-all-empty@usant.edu.ph",
        display_name="Label All Empty",
        password=PASSWORD,
        role_name="Super Administrator",
        department_code=None,
    )
    monkeypatch.setattr(
        "app.services.label_items.branch_ids",
        lambda _db, _user: [],
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "label-all-empty")

    items_response = auth_client.get(
        "/api/v1/labels/items",
        params={"field": "barcode", "q": "COL"},
    )
    assert items_response.status_code == 200
    assert items_response.json()["items"] == []


def test_labels_items_search_calls_koha_and_normalizes(auth_client, db, monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return _oauth_token_response()
        if request.url.path.endswith("/items") and request.method == "GET":
            captured["params"] = dict(request.url.params)
            captured["headers"] = dict(request.headers)
            return httpx.Response(
                200,
                json=[
                    {
                        "item_id": 42,
                        "external_id": "COL-42",
                        "itemcallnumber": "CIR 570.72 R165 2025",
                        "home_library_id": "COLLEGE",
                        "item_type_id": "BK",
                        "biblio": {
                            "title": "Research Methods",
                            "author": "Ramos",
                            "copyright_date": 2025,
                        },
                    }
                ],
                headers={"X-Total-Count": "1"},
            )
        return httpx.Response(404)

    add_user(
        db,
        username="label-items-search",
        email="label-items-search@usant.edu.ph",
        display_name="Label Items Search",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "label-items-search")
    response = auth_client.get(
        "/api/v1/labels/items",
        params={"field": "barcode", "q": "COL"},
    )
    assert response.status_code == 200
    assert captured["headers"].get("x-koha-embed") == "biblio"
    query = json.loads(captured["params"]["q"])
    assert query == {
        "-and": [
            {"home_library_id": "COLLEGE"},
            {
                "-or": [
                    {"barcode": {"-like": "%COL%"}},
                    {"external_id": {"-like": "%COL%"}},
                ],
            },
        ],
    }
    body = response.json()
    assert body["page"] == 1
    assert body["per_page"] == 20
    assert body["total"] == 1
    assert body["sorted_on_page"] is False
    item = body["items"][0]
    assert item["barcode"] == "COL-42"
    assert item["call_number"] == "CIR 570.72 R165 2025"
    assert item["title"] == "Research Methods"


def test_labels_resolve_missing_ids(auth_client, db, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return _oauth_token_response()
        if request.url.path.endswith("/items") and request.method == "GET":
            return httpx.Response(
                200,
                json=[
                    {
                        "item_id": 1,
                        "external_id": "B-1",
                        "home_library_id": "COLLEGE",
                        "item_type_id": "BK",
                        "biblio": {"title": "One"},
                    },
                ],
                headers={"X-Total-Count": "1"},
            )
        return httpx.Response(404)

    add_user(
        db,
        username="label-resolve",
        email="label-resolve@usant.edu.ph",
        display_name="Label Resolve",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _patch_koha(monkeypatch, handler)
    _login(auth_client, db, "label-resolve")
    response = auth_client.post(
        "/api/v1/labels/items/resolve",
        json={"item_ids": [1, 2]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["missing_ids"] == [2]
    assert len(body["items"]) == 1


def test_librarian_cannot_put_colors(auth_client, db):
    add_user(
        db,
        username="label-lib-colors",
        email="label-lib-colors@usant.edu.ph",
        display_name="Label Lib Colors",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-lib-colors")
    response = auth_client.put(
        "/api/v1/labels/colors",
        json=legend_payload(db),
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_admin_put_colors_duplicate_code(auth_client, db):
    rules = legend_payload(db)
    rules[0] = {**rules[0], "code": "cir"}
    base = next(row for row in rules if row["group"] == "general")
    rules.append(
        {
            "id": str(uuid.uuid4()),
            "group": base["group"],
            "group_name": base["group_name"],
            "code": "CIR",
            "display_name": "CIR duplicate",
            "color": "#FFC000",
            "enabled": True,
        },
    )
    add_user(
        db,
        username="label-admin-colors",
        email="label-admin-colors@usant.edu.ph",
        display_name="Label Admin Colors",
        password=PASSWORD,
        role_name="Library Administrator",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-admin-colors")
    response = auth_client.put(
        "/api/v1/labels/colors",
        json=rules,
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "duplicate_code"
    assert detail["message"] == "Each enabled code maps to one color."


def test_admin_put_template_invalid_columns(auth_client, db):
    add_user(
        db,
        username="label-admin-template",
        email="label-admin-template@usant.edu.ph",
        display_name="Label Admin Template",
        password=PASSWORD,
        role_name="Library Administrator",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-admin-template")
    body = template_payload(db)
    body["columns"] = 0
    response = auth_client.put(
        "/api/v1/labels/template",
        json=body,
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_template"
    assert detail["message"] == "That layout value is out of range."


def test_librarian_print_audits_without_item_fields(auth_client, db):
    librarian = add_user(
        db,
        username="label-lib-print",
        email="label-lib-print@usant.edu.ph",
        display_name="Label Lib Print",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-lib-print")
    response = auth_client.post(
        "/api/v1/labels/prints",
        json={
            "sticker_count": 2,
            "page_count": 1,
            "paper": "A4",
            "orientation": "portrait",
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 204
    audit = (
        db.query(AuditLog)
        .filter_by(action="labels.print", module="labels", user_id=librarian.id)
        .one()
    )
    assert audit.entity_type == "label_print"
    assert audit.entity_id is None
    details = audit.details
    assert details["sticker_count"] == 2
    assert details["page_count"] == 1
    assert details["paper"] == "A4"
    assert details["orientation"] == "portrait"
    assert details["department_id"] is not None
    assert "barcode" not in details
    assert "title" not in details
    assert "item_id" not in details


def test_super_admin_print_all_departments_without_active_department(
    auth_client, db
):
    admin = add_user(
        db,
        username="label-admin-all-print",
        email="label-admin-all-print@usant.edu.ph",
        display_name="Label Admin All Print",
        password=PASSWORD,
        role_name="Super Administrator",
        department_code=None,
    )
    _login(auth_client, db, "label-admin-all-print")
    response = auth_client.post(
        "/api/v1/labels/prints",
        json={
            "sticker_count": 1,
            "page_count": 1,
            "paper": "A4",
            "orientation": "portrait",
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 204
    audit = (
        db.query(AuditLog)
        .filter_by(action="labels.print", module="labels", user_id=admin.id)
        .one()
    )
    assert audit.details["department_id"] is None


def test_librarian_print_without_department_is_required(auth_client, db):
    librarian = add_user(
        db,
        username="label-lib-no-dept",
        email="label-lib-no-dept@usant.edu.ph",
        display_name="Label Lib No Dept",
        password=PASSWORD,
        role_name="Librarian",
        department_code="COLLEGE",
    )
    _login(auth_client, db, "label-lib-no-dept")
    session_row = (
        db.query(UserSession).filter(UserSession.user_id == librarian.id).one()
    )
    session_row.active_department_id = None
    db.commit()
    response = auth_client.post(
        "/api/v1/labels/prints",
        json={
            "sticker_count": 1,
            "page_count": 1,
            "paper": "A4",
            "orientation": "portrait",
        },
        headers=csrf_headers(auth_client),
    )
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["code"] == "department_required"
    assert detail["message"] == "Select a department to print labels."