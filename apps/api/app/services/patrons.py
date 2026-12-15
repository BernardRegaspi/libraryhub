from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.integrations.koha.exceptions import (
    KohaError,
    KohaNotFound,
    KohaRequestError,
    KohaTimeoutError,
)
from app.integrations.koha.patron_query import build_patron_query, patron_order_by
from app.models.academic import (
    AcademicDepartment,
    AcademicGradeLevel,
    AcademicLevel,
    AcademicProgram,
    AcademicProgramYear,
    AcademicStrand,
)
from app.models.identity import AuditLog
from app.schemas.patrons import PatronSearchParams, PatronWrite
from app.services.academic_catalog import AcademicError
from app.services.patron_academics import (
    matching_patron_ids,
    overlay_for_patron,
    overlays_for_patrons,
    save_overlay,
)

_DIRECTORY_FIELDS = (
    "patron_id",
    "firstname",
    "surname",
    "preferred_name",
    "cardnumber",
    "category_id",
    "library_id",
    "expiry_date",
    "expired",
    "restricted",
    "patron_card_lost",
)

_COUNT_FIELDS = ("checkouts_count", "overdues_count")


class PatronError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: list[dict] | None = None,
        patron_id: int | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields
        self.patron_id = patron_id
        super().__init__(message)


_SORTS = frozenset({"surname", "firstname", "cardnumber", "category_id", "expiry_date"})
_STATUSES = frozenset({"active", "expired", "restricted"})
_INVALID = PatronError(422, "invalid_search", "That search is not valid.")
_UNAVAILABLE = PatronError(
    503,
    "patrons_unavailable",
    "Patron records are unavailable. Try again.",
)
_TIMEOUT = PatronError(
    504,
    "patrons_timeout",
    "Patron records took too long to respond. Try again.",
)
_NOT_FOUND = PatronError(404, "not_found", "That patron was not found.")
_PERMISSION_DENIED = PatronError(
    403,
    "permission_denied",
    "You do not have access to patron records.",
)

_WRITE_ALLOWLIST = (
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
)
_WRITE_ALLOWLIST_SET = frozenset(_WRITE_ALLOWLIST)
_SENSITIVE_WRITE_KEYS = frozenset(
    {
        "date_of_birth",
        "address",
        "address2",
        "city",
        "state",
        "postal_code",
        "country",
        "staff_notes",
    }
)
_LEN_255 = frozenset(
    {
        "surname",
        "firstname",
        "preferred_name",
        "cardnumber",
        "userid",
        "email",
        "library_id",
        "category_id",
        "address",
        "address2",
        "city",
        "state",
        "postal_code",
        "country",
    }
)
_LEN_64 = frozenset({"phone", "mobile"})
_DATE_FIELDS = frozenset({"expiry_date", "date_of_birth"})

def _lookup_name(key: Any, mapping: dict[str, str]) -> str | None:
    if key is None or key == "":
        return None
    return mapping.get(str(key))


def directory_item(
    row: dict,
    categories: dict[str, str],
    libraries: dict[str, str],
) -> dict:
    item = {field: row.get(field) for field in _DIRECTORY_FIELDS}
    item["category_name"] = _lookup_name(row.get("category_id"), categories)
    item["library_name"] = _lookup_name(row.get("library_id"), libraries)
    for field in _COUNT_FIELDS:
        item[field] = row.get(field, None)
    return item


def detail_item(
    row: dict,
    categories: dict[str, str],
    libraries: dict[str, str],
    *,
    sensitive: bool,
) -> dict:
    item = directory_item(row, categories, libraries)
    item["userid"] = row.get("userid")
    item["email"] = row.get("email")
    item["phone"] = row.get("phone")
    item["mobile"] = row.get("mobile")
    item["date_enrolled"] = row.get("date_enrolled")
    if sensitive:
        for field in (
            "date_of_birth",
            "address",
            "address2",
            "city",
            "state",
            "postal_code",
            "country",
            "staff_notes",
        ):
            item[field] = row.get(field)
    return item


