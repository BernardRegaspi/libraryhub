import csv
import io

import pytest

from app.schemas.academic import AcademicWrite
from app.services.import_export import (
    ImportExportError,
    build_template,
    error_report,
    export_dataset,
    get_import_job,
    list_import_jobs,
    parse_tabular_file,
)
from app.models.academic import PatronAcademicRecord
from app.services.patron_academics import save_overlay


def _clear_academic_overlays(db) -> None:
    """Hide committed overlays for this test; db fixture rollback restores them."""
    db.query(PatronAcademicRecord).delete()
    db.flush()


class FakeKoha:
    def __init__(self, patrons: dict[int, dict] | None = None) -> None:
        self._patrons = patrons or {}

    def get_patron(self, patron_id: int, *, embed: str | None = None) -> dict:
        if patron_id not in self._patrons:
            from app.integrations.koha.exceptions import KohaNotFound

            raise KohaNotFound()
        return dict(self._patrons[patron_id])

    def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
        return []

    def list_patron_categories(self) -> list[dict]:
        return [{"patron_category_id": "ST", "name": "Student"}]

    def library_names(self) -> dict[str, str]:
        return {"CPL": "College Library"}


def _save_college(db, patron_id: int, student_number: str) -> None:
    save_overlay(
        db,
        patron_id=patron_id,
        student_number=student_number,
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()


def test_student_template_headers():
    content, media, filename = build_template("student_academic", "csv")
    text = content.decode("utf-8-sig")
    assert text.splitlines()[0] == (
        "student_id,firstname,middlename,lastname,educational_level,department,"
        "course_code,course_name,year_level,grade_level,strand,academic_year"
    )
    assert filename.endswith(".csv")
    assert media == "text/csv"


def test_student_template_xlsx_has_instructions_sheet(db):
    content, media, filename = build_template("student_academic", "xlsx", db)
    assert filename.endswith(".xlsx")
    assert "spreadsheetml" in media
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), read_only=True)
    try:
        assert "Instructions" in workbook.sheetnames
        data_name = next(name for name in workbook.sheetnames if name != "Instructions")
        data_sheet = workbook[data_name]
        first_row = [cell.value for cell in next(data_sheet.iter_rows(min_row=1, max_row=1))]
        assert first_row[0] == "student_id"
        assert workbook.sheetnames[0] == data_name
    finally:
        workbook.close()


def test_parse_student_xlsx_template_sees_student_id_header(db):
    content, _, filename = build_template("student_academic", "xlsx", db)
    table = parse_tabular_file(filename, content)
    assert "student_id" in table.headers


def test_export_omits_sensitive_fields(db):
    _clear_academic_overlays(db)
    _save_college(db, 99001, "SN-99001")
    fake_koha = FakeKoha(
        {
            99001: {
                "patron_id": 99001,
                "surname": "Doe",
                "firstname": "Jane",
                "date_of_birth": "2000-01-01",
                "address": "Secret St",
            }
        }
    )
    content, _media, _filename, count = export_dataset(
        db, fake_koha, dataset="student_academic", format="csv", filters={}
    )
    header = content.decode("utf-8-sig").splitlines()[0]
    assert "date_of_birth" not in header
    assert "address" not in header
    assert count == 1
    assert "student_number,patron_id,surname,firstname" in header


def test_export_escapes_formula_cells(db):
    _clear_academic_overlays(db)
    _save_college(db, 99002, "=CMD")
    fake_koha = FakeKoha(
        {99002: {"patron_id": 99002, "surname": "+evil", "firstname": "@bad"}}
    )
    content, _, _, count = export_dataset(
        db, fake_koha, dataset="student_academic", format="csv", filters={}
    )
    assert count == 1
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    row = next(reader)
    assert row["student_number"].startswith("'")
    assert row["surname"].startswith("'")
    assert row["firstname"].startswith("'")


def test_export_xlsx_headers_row_count_and_formula_escape(db):
    from openpyxl import load_workbook

    _clear_academic_overlays(db)
    _save_college(db, 99004, "=XLSX")
    fake_koha = FakeKoha(
        {99004: {"patron_id": 99004, "surname": "+x", "firstname": "Pat"}}
    )
    content, media, filename, count = export_dataset(
        db, fake_koha, dataset="student_academic", format="xlsx", filters={}
    )
    assert count == 1
    assert filename.endswith(".xlsx")
    assert "spreadsheetml" in media
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = workbook.active
        headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
        assert headers[0] == "student_number"
        data_rows = list(sheet.iter_rows(min_row=2, values_only=True))
        assert len(data_rows) == 1
        assert str(data_rows[0][0]).startswith("'")
        assert str(data_rows[0][2]).startswith("'")
    finally:
        workbook.close()


def test_export_unknown_status_raises_invalid_search(db):
    with pytest.raises(ImportExportError) as exc:
        export_dataset(
            db,
            FakeKoha(),
            dataset="student_academic",
            format="csv",
            filters={"status": "bogus"},
        )
    assert exc.value.code == "invalid_search"


def test_export_unknown_category_id_raises_invalid_search(db):
    with pytest.raises(ImportExportError) as exc:
        export_dataset(
            db,
            FakeKoha(),
            dataset="student_academic",
            format="csv",
            filters={"category_id": "NOTACAT"},
        )
    assert exc.value.code == "invalid_search"
    assert exc.value.message == "That search is not valid."


