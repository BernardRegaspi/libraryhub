from __future__ import annotations

import csv
import io
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from openpyxl import Workbook, load_workbook
from sqlalchemy.orm import Session

from app.integrations.koha.exceptions import KohaError, KohaNotFound, KohaTimeoutError
from app.integrations.koha.patron_query import build_patron_query
from app.models.academic import (
    AcademicDepartment,
    AcademicGradeLevel,
    AcademicLevel,
    AcademicProgram,
    AcademicProgramYear,
    AcademicStrand,
    DataTransferJob,
    DataTransferJobRow,
    PatronAcademicRecord,
)
from app.schemas.academic import AcademicWrite
from app.schemas.patrons import PatronSearchParams
from app.services.academic_catalog import AcademicError, validate_academic_selection
from app.models.identity import AppUser, AuditLog
from app.services.patron_academics import (
    matching_patron_ids,
    overlay_for_patron,
    overlays_for_patrons,
    save_overlay,
)
from app.services.patrons import (
    PatronError,
    _load_label_maps,
    _manila_today,
    _row_matches_patron_query,
    _validate_academic_search_catalog,
    _year_or_grade_filter,
)

_MAX_FILE_BYTES = 5 * 1024 * 1024
_ALLOWED_EXTENSIONS = frozenset({".csv", ".xlsx"})

_TITLE_ROW_MARKER = "ENROLLED STUDENTS"

_FIELD_ALIASES: dict[str, str] = {
    "student_no": "student_id",
    "student_number": "student_id",
    "student_id": "student_id",
    "program_code": "course_code",
    "course_code": "course_code",
    "program_name": "course_name",
    "course_name": "course_name",
    "year_level": "year_level",
    "grade_level": "grade_level",
    "strand": "strand",
    "firstname": "firstname",
    "middlename": "middlename",
    "lastname": "lastname",
    "educational_level": "educational_level",
    "department": "department",
    "academic_year": "academic_year",
    "surname": "lastname",
    "first_name": "firstname",
    "middle_name": "middlename",
}

_PRESCHOOL_GRADES: dict[str, str] = {
    "toddler": "Toddler",
    "nursery 1": "Nursery 1",
    "nursery1": "Nursery 1",
    "nursery 2": "Nursery 2",
    "nursery2": "Nursery 2",
    "kindergarten": "Kindergarten",
}

_SCHOOL_GRADE_PATTERN = re.compile(r"^grade\s*(\d{1,2})$", re.IGNORECASE)
_YEAR_LEVEL_PATTERN = re.compile(r"^year\s*(\d+)$", re.IGNORECASE)
_DEGREE_LEVEL_CODES = frozenset({"COLLEGE", "GRADUATE"})
_SCHOOL_LEVEL_CODES = frozenset({"PRESCHOOL", "GRADE", "JHS", "SHS"})


class ImportExportError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _invalid_import_file() -> ImportExportError:
    return ImportExportError(422, "invalid_import_file", "That import file is not valid.")


@dataclass(frozen=True)
class ParsedTable:
    headers: list[str]
    rows: list[dict[str, str]]


def _extension(filename: str) -> str:
    dot = filename.rfind(".")
    if dot < 0:
        return ""
    return filename[dot:].lower()


def _normalize_header_key(header: str) -> str:
    key = header.strip().lower().replace(" ", "_")
    key = key.replace(".", "")
    return key


def _cell_str(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _is_title_row(row: list[str]) -> bool:
    for cell in row:
        trimmed = cell.strip()
        if trimmed:
            return trimmed.upper() == _TITLE_ROW_MARKER
    return False


def _first_nonempty_row_index(matrix: list[list[str]]) -> int | None:
    for index, row in enumerate(matrix):
        if any(_cell_str(cell) for cell in row):
            return index
    return None


def _rows_from_matrix(matrix: list[list[str]]) -> ParsedTable:
    if not matrix:
        return ParsedTable(headers=[], rows=[])

    first = _first_nonempty_row_index(matrix)
    if first is None:
        return ParsedTable(headers=[], rows=[])

    start = first
    if _is_title_row(matrix[start]):
        start += 1
        if start >= len(matrix):
            return ParsedTable(headers=[], rows=[])

    headers = [_cell_str(cell) for cell in matrix[start]]
    rows: list[dict[str, str]] = []
    for raw in matrix[start + 1 :]:
        if not any(_cell_str(cell) for cell in raw):
            continue
        padded = list(raw)
        if len(padded) < len(headers):
            padded.extend([""] * (len(headers) - len(padded)))
        row = {headers[i]: _cell_str(padded[i]) for i in range(len(headers))}
        rows.append(row)
    return ParsedTable(headers=headers, rows=rows)


def _parse_csv(content: bytes) -> ParsedTable:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _invalid_import_file() from exc
    try:
        reader = csv.reader(io.StringIO(text))
        matrix = [[cell for cell in row] for row in reader]
    except csv.Error as exc:
        raise _invalid_import_file() from exc
    return _rows_from_matrix(matrix)


def _parse_xlsx(content: bytes) -> ParsedTable:
    workbook = None
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.worksheets[0]
        matrix: list[list[str]] = []
        for row in sheet.iter_rows(values_only=True):
            matrix.append([_cell_str(cell) for cell in row])
    except Exception as exc:
        raise _invalid_import_file() from exc
    finally:
        if workbook is not None:
            workbook.close()
    return _rows_from_matrix(matrix)


def parse_tabular_file(filename: str, content: bytes) -> ParsedTable:
    if len(content) > _MAX_FILE_BYTES:
        raise _invalid_import_file()
    ext = _extension(filename)
    if ext not in _ALLOWED_EXTENSIONS:
        raise _invalid_import_file()
    if ext == ".csv":
        return _parse_csv(content)
    return _parse_xlsx(content)


def suggest_mapping(headers: list[str], dataset: str) -> dict[str, str]:
    catalog_aliases: dict[str, str] = {}
    if dataset == "academic_departments":
        catalog_aliases = {"code": "code", "name": "name"}
    elif dataset == "academic_programs":
        catalog_aliases = {
            "code": "code",
            "program_code": "code",
            "name": "name",
            "program_name": "name",
            "department": "department",
            "department_code": "department",
        }
    elif dataset == "academic_structure":
        catalog_aliases = {
            "grade_level": "grade_level",
            "year_level": "year_level",
            "strand": "strand",
            "course_code": "course_code",
            "program_code": "course_code",
            "department": "department",
        }

    mapping: dict[str, str] = {}
    for header in headers:
        key = _normalize_header_key(header)
        field = catalog_aliases.get(key)
        if field is None:
            field = _FIELD_ALIASES.get(key)
        if field is not None:
            mapping[header] = field
    return mapping


def _normalize_year_value(raw: str) -> str:
    trimmed = raw.strip()
    if not trimmed:
        return trimmed
    match = _YEAR_LEVEL_PATTERN.match(trimmed)
    if match:
        return match.group(1)
    if trimmed.isdigit():
        return trimmed
    return trimmed


def _normalize_grade_value(raw: str) -> str:
    trimmed = raw.strip()
    if not trimmed:
        return trimmed
    lowered = trimmed.lower()
    preschool = _PRESCHOOL_GRADES.get(lowered)
    if preschool is not None:
        return preschool
    match = _SCHOOL_GRADE_PATTERN.match(trimmed)
    if match:
        return f"Grade {int(match.group(1))}"
    return trimmed


def normalize_academic_row(row: dict[str, str], *, level_code: str) -> dict[str, str]:
    level = level_code.strip().upper()
    normalize_years = level in _DEGREE_LEVEL_CODES
    normalize_grades = level in _SCHOOL_LEVEL_CODES
    normalized: dict[str, str] = {}
    for key, value in row.items():
        stripped = value.strip()
        if key == "year_level" and normalize_years:
            normalized[key] = _normalize_year_value(stripped)
        elif key == "grade_level" and normalize_grades:
            normalized[key] = _normalize_grade_value(stripped)
        else:
            normalized[key] = stripped
    return normalized


class KohaPatronLookup(Protocol):
    def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]: ...


class KohaPatronHydration(Protocol):
    def get_patron(self, patron_id: int, *, embed: str | None = None) -> dict: ...


_DATASETS = frozenset(
    {
        "student_academic",
        "academic_departments",
        "academic_programs",
        "academic_structure",
    }
)

_CAREGIVING_CODE = "CAREGIVING-II"
_STUDENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{1,32}$")