def is_overdue(
    due_date: str | None,
    checkin_date: str | None,
    today: date,
) -> bool:
    if not due_date or checkin_date:
        return False
    try:
        due = date.fromisoformat(due_date[:10])
    except ValueError:
        return False
    return due < today


def _checkout_title(row: dict) -> Any:
    item = row.get("item")
    if isinstance(item, dict):
        biblio = item.get("biblio")
        if isinstance(biblio, dict) and "title" in biblio:
            return biblio.get("title")
    biblio = row.get("biblio")
    if isinstance(biblio, dict) and "title" in biblio:
        return biblio.get("title")
    return None


def checkout_item(row: dict, *, include_barcode: bool, today: date) -> dict:
    item: dict[str, Any] = {
        "checkout_id": row.get("checkout_id"),
        "item_id": row.get("item_id"),
        "title": _checkout_title(row),
        "checkout_date": row.get("checkout_date"),
        "due_date": row.get("due_date"),
        "renewals_count": row.get("renewals_count"),
        "overdue": is_overdue(row.get("due_date"), row.get("checkin_date"), today),
    }
    if include_barcode and "external_id" in row:
        item["external_id"] = row["external_id"]
    return item


def _hold_title(row: dict) -> Any:
    biblio = row.get("biblio")
    if isinstance(biblio, dict) and "title" in biblio:
        return biblio.get("title")
    return None


def hold_item(row: dict, libraries: dict[str, str]) -> dict:
    pickup_library_id = row.get("pickup_library_id")
    return {
        "hold_id": row.get("hold_id"),
        "status": row.get("status"),
        "hold_date": row.get("hold_date"),
        "waiting_date": row.get("waiting_date"),
        "expiration_date": row.get("expiration_date"),
        "pickup_library_id": pickup_library_id,
        "pickup_library_name": _lookup_name(pickup_library_id, libraries),
        "biblio_id": row.get("biblio_id"),
        "title": _hold_title(row),
    }


def patron_checkouts(
    client,
    patron_id: int,
    *,
    include_barcode: bool,
    today: date,
) -> dict:
    try:
        rows = client.list_checkouts(patron_id)
    except KohaError:
        return {"status": "unavailable"}
    items = [
        checkout_item(row, include_barcode=include_barcode, today=today) for row in rows
    ]
    return {"status": "ok", "items": items}


def patron_holds(client, patron_id: int) -> dict:
    try:
        rows = client.list_holds(patron_id)
    except KohaError:
        return {"status": "unavailable"}
    try:
        libraries = client.library_names()
    except KohaError:
        libraries = {}
    items = [hold_item(row, libraries) for row in rows]
    return {"status": "ok", "items": items}


