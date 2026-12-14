import csv
import io

import pytest

from app.schemas.academic import AcademicWrite
from app.services.import_export import (
    ImportExportError,
    build_template,
    error_report,
    export_dataset,
)
from app.services.patron_academics import save_overlay


class FakeKoha:
    def __init__(self, patrons: dict[int, dict] | None = None) -> None:
        self._patrons = patrons or {}

    def get_patron(self, patron_id: int, *, embed: str | None = None) -> dict:
        if patron_id not in self._patrons:
            from app.integrations.koha.exceptions import KohaNotFound

            raise KohaNotFound("missing")
        return dict(self._patrons[patron_id])

    def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
        return []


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
    finally:
        workbook.close()


def test_export_omits_sensitive_fields(db):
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