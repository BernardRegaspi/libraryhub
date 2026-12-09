from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies.session import require_labels_permission
from app.core.config import get_settings
from app.database.session import get_db_session
from app.integrations.koha.client import KohaClient
from app.integrations.koha.exceptions import (
    KohaAuthError,
    KohaConnectionError,
    KohaError,
    KohaResponseError,
    KohaTimeoutError,
)
from app.integrations.koha.labels import (
    ITEM_FILTER_FIELDS,
    ITEM_SEARCH_FIELDS,
    ITEM_SORT_FIELDS,
    build_item_query,
    normalize_label_item,
)
from app.integrations.koha.query import order_by
from app.models.identity import AuditLog, LibraryDepartment, UserSession
from app.models.labels import LabelColorRule
from app.schemas.auth import CurrentUserOut
from app.schemas.labels import ItemsResolveIn, LabelColorRuleIn, LabelPrintIn, LabelTemplateIn
from app.services.auth import AuthError, assert_csrf
from app.services.label_config import (
    LabelConfigError,
    _ALLOWED_ORIENTATION,
    _ALLOWED_PAPER,
    legend_payload,
    replace_rules,
    replace_template,
    template_payload,
)
from app.services.label_items import label_branches

router = APIRouter(prefix="/labels", tags=["labels"])

_SEARCH_QUERY_PARAMS = frozenset({"q", "field", "page", "sort", "direction"})
_INVALID_QUERY = LabelConfigError(
    422,
    "invalid_query",
    "That search is not available for items.",
)

_LABELS_TIMEOUT = HTTPException(
    status_code=504,
    detail={
        "code": "labels_timeout",
        "message": "The catalog took too long to respond. Try again.",
    },
)
_LABELS_UNAVAILABLE = HTTPException(
    status_code=503,
    detail={
        "code": "labels_unavailable",
        "message": "Koha is not responding. Your print queue is still here.",
    },
)


def _koha_client() -> KohaClient:
    return KohaClient(get_settings())


def _validation_error() -> None:
    raise HTTPException(
        status_code=422,
        detail={"code": "validation_error", "message": "That request is not valid."},
    )


def _raise_label_config(exc: LabelConfigError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


def _handle_koha(exc: KohaError) -> None:
    if isinstance(exc, KohaTimeoutError):
        raise _LABELS_TIMEOUT from exc
    if isinstance(exc, (KohaConnectionError, KohaAuthError, KohaResponseError)):
        raise _LABELS_UNAVAILABLE from exc
    raise _LABELS_UNAVAILABLE from exc


def _assert_write_csrf(request: Request, session_row: UserSession) -> None:
    try:
        assert_csrf(
            session_row,
            request.headers.get("X-CSRF-Token"),
            request.cookies.get("libraryhub_csrf"),
        )
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


def _departments_by_branch(db: Session, user: CurrentUserOut) -> dict[str, str]:
    dept_ids = [department.id for department in user.departments]
    if not dept_ids:
        return {}
    rows = (
        db.query(LibraryDepartment)
        .filter(
            LibraryDepartment.id.in_(dept_ids),
            LibraryDepartment.is_active.is_(True),
        )
        .all()
    )
    mapping: dict[str, str] = {}
    for row in rows:
        branch = (row.koha_branchcode or "").strip()
        if branch:
            mapping[branch] = row.name
    return mapping


def _enabled_legend_codes(db: Session) -> list[str]:
    return [
        code
        for (code,) in db.query(LabelColorRule.code)
        .filter(LabelColorRule.enabled.is_(True))
        .all()
    ]


def _label_item_filters(request: Request) -> dict[str, str]:
    allowed = _SEARCH_QUERY_PARAMS | ITEM_FILTER_FIELDS
    for key in request.query_params:
        if key not in allowed:
            raise _INVALID_QUERY
    return {
        key: value
        for key in ITEM_FILTER_FIELDS
        if (value := request.query_params.get(key)) not in (None, "")
    }


def _parse_page(page: str) -> int:
    if not page or any(char < "0" or char > "9" for char in page):
        _validation_error()
    parsed = int(page)
    if parsed < 1:
        _validation_error()
    return parsed


def _resolve_query(branches: list[str], item_ids: list[int]) -> dict[str, Any]:
    if len(branches) == 1:
        branch_clause: dict[str, Any] = {"home_library_id": branches[0]}
    else:
        branch_clause = {"-or": [{"home_library_id": branch} for branch in branches]}
    if len(branches) == 0:
        return {"item_id": {"-in": item_ids}}
    return {"-and": [branch_clause, {"item_id": {"-in": item_ids}}]}


def _sort_items_on_page(
    items: list[dict[str, Any]],
    sort: str,
    direction: str,
) -> None:
    reverse = direction == "desc"

    def sort_key(row: dict[str, Any]) -> tuple:
        value = row.get(sort)
        return (value is None, value or "")

    items.sort(key=sort_key, reverse=reverse)


@router.get("/config")
def labels_config(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_labels_permission("labels.view")),
    ],
    db: Annotated[Session, Depends(get_db_session)],
) -> dict:
    _payload, _session = user
    return {
        "template": template_payload(db),
        "legend": legend_payload(db),
        "fields": {
            "search": sorted(ITEM_SEARCH_FIELDS),
            "filters": sorted(ITEM_FILTER_FIELDS),
            "sort": sorted(ITEM_SORT_FIELDS),
        },
    }