def _optional_text(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    return value


def _has_academic_filter(params: PatronSearchParams) -> bool:
    return any(
        _optional_text(getattr(params, name)) is not None
        for name in (
            "academic_level",
            "academic_department",
            "program_code",
            "year_or_grade",
            "strand",
        )
    )


def _validate_academic_search_catalog(db: Session, params: PatronSearchParams) -> None:
    if params.academic_level is not None:
        exists = (
            db.query(AcademicLevel.id)
            .filter_by(code=params.academic_level)
            .limit(1)
            .count()
        )
        if not exists:
            raise _INVALID
    if params.academic_department is not None:
        exists = (
            db.query(AcademicDepartment.id)
            .filter_by(code=params.academic_department)
            .limit(1)
            .count()
        )
        if not exists:
            raise _INVALID
    if params.program_code is not None:
        program = (
            db.query(AcademicProgram)
            .filter_by(code=params.program_code)
            .one_or_none()
        )
        if program is None:
            raise _INVALID
    else:
        program = None
    if params.strand is not None:
        exists = (
            db.query(AcademicStrand.id).filter_by(code=params.strand).limit(1).count()
        )
        if not exists:
            raise _INVALID
    if params.year_or_grade is not None:
        yg = params.year_or_grade
        if yg.isdigit():
            year_level = int(yg)
            if program is not None:
                exists = (
                    db.query(AcademicProgramYear.id)
                    .filter_by(program_id=program.id, year_level=year_level)
                    .limit(1)
                    .count()
                )
            else:
                exists = (
                    db.query(AcademicProgramYear.id)
                    .filter_by(year_level=year_level)
                    .limit(1)
                    .count()
                )
            if not exists:
                raise _INVALID
        else:
            exists = (
                db.query(AcademicGradeLevel.id)
                .filter_by(code=yg)
                .limit(1)
                .count()
            )
            if not exists:
                raise _INVALID


def validate_search(params: PatronSearchParams) -> None:
    for ch in params.q:
        if ord(ch) < 32 or ord(ch) == 127:
            raise _INVALID
    q = params.q.strip()
    params.q = q
    if q and len(q) > 80:
        raise _INVALID
    if not (1 <= params.page <= 10000):
        raise _INVALID
    if not (1 <= params.per_page <= 50):
        raise _INVALID
    if params.sort not in _SORTS:
        raise _INVALID
    if params.direction not in ("asc", "desc"):
        raise _INVALID
    status = params.status
    if status is not None and status != "" and status not in _STATUSES:
        raise _INVALID
    if status == "":
        params.status = None
    params.academic_level = _optional_text(params.academic_level)
    params.academic_department = _optional_text(params.academic_department)
    params.program_code = _optional_text(params.program_code)
    params.year_or_grade = _optional_text(params.year_or_grade)
    params.strand = _optional_text(params.strand)


def _parse_total(headers) -> int | None:
    for key in ("X-Total-Count", "x-total-count"):
        raw = headers.get(key)
        if raw is None:
            continue
        digits = "".join(ch for ch in str(raw) if ch.isdigit())
        if digits:
            return int(digits)
    return None


def _has_next(total: int | None, page: int, per_page: int, result_count: int) -> bool:
    if total is not None:
        return page * per_page < total
    return result_count == per_page


def _category_map(client) -> dict[str, str] | None:
    try:
        rows = client.list_patron_categories()
    except KohaError:
        return None
    mapping: dict[str, str] = {}
    for row in rows:
        cat_id = row.get("patron_category_id")
        name = row.get("name")
        if cat_id is not None and name is not None:
            mapping[str(cat_id)] = str(name)
    return mapping


def _library_map(client) -> dict[str, str] | None:
    try:
        return client.library_names()
    except KohaError:
        return None


def _load_label_maps(
    client,
    params: PatronSearchParams,
) -> tuple[dict[str, str], dict[str, str]]:
    categories = _category_map(client)
    libraries = _library_map(client)
    if params.category_id is not None:
        if categories is None:
            raise _UNAVAILABLE
        if params.category_id not in categories:
            raise _INVALID
    if params.library_id is not None:
        if libraries is None:
            raise _UNAVAILABLE
        if params.library_id not in libraries:
            raise _INVALID
    return categories or {}, libraries or {}


def _manila_today() -> str:
    return datetime.now(ZoneInfo("Asia/Manila")).date().isoformat()


def _like_field_match(row: dict, field: str, pattern: str) -> bool:
    value = row.get(field)
    if value is None:
        return False
    text = str(value)
    if not pattern.startswith("%") or not pattern.endswith("%"):
        return text == pattern
    inner = pattern[1:-1]
    inner = inner.replace("\\%", "%").replace("\\_", "_").replace("\\\\", "\\")
    return inner.casefold() in text.casefold()


def _iso_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _row_matches_patron_query(row: dict, clause: dict, today: str) -> bool:
    if "-or" in clause:
        return any(_row_matches_patron_query(row, part, today) for part in clause["-or"])
    if "-and" in clause:
        return all(_row_matches_patron_query(row, part, today) for part in clause["-and"])
    for field, spec in clause.items():
        if field.startswith("-"):
            continue
        if isinstance(spec, dict):
            if "-like" in spec:
                if not _like_field_match(row, field, spec["-like"]):
                    return False
            elif ">=" in spec:
                row_date = _iso_date(row.get(field))
                limit = _iso_date(spec[">="])
                if limit is None:
                    if row_date is not None:
                        return False
                elif row_date is None or row_date < limit:
                    return False
            elif "<" in spec:
                row_date = _iso_date(row.get(field))
                limit = _iso_date(spec["<"])
                if limit is None:
                    return row_date is not None
                elif row_date is None or row_date >= limit:
                    return False
            continue
        row_value = row.get(field)
        if spec is None:
            if row_value is not None and row_value != "":
                return False
        elif str(row_value) != str(spec):
            return False
    return True


def _attach_academics(db: Session, items: list[dict]) -> None:
    patron_ids = [int(item["patron_id"]) for item in items if item.get("patron_id") is not None]
    overlays = overlays_for_patrons(db, patron_ids)
    for item in items:
        patron_id = item.get("patron_id")
        item["academic"] = overlays.get(int(patron_id)) if patron_id is not None else None


def _year_or_grade_filter(
    year_or_grade: str | None,
) -> int | str | None:
    if year_or_grade is None:
        return None
    if year_or_grade.isdigit():
        return int(year_or_grade)
    return year_or_grade


_ACADEMIC_DIRECT_LIMIT = 200
_ACADEMIC_COUNT_CHUNK = 200
_ACADEMIC_SCAN_PAGE = 200


def _patron_id_query(patron_ids: list[int]) -> dict:
    if len(patron_ids) == 1:
        return {"patron_id": patron_ids[0]}
    return {"-or": [{"patron_id": patron_id} for patron_id in patron_ids]}


def _academic_match_ids(db: Session, params: PatronSearchParams) -> list[int]:
    _validate_academic_search_catalog(db, params)
    return matching_patron_ids(
        db,
        academic_level=params.academic_level,
        academic_department=params.academic_department,
        program_code=params.program_code,
        year_or_grade=_year_or_grade_filter(params.year_or_grade),
        strand=params.strand,
    )


def _academic_id_set_query(patron_ids: list[int], directory_query: dict | None) -> dict:
    id_query = _patron_id_query(patron_ids)
    if directory_query is None:
        return id_query
    return {"-and": [id_query, directory_query]}


def _academic_directory_query(
    params: PatronSearchParams,
    *,
    category_id: str | None = None,
) -> dict | None:
    return build_patron_query(
        params.q,
        category_id=params.category_id if category_id is None else category_id,
        library_id=params.library_id,
        status=params.status,
        today=_manila_today(),
    )


def _list_academic_id_set(
    client,
    patron_ids: list[int],
    params: PatronSearchParams,
    *,
    page: int,
    per_page: int,
    category_id: str | None = None,
) -> tuple[list[dict], int | None]:
    if not patron_ids:
        return [], 0
    koha_params: dict[str, str] = {
        "q": json.dumps(
            _academic_id_set_query(
                patron_ids,
                _academic_directory_query(params, category_id=category_id),
            )
        ),
        "_page": str(page),
        "_per_page": str(per_page),
        "_order_by": patron_order_by(params.sort, params.direction),
    }
    try:
        rows, headers = client.list_patrons(koha_params)
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    return rows, _parse_total(headers)


def _academic_filtered_total(
    client,
    patron_ids: list[int],
    params: PatronSearchParams,
    *,
    category_id: str | None = None,
) -> int | None:
    if not patron_ids:
        return 0
    if len(patron_ids) <= _ACADEMIC_DIRECT_LIMIT:
        _rows, total = _list_academic_id_set(
            client,
            patron_ids,
            params,
            page=1,
            per_page=1,
            category_id=category_id,
        )
        return total
    total = 0
    for start in range(0, len(patron_ids), _ACADEMIC_COUNT_CHUNK):
        chunk = patron_ids[start : start + _ACADEMIC_COUNT_CHUNK]
        _rows, chunk_total = _list_academic_id_set(
            client,
            chunk,
            params,
            page=1,
            per_page=1,
            category_id=category_id,
        )
        if chunk_total is None:
            return None
        total += chunk_total
    return total


def _flip_patron_order(order_by: str) -> str:
    if order_by.startswith("-"):
        return order_by[1:]
    return f"-{order_by}"


def _scan_academic_matches(
    client,
    patron_ids: list[int],
    params: PatronSearchParams,
    *,
    needed: int,
    order_by: str,
) -> list[dict]:
    if needed <= 0:
        return []
    wanted = set(patron_ids)
    directory_query = _academic_directory_query(params)
    matched: list[dict] = []
    page = 1
    while len(matched) < needed:
        koha_params: dict[str, str] = {
            "_page": str(page),
            "_per_page": str(_ACADEMIC_SCAN_PAGE),
            "_order_by": order_by,
        }
        if directory_query is not None:
            koha_params["q"] = json.dumps(directory_query)
        try:
            rows, _headers = client.list_patrons(koha_params)
        except KohaTimeoutError as exc:
            raise _TIMEOUT from exc
        except KohaError as exc:
            raise _UNAVAILABLE from exc
        for row in rows:
            patron_id = row.get("patron_id")
            if patron_id is None:
                continue
            if int(patron_id) in wanted:
                matched.append(row)
                if len(matched) >= needed:
                    break
        if len(rows) < _ACADEMIC_SCAN_PAGE:
            break
        page += 1
    return matched


def _academic_directory_page(
    client,
    db: Session,
    params: PatronSearchParams,
) -> tuple[list[dict], int | None]:
    patron_ids = _academic_match_ids(db, params)
    if not patron_ids:
        return [], 0
    if len(patron_ids) <= _ACADEMIC_DIRECT_LIMIT:
        return _list_academic_id_set(
            client,
            patron_ids,
            params,
            page=params.page,
            per_page=params.per_page,
        )
    total = _academic_filtered_total(client, patron_ids, params)
    order_by = patron_order_by(params.sort, params.direction)
    page_start = (params.page - 1) * params.per_page
    if total is not None and page_start >= total:
        return [], total
    scan_from_end = (
        total is not None and params.page * params.per_page > (total / 2)
    )
    if scan_from_end and total is not None:
        needed = total - page_start
        matched = _scan_academic_matches(
            client,
            patron_ids,
            params,
            needed=needed,
            order_by=_flip_patron_order(order_by),
        )
        matched.reverse()
        return matched[: params.per_page], total
    matched = _scan_academic_matches(
        client,
        patron_ids,
        params,
        needed=params.page * params.per_page,
        order_by=order_by,
    )
    return matched[page_start : page_start + params.per_page], total


def _raise_academic_error(exc: AcademicError, *, patron_id: int) -> None:
    raise PatronError(
        exc.status_code,
        exc.code,
        exc.message,
        patron_id=patron_id,
    ) from exc


def _commit_overlay_after_koha(
    db: Session,
    *,
    patron_id: int,
    cardnumber: str | None,
    academic,
    user_id,
    item: dict,
) -> None:
    if academic is None:
        item["academic"] = overlay_for_patron(db, patron_id)
        return
    if _is_blank(cardnumber):
        db.commit()
        raise PatronError(
            422,
            "invalid_academic",
            "That academic selection is not valid.",
            patron_id=patron_id,
        )
    try:
        item["academic"] = save_overlay(
            db,
            patron_id=patron_id,
            student_number=str(cardnumber),
            payload=academic,
            user_id=user_id,
        )
    except AcademicError as exc:
        db.commit()
        _raise_academic_error(exc, patron_id=patron_id)


def _patron_total(client, query: dict | None) -> int | None:
    koha_params: dict[str, str] = {
        "_page": "1",
        "_per_page": "1",
        "_order_by": "surname",
    }
    if query is not None:
        koha_params["q"] = json.dumps(query)
    _rows, headers = client.list_patrons(koha_params)
    return _parse_total(headers)


def _category_role(name: str) -> str | None:
    folded = name.casefold()
    if "student" in folded:
        return "student"
    if "faculty" in folded or "staff" in folded or "teacher" in folded:
        return "faculty_staff"
    return None


def _sum_category_role(
    client,
    params: PatronSearchParams,
    today: str,
    roles: dict[str, str],
    role: str,
) -> int | None:
    total = 0
    matched = False
    for category_id, category_role in roles.items():
        if category_role != role:
            continue
        matched = True
        query = build_patron_query(
            params.q,
            category_id=category_id,
            library_id=params.library_id,
            status=params.status,
            today=today,
        )
        try:
            count = _patron_total(client, query)
        except KohaError:
            return None
        if count is None:
            return None
        total += count
    if not matched:
        return 0
    return total


def patron_summary(client, params: PatronSearchParams, db: Session) -> dict:
    validate_search(params)
    if _has_academic_filter(params):
        patron_ids = _academic_match_ids(db, params)
        total = _academic_filtered_total(client, patron_ids, params)
        students: int | None = None
        faculty_staff: int | None = None
        try:
            categories = client.list_patron_categories()
        except KohaError:
            categories = None
        if categories is not None and total is not None:
            roles = {
                str(row["patron_category_id"]): role
                for row in categories
                if row.get("patron_category_id") is not None
                and isinstance(row.get("name"), str)
                and (role := _category_role(row["name"])) is not None
            }
            if params.category_id:
                selected = roles.get(params.category_id)
                students = total if selected == "student" else 0
                faculty_staff = total if selected == "faculty_staff" else 0
            else:
                students = 0
                faculty_staff = 0
                for category_id, role in roles.items():
                    if role not in ("student", "faculty_staff"):
                        continue
                    count = _academic_filtered_total(
                        client,
                        patron_ids,
                        params,
                        category_id=category_id,
                    )
                    if count is None:
                        students = None
                        faculty_staff = None
                        break
                    if role == "student":
                        students += count
                    else:
                        faculty_staff += count
        return {
            "total": total,
            "students": students,
            "faculty_staff": faculty_staff,
            "outstanding_fines": None,
        }
    today = _manila_today()
    query = build_patron_query(
        params.q,
        category_id=params.category_id,
        library_id=params.library_id,
        status=params.status,
        today=today,
    )
    try:
        total = _patron_total(client, query)
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    students: int | None = None
    faculty_staff: int | None = None
    try:
        categories = client.list_patron_categories()
    except KohaError:
        categories = None
    if total is not None and categories is not None:
        roles = {
            str(row["patron_category_id"]): role
            for row in categories
            if row.get("patron_category_id") is not None
            and isinstance(row.get("name"), str)
            and (role := _category_role(row["name"])) is not None
        }
        if params.category_id:
            selected = roles.get(params.category_id)
            students = total if selected == "student" else 0
            faculty_staff = total if selected == "faculty_staff" else 0
        else:
            students = _sum_category_role(client, params, today, roles, "student")
            faculty_staff = _sum_category_role(
                client, params, today, roles, "faculty_staff"
            )
    return {
        "total": total,
        "students": students,
        "faculty_staff": faculty_staff,
        "outstanding_fines": None,
    }


def patron_balance(client, patron_id: int) -> dict:
    try:
        balance = client.get_patron_balance(patron_id)
    except KohaError:
        return {"status": "unavailable"}
    if isinstance(balance, str):
        try:
            balance = float(balance)
        except ValueError:
            return {"status": "unavailable"}
    if isinstance(balance, bool) or not isinstance(balance, (int, float)):
        return {"status": "unavailable"}
    return {"status": "ok", "balance": balance}


def search_patrons(client, params: PatronSearchParams, db: Session) -> dict:
    validate_search(params)
    categories, libraries = _load_label_maps(client, params)
    if _has_academic_filter(params):
        page_rows, total = _academic_directory_page(client, db, params)
        items = [directory_item(row, categories, libraries) for row in page_rows]
        _attach_academics(db, items)
        return {
            "query": params.q,
            "page": params.page,
            "per_page": params.per_page,
            "total": total,
            "sort": params.sort,
            "direction": params.direction,
            "category_id": params.category_id,
            "library_id": params.library_id,
            "status": params.status,
            "has_next": _has_next(total, params.page, params.per_page, len(page_rows)),
            "items": items,
        }
    query = build_patron_query(
        params.q,
        category_id=params.category_id,
        library_id=params.library_id,
        status=params.status,
        today=_manila_today(),
    )
    koha_params: dict[str, str] = {
        "_page": str(params.page),
        "_per_page": str(params.per_page),
        "_order_by": patron_order_by(params.sort, params.direction),
    }
    if query is not None:
        koha_params["q"] = json.dumps(query)
    try:
        rows, headers = client.list_patrons(koha_params)
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    total = _parse_total(headers)
    items = [directory_item(row, categories, libraries) for row in rows]
    _attach_academics(db, items)
    return {
        "query": params.q,
        "page": params.page,
        "per_page": params.per_page,
        "total": total,
        "sort": params.sort,
        "direction": params.direction,
        "category_id": params.category_id,
        "library_id": params.library_id,
        "status": params.status,
        "has_next": _has_next(total, params.page, params.per_page, len(rows)),
        "items": items,
    }


def patron_options(client) -> dict:
    categories: list[dict] | None
    try:
        rows = client.list_patron_categories()
        categories = [
            {
                "patron_category_id": row["patron_category_id"],
                "name": row["name"],
            }
            for row in rows
            if row.get("patron_category_id") is not None and row.get("name") is not None
        ]
    except KohaError:
        categories = None
    libraries: list[dict] | None
    try:
        names = client.library_names()
        libraries = [{"id": lib_id, "name": name} for lib_id, name in names.items()]
    except KohaError:
        libraries = None
    return {"categories": categories, "libraries": libraries}


def get_patron_detail(
    db: Session,
    client,
    patron_id: int,
    *,
    user_id,
    sensitive: bool,
) -> dict:
    try:
        row = client.get_patron(patron_id)
    except KohaNotFound as exc:
        raise _NOT_FOUND from exc
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    categories = _category_map(client) or {}
    libraries = _library_map(client) or {}
    item = detail_item(row, categories, libraries, sensitive=sensitive)
    db.add(
        AuditLog(
            user_id=user_id,
            action="patrons.detail",
            module="patrons",
            entity_type="patron",
            entity_id=str(patron_id),
            details={"sensitive": sensitive},
        )
    )
    item["academic"] = overlay_for_patron(db, patron_id)
    db.commit()
    return item


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _assert_sensitive_write(payload: PatronWrite, sensitive: bool, *, update: bool) -> None:
    if sensitive:
        return
    data = payload.model_dump(
        exclude_unset=update,
        exclude={"confirm_duplicate"},
    )
    for key in _SENSITIVE_WRITE_KEYS:
        if data.get(key) is not None:
            raise _PERMISSION_DENIED


def _validation_failure(fields: list[dict]) -> None:
    raise PatronError(
        422,
        "validation_error",
        "That patron record is not valid.",
        fields=fields,
    )


def _validate_write(
    payload: PatronWrite,
    *,
    is_create: bool,
    categories: dict[str, str],
    libraries: dict[str, str],
) -> None:
    data = payload.model_dump(exclude_unset=not is_create, exclude={"confirm_duplicate"})
    fields: list[dict] = []

    if is_create:
        for name in ("surname", "library_id", "category_id"):
            if _is_blank(data.get(name)):
                fields.append({"name": name, "message": "This field is required."})
    elif "surname" in data and _is_blank(data["surname"]):
        fields.append({"name": "surname", "message": "This field is required."})

    for name, value in data.items():
        if value is None or value == "":
            continue
        if name in _LEN_255 and len(value) > 255 or name in _LEN_64 and len(value) > 64 or name == "staff_notes" and len(value) > 1024:
            fields.append({"name": name, "message": "This value is too long."})
        elif name == "email":
            if " " in value or value.count("@") != 1:
                fields.append({"name": name, "message": "Enter a valid email address."})
        elif name in _DATE_FIELDS:
            try:
                date.fromisoformat(value)
            except ValueError:
                fields.append({"name": name, "message": "Use YYYY-MM-DD."})
        elif name == "library_id" and value not in libraries or name == "category_id" and value not in categories:
            fields.append({"name": name, "message": "This value is not valid."})

    if fields:
        _validation_failure(fields)


def _load_write_maps(client) -> tuple[dict[str, str], dict[str, str]]:
    categories = _category_map(client)
    libraries = _library_map(client)
    if categories is None or libraries is None:
        raise _UNAVAILABLE
    return categories, libraries


def _audit_create_fields(body: dict) -> list[str]:
    required = [key for key in ("surname", "library_id", "category_id") if key in body]
    rest = sorted(key for key in body if key not in {"surname", "library_id", "category_id"})
    return required + rest


def _create_body(payload: PatronWrite) -> dict:
    data = payload.model_dump(exclude={"confirm_duplicate"})
    body: dict = {}
    for key, value in data.items():
        if value is None or value == "":
            continue
        body[key] = value
    return body


def _merge_update(row: dict, payload: PatronWrite) -> dict:
    merged = dict(row)
    overlays = payload.model_dump(exclude_unset=True, exclude={"confirm_duplicate"})
    for key, value in overlays.items():
        merged[key] = None if value == "" else value
    return merged


def _changed_write_keys(before: dict, after: dict) -> list[str]:
    changed: list[str] = []
    for key in _WRITE_ALLOWLIST:
        if before.get(key) != after.get(key):
            changed.append(key)
    return changed


def _raise_koha_write_error(exc: KohaRequestError) -> None:
    if exc.status_code == 409:
        raise PatronError(
            409,
            "patron_duplicate",
            "Koha already has a patron with that identifier.",
        ) from exc
    field_errors = [
        {"name": name, "message": "Koha did not accept this field."}
        for name in exc.fields
        if name in _WRITE_ALLOWLIST_SET
    ]
    raise PatronError(
        422,
        "patron_rejected",
        "Koha did not accept the patron record.",
        fields=field_errors or None,
    ) from exc


def _detail_from_row(
    row: dict,
    client,
    *,
    sensitive: bool,
) -> dict:
    categories = _category_map(client) or {}
    libraries = _library_map(client) or {}
    return detail_item(row, categories, libraries, sensitive=sensitive)


def create_patron_record(
    db: Session,
    client,
    payload: PatronWrite,
    *,
    user_id,
    sensitive: bool,
    academic=None,
) -> dict:
    _assert_sensitive_write(payload, sensitive, update=False)
    categories, libraries = _load_write_maps(client)
    _validate_write(payload, is_create=True, categories=categories, libraries=libraries)
    body = _create_body(payload)
    try:
        row = client.create_patron(body, confirm_duplicate=payload.confirm_duplicate)
    except KohaRequestError as exc:
        _raise_koha_write_error(exc)
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    item = _detail_from_row(row, client, sensitive=sensitive)
    patron_id = item.get("patron_id", row.get("patron_id"))
    db.add(
        AuditLog(
            user_id=user_id,
            action="patrons.create",
            module="patrons",
            entity_type="patron",
            entity_id=str(patron_id),
            details={"fields": _audit_create_fields(body)},
        )
    )
    _commit_overlay_after_koha(
        db,
        patron_id=int(patron_id),
        cardnumber=item.get("cardnumber") or row.get("cardnumber"),
        academic=academic,
        user_id=user_id,
        item=item,
    )
    db.commit()
    return item


def update_patron_record(
    db: Session,
    client,
    patron_id: int,
    payload: PatronWrite,
    *,
    user_id,
    sensitive: bool,
    academic=None,
) -> dict:
    _assert_sensitive_write(payload, sensitive, update=True)
    try:
        row = client.get_patron(patron_id)
    except KohaNotFound as exc:
        raise _NOT_FOUND from exc
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    categories, libraries = _load_write_maps(client)
    _validate_write(payload, is_create=False, categories=categories, libraries=libraries)
    merged = _merge_update(row, payload)
    try:
        updated = client.update_patron(patron_id, merged)
    except KohaRequestError as exc:
        _raise_koha_write_error(exc)
    except KohaTimeoutError as exc:
        raise _TIMEOUT from exc
    except KohaError as exc:
        raise _UNAVAILABLE from exc
    changed = _changed_write_keys(row, merged)
    item = _detail_from_row(updated, client, sensitive=sensitive)
    db.add(
        AuditLog(
            user_id=user_id,
            action="patrons.update",
            module="patrons",
            entity_type="patron",
            entity_id=str(patron_id),
            details={"fields": changed},
        )
    )
    _commit_overlay_after_koha(
        db,
        patron_id=patron_id,
        cardnumber=item.get("cardnumber") or merged.get("cardnumber"),
        academic=academic,
        user_id=user_id,
        item=item,
    )
    db.commit()
    return item