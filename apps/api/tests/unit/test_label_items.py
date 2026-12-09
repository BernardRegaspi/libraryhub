import httpx
import pytest

from app.integrations.koha.client import KohaClient
from app.integrations.koha.labels import build_item_query, normalize_label_item
from app.services.label_config import LabelConfigError


class Settings:
    koha_base_url = "http://koha.test/"
    koha_client_id = "client-id"
    koha_client_secret = "client-secret"
    koha_api_timeout = 15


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