_TAB_CLASSIFICATIONS: dict[str, frozenset[str]] = {
    "all": frozenset(
        {
            "valid",
            "update",
            "unchanged",
            "duplicate",
            "invalid",
            "unmatched",
            "conflict",
        }
    ),
    "valid": frozenset({"valid", "unchanged"}),
    "to_update": frozenset({"update"}),
    "duplicate": frozenset({"duplicate"}),
    "invalid": frozenset({"invalid"}),
    "unmatched": frozenset({"unmatched"}),
    "conflict": frozenset({"conflict"}),
}


def _invalid_import_mapping() -> ImportExportError:
    return ImportExportError(
        422,
        "invalid_import_mapping",
        "That column mapping is not valid.",
    )


def _patrons_unavailable() -> ImportExportError:
    return ImportExportError(
        503,
        "patrons_unavailable",
        "Patron records are unavailable. Try again.",
    )


def _not_found() -> ImportExportError:
    return ImportExportError(404, "not_found", "That job was not found.")


def _invalid_search() -> ImportExportError:
    return ImportExportError(422, "invalid_search", "That search is not valid.")


_PATRON_EXPORT_STATUSES = frozenset({"active", "expired", "restricted"})


def _optional_export_filter_text(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = str(value).strip()
    return text or None


def _patron_error_to_import(exc: PatronError) -> ImportExportError:
    if exc.code == "invalid_search":
        return _invalid_search()
    if exc.code == "patrons_unavailable":
        return _patrons_unavailable()
    return ImportExportError(exc.status_code, exc.code, exc.message)


def _student_export_search_params(filter_map: dict[str, Any]) -> PatronSearchParams:
    return PatronSearchParams(
        academic_level=filter_map.get("academic_level"),
        academic_department=filter_map.get("academic_department"),
        program_code=filter_map.get("program_code"),
        year_or_grade=filter_map.get("year_or_grade"),
        strand=filter_map.get("strand"),
        category_id=filter_map.get("category_id"),
        library_id=filter_map.get("library_id"),
        status=filter_map.get("status"),
    )


def _validate_export_student_filters(
    db: Session,
    client: KohaPatronHydration,
    filter_map: dict[str, Any],
) -> None:
    params = _student_export_search_params(filter_map)
    if params.category_id is not None or params.library_id is not None:
        try:
            _load_label_maps(client, params)
        except PatronError as exc:
            raise _patron_error_to_import(exc) from exc

    academic_keys = (
        "academic_level",
        "academic_department",
        "program_code",
        "year_or_grade",
        "strand",
    )
    if not any(filter_map.get(key) for key in academic_keys):
        return
    try:
        _validate_academic_search_catalog(db, params)
    except PatronError as exc:
        raise _patron_error_to_import(exc) from exc


def _normalize_export_filters(filters: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(filters or {})
    status = normalized.get("status")
    if status is not None and status != "" and status not in _PATRON_EXPORT_STATUSES:
        raise _invalid_search()
    if status == "":
        normalized["status"] = None
    else:
        normalized["status"] = _optional_export_filter_text(status)
    for key in (
        "academic_level",
        "academic_department",
        "program_code",
        "year_or_grade",
        "strand",
        "category_id",
        "library_id",
    ):
        normalized[key] = _optional_export_filter_text(normalized.get(key))
    return normalized


def _import_not_ready() -> ImportExportError:
    return ImportExportError(
        409,
        "import_not_ready",
        "That import is not ready to confirm.",
    )


def _import_expired() -> ImportExportError:
    return ImportExportError(
        409,
        "import_expired",
        "That import preview has expired.",
    )


def _required_mapped_fields(dataset: str) -> set[str]:
    if dataset == "student_academic":
        return {"student_id"}
    if dataset == "academic_departments":
        return {"code", "name", "educational_level"}
    if dataset == "academic_programs":
        return {"code", "name", "educational_level"}
    if dataset == "academic_structure":
        return {"educational_level"}
    return set()


def _mapping_usable(dataset: str, mapping: dict[str, str]) -> bool:
    if dataset not in _DATASETS:
        return False
    mapped_values = set(mapping.values())
    required = _required_mapped_fields(dataset)
    if not required.issubset(mapped_values):
        return False
    if dataset == "academic_structure":
        structure_fields = {"grade_level", "year_level", "strand", "course_code"}
        if not mapped_values & structure_fields:
            return False
    return True


def _preview_expires_at() -> datetime:
    return datetime.now(UTC) + timedelta(hours=24)


def _resolve_level(db: Session, raw: str) -> AcademicLevel | None:
    trimmed = raw.strip()
    if not trimmed:
        return None
    upper = trimmed.upper()
    level = db.query(AcademicLevel).filter_by(code=upper).one_or_none()
    if level is not None:
        return level
    for row in db.query(AcademicLevel).all():
        if row.name.casefold() == trimmed.casefold():
            return row
    return None


def _resolve_department(
    db: Session,
    *,
    level_id: uuid.UUID,
    raw: str,
) -> AcademicDepartment | None:
    trimmed = raw.strip()
    if not trimmed:
        return None
    department = db.query(AcademicDepartment).filter_by(code=trimmed.upper()).one_or_none()
    if department is not None and department.level_id == level_id:
        return department
    for row in db.query(AcademicDepartment).filter_by(level_id=level_id).all():
        if row.code.casefold() == trimmed.casefold() or row.name.casefold() == trimmed.casefold():
            return row
    return None


def _resolve_program(
    db: Session,
    *,
    level_id: uuid.UUID,
    raw: str,
) -> AcademicProgram | None:
    trimmed = raw.strip()
    if not trimmed:
        return None
    program = db.query(AcademicProgram).filter_by(code=trimmed.upper()).one_or_none()
    if program is not None and program.level_id == level_id:
        return program
    for row in db.query(AcademicProgram).filter_by(level_id=level_id).all():
        if row.code.casefold() == trimmed.casefold() or row.name.casefold() == trimmed.casefold():
            return row
    return None


def _resolve_grade(db: Session, *, level_id: uuid.UUID, raw: str) -> AcademicGradeLevel | None:
    trimmed = raw.strip()
    if not trimmed:
        return None
    for row in db.query(AcademicGradeLevel).filter_by(level_id=level_id).all():
        if row.code.casefold() == trimmed.casefold() or row.name.casefold() == trimmed.casefold():
            return row
    return None


def _resolve_strand(db: Session, raw: str) -> AcademicStrand | None:
    trimmed = raw.strip()
    if not trimmed:
        return None
    strand = db.query(AcademicStrand).filter_by(code=trimmed.upper()).one_or_none()
    if strand is not None:
        return strand
    for row in db.query(AcademicStrand).all():
        if row.code.casefold() == trimmed.casefold() or row.name.casefold() == trimmed.casefold():
            return row
    return None


def _map_source_row(
    source: dict[str, str],
    mapping: dict[str, str],
) -> dict[str, str]:
    mapped: dict[str, str] = {}
    for header, field in mapping.items():
        if header in source:
            mapped[field] = source[header]
    return mapped


def _row_errors(
    errors: list[dict[str, str]],
    *,
    source_file: str,
    row_number: int,
    student_id: str | None,
) -> list[dict[str, Any]]:
    student_value = (student_id or "").strip()
    return [
        {
            "source_file": source_file,
            "row_number": row_number,
            "student_id": student_value,
            "field": item["field"],
            "reason": item["reason"],
        }
        for item in errors
    ]


def _academic_signature(preview: dict[str, Any]) -> tuple[Any, ...]:
    return (
        preview.get("educational_level"),
        preview.get("department"),
        preview.get("course_code"),
        preview.get("year_level"),
        preview.get("grade_level"),
        preview.get("strand"),
        preview.get("academic_year"),
    )


def _mapped_academic_signature(
    db: Session,
    mapped: dict[str, str],
    *,
    job_level: str,
    job_academic_year: str | None,
) -> tuple[Any, ...]:
    level = _resolve_level(db, job_level.strip())
    canonical_level_code = level.code if level is not None else job_level.strip().upper()
    edu_level = canonical_level_code

    normalized = normalize_academic_row(mapped, level_code=canonical_level_code)
    mapped_level = normalized.get("educational_level", "").strip()
    if mapped_level:
        resolved_level = _resolve_level(db, mapped_level)
        edu_level = resolved_level.code if resolved_level is not None else mapped_level.upper()

    academic_year = job_academic_year
    if normalized.get("academic_year"):
        academic_year = normalized["academic_year"]

    effective_level = level
    if effective_level is None and mapped_level:
        effective_level = _resolve_level(db, mapped_level)

    department_sig: Any = None
    course_sig: Any = None
    year_sig: Any = None
    grade_sig: Any = None
    strand_sig: Any = None
    course_name_sig: Any = None

    mapped_department = normalized.get("department", "").strip()
    grade_raw = normalized.get("grade_level", "").strip()
    strand_raw = normalized.get("strand", "").strip()
    course_raw = normalized.get("course_code", "").strip()
    year_raw = normalized.get("year_level", "")

    if effective_level is not None and effective_level.code in _DEGREE_LEVEL_CODES:
        if year_raw:
            parsed = _parse_year_level(year_raw)
            year_sig = parsed if parsed is not None else year_raw.strip()

        program = (
            _resolve_program(db, level_id=effective_level.id, raw=course_raw) if course_raw else None
        )
        program_department_code: str | None = None
        if program is not None:
            course_sig = program.code
            if program.department_id is not None:
                department = db.get(AcademicDepartment, program.department_id)
                if department is not None:
                    program_department_code = department.code
        elif course_raw:
            course_sig = course_raw.strip().upper()
        else:
            name = normalized.get("course_name", "").strip()
            course_name_sig = name.casefold() if name else None

        if mapped_department:
            resolved_department = _resolve_department(
                db,
                level_id=effective_level.id,
                raw=mapped_department,
            )
            department_sig = (
                resolved_department.code if resolved_department is not None else mapped_department
            )
        elif program_department_code is not None:
            department_sig = program_department_code

        if grade_raw:
            grade = _resolve_grade(db, level_id=effective_level.id, raw=grade_raw)
            grade_sig = grade.code if grade is not None else grade_raw

        if strand_raw:
            strand = _resolve_strand(db, strand_raw)
            strand_sig = strand.code if strand is not None else strand_raw

    elif effective_level is not None and effective_level.code in _SCHOOL_LEVEL_CODES:
        if mapped_department:
            resolved_department = _resolve_department(
                db,
                level_id=effective_level.id,
                raw=mapped_department,
            )
            department_sig = (
                resolved_department.code
                if resolved_department is not None
                else mapped_department
            )
        else:
            department_sig = effective_level.code

        if grade_raw:
            grade = _resolve_grade(db, level_id=effective_level.id, raw=grade_raw)
            grade_sig = grade.code if grade is not None else grade_raw

        if strand_raw:
            strand = _resolve_strand(db, strand_raw)
            strand_sig = strand.code if strand is not None else strand_raw

        if course_raw:
            program = _resolve_program(db, level_id=effective_level.id, raw=course_raw)
            course_sig = program.code if program is not None else course_raw.strip().upper()

        if year_raw:
            parsed = _parse_year_level(year_raw)
            year_sig = parsed if parsed is not None else year_raw.strip()

    return (
        edu_level,
        department_sig,
        course_sig,
        year_sig,
        grade_sig,
        strand_sig,
        academic_year,
        course_name_sig,
    )


def _overlay_matches(existing: dict[str, Any], proposed: dict[str, Any]) -> bool:
    keys = (
        "student_number",
        "educational_level",
        "department",
        "course_code",
        "year_level",
        "grade_level",
        "strand",
        "academic_year",
    )
    return all(existing.get(key) == proposed.get(key) for key in keys)


def _parse_year_level(raw: str) -> int | None:
    trimmed = raw.strip()
    if not trimmed:
        return None
    if trimmed.isdigit():
        return int(trimmed)
    return None


_CARD_LOOKUP_CHUNK = 100


def _cardnumber_query(cardnumbers: list[str]) -> dict:
    if len(cardnumbers) == 1:
        return {"cardnumber": cardnumbers[0]}
    return {"-or": [{"cardnumber": card} for card in cardnumbers]}


def _search_patrons_by_card(client: KohaPatronLookup, cardnumber: str) -> list[dict]:
    return _search_card_chunk(client, [cardnumber.strip()])


def _search_card_chunk(client: KohaPatronLookup, cardnumbers: list[str]) -> list[dict]:
    per_page = 5 * len(cardnumbers)
    params = {
        "q": json.dumps(_cardnumber_query(cardnumbers)),
        "_per_page": per_page,
    }
    try:
        rows = client.search_patrons(params)
    except KohaError:
        raise _patrons_unavailable() from None
    if len(cardnumbers) > 1 and len(rows) >= per_page:
        flattened: list[dict] = []
        for card in cardnumbers:
            flattened.extend(_search_patrons_by_card(client, card))
        return flattened
    return rows


def _patrons_by_cardnumber(
    client: KohaPatronLookup,
    cardnumbers: list[str],
) -> dict[str, list[dict]]:
    unique: list[str] = []
    seen: set[str] = set()
    for raw in cardnumbers:
        trimmed = raw.strip()
        if not trimmed or trimmed in seen:
            continue
        seen.add(trimmed)
        unique.append(trimmed)
    grouped: dict[str, list[dict]] = {card: [] for card in unique}
    for start in range(0, len(unique), _CARD_LOOKUP_CHUNK):
        chunk = unique[start : start + _CARD_LOOKUP_CHUNK]
        for row in _search_card_chunk(client, chunk):
            card = str(row.get("cardnumber", "")).strip()
            if card in grouped:
                grouped[card].append(row)
    return grouped


def _validate_student_row(
    db: Session,
    *,
    mapped: dict[str, str],
    job_level: str,
    job_academic_year: str | None,
) -> tuple[list[dict[str, str]], dict[str, Any] | None, AcademicWrite | None, bool]:
    errors: list[dict[str, str]] = []
    missing_academic = False

    student_raw = mapped.get("student_id", "").strip()
    if not student_raw:
        errors.append({"field": "student_id", "reason": "Student number is required."})
        return errors, None, None, missing_academic

    if not _STUDENT_ID_PATTERN.fullmatch(student_raw):
        errors.append(
            {
                "field": "student_id",
                "reason": "Student number must be 1-32 letters or digits.",
            }
        )

    level_code = job_level.strip().upper()
    level = _resolve_level(db, level_code)
    if level is None:
        errors.append({"field": "educational_level", "reason": "Unknown educational level."})
        return errors, None, None, missing_academic

    mapped_level = mapped.get("educational_level", "").strip()
    if mapped_level:
        resolved_level = _resolve_level(db, mapped_level)
        if resolved_level is None:
            errors.append({"field": "educational_level", "reason": "Unknown educational level."})
        elif resolved_level.code != level.code:
            errors.append(
                {
                    "field": "educational_level",
                    "reason": "Educational level does not match this import job.",
                }
            )

    normalized = normalize_academic_row(mapped, level_code=level.code)

    academic_year = job_academic_year
    if normalized.get("academic_year"):
        academic_year = normalized["academic_year"]

    write = AcademicWrite(
        educational_level=level.code,
        academic_year=academic_year,
    )

    if level.code in _DEGREE_LEVEL_CODES:
        course_raw = normalized.get("course_code", "")
        if not course_raw:
            errors.append({"field": "course_code", "reason": "Program code is required."})
            missing_academic = True
        year_raw = normalized.get("year_level", "")
        if not year_raw:
            errors.append({"field": "year_level", "reason": "Year level is required."})
            missing_academic = True
        year_value = _parse_year_level(year_raw) if year_raw else None
        if year_raw and year_value is None:
            errors.append({"field": "year_level", "reason": "Year level is not allowed."})

        program = _resolve_program(db, level_id=level.id, raw=course_raw) if course_raw else None
        if course_raw and program is None:
            errors.append({"field": "course_code", "reason": "Unknown program."})

        department = None
        if program is not None:
            if program.department_id is not None:
                department = db.get(AcademicDepartment, program.department_id)
            mapped_department = normalized.get("department", "").strip()
            derived_department_code = department.code if department is not None else None
            if mapped_department:
                resolved_department = _resolve_department(
                    db,
                    level_id=level.id,
                    raw=mapped_department,
                )
                if resolved_department is None:
                    errors.append({"field": "department", "reason": "Unknown department."})
                elif (
                    derived_department_code is None
                    or resolved_department.code != derived_department_code
                ):
                    errors.append(
                        {
                            "field": "department",
                            "reason": "Department does not match the selected program.",
                        }
                    )
            write.department = derived_department_code
            write.course_code = program.code
            write.year_level = year_value
        elif course_raw:
            write.course_code = course_raw
            write.year_level = year_value

        grade_raw = normalized.get("grade_level", "").strip()
        if grade_raw:
            errors.append(
                {"field": "grade_level", "reason": "Grade level is not used for this level."}
            )
        strand_raw = normalized.get("strand", "").strip()
        if strand_raw:
            errors.append({"field": "strand", "reason": "Strand is not used for this level."})

    elif level.code in _SCHOOL_LEVEL_CODES:
        derived_department_code = level.code
        mapped_department = normalized.get("department", "").strip()
        if mapped_department:
            resolved_department = _resolve_department(
                db,
                level_id=level.id,
                raw=mapped_department,
            )
            if resolved_department is None:
                errors.append({"field": "department", "reason": "Unknown department."})
            elif resolved_department.code != derived_department_code:
                errors.append(
                    {
                        "field": "department",
                        "reason": "Department does not match this educational level.",
                    }
                )
        write.department = derived_department_code
        if normalized.get("course_code") or normalized.get("year_level"):
            errors.append(
                {"field": "course_code", "reason": "Program is not used for this level."}
            )
        grade_raw = normalized.get("grade_level", "")
        if not grade_raw:
            errors.append({"field": "grade_level", "reason": "Grade level is required."})
            missing_academic = True
        grade = _resolve_grade(db, level_id=level.id, raw=grade_raw) if grade_raw else None
        if grade_raw and grade is None:
            errors.append({"field": "grade_level", "reason": "Unknown grade level."})
        strand_raw = normalized.get("strand", "").strip()
        if level.code == "SHS":
            if not strand_raw:
                errors.append({"field": "strand", "reason": "Strand is required."})
                missing_academic = True
            strand = _resolve_strand(db, strand_raw) if strand_raw else None
            if strand_raw and strand is None:
                errors.append({"field": "strand", "reason": "Unknown strand."})
            if strand is not None:
                write.strand = strand.code
        elif strand_raw:
            errors.append({"field": "strand", "reason": "Strand is not used for this level."})
        if grade is not None:
            write.grade_level = grade.code
    else:
        errors.append({"field": "educational_level", "reason": "Unknown educational level."})

    if errors:
        return errors, None, None, missing_academic

    try:
        selection = validate_academic_selection(db, write)
    except AcademicError:
        errors.append({"field": "academic", "reason": "That academic selection is not valid."})
        return errors, None, None, missing_academic

    preview = {
        "student_number": student_raw,
        "educational_level": selection.level_code,
        "educational_level_name": selection.level_name,
        "department": selection.department_code,
        "department_name": selection.department_name,
        "course_code": selection.course_code,
        "course_name": selection.course_name,
        "year_level": selection.year_level,
        "grade_level": selection.grade_level,
        "strand": selection.strand,
        "academic_year": selection.academic_year,
        "needs_department_review": (
            selection.course_code == _CAREGIVING_CODE and selection.department_code is None
        ),
    }
    return errors, preview, write, missing_academic


def _validate_catalog_row(
    dataset: str,
    mapped: dict[str, str],
    db: Session,
) -> tuple[list[dict[str, str]], dict[str, Any] | None]:
    errors: list[dict[str, str]] = []
    if dataset == "academic_departments":
        code = mapped.get("code", "").strip()
        name = mapped.get("name", "").strip()
        level_raw = mapped.get("educational_level", "").strip()
        if not code:
            errors.append({"field": "code", "reason": "Department code is required."})
        if not name:
            errors.append({"field": "name", "reason": "Department name is required."})
        if not level_raw:
            errors.append({"field": "educational_level", "reason": "Educational level is required."})
        elif _resolve_level(db, level_raw) is None:
            errors.append({"field": "educational_level", "reason": "Unknown educational level."})
        if errors:
            return errors, None
        level = _resolve_level(db, level_raw)
        assert level is not None
        return [], {
            "code": code.upper(),
            "name": name,
            "educational_level": level.code,
        }

    if dataset == "academic_programs":
        code = mapped.get("code", "").strip()
        name = mapped.get("name", "").strip()
        level_raw = mapped.get("educational_level", "").strip()
        department_raw = mapped.get("department", "").strip()
        if not code:
            errors.append({"field": "code", "reason": "Program code is required."})
        if not name:
            errors.append({"field": "name", "reason": "Program name is required."})
        if not level_raw:
            errors.append({"field": "educational_level", "reason": "Educational level is required."})
        is_caregiving = code.upper() == _CAREGIVING_CODE
        if not department_raw and not is_caregiving:
            errors.append({"field": "department", "reason": "Department is required."})
        level = _resolve_level(db, level_raw) if level_raw else None
        if level_raw and level is None:
            errors.append({"field": "educational_level", "reason": "Unknown educational level."})
        department = (
            _resolve_department(db, level_id=level.id, raw=department_raw)
            if level is not None and department_raw
            else None
        )
        if department_raw and department is None:
            errors.append({"field": "department", "reason": "Unknown department."})
        if errors:
            return errors, None
        assert level is not None
        preview: dict[str, Any] = {
            "code": code.upper(),
            "name": name,
            "educational_level": level.code,
        }
        if department is not None:
            preview["department"] = department.code
        elif is_caregiving:
            preview["department"] = None
        return [], preview

    if dataset == "academic_structure":
        level_raw = mapped.get("educational_level", "").strip()
        if not level_raw:
            errors.append({"field": "educational_level", "reason": "Educational level is required."})
            return errors, None
        level = _resolve_level(db, level_raw)
        if level is None:
            errors.append({"field": "educational_level", "reason": "Unknown educational level."})
            return errors, None
        preview: dict[str, Any] = {"educational_level": level.code}
        for field in ("grade_level", "year_level", "strand", "course_code", "department"):
            value = mapped.get(field, "").strip()
            if value:
                preview[field] = value
        if len(preview) == 1:
            errors.append(
                {
                    "field": "structure",
                    "reason": "A structure row needs a grade, year, strand, or program value.",
                }
            )
            return errors, None
        return [], preview

    errors.append({"field": "dataset", "reason": "Unknown dataset."})
    return errors, None


def _empty_counts() -> dict[str, int]:
    return {
        "processed": 0,
        "valid": 0,
        "matched": 0,
        "to_update": 0,
        "unmatched": 0,
        "duplicate": 0,
        "invalid": 0,
        "missing_academic_information": 0,
        "conflicts": 0,
        "successfully_written_rows": 0,
    }


def _build_counts(rows: list[DataTransferJobRow]) -> dict[str, int]:
    counts = _empty_counts()
    counts["processed"] = len(rows)
    for row in rows:
        classification = row.classification
        if classification in {"valid", "unchanged"}:
            counts["valid"] += 1
        if classification == "update":
            counts["to_update"] += 1
        if classification in {"valid", "update", "unchanged"}:
            counts["matched"] += 1
        if classification == "unmatched":
            counts["unmatched"] += 1
        if classification == "duplicate":
            counts["duplicate"] += 1
        if classification == "invalid":
            counts["invalid"] += 1
        if classification == "conflict":
            counts["conflicts"] += 1
        payload = row.row_payload or {}
        if payload.get("missing_academic"):
            counts["missing_academic_information"] += 1
    return counts


def _rows_to_tab_payload(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for key, classifications in _TAB_CLASSIFICATIONS.items():
        if key == "conflict":
            continue
        tab_rows = [row for row in rows if row["classification"] in classifications]
        payload.append({"key": key, "count": len(tab_rows), "rows": tab_rows})
    conflict_rows = [row for row in rows if row["classification"] == "conflict"]
    payload.append({"key": "conflict", "count": len(conflict_rows), "rows": conflict_rows})
    return payload


def _job_payload(
    job: DataTransferJob,
    *,
    rows: list[dict[str, Any]] | None = None,
    include_tabs: bool = False,
) -> dict[str, Any]:
    mapping_blob = job.column_mapping or {}
    mapping = mapping_blob.get("mapping", {})
    headers = mapping_blob.get("headers", [])
    counts = job.counts or _empty_counts()
    payload: dict[str, Any] = {
        "id": str(job.id),
        "direction": job.direction,
        "dataset": job.dataset_type,
        "filename": job.filename,
        "status": job.status,
        "educational_level": job.educational_level_code,
        "academic_year": mapping_blob.get("academic_year"),
        "mapping": mapping,
        "headers": headers,
        "counts": counts,
        "created_at": job.created_at.isoformat(),
        "preview_expires_at": (
            job.preview_expires_at.isoformat() if job.preview_expires_at else None
        ),
    }
    if include_tabs and rows is not None:
        payload["tabs"] = _rows_to_tab_payload(rows)
    return payload


def _delete_job_rows(db: Session, job_id: uuid.UUID) -> None:
    db.query(DataTransferJobRow).filter_by(job_id=job_id).delete()


def _process_preview(
    db: Session,
    job: DataTransferJob,
    *,
    client: KohaPatronLookup,
    table: ParsedTable,
    mapping: dict[str, str],
    job_academic_year: str | None,
) -> list[dict[str, Any]]:
    _delete_job_rows(db, job.id)

    if job.dataset_type == "student_academic":
        assert job.educational_level_code is not None
        job_level = job.educational_level_code
    else:
        job_level = ""

    prepared: list[dict[str, Any]] = []
    for index, source in enumerate(table.rows, start=1):
        mapped = _map_source_row(source, mapping)
        prepared.append({"row_number": index, "mapped": mapped, "source": source})

    validated: dict[int, dict[str, Any]] = {}
    if job.dataset_type == "student_academic":
        for item in prepared:
            errors, preview, _write, missing_academic = _validate_student_row(
                db,
                mapped=item["mapped"],
                job_level=job_level,
                job_academic_year=job_academic_year,
            )
            validated[item["row_number"]] = {
                "errors": errors,
                "preview": preview,
                "missing_academic": missing_academic,
            }

    student_groups: dict[str, list[int]] = {}
    for item in prepared:
        student_id = item["mapped"].get("student_id", "").strip()
        if student_id:
            student_groups.setdefault(student_id, []).append(item["row_number"])

    prepared_by_row = {item["row_number"]: item for item in prepared}

    row_flags: dict[int, str] = {}
    for _student_id, row_numbers in student_groups.items():
        if len(row_numbers) < 2:
            continue
        preview_signatures: list[tuple[Any, ...]] = []
        for row_number in row_numbers:
            preview = validated.get(row_number, {}).get("preview")
            if preview is None:
                mapped = prepared_by_row[row_number]["mapped"]
                preview_signatures.append(
                    _mapped_academic_signature(
                        db,
                        mapped,
                        job_level=job_level,
                        job_academic_year=job_academic_year,
                    )
                )
            else:
                preview_signatures.append(_academic_signature(preview))
        if len(set(preview_signatures)) > 1:
            for row_number in row_numbers:
                row_flags[row_number] = "conflict"
        else:
            for row_number in row_numbers[1:]:
                row_flags[row_number] = "duplicate"

    rendered_rows: list[dict[str, Any]] = []
    db_rows: list[DataTransferJobRow] = []
    source_file = job.filename
    lookup_cards: list[str] = []
    if job.dataset_type == "student_academic":
        for item in prepared:
            if row_flags.get(item["row_number"]):
                continue
            cached = validated.get(item["row_number"], {})
            preview = cached.get("preview")
            if cached.get("errors") or preview is None:
                continue
            lookup_cards.append(str(preview["student_number"]))
    matches_by_card = (
        _patrons_by_cardnumber(client, lookup_cards) if lookup_cards else {}
    )

    for item in prepared:
        row_number = item["row_number"]
        mapped = item["mapped"]
        flag = row_flags.get(row_number)
        errors: list[dict[str, str]] = []
        preview: dict[str, Any] | None = None
        missing_academic = False
        patron_id: int | None = None
        classification = "invalid"

        if flag == "conflict":
            cached = validated.get(row_number, {})
            missing_academic = bool(cached.get("missing_academic"))
            errors = [
                {
                    "field": "student_id",
                    "reason": "Conflicting academic values for this student number.",
                }
            ]
            classification = "conflict"
        elif flag == "duplicate":
            cached = validated.get(row_number, {})
            missing_academic = bool(cached.get("missing_academic"))
            errors = [
                {
                    "field": "student_id",
                    "reason": "Duplicate student number in this file.",
                }
            ]
            classification = "duplicate"
        elif job.dataset_type == "student_academic":
            cached = validated.get(row_number, {})
            errors = list(cached.get("errors", []))
            preview = cached.get("preview")
            missing_academic = bool(cached.get("missing_academic"))
            if errors:
                classification = "invalid"
            elif preview is not None:
                matches = matches_by_card.get(str(preview["student_number"]).strip(), [])
                if len(matches) == 0:
                    classification = "unmatched"
                    errors = [
                        {
                            "field": "student_id",
                            "reason": "No Koha patron matches this student number.",
                        }
                    ]
                elif len(matches) > 1:
                    classification = "conflict"
                    errors = [
                        {
                            "field": "student_id",
                            "reason": "More than one Koha patron matches this student number.",
                        }
                    ]
                else:
                    patron_id = int(matches[0]["patron_id"])
                    existing = overlay_for_patron(db, patron_id)
                    if existing is None:
                        classification = "valid"
                    elif _overlay_matches(existing, preview):
                        classification = "unchanged"
                    else:
                        classification = "update"
        else:
            errors, preview = _validate_catalog_row(job.dataset_type, mapped, db)
            classification = "invalid" if errors else "valid"

        student_value = mapped.get("student_id")
        stored_errors = _row_errors(
            errors,
            source_file=source_file,
            row_number=row_number,
            student_id=student_value,
        )
        if missing_academic:
            stored_errors = [
                {**err, "missing_academic": True} for err in stored_errors
            ]

        row_payload = {
            "row_number": row_number,
            "classification": classification,
            "student_id": mapped.get("student_id"),
            "patron_id": patron_id,
            "preview": preview,
            "errors": stored_errors,
        }
        rendered_rows.append(row_payload)
        row_payload_store: dict[str, Any] = {
            "student_id": mapped.get("student_id"),
            "patron_id": patron_id,
            "preview": preview,
            "source": item["source"],
        }
        if missing_academic:
            row_payload_store["missing_academic"] = True
        db_rows.append(
            DataTransferJobRow(
                job_id=job.id,
                row_number=row_number,
                classification=classification,
                row_payload=row_payload_store,
                errors=stored_errors or None,
            )
        )

    db.add_all(db_rows)
    job.counts = _build_counts(db_rows)
    db.flush()
    return rendered_rows


def create_preview_job(
    db: Session,
    *,
    client: KohaPatronLookup,
    dataset: str,
    educational_level: str | None,
    academic_year: str | None,
    filename: str,
    content: bytes,
    user_id: uuid.UUID | None,
) -> dict[str, Any]:
    if dataset not in _DATASETS:
        raise _invalid_import_mapping()
    if dataset == "student_academic" and not educational_level:
        raise _invalid_import_mapping()

    table = parse_tabular_file(filename, content)
    if not table.headers:
        raise _invalid_import_file()
    mapping = suggest_mapping(table.headers, dataset)

    resolved_level_code: str | None = None
    if dataset == "student_academic":
        level = _resolve_level(db, (educational_level or "").strip())
        if level is None:
            raise _invalid_import_mapping()
        resolved_level_code = level.code

    job = DataTransferJob(
        dataset_type=dataset,
        direction="import",
        filename=filename,
        educational_level_code=resolved_level_code,
        actor_user_id=user_id,
        status="preview",
        column_mapping={
            "mapping": mapping,
            "headers": table.headers,
            "academic_year": academic_year,
        },
        counts=_empty_counts(),
        preview_expires_at=_preview_expires_at(),
    )
    db.add(job)
    db.flush()

    rows = _process_preview(
        db,
        job,
        client=client,
        table=table,
        mapping=mapping,
        job_academic_year=academic_year,
    )
    return _job_payload(job, rows=rows, include_tabs=True)


def apply_mapping(
    db: Session,
    job_id: uuid.UUID,
    *,
    mapping: dict[str, str],
    client: KohaPatronLookup,
) -> dict[str, Any]:
    job = db.get(DataTransferJob, job_id)
    if job is None or job.direction != "import":
        raise _not_found()
    if job.status != "preview":
        raise _import_not_ready()
    if _preview_is_overdue(job):
        _expire_preview_job(db, job)
        raise _import_expired()
    if not _mapping_usable(job.dataset_type, mapping):
        raise _invalid_import_mapping()

    blob = dict(job.column_mapping or {})
    headers = blob.get("headers", [])
    blob["mapping"] = mapping
    job.column_mapping = blob

    db_rows = (
        db.query(DataTransferJobRow)
        .filter_by(job_id=job.id)
        .order_by(DataTransferJobRow.row_number)
        .all()
    )
    sources = [row.row_payload.get("source", {}) if row.row_payload else {} for row in db_rows]
    if not headers and sources:
        headers = list(sources[0].keys())
    table = ParsedTable(headers=headers, rows=sources)

    job_academic_year = blob.get("academic_year")
    rows = _process_preview(
        db,
        job,
        client=client,
        table=table,
        mapping=mapping,
        job_academic_year=job_academic_year,
    )
    return _job_payload(job, rows=rows, include_tabs=True)


def _academic_write_from_preview(preview: dict[str, Any]) -> AcademicWrite:
    return AcademicWrite(
        educational_level=preview.get("educational_level"),
        department=preview.get("department"),
        course_code=preview.get("course_code"),
        year_level=preview.get("year_level"),
        grade_level=preview.get("grade_level"),
        strand=preview.get("strand"),
        academic_year=preview.get("academic_year"),
    )


def _preview_is_overdue(job: DataTransferJob) -> bool:
    if job.preview_expires_at is None:
        return False
    return job.preview_expires_at <= datetime.now(UTC)


def _expire_preview_job(db: Session, job: DataTransferJob) -> None:
    job.status = "expired"
    job.preview_expires_at = None
    (
        db.query(DataTransferJobRow)
        .filter_by(job_id=job.id)
        .delete(synchronize_session=False)
    )
    db.flush()


def _confirm_department_row(db: Session, preview: dict[str, Any]) -> None:
    level = db.query(AcademicLevel).filter_by(code=preview["educational_level"]).one()
    code = preview["code"]
    department = db.query(AcademicDepartment).filter_by(code=code).one_or_none()
    if department is None:
        db.add(
            AcademicDepartment(
                code=code,
                name=preview["name"],
                level_id=level.id,
            )
        )
    else:
        department.name = preview["name"]
        department.level_id = level.id
    db.flush()


def _confirm_program_row(db: Session, preview: dict[str, Any]) -> None:
    level = db.query(AcademicLevel).filter_by(code=preview["educational_level"]).one()
    code = preview["code"]
    program = db.query(AcademicProgram).filter_by(code=code).one_or_none()

    department_id: uuid.UUID | None = None
    if "department" in preview:
        dept_code = preview["department"]
        if dept_code is not None:
            department = db.query(AcademicDepartment).filter_by(code=dept_code).one()
            department_id = department.id

    if program is None:
        db.add(
            AcademicProgram(
                code=code,
                name=preview["name"],
                level_id=level.id,
                department_id=department_id,
            )
        )
    else:
        program.name = preview["name"]
        program.level_id = level.id
        program.department_id = department_id
    db.flush()


def _confirm_structure_row(db: Session, preview: dict[str, Any]) -> None:
    level = db.query(AcademicLevel).filter_by(code=preview["educational_level"]).one()

    has_writable_payload = (
        "grade_level" in preview
        or "strand" in preview
        or ("course_code" in preview and "year_level" in preview)
    )
    if not has_writable_payload:
        raise _import_not_ready()

    if "grade_level" in preview:
        normalized = normalize_academic_row(
            {"grade_level": preview["grade_level"]},
            level_code=level.code,
        )["grade_level"]
        grade = _resolve_grade(db, level_id=level.id, raw=normalized)
        if grade is None:
            max_sort_row = (
                db.query(AcademicGradeLevel)
                .filter_by(level_id=level.id)
                .order_by(AcademicGradeLevel.sort_order.desc())
                .first()
            )
            next_sort = (max_sort_row.sort_order + 1) if max_sort_row is not None else 1
            db.add(
                AcademicGradeLevel(
                    level_id=level.id,
                    code=normalized,
                    name=normalized,
                    sort_order=next_sort,
                )
            )

    if "year_level" in preview and "course_code" not in preview:
        raise _import_not_ready()

    if "course_code" in preview and "year_level" in preview:
        program = _resolve_program(db, level_id=level.id, raw=preview["course_code"])
        if program is None:
            raise _import_not_ready()
        normalized_year = normalize_academic_row(
            {"year_level": preview["year_level"]},
            level_code=level.code,
        )["year_level"]
        year_value = _parse_year_level(normalized_year)
        if year_value is None:
            raise _import_not_ready()
        exists = (
            db.query(AcademicProgramYear)
            .filter_by(program_id=program.id, year_level=year_value)
            .one_or_none()
        )
        if exists is None:
            db.add(AcademicProgramYear(program_id=program.id, year_level=year_value))

    if "strand" in preview:
        raw = preview["strand"].strip()
        strand = _resolve_strand(db, raw)
        if strand is None:
            db.add(AcademicStrand(code=raw.upper(), name=raw))

    db.flush()


def confirm_job(
    db: Session,
    job_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None,
) -> dict[str, Any]:
    job = db.get(DataTransferJob, job_id)
    if job is None or job.direction != "import":
        raise _not_found()

    if job.status != "preview":
        raise _import_not_ready()

    now = datetime.now(UTC)
    if job.preview_expires_at is not None and job.preview_expires_at <= now:
        _expire_preview_job(db, job)
        raise _import_expired()

    stored_rows = (
        db.query(DataTransferJobRow)
        .filter_by(job_id=job.id)
        .order_by(DataTransferJobRow.row_number)
        .all()
    )
    writable = [row for row in stored_rows if row.classification in {"valid", "update"}]

    written = 0
    try:
        for row in writable:
            payload = row.row_payload or {}
            preview = payload.get("preview")
            if not preview:
                raise _import_not_ready()
            if job.dataset_type == "student_academic":
                patron_id = payload.get("patron_id")
                if patron_id is None:
                    raise _import_not_ready()
                save_overlay(
                    db,
                    patron_id=int(patron_id),
                    student_number=str(preview["student_number"]),
                    payload=_academic_write_from_preview(preview),
                    user_id=user_id,
                    job_id=job.id,
                )
                written += 1
            elif job.dataset_type == "academic_departments":
                _confirm_department_row(db, preview)
                written += 1
            elif job.dataset_type == "academic_programs":
                _confirm_program_row(db, preview)
                written += 1
            elif job.dataset_type == "academic_structure":
                _confirm_structure_row(db, preview)
                written += 1
            else:
                raise _import_not_ready()

        counts = dict(job.counts or _empty_counts())
        counts["successfully_written_rows"] = written
        job.counts = counts
        job.status = "completed"
        job.completed_at = now
        job.preview_expires_at = None
        db.add(
            AuditLog(
                user_id=user_id,
                action="imports.confirm",
                module="import_export",
                entity_type="data_transfer_job",
                entity_id=str(job.id),
                details={
                    "job_id": str(job.id),
                    "dataset": job.dataset_type,
                    "status": "completed",
                    "counts": {
                        "successfully_written_rows": written,
                        "processed": counts.get("processed", 0),
                    },
                },
            )
        )
        db.flush()
    except ImportExportError:
        db.rollback()
        job = db.get(DataTransferJob, job_id)
        if job is not None:
            job.status = "failed"
            db.commit()
        raise
    except Exception:
        db.rollback()
        job = db.get(DataTransferJob, job_id)
        if job is not None:
            job.status = "failed"
            db.commit()
        raise

    return _job_payload(job, include_tabs=False)


def get_import_job(db: Session, job_id: uuid.UUID) -> dict[str, Any]:
    job = db.get(DataTransferJob, job_id)
    if job is None:
        raise _not_found()
    if job.direction == "export":
        return _job_payload(job, include_tabs=False)
    if job.direction != "import":
        raise _not_found()
    if job.status == "preview" and _preview_is_overdue(job):
        _expire_preview_job(db, job)
    stored_rows = (
        db.query(DataTransferJobRow)
        .filter_by(job_id=job.id)
        .order_by(DataTransferJobRow.row_number)
        .all()
    )
    rows = [
        {
            "row_number": row.row_number,
            "classification": row.classification,
            "student_id": (row.row_payload or {}).get("student_id"),
            "patron_id": (row.row_payload or {}).get("patron_id"),
            "preview": (row.row_payload or {}).get("preview"),
            "errors": row.errors or [],
        }
        for row in stored_rows
    ]
    return _job_payload(job, rows=rows, include_tabs=True)


def _actor_for_job(db: Session, job: DataTransferJob) -> dict[str, str] | None:
    if job.actor_user_id is None:
        return None
    user = db.get(AppUser, job.actor_user_id)
    if user is None:
        return None
    return {"id": str(user.id), "display_name": user.display_name}


def _history_job_item(db: Session, job: DataTransferJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "direction": job.direction,
        "dataset": job.dataset_type,
        "filename": job.filename,
        "status": job.status,
        "counts": job.counts or _empty_counts(),
        "actor": _actor_for_job(db, job),
        "created_at": job.created_at.isoformat(),
    }


def list_import_jobs(db: Session) -> dict[str, Any]:
    jobs = (
        db.query(DataTransferJob)
        .order_by(DataTransferJob.created_at.desc())
        .all()
    )
    return {"items": [_history_job_item(db, job) for job in jobs]}


def import_summary(db: Session) -> dict[str, Any]:
    jobs = (
        db.query(DataTransferJob)
        .filter_by(direction="import")
        .order_by(DataTransferJob.created_at.desc())
        .all()
    )
    last_job = jobs[0] if jobs else None
    preview_count = sum(1 for job in jobs if job.status == "preview")
    completed_count = sum(1 for job in jobs if job.status == "completed")
    return {
        "preview_jobs": preview_count,
        "completed_jobs": completed_count,
        "last_job": _history_job_item(db, last_job) if last_job is not None else None,
    }


_FORMULA_PREFIX = re.compile(r"^[=+@]|^-(?!\d)")

_DATASET_SLUGS = {
    "student_academic": "student-academic",
    "academic_departments": "academic-departments",
    "academic_programs": "academic-programs",
    "academic_structure": "academic-structure",
}

_STUDENT_TEMPLATE_HEADERS: tuple[str, ...] = (
    "student_id",
    "firstname",
    "middlename",
    "lastname",
    "educational_level",
    "department",
    "course_code",
    "course_name",
    "year_level",
    "grade_level",
    "strand",
    "academic_year",
)

_STUDENT_EXPORT_COLUMNS: tuple[str, ...] = (
    "student_number",
    "patron_id",
    "surname",
    "firstname",
    "educational_level",
    "department",
    "course_code",
    "course_name",
    "year_or_grade",
    "strand",
    "academic_year",
)

_CATALOG_TEMPLATE_HEADERS: dict[str, tuple[str, ...]] = {
    "academic_departments": ("code", "name", "educational_level"),
    "academic_programs": ("code", "name", "educational_level", "department"),
    "academic_structure": (
        "educational_level",
        "department",
        "course_code",
        "year_level",
        "grade_level",
        "strand",
    ),
}

_ERROR_REPORT_COLUMNS: tuple[str, ...] = (
    "source_file",
    "row_number",
    "student_id",
    "field",
    "reason",
)


def _escape_spreadsheet_cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if _FORMULA_PREFIX.match(text):
        return f"'{text}"
    return text


def _normalize_export_format(format: str) -> str:
    normalized = format.strip().lower()
    if normalized in {"csv", "xlsx"}:
        return normalized
    raise _invalid_import_mapping()


def _render_tabular(
    columns: tuple[str, ...],
    rows: list[dict[str, Any]],
    *,
    format: str,
    filename_stem: str,
) -> tuple[bytes, str, str]:
    export_format = _normalize_export_format(format)
    if export_format == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {column: _escape_spreadsheet_cell(row.get(column, "")) for column in columns}
            )
        return (
            buf.getvalue().encode("utf-8-sig"),
            "text/csv",
            f"{filename_stem}.csv",
        )

    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        sheet = workbook.create_sheet("Data")
    else:
        sheet.title = "Data"
    sheet.append(list(columns))
    for row in rows:
        sheet.append(
            [_escape_spreadsheet_cell(row.get(column, "")) for column in columns]
        )
    out = io.BytesIO()
    workbook.save(out)
    return (
        out.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        f"{filename_stem}.xlsx",
    )


def _catalog_instruction_lines(db: Session) -> list[str]:
    lines = ["Official catalog values:"]
    levels = db.query(AcademicLevel).order_by(AcademicLevel.sort_order).all()
    lines.append("Educational levels: " + ", ".join(level.code for level in levels))
    departments = (
        db.query(AcademicDepartment, AcademicLevel)
        .join(AcademicLevel, AcademicDepartment.level_id == AcademicLevel.id)
        .order_by(AcademicLevel.sort_order, AcademicDepartment.code)
        .all()
    )
    lines.append(
        "Departments: "
        + "; ".join(f"{dept.code} ({level.code})" for dept, level in departments)
    )
    programs = (
        db.query(AcademicProgram, AcademicLevel, AcademicDepartment)
        .join(AcademicLevel, AcademicProgram.level_id == AcademicLevel.id)
        .outerjoin(
            AcademicDepartment,
            AcademicProgram.department_id == AcademicDepartment.id,
        )
        .order_by(AcademicLevel.sort_order, AcademicProgram.code)
        .all()
    )
    program_bits = []
    for program, level, department in programs:
        dept_code = department.code if department is not None else ""
        program_bits.append(f"{program.code} ({level.code}/{dept_code})")
    lines.append("Programs: " + "; ".join(program_bits))
    grades = (
        db.query(AcademicGradeLevel, AcademicLevel)
        .join(AcademicLevel, AcademicGradeLevel.level_id == AcademicLevel.id)
        .order_by(AcademicLevel.sort_order, AcademicGradeLevel.sort_order)
        .all()
    )
    lines.append(
        "Grade levels: "
        + "; ".join(f"{grade.code} ({level.code})" for grade, level in grades)
    )
    strands = db.query(AcademicStrand).order_by(AcademicStrand.code).all()
    lines.append("Strands: " + ", ".join(strand.code for strand in strands))
    return lines


def _template_instruction_lines(db: Session, dataset: str) -> list[str]:
    lines = ["Required and optional fields"]
    if dataset == "student_academic":
        lines.extend(
            [
                "Required: student_id, educational_level",
                "College and graduate rows also require course_code and year_level.",
                "School rows require grade_level. Senior High rows also require strand.",
                "Name fields are optional review aids.",
                "Sample row: 202600001,Jane,,Doe,COLLEGE,CLA,ABCOM,Bachelor of Arts in Communication,1,,,2026-2027",
            ]
        )
    elif dataset == "academic_departments":
        lines.extend(
            [
                "Required: code, name, educational_level",
                "Sample row: COA,College of Accountancy,COLLEGE",
            ]
        )
    elif dataset == "academic_programs":
        lines.extend(
            [
                "Required: code, name, educational_level. Department required except Caregiving NC II.",
                "Sample row: ABCOM,Bachelor of Arts in Communication,COLLEGE,CLA",
            ]
        )
    elif dataset == "academic_structure":
        lines.extend(
            [
                "Required: educational_level and one of grade_level, course_code+year_level, or strand.",
                "Sample program year row: COLLEGE,CLA,ABCOM,1,,",
                "Sample grade row: SHS,,, ,Grade 11,STEM",
            ]
        )
    lines.extend(_catalog_instruction_lines(db))
    return lines


def _write_template_workbook(
    db: Session,
    dataset: str,
    headers: tuple[str, ...],
) -> tuple[bytes, str, str]:
    slug = _DATASET_SLUGS[dataset]
    workbook = Workbook()
    data_sheet = workbook.active
    if data_sheet is None:
        data_sheet = workbook.create_sheet("Template")
    else:
        data_sheet.title = "Template"
    data_sheet.append(list(headers))

    instructions = workbook.create_sheet("Instructions")
    for line in _template_instruction_lines(db, dataset):
        instructions.append([line])

    out = io.BytesIO()
    workbook.save(out)
    return (
        out.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        f"{slug}-template.xlsx",
    )


def build_template(
    dataset: str,
    format: str,
    db: Session | None = None,
) -> tuple[bytes, str, str]:
    if dataset not in _DATASETS:
        raise _invalid_import_mapping()
    export_format = _normalize_export_format(format)
    slug = _DATASET_SLUGS[dataset]
    if dataset == "student_academic":
        headers = _STUDENT_TEMPLATE_HEADERS
    else:
        headers = _CATALOG_TEMPLATE_HEADERS[dataset]
    if export_format == "csv":
        return _render_tabular(
            headers,
            [],
            format="csv",
            filename_stem=f"{slug}-template",
        )
    if db is None:
        raise _invalid_import_mapping()
    return _write_template_workbook(db, dataset, headers)


def _student_export_row(
    patron_id: int,
    patron: dict[str, Any],
    overlay: dict[str, Any],
) -> dict[str, Any]:
    year_or_grade = ""
    if overlay.get("year_level") is not None:
        year_or_grade = str(overlay["year_level"])
    elif overlay.get("grade_level"):
        year_or_grade = str(overlay["grade_level"])
    return {
        "student_number": overlay.get("student_number", ""),
        "patron_id": str(patron_id),
        "surname": patron.get("surname", ""),
        "firstname": patron.get("firstname", ""),
        "educational_level": overlay.get("educational_level", ""),
        "department": overlay.get("department") or "",
        "course_code": overlay.get("course_code") or "",
        "course_name": overlay.get("course_name") or "",
        "year_or_grade": year_or_grade,
        "strand": overlay.get("strand") or "",
        "academic_year": overlay.get("academic_year") or "",
    }


def _export_student_academic_rows(
    db: Session,
    client: KohaPatronHydration,
    filters: dict[str, Any],
) -> list[dict[str, Any]]:
    filter_map = filters or {}
    academic_filter_keys = (
        "academic_level",
        "academic_department",
        "program_code",
        "year_or_grade",
        "strand",
    )
    if any(filter_map.get(key) for key in academic_filter_keys):
        patron_ids = matching_patron_ids(
            db,
            academic_level=filter_map.get("academic_level"),
            academic_department=filter_map.get("academic_department"),
            program_code=filter_map.get("program_code"),
            year_or_grade=_year_or_grade_filter(filter_map.get("year_or_grade")),
            strand=filter_map.get("strand"),
        )
    else:
        patron_ids = [
            int(record.koha_patron_id)
            for record in db.query(PatronAcademicRecord)
            .order_by(PatronAcademicRecord.student_number)
            .all()
        ]

    query = build_patron_query(
        "",
        category_id=filter_map.get("category_id"),
        library_id=filter_map.get("library_id"),
        status=filter_map.get("status"),
        today=_manila_today(),
    )
    today = _manila_today()
    overlays = overlays_for_patrons(db, patron_ids)
    rows: list[dict[str, Any]] = []
    for patron_id in patron_ids:
        overlay = overlays.get(patron_id)
        if overlay is None:
            continue
        try:
            patron = client.get_patron(patron_id)
        except KohaNotFound:
            continue
        except KohaTimeoutError as exc:
            raise _patrons_unavailable() from exc
        except KohaError as exc:
            raise _patrons_unavailable() from exc
        if query is not None and not _row_matches_patron_query(patron, query, today):
            continue
        rows.append(_student_export_row(patron_id, patron, overlay))
    return rows


def _export_academic_departments(db: Session) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    query = (
        db.query(AcademicDepartment, AcademicLevel)
        .join(AcademicLevel, AcademicDepartment.level_id == AcademicLevel.id)
        .order_by(AcademicLevel.sort_order, AcademicDepartment.code)
    )
    for department, level in query:
        rows.append(
            {
                "code": department.code,
                "name": department.name,
                "educational_level": level.code,
            }
        )
    return rows


def _export_academic_programs(db: Session) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    query = (
        db.query(AcademicProgram, AcademicLevel, AcademicDepartment)
        .join(AcademicLevel, AcademicProgram.level_id == AcademicLevel.id)
        .outerjoin(
            AcademicDepartment,
            AcademicProgram.department_id == AcademicDepartment.id,
        )
        .order_by(AcademicLevel.sort_order, AcademicProgram.code)
    )
    for program, level, department in query:
        rows.append(
            {
                "code": program.code,
                "name": program.name,
                "educational_level": level.code,
                "department": department.code if department is not None else "",
            }
        )
    return rows


def _export_academic_structure(db: Session) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    program_years = (
        db.query(AcademicProgramYear, AcademicProgram, AcademicLevel, AcademicDepartment)
        .join(AcademicProgram, AcademicProgramYear.program_id == AcademicProgram.id)
        .join(AcademicLevel, AcademicProgram.level_id == AcademicLevel.id)
        .outerjoin(
            AcademicDepartment,
            AcademicProgram.department_id == AcademicDepartment.id,
        )
        .order_by(AcademicLevel.sort_order, AcademicProgram.code, AcademicProgramYear.year_level)
    )
    for year_row, program, level, department in program_years:
        rows.append(
            {
                "educational_level": level.code,
                "department": department.code if department is not None else "",
                "course_code": program.code,
                "year_level": str(year_row.year_level),
                "grade_level": "",
                "strand": "",
            }
        )

    grades = (
        db.query(AcademicGradeLevel, AcademicLevel)
        .join(AcademicLevel, AcademicGradeLevel.level_id == AcademicLevel.id)
        .order_by(AcademicLevel.sort_order, AcademicGradeLevel.sort_order)
    )
    for grade, level in grades:
        rows.append(
            {
                "educational_level": level.code,
                "department": "",
                "course_code": "",
                "year_level": "",
                "grade_level": grade.code,
                "strand": "",
            }
        )

    strands = db.query(AcademicStrand).order_by(AcademicStrand.code).all()
    for strand in strands:
        rows.append(
            {
                "educational_level": "SHS",
                "department": "",
                "course_code": "",
                "year_level": "",
                "grade_level": "",
                "strand": strand.code,
            }
        )
    return rows


def export_dataset(
    db: Session,
    client: KohaPatronHydration,
    *,
    dataset: str,
    format: str,
    filters: dict[str, Any],
    user_id: uuid.UUID | None = None,
) -> tuple[bytes, str, str, int]:
    if dataset not in _DATASETS:
        raise _invalid_import_mapping()

    filter_map = _normalize_export_filters(filters)

    if dataset == "student_academic":
        _validate_export_student_filters(db, client, filter_map)
        columns = _STUDENT_EXPORT_COLUMNS
        rows = _export_student_academic_rows(db, client, filter_map)
    elif dataset == "academic_departments":
        columns = _CATALOG_TEMPLATE_HEADERS["academic_departments"]
        rows = _export_academic_departments(db)
    elif dataset == "academic_programs":
        columns = _CATALOG_TEMPLATE_HEADERS["academic_programs"]
        rows = _export_academic_programs(db)
    else:
        columns = _CATALOG_TEMPLATE_HEADERS["academic_structure"]
        rows = _export_academic_structure(db)

    slug = _DATASET_SLUGS[dataset]
    content, media_type, filename = _render_tabular(
        columns,
        rows,
        format=format,
        filename_stem=f"{slug}-export",
    )
    row_count = len(rows)
    now = datetime.now(UTC)
    job = DataTransferJob(
        dataset_type=dataset,
        direction="export",
        filename=filename,
        actor_user_id=user_id,
        status="completed",
        counts={"exported_rows": row_count},
        completed_at=now,
    )
    db.add(job)
    db.flush()
    db.add(
        AuditLog(
            user_id=user_id,
            action="exports.execute",
            module="import_export",
            entity_type="data_transfer_job",
            entity_id=str(job.id),
            details={
                "job_id": str(job.id),
                "dataset": dataset,
                "status": "completed",
                "counts": {"exported_rows": row_count},
            },
        )
    )
    db.flush()
    return content, media_type, filename, row_count


def error_report(db: Session, job_id: uuid.UUID) -> tuple[bytes, str, str]:
    job = db.get(DataTransferJob, job_id)
    if job is None or job.direction != "import":
        raise _not_found()
    if job.status == "preview" and _preview_is_overdue(job):
        _expire_preview_job(db, job)
        raise _import_expired()
    if job.status == "expired":
        raise _import_expired()

    stored_rows = (
        db.query(DataTransferJobRow)
        .filter_by(job_id=job.id)
        .order_by(DataTransferJobRow.row_number)
        .all()
    )
    error_rows: list[dict[str, Any]] = []
    for row in stored_rows:
        for item in row.errors or []:
            error_rows.append(
                {
                    "source_file": item.get("source_file", job.filename),
                    "row_number": item.get("row_number", row.row_number),
                    "student_id": item.get("student_id", ""),
                    "field": item.get("field", ""),
                    "reason": item.get("reason", ""),
                }
            )

    slug = _DATASET_SLUGS.get(job.dataset_type, job.dataset_type)
    short_id = str(job.id).split("-")[0]
    content, media_type, _filename = _render_tabular(
        _ERROR_REPORT_COLUMNS,
        error_rows,
        format="csv",
        filename_stem=f"{slug}-{short_id}-errors",
    )
    return content, media_type, f"{slug}-{short_id}-errors.csv"