def test_export_unknown_library_id_raises_invalid_search(db):
    with pytest.raises(ImportExportError) as exc:
        export_dataset(
            db,
            FakeKoha(),
            dataset="student_academic",
            format="csv",
            filters={"library_id": "NOTALIB"},
        )
    assert exc.value.code == "invalid_search"
    assert exc.value.message == "That search is not valid."


def test_export_padded_academic_department_exports_matching_rows(db):
    _save_college(db, 99007, "SN-99007")
    fake_koha = FakeKoha(
        {99007: {"patron_id": 99007, "surname": "Pad", "firstname": "Ded"}}
    )
    content, _, _, count = export_dataset(
        db,
        fake_koha,
        dataset="student_academic",
        format="csv",
        filters={"academic_department": "CLA "},
    )
    assert count == 1
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    row = next(reader)
    assert row["student_number"] == "SN-99007"


def test_export_unknown_academic_department_raises_invalid_search(db):
    with pytest.raises(ImportExportError) as exc:
        export_dataset(
            db,
            FakeKoha(),
            dataset="student_academic",
            format="csv",
            filters={"academic_department": "NOTADEPT"},
        )
    assert exc.value.code == "invalid_search"
    assert exc.value.message == "That search is not valid."


def test_export_unknown_program_code_raises_invalid_search(db):
    with pytest.raises(ImportExportError) as exc:
        export_dataset(
            db,
            FakeKoha(),
            dataset="student_academic",
            format="csv",
            filters={"program_code": "NOTAPROG"},
        )
    assert exc.value.code == "invalid_search"
    assert exc.value.message == "That search is not valid."


def test_get_export_job_detail_returns_header(db):
    from app.models.academic import DataTransferJob

    _clear_academic_overlays(db)
    _save_college(db, 99006, "SN-99006")
    fake_koha = FakeKoha({99006: {"patron_id": 99006, "surname": "Kay", "firstname": "Mo"}})
    export_dataset(
        db,
        fake_koha,
        dataset="student_academic",
        format="csv",
        filters={},
        user_id=None,
    )
    db.flush()
    job = (
        db.query(DataTransferJob)
        .filter_by(direction="export")
        .order_by(DataTransferJob.created_at.desc())
        .first()
    )
    assert job is not None
    detail = get_import_job(db, job.id)
    assert detail["id"] == str(job.id)
    assert detail["dataset"] == "student_academic"
    assert detail["status"] == "completed"
    assert detail["counts"].get("exported_rows") == 1
    assert "tabs" not in detail


def test_successful_export_persisted_in_history(db):
    from app.models.academic import DataTransferJob

    _clear_academic_overlays(db)
    _save_college(db, 99005, "SN-99005")
    fake_koha = FakeKoha({99005: {"patron_id": 99005, "surname": "Lee", "firstname": "Sam"}})
    export_dataset(
        db,
        fake_koha,
        dataset="student_academic",
        format="csv",
        filters={},
        user_id=None,
    )
    db.flush()
    job = (
        db.query(DataTransferJob)
        .filter_by(direction="export")
        .order_by(DataTransferJob.created_at.desc())
        .first()
    )
    assert job is not None
    history = list_import_jobs(db)
    export_items = [item for item in history["items"] if item["id"] == str(job.id)]
    assert len(export_items) == 1
    item = export_items[0]
    assert item["dataset"] == "student_academic"
    assert item["status"] == "completed"
    assert item["counts"].get("exported_rows") == 1
    assert "student_number" not in str(item)


def test_export_patrons_unavailable(db):
    _save_college(db, 99003, "SN-99003")

    class BrokenKoha:
        def get_patron(self, patron_id: int, *, embed: str | None = None) -> dict:
            from app.integrations.koha.exceptions import KohaError

            raise KohaError()

        def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
            return []

    with pytest.raises(ImportExportError) as exc:
        export_dataset(
            db,
            BrokenKoha(),
            dataset="student_academic",
            format="csv",
            filters={},
        )
    assert exc.value.code == "patrons_unavailable"


def test_unknown_dataset_template_raises():
    with pytest.raises(ImportExportError) as exc:
        build_template("not_a_dataset", "csv")
    assert exc.value.code == "invalid_import_mapping"


def test_error_report_csv_columns(db):
    from app.models.academic import DataTransferJob, DataTransferJobRow

    job = DataTransferJob(
        dataset_type="student_academic",
        direction="import",
        filename="college.csv",
        status="preview",
        counts={},
    )
    db.add(job)
    db.flush()
    db.add(
        DataTransferJobRow(
            job_id=job.id,
            row_number=2,
            classification="invalid",
            row_payload={"student_id": "ABC"},
            errors=[
                {
                    "source_file": "college.csv",
                    "row_number": 2,
                    "student_id": "ABC",
                    "field": "course_code",
                    "reason": "Unknown program.",
                }
            ],
        )
    )
    db.commit()

    content, media, filename = error_report(db, job.id)
    assert media == "text/csv"
    assert filename.endswith("-errors.csv")
    text = content.decode("utf-8-sig")
    assert text.splitlines()[0] == "source_file,row_number,student_id,field,reason"
    assert "college.csv,2,ABC,course_code,Unknown program." in text