@router.get("/items")
def labels_items(
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_labels_permission("labels.view")),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    q: Annotated[str, Query()] = "",
    field: Annotated[str, Query()] = "barcode",
    page: Annotated[str, Query()] = "1",
    sort: Annotated[str, Query()] = "",
    direction: Annotated[str, Query()] = "asc",
) -> dict:
    payload, _session = user
    parsed_page = _parse_page(page)
    if sort and direction not in {"asc", "desc"}:
        _validation_error()
    try:
        filters = _label_item_filters(request)
    except LabelConfigError as exc:
        _raise_label_config(exc)
    try:
        branches = label_branches(db, payload)
    except LabelConfigError as exc:
        _raise_label_config(exc)
    if not branches:
        return {
            "items": [],
            "page": parsed_page,
            "per_page": 20,
            "total": 0,
            "sorted_on_page": False,
        }
    try:
        query = build_item_query(branches, field, q, filters)
    except LabelConfigError as exc:
        _raise_label_config(exc)

    koha_params: dict[str, Any] = {
        "q": json.dumps(query),
        "_page": parsed_page,
        "_per_page": 20,
    }
    sort_on_page = bool(sort and sort not in ITEM_SORT_FIELDS)
    if sort in ITEM_SORT_FIELDS:
        koha_params["_order_by"] = order_by(sort, direction)

    client = _koha_client()
    branch_names = _departments_by_branch(db, payload)
    legend_codes = _enabled_legend_codes(db)
    try:
        raw_items, total = client.search_items_page(koha_params)
    except KohaError as exc:
        _handle_koha(exc)

    items = [
        normalize_label_item(row, branch_names, legend_codes)
        for row in raw_items
        if row.get("home_library_id") in branches
    ]
    if sort_on_page:
        _sort_items_on_page(items, sort, direction)

    return {
        "items": items,
        "page": parsed_page,
        "per_page": 20,
        "total": total,
        "sorted_on_page": sort_on_page,
    }


@router.post("/items/resolve")
def labels_resolve_items(
    body: ItemsResolveIn,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_labels_permission("labels.view")),
    ],
    db: Annotated[Session, Depends(get_db_session)],
) -> dict:
    payload, _session = user
    try:
        branches = label_branches(db, payload)
    except LabelConfigError as exc:
        _raise_label_config(exc)
    if not branches:
        return {"items": [], "missing_ids": list(body.item_ids)}

    query = _resolve_query(branches, body.item_ids)
    client = _koha_client()
    branch_names = _departments_by_branch(db, payload)
    legend_codes = _enabled_legend_codes(db)
    try:
        raw_items, _total = client.search_items_page(
            {
                "q": json.dumps(query),
                "_page": 1,
                "_per_page": len(body.item_ids),
            },
        )
    except KohaError as exc:
        _handle_koha(exc)

    items = [
        normalize_label_item(row, branch_names, legend_codes)
        for row in raw_items
        if row.get("home_library_id") in branches
    ]
    found_ids = {item["item_id"] for item in items if item.get("item_id") is not None}
    missing_ids = [item_id for item_id in body.item_ids if item_id not in found_ids]
    return {"items": items, "missing_ids": missing_ids}


@router.put("/colors")
def labels_put_colors(
    request: Request,
    body: list[LabelColorRuleIn],
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_labels_permission("labels.manage_colors")),
    ],
    db: Annotated[Session, Depends(get_db_session)],
) -> dict:
    payload, session_row = user
    _assert_write_csrf(request, session_row)
    try:
        legend = replace_rules(db, payload.user.id, [rule.as_dict() for rule in body])
    except LabelConfigError as exc:
        _raise_label_config(exc)
    db.commit()
    return {"legend": legend}


@router.put("/template")
def labels_put_template(
    request: Request,
    body: LabelTemplateIn,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_labels_permission("labels.manage_templates")),
    ],
    db: Annotated[Session, Depends(get_db_session)],
) -> dict:
    payload, session_row = user
    _assert_write_csrf(request, session_row)
    try:
        template = replace_template(db, payload.user.id, body.model_dump())
    except LabelConfigError as exc:
        _raise_label_config(exc)
    db.commit()
    return {"template": template}


@router.post("/prints", status_code=204)
def labels_print(
    request: Request,
    body: LabelPrintIn,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_labels_permission("labels.print")),
    ],
    db: Annotated[Session, Depends(get_db_session)],
) -> Response:
    payload, session_row = user
    _assert_write_csrf(request, session_row)
    if (
        body.sticker_count < 1
        or body.page_count < 1
        or not isinstance(body.sticker_count, int)
        or not isinstance(body.page_count, int)
        or body.paper not in _ALLOWED_PAPER
        or body.orientation not in _ALLOWED_ORIENTATION
    ):
        _validation_error()
    department_id = payload.active_department_id
    if department_id is None and not payload.can_select_all_departments:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "department_required",
                "message": "Select a department to print labels.",
            },
        )
    db.add(
        AuditLog(
            user_id=payload.user.id,
            action="labels.print",
            module="labels",
            entity_type="label_print",
            entity_id=None,
            details={
                "sticker_count": body.sticker_count,
                "page_count": body.page_count,
                "paper": body.paper,
                "orientation": body.orientation,
                "department_id": (
                    str(department_id) if department_id is not None else None
                ),
            },
        ),
    )
    db.commit()
    return Response(status_code=204)