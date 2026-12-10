from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.integrations.koha.item_normalize import normalize_koha_item
from app.integrations.koha.query import escape_like, order_by
from app.services.label_config import LabelConfigError

ITEM_SEARCH_FIELDS = frozenset({"barcode", "call_number", "item_id", "title", "author"})
ITEM_FILTER_FIELDS = frozenset(
    {"item_type", "location", "material", "publication_year", "collection"}
)
ITEM_SORT_FIELDS = frozenset({"call_number"})

RECORDED_KOHA_KEYS = (
    "abstract",
    "acquisition_date",
    "acquisition_source",
    "age_restriction",
    "author",
    "barcode",
    "biblio",
    "biblio_id",
    "bookable",
    "call_number",
    "call_number_sort",
    "call_number_source",
    "callnumber",
    "checked_out_date",
    "checkouts_count",
    "cn_class",
    "cn_item",
    "cn_sort",
    "cn_source",
    "cn_suffix",
    "coded_location_qualifier",
    "collection_code",
    "collection_issn",
    "collection_title",
    "collection_volume",
    "copy_number",
    "copyright_date",
    "creation_date",
    "damaged_date",
    "damaged_status",
    "ean",
    "edition_statement",
    "effective_bookable",
    "effective_item_type_id",
    "effective_not_for_loan_status",
    "exclude_from_local_holds_priority",
    "extended_subfields",
    "external_id",
    "framework_id",
    "holding_library_id",
    "holds_count",
    "home_library_id",
    "illustrations",
    "internal_notes",
    "inventory_number",
    "isbn",
    "issn",
    "item_id",
    "item_type",
    "item_type_id",
    "itemcallnumber",
    "last_checkout_date",
    "last_seen_date",
    "lc_control_number",
    "localuse",
    "location",
    "lost_date",
    "lost_status",
    "material_size",
    "materials_notes",
    "medium",
    "new_status",
    "not_for_loan_status",
    "notes",
    "number",
    "opac_suppressed",
    "pages",
    "part_name",
    "part_number",
    "permanent_location",
    "public_notes",
    "publication_place",
    "publication_year",
    "publisher",
    "purchase_price",
    "renewals_count",
    "replacement_price",
    "replacement_price_date",
    "restricted_status",
    "serial",
    "serial_issue_number",
    "serial_total_issues",
    "series_title",
    "shelving_control_number",
    "subtitle",
    "timestamp",
    "title",
    "uniform_title",
    "uri",
    "url",
    "volume",
    "volume_date",
    "volume_description",
    "withdrawn",
    "withdrawn_date",
)

RECORDED_ITEM_KEYS = (
    "author",
    "barcode",
    "call_number",
    "callnumber",
    "collection_code",
    "external_id",
    "home_library_id",
    "isbn",
    "item_id",
    "item_type",
    "item_type_id",
    "itemcallnumber",
    "location",
    "material",
    "permanent_location",
    "publication_year",
    "title",
)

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
            ],
        }
    if field in {"title", "author"}:
        return _like(field, stripped)
    if field == "item_id":
        try:
            item_id = int(stripped)
        except ValueError:
            raise _INVALID_QUERY from None
        return {"item_id": item_id}
    raise _INVALID_QUERY


def _filter_clauses(filters: dict[str, Any]) -> list[dict]:
    clauses: list[dict] = []
    for key in filters:
        if key not in ITEM_FILTER_FIELDS:
            raise _INVALID_QUERY
    for key, value in filters.items():
        if key == "item_type":
            clauses.append({"item_type_id": value})
        elif key == "location":
            clauses.append({"location": value})
        elif key == "material":
            clauses.append({"materials_notes": value})
        elif key == "publication_year":
            try:
                year = int(value)
            except (TypeError, ValueError):
                raise _INVALID_QUERY from None
            clauses.append({"copyright_date": year})
        elif key == "collection":
            stripped = str(value).strip()
            if not stripped:
                continue
            like = f"{escape_like(stripped)} %"
            clauses.append(
                {
                    "-or": [
                        {"collection_code": stripped},
                        {"ccode": stripped},
                        {"itemcallnumber": {"-like": like}},
                        {"callnumber": {"-like": like}},
                    ],
                },
            )
    return clauses


def koha_item_order(sort: str, direction: str) -> str:
    column = "itemcallnumber" if sort == "call_number" else sort
    return order_by(column, direction)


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


def _text_or_none(value: Any) -> str | None:
    if value in (None, ""):
        return None
    text = str(value).strip()
    return text or None


def _legend_code(value: str | None, by_fold: dict[str, str]) -> str | None:
    if not value:
        return None
    return by_fold.get(value.casefold())


def normalize_label_item(
    raw: dict,
    departments_by_branch: dict[str, str],
    legend_codes: Iterable[str] | None = None,
) -> dict[str, Any]:
    normalized = normalize_koha_item(raw)
    biblio = raw.get("biblio") if isinstance(raw.get("biblio"), dict) else {}
    home_library_id = normalized.get("home_library_id")
    branch_key = str(home_library_id) if home_library_id not in (None, "") else None
    collection_code = _text_or_none(raw.get("collection_code"))
    if collection_code is None:
        collection_code = _text_or_none(raw.get("ccode"))
    if legend_codes is not None:
        by_fold = {
            code.strip().casefold(): code.strip()
            for code in legend_codes
            if code and code.strip()
        }
        matched = _legend_code(collection_code, by_fold)
        if matched is None:
            call_number = _text_or_none(normalized.get("call_number"))
            first = call_number.split()[0] if call_number else None
            matched = _legend_code(first, by_fold)
        if matched is not None:
            collection_code = matched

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