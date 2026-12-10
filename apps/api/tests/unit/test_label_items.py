import uuid

import httpx
import pytest

from app.integrations.koha.client import KohaClient
from app.integrations.koha.labels import (
    build_item_query,
    koha_item_order,
    normalize_label_item,
)
from app.models.identity import LibraryDepartment
from app.schemas.auth import CurrentUserOut, DepartmentBrief, UserOut
from app.services.label_config import LabelConfigError
from app.services.label_items import branch_ids, label_branches


class Settings:
    koha_base_url = "http://koha.test/"
    koha_client_id = "client-id"
    koha_client_secret = "client-secret"
    koha_api_timeout = 15


def _current_user(**overrides) -> CurrentUserOut:
    user_id = overrides.pop("user_id", uuid.uuid4())
    base = {
        "user": UserOut(
            id=user_id,
            username="label-user",
            display_name="Label User",
            email="label-user@test.local",
            initials="LU",
            status="active",
        ),
        "assignments": [],
        "permissions": [],
        "departments": [],
        "active_department_id": None,
        "can_select_all_departments": False,
        "koha_configured": True,
    }
    base.update(overrides)
    return CurrentUserOut(**base)


def _department_brief(department: LibraryDepartment) -> DepartmentBrief:
    return DepartmentBrief(id=department.id, code=department.code, name=department.name)


def test_branch_ids_requires_department_when_not_all_scope(db):
    with pytest.raises(LabelConfigError) as exc_info:
        branch_ids(db, _current_user())
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "department_required"
    assert exc_info.value.message == "Select a department to print labels."


def test_branch_ids_trims_active_department_branch(db):
    department = LibraryDepartment(
        code=f"ucl-{uuid.uuid4().hex[:6]}",
        name="University College Library",
        koha_branchcode=" UCL ",
    )
    db.add(department)
    db.flush()
    user = _current_user(
        active_department_id=department.id,
        departments=[_department_brief(department)],
    )
    assert branch_ids(db, user) == ["UCL"]


@pytest.mark.parametrize(
    ("branchcode", "is_active"),
    [
        (None, True),
        ("   ", True),
        ("UCL", False),
    ],
    ids=["blank", "whitespace", "inactive"],
)
def test_branch_ids_active_department_unusable_returns_empty(
    db,
    branchcode,
    is_active,
):
    department = LibraryDepartment(
        code=f"dep-{uuid.uuid4().hex[:6]}",
        name="Department",
        koha_branchcode=branchcode,
        is_active=is_active,
    )
    db.add(department)
    db.flush()
    user = _current_user(active_department_id=department.id)
    assert branch_ids(db, user) == []


def test_branch_ids_missing_active_department_returns_empty(db):
    user = _current_user(active_department_id=uuid.uuid4())
    assert branch_ids(db, user) == []


def test_label_branches_active_department_unmapped_raises(db):
    department = LibraryDepartment(
        code=f"unmap-{uuid.uuid4().hex[:6]}",
        name="Unmapped",
        koha_branchcode=None,
    )
    db.add(department)
    db.flush()
    user = _current_user(
        active_department_id=department.id,
        departments=[_department_brief(department)],
    )
    with pytest.raises(LabelConfigError) as exc_info:
        label_branches(db, user)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "branch_unmapped"
    assert exc_info.value.message == "This department has no Koha library."


def test_branch_ids_all_departments_returns_accessible_branches(db):
    suffix = uuid.uuid4().hex[:6]
    with_branch = LibraryDepartment(
        code=f"lbl-ucl-{suffix}",
        name="UCL",
        koha_branchcode="UCL",
    )
    blank_branch = LibraryDepartment(
        code=f"lbl-blank-{suffix}",
        name="Blank",
        koha_branchcode=None,
    )
    inactive = LibraryDepartment(
        code=f"lbl-old-{suffix}",
        name="Inactive",
        koha_branchcode="OLD",
        is_active=False,
    )
    trimmed = LibraryDepartment(
        code=f"lbl-gl-{suffix}",
        name="Grad",
        koha_branchcode=" GL ",
    )
    not_on_user_list = LibraryDepartment(
        code=f"lbl-other-{suffix}",
        name="Other",
        koha_branchcode="OTHER",
    )
    for row in (with_branch, blank_branch, inactive, trimmed, not_on_user_list):
        db.add(row)
    db.flush()
    user = _current_user(
        can_select_all_departments=True,
        departments=[
            _department_brief(with_branch),
            _department_brief(blank_branch),
            _department_brief(inactive),
            _department_brief(trimmed),
        ],
    )
    assert set(branch_ids(db, user)) == {"UCL", "GL"}


