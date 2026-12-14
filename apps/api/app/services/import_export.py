from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from openpyxl import load_workbook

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
    del dataset  # reserved for future dataset-specific rules
    mapping: dict[str, str] = {}
    for header in headers:
        key = _normalize_header_key(header)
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