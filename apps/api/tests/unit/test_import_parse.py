import io
import re
import zipfile

import openpyxl
import pytest

from app.services.import_export import (
    ImportExportError,
    normalize_academic_row,
    parse_tabular_file,
    suggest_mapping,
)

_MAX_BYTES = 5 * 1024 * 1024


def test_college_csv_maps_student_number():
    content = (
        "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
        "202621671,Añes,Francis Jeff,Selga,Male,1,ABCOM,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    table = parse_tabular_file("college.csv", content)
    mapping = suggest_mapping(table.headers, "student_academic")
    assert mapping["Student No."] == "student_id"
    assert mapping["Program Code"] == "course_code"
    assert mapping["Surname"] == "lastname"
    assert mapping["First Name"] == "firstname"
    assert mapping["Middle Name"] == "middlename"
    assert table.rows[0]["Student No."] == "202621671"


def test_basic_education_skips_title_row():
    content = (
        "ENROLLED STUDENTS,,,,,\n"
        "Student Number,Name of Student,Sex,Grade Level,Strand,Date Enlisted\n"
        "227151443,\"Ababa, Marjho\",F,Grade 11,NMRC,2026-05-21\n"
    ).encode("utf-8")
    table = parse_tabular_file("shs.csv", content)
    mapping = suggest_mapping(table.headers, "student_academic")
    assert mapping["Student Number"] == "student_id"
    assert mapping["Grade Level"] == "grade_level"
    assert mapping["Strand"] == "strand"
    assert table.rows[0]["Student Number"] == "227151443"


def test_rejects_bad_extension():
    with pytest.raises(ImportExportError) as exc:
        parse_tabular_file("notes.txt", b"a,b\n1,2\n")
    assert exc.value.status_code == 422
    assert exc.value.code == "invalid_import_file"


def test_rejects_oversize_file():
    content = b"x" * (_MAX_BYTES + 1)
    with pytest.raises(ImportExportError) as exc:
        parse_tabular_file("big.csv", content)
    assert exc.value.code == "invalid_import_file"


def test_csv_utf8_bom():
    content = "\ufeffStudent Number,Grade Level\n227151443,Grade 11\n".encode("utf-8")
    table = parse_tabular_file("bom.csv", content)
    assert table.headers[0] == "Student Number"
    assert table.rows[0]["Student Number"] == "227151443"


def test_xlsx_first_sheet():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Student Number", "Grade Level", "Strand"])
    ws.append(["227151443", "Grade 11", "NMRC"])
    buf = io.BytesIO()
    wb.save(buf)
    table = parse_tabular_file("enrolled.XLSX", buf.getvalue())
    assert table.headers == ["Student Number", "Grade Level", "Strand"]
    assert table.rows[0]["Grade Level"] == "Grade 11"


def test_template_headers_map_to_themselves():
    headers = [
        "firstname",
        "middlename",
        "lastname",
        "educational_level",
        "department",
        "academic_year",
    ]
    mapping = suggest_mapping(headers, "student_academic")
    assert mapping["firstname"] == "firstname"
    assert mapping["educational_level"] == "educational_level"
    assert mapping["academic_year"] == "academic_year"


def test_unknown_headers_stay_unmapped():
    mapping = suggest_mapping(["Name of Student", "Sex"], "student_academic")
    assert "Name of Student" not in mapping
    assert "Sex" not in mapping


def test_normalize_year_level():
    row = normalize_academic_row(
        {"year_level": "  Year 1  ", "course_code": "ABCOM"},
        level_code="COLLEGE",
    )
    assert row["year_level"] == "1"
    assert row["course_code"] == "ABCOM"

    assert normalize_academic_row({"year_level": "1"}, level_code="COLLEGE")["year_level"] == "1"


def test_normalize_grade_level():
    row = normalize_academic_row(
        {"grade_level": "grade 11", "strand": "nmrc"},
        level_code="SHS",
    )
    assert row["grade_level"] == "Grade 11"
    assert row["strand"] == "nmrc"


def test_normalize_preschool_grade():
    row = normalize_academic_row({"grade_level": "  kindergarten  "}, level_code="PRESCHOOL")
    assert row["grade_level"] == "Kindergarten"


def test_normalize_leaves_unknown_unchanged():
    row = normalize_academic_row(
        {"grade_level": "  Not A Grade  ", "year_level": "Year 9"},
        level_code="GRADE",
    )
    assert row["grade_level"] == "Not A Grade"
    assert row["year_level"] == "Year 9"


def test_case_insensitive_extension():
    table = parse_tabular_file("DATA.CsV", b"Student Number\n1\n")
    assert table.headers == ["Student Number"]


def test_college_csv_skips_leading_blank_row():
    content = (
        "\n"
        "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
        "202621671,Añes,Francis Jeff,Selga,Male,1,ABCOM,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    table = parse_tabular_file("college.csv", content)
    mapping = suggest_mapping(table.headers, "student_academic")
    assert mapping["Student No."] == "student_id"
    assert table.rows[0]["Student No."] == "202621671"


def test_basic_education_skips_leading_blank_line_before_title():
    content = (
        "\n"
        "ENROLLED STUDENTS,,,,,\n"
        "Student Number,Name of Student,Sex,Grade Level,Strand,Date Enlisted\n"
        "227151443,\"Ababa, Marjho\",F,Grade 11,NMRC,2026-05-21\n"
    ).encode("utf-8")
    table = parse_tabular_file("shs.csv", content)
    mapping = suggest_mapping(table.headers, "student_academic")
    assert mapping["Student Number"] == "student_id"
    assert mapping["Grade Level"] == "grade_level"
    assert table.rows[0]["Student Number"] == "227151443"


def _xlsx_bytes_without_sheets() -> bytes:
    wb = openpyxl.Workbook()
    saved = io.BytesIO()
    wb.save(saved)
    in_buf = io.BytesIO(saved.getvalue())
    out_buf = io.BytesIO()
    with zipfile.ZipFile(in_buf, "r") as zin, zipfile.ZipFile(out_buf, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/workbook.xml":
                text = data.decode("utf-8")
                text = re.sub(
                    r"<sheets>.*?</sheets>",
                    "<sheets/>",
                    text,
                    count=1,
                    flags=re.DOTALL,
                )
                data = text.encode("utf-8")
            zout.writestr(item, data)
    return out_buf.getvalue()


def test_xlsx_with_no_worksheets_is_invalid():
    with pytest.raises(ImportExportError) as exc:
        parse_tabular_file("empty.xlsx", _xlsx_bytes_without_sheets())
    assert exc.value.status_code == 422
    assert exc.value.code == "invalid_import_file"
    assert exc.value.message == "That import file is not valid."