def test_branch_query_uses_one_or():
    query = build_item_query(["UCL", "GL"], "barcode", "", {})
    assert query["-or"] == [
        {"home_library_id": "UCL"},
        {"home_library_id": "GL"},
    ]


def test_single_branch_query_is_not_wrapped():
    query = build_item_query(["UCL"], "barcode", "", {})
    assert query == {"home_library_id": "UCL"}


def test_unknown_filter_is_rejected():
    with pytest.raises(LabelConfigError) as exc_info:
        build_item_query(["UCL"], "title", "Ada", {"ccode": "CIR"})
    assert exc_info.value.code == "invalid_query"


def test_collection_filter_matches_code_or_call_prefix():
    query = build_item_query(["UCL"], "title", "", {"collection": "CIR"})
    assert query["-and"][1]["-or"] == [
        {"collection_code": "CIR"},
        {"ccode": "CIR"},
        {"itemcallnumber": {"-like": "CIR %"}},
        {"callnumber": {"-like": "CIR %"}},
    ]


def test_call_number_sort_uses_itemcallnumber():
    assert koha_item_order("call_number", "asc") == "itemcallnumber"
    assert koha_item_order("call_number", "desc") == "-itemcallnumber"


def test_call_number_search_uses_queryable_columns():
    query = build_item_query(["UCL"], "call_number", "FIL", {})
    assert query["-and"][1]["-or"] == [
        {"itemcallnumber": {"-like": "%FIL%"}},
        {"callnumber": {"-like": "%FIL%"}},
    ]


def test_normalize_collection_code_without_ccode():
    raw = {
        "item_id": 10,
        "collection_code": "CIR",
        "itemcallnumber": "CIR 100",
        "home_library_id": "UCL",
    }
    row = normalize_label_item(raw, {})
    assert row["collection_code"] == "CIR"


def test_normalize_maps_collection_description_through_call_prefix():
    raw = {
        "item_id": 11,
        "collection_code": "Circulation",
        "itemcallnumber": "CIR 823 B223 2024",
        "home_library_id": "UCL",
    }
    row = normalize_label_item(raw, {}, legend_codes=["FIL", "cir"])
    assert row["collection_code"] == "cir"


def test_normalize_keeps_description_when_prefix_is_not_in_legend():
    raw = {
        "item_id": 12,
        "collection_code": "Undergraduate",
        "itemcallnumber": "UTH 100 A1 2020",
        "home_library_id": "UCL",
    }
    row = normalize_label_item(raw, {}, legend_codes=["CIR"])
    assert row["collection_code"] == "Undergraduate"


def test_normalize_uses_itemcallnumber_and_biblio():
    raw = {
        "item_id": 9,
        "external_id": "COL-1",
        "itemcallnumber": "CIR 570.72 R165 2025",
        "home_library_id": "UCL",
        "item_type_id": "BK",
        "biblio": {
            "title": "Research Methods",
            "author": "Ramos",
            "copyright_date": 2025,
        },
    }
    row = normalize_label_item(raw, {})
    assert row["call_number"] == "CIR 570.72 R165 2025"
    assert row["barcode"] == "COL-1"
    assert row["title"] == "Research Methods"
    assert row["publication_year"] == 2025
    assert row["collection_code"] is None


def test_search_items_page_reads_total():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token"):
            return httpx.Response(
                200,
                json={"access_token": "staff-token", "expires_in": 3600},
            )
        if request.url.path.endswith("/items") and request.method == "GET":
            return httpx.Response(
                200,
                json=[{"item_id": 1, "barcode": "B-1"}],
                headers={"X-Total-Count": "12"},
            )
        raise AssertionError(f"unexpected {request.method} {request.url.path}")

    client = KohaClient(Settings(), transport=httpx.MockTransport(handler))
    items, total = client.search_items_page({"_page": 1, "_per_page": 10})
    assert len(items) == 1
    assert total == 12