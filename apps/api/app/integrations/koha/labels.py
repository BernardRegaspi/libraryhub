from __future__ import annotations

from typing import Any

from app.integrations.koha.item_normalize import normalize_koha_item
from app.integrations.koha.query import escape_like
from app.services.label_config import LabelConfigError

ITEM_SEARCH_FIELDS = frozenset({"barcode", "call_number", "item_id"})
ITEM_FILTER_FIELDS = frozenset({"item_type"})
ITEM_SORT_FIELDS = frozenset({"call_number"})

_INVALID_QUERY = LabelConfigError(
    422,
    "invalid_query",
    "That search is not available for items.",
)


def _like(field: str, text: str) -> dict:
    return {field: {"-like": f"%{escape_like(text)}%"}}


def _branch_clause(branches: list[str]) -> dict:
    if len(branches) == 1:
        return {"home_library_id": branches[0]}
    return {"-or": [{"home_library_id": branch} for branch in branches]}


def _search_clause(field: str, text: str) -> dict | None:
    if field not in ITEM_SEARCH_FIELDS:
        raise _INVALID_QUERY
    stripped = (text or "").strip()
    if not stripped:
        return None
    if field == "barcode":
        return {
            "-or": [
                _like("barcode", stripped),
                _like("external_id", stripped),
            ],
        }
    if field == "call_number":
        return {
            "-or": [
                _like("itemcallnumber", stripped),
                _like("callnumber", stripped),
                _like("call_number", stripped),
            ],
        }
    try:
        item_id = int(stripped)
    except ValueError:
        raise _INVALID_QUERY from None
    return {"item_id": item_id}


def _filter_clauses(filters: dict[str, Any]) -> list[dict]:
    clauses: list[dict] = []
    for key in filters:
        if key not in ITEM_FILTER_FIELDS:
            raise _INVALID_QUERY
    for key, value in filters.items():
        if key == "item_type":
            clauses.append({"item_type_id": value})
    return clauses


def build_item_query(
    branches: list[str],
    field: str,
    text: str,
    filters: dict[str, Any] | None,
) -> dict:
    clauses: list[dict] = [_branch_clause(branches)]
    search = _search_clause(field, text)
    if search is not None:
        clauses.append(search)
    clauses.extend(_filter_clauses(filters or {}))
    if len(clauses) == 1:
        return clauses[0]
    return {"-and": clauses}


def _publication_year(raw: dict, biblio: dict) -> int | None:
    for source in (biblio, raw):
        for key in ("copyright_date", "publication_year"):
            value = source.get(key)
            if value in (None, ""):
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return None


def _optional_isbn(biblio: dict) -> str | None:
    value = biblio.get("isbn")
    if value in (None, ""):
        return None
    return str(value)


def _location(raw: dict) -> str | None:
    for key in ("location", "permanent_location"):
        value = raw.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def _item_type_label(raw: dict, normalized: dict) -> str | None:
    label = normalized.get("item_type_label")
    if label not in (None, ""):
        return str(label)
    item_type = raw.get("item_type")
    if isinstance(item_type, dict):
        description = item_type.get("description")
        if description not in (None, ""):
            return str(description)
    return None


def normalize_label_item(
    raw: dict,
    departments_by_branch: dict[str, str],
) -> dict[str, Any]:
    normalized = normalize_koha_item(raw)
    biblio = raw.get("biblio") if isinstance(raw.get("biblio"), dict) else {}
    home_library_id = normalized.get("home_library_id")
    branch_key = str(home_library_id) if home_library_id not in (None, "") else None
    collection_code = raw.get("ccode")
    if collection_code in ("",):
        collection_code = None

    return {
        "item_id": normalized.get("item_id"),
        "barcode": normalized.get("barcode"),
        "call_number": normalized.get("call_number"),
        "collection_code": collection_code,
        "title": normalized.get("title"),
        "author": normalized.get("author"),
        "isbn": _optional_isbn(biblio),
        "item_type_id": normalized.get("item_type_id"),
        "item_type_label": _item_type_label(raw, normalized),
        "material": None,
        "location": _location(raw),
        "publication_year": _publication_year(raw, biblio),
        "home_library_id": branch_key,
        "department_name": departments_by_branch.get(branch_key) if branch_key else None,
    }