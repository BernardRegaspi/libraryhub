import uuid
from datetime import UTC, datetime, timedelta

import pytest

from sqlalchemy import text

from app.models.academic import (
    AcademicDepartment,
    AcademicProgram,
    DataTransferJob,
    DataTransferJobRow,
)
from app.models.identity import AuditLog
from app.services.import_export import (
    ImportExportError,
    confirm_job,
    create_preview_job,
)
from app.services.patron_academics import overlay_for_patron

COLLEGE_CSV = (
    "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
    "202621671,Añes,Francis Jeff,Selga,Male,1,ABCOM,Bachelor of Arts in Communication\n"
).encode("utf-8")

admin_id = None


class FakeKoha:
    def __init__(self, *, by_card: dict[str, list[dict]] | None = None) -> None:
        self._by_card = by_card or {}

    def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
        import json

        query = json.loads(params["q"])
        card = str(query.get("cardnumber", "")).strip()
        return list(self._by_card.get(card, []))


NEW_PROGRAM_CSV = (
    "code,name,educational_level,department\n"
    "NEWPROG,New Program Name,COLLEGE,CLA\n"
).encode("utf-8")

UPDATE_PROGRAM_CSV = (
    "code,name,educational_level,department\n"
    "ABCOM,Updated Communication Name,COLLEGE,CLA\n"
).encode("utf-8")

CAREGIVING_UPDATE_CSV = (
    "code,name,educational_level\n"
    "CAREGIVING-II,Caregiving NC II Updated,COLLEGE\n"
).encode("utf-8")

STRUCTURE_YEAR_CSV = (
    "educational_level,course_code,year_level\n"
    "COLLEGE,ABCOM,6\n"
).encode("utf-8")

STRUCTURE_YEAR_LABEL_CSV = (
    "educational_level,course_code,year_level\n"
    "COLLEGE,ABCOM,Year 1\n"
).encode("utf-8")

STRUCTURE_YEAR_ONLY_CSV = (
    "educational_level,year_level\n"
    "COLLEGE,6\n"
).encode("utf-8")

STRUCTURE_UNKNOWN_PROGRAM_CSV = (
    "educational_level,course_code,year_level\n"
    "COLLEGE,NOTAREAL,1\n"
).encode("utf-8")

STRUCTURE_DEPARTMENT_ONLY_CSV = (
    "educational_level,department\n"
    "COLLEGE,CLA\n"
).encode("utf-8")

STRUCTURE_PROGRAM_WITHOUT_YEAR_CSV = (
    "educational_level,course_code\n"
    "COLLEGE,ABCOM\n"
).encode("utf-8")


def fake_koha_with_card(cardnumber: str, *, patron_id: int) -> FakeKoha:
    return FakeKoha(
        by_card={
            cardnumber: [
                {
                    "patron_id": patron_id,
                    "cardnumber": cardnumber,
                    "firstname": "Francis",
                    "surname": "Añes",
                }
            ]
        }
    )


def preview_college_job(db):
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college.csv",
        content=COLLEGE_CSV,
        user_id=None,
    )
    return job


def test_confirm_writes_only_insert_and_update_rows(db):
    job = preview_college_job(db)
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    overlay = overlay_for_patron(db, 17333)
    assert overlay is not None
    assert overlay["course_code"] == "ABCOM"


def test_failed_confirm_rolls_back(db, monkeypatch):
    job = preview_college_job(db)
    monkeypatch.setattr(
        "app.services.import_export.save_overlay",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    with pytest.raises(RuntimeError):
        confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.rollback()
    assert overlay_for_patron(db, 17333) is None


def test_failed_confirm_persists_failed_status_after_rollback(db, monkeypatch):
    """Matches confirm route: no commit on write failure; session may roll back afterward."""
    job = preview_college_job(db)
    job_id = uuid.UUID(job["id"])
    db.commit()
    monkeypatch.setattr(
        "app.services.import_export.save_overlay",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    with pytest.raises(RuntimeError):
        confirm_job(db, job_id, user_id=admin_id)
    db.rollback()
    assert overlay_for_patron(db, 17333) is None
    refreshed = db.get(DataTransferJob, job_id)
    assert refreshed is not None
    assert refreshed.status == "failed"


def test_confirm_non_preview_job_returns_import_not_ready(db):
    job = preview_college_job(db)
    row = db.get(DataTransferJob, uuid.UUID(job["id"]))
    assert row is not None
    row.status = "completed"
    db.flush()
    with pytest.raises(ImportExportError) as exc:
        confirm_job(db, row.id, user_id=admin_id)
    assert exc.value.status_code == 409
    assert exc.value.code == "import_not_ready"
    assert exc.value.message == "That import is not ready to confirm."


def test_confirm_after_expiry_returns_import_expired(db):
    job = preview_college_job(db)
    row = db.get(DataTransferJob, uuid.UUID(job["id"]))
    assert row is not None
    row.preview_expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.flush()
    with pytest.raises(ImportExportError) as exc:
        confirm_job(db, row.id, user_id=admin_id)
    assert exc.value.status_code == 409
    assert exc.value.code == "import_expired"
    assert exc.value.message == "That import preview has expired."
    db.commit()
    refreshed = db.get(DataTransferJob, row.id)
    assert refreshed is not None
    assert refreshed.status == "expired"
    assert db.query(DataTransferJobRow).filter_by(job_id=row.id).count() == 0


def test_confirm_academic_programs_preview_writes_new_program(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_programs",
        educational_level=None,
        academic_year=None,
        filename="programs.csv",
        content=NEW_PROGRAM_CSV,
        user_id=None,
    )
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    program = db.query(AcademicProgram).filter_by(code="NEWPROG").one_or_none()
    assert program is not None
    assert program.name == "New Program Name"
    department = db.get(AcademicDepartment, program.department_id)
    assert department is not None
    assert department.code == "CLA"


def test_confirm_academic_programs_preview_updates_program(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_programs",
        educational_level=None,
        academic_year=None,
        filename="programs.csv",
        content=UPDATE_PROGRAM_CSV,
        user_id=None,
    )
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    program = db.query(AcademicProgram).filter_by(code="ABCOM").one()
    assert program.name == "Updated Communication Name"


def test_confirm_caregiving_program_keeps_null_department(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_programs",
        educational_level=None,
        academic_year=None,
        filename="programs.csv",
        content=CAREGIVING_UPDATE_CSV,
        user_id=None,
    )
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    program = db.query(AcademicProgram).filter_by(code="CAREGIVING-II").one()
    assert program.department_id is None
    assert program.name == "Caregiving NC II Updated"


def test_confirm_academic_structure_preview_writes_stored_year_level(db):
    before = db.execute(
        text(
            """
            SELECT count(*)
            FROM libraryhub.academic_program_years y
            JOIN libraryhub.academic_programs p ON p.id = y.program_id
            WHERE p.code = 'ABCOM' AND y.year_level = 6
            """
        )
    ).scalar_one()
    assert before == 0
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_structure",
        educational_level=None,
        academic_year=None,
        filename="structure.csv",
        content=STRUCTURE_YEAR_CSV,
        user_id=None,
    )
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"][0]["preview"]["year_level"] == "6"
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    after = db.execute(
        text(
            """
            SELECT count(*)
            FROM libraryhub.academic_program_years y
            JOIN libraryhub.academic_programs p ON p.id = y.program_id
            WHERE p.code = 'ABCOM' AND y.year_level = 6
            """
        )
    ).scalar_one()
    assert after == 1


def test_confirm_academic_structure_preview_normalizes_year_one_label(db):
    db.execute(
        text(
            """
            DELETE FROM libraryhub.academic_program_years y
            USING libraryhub.academic_programs p
            WHERE y.program_id = p.id AND p.code = 'ABCOM' AND y.year_level = 1
            """
        )
    )
    db.flush()
    before = db.execute(
        text(
            """
            SELECT count(*)
            FROM libraryhub.academic_program_years y
            JOIN libraryhub.academic_programs p ON p.id = y.program_id
            WHERE p.code = 'ABCOM' AND y.year_level = 1
            """
        )
    ).scalar_one()
    assert before == 0
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_structure",
        educational_level=None,
        academic_year=None,
        filename="structure.csv",
        content=STRUCTURE_YEAR_LABEL_CSV,
        user_id=None,
    )
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"][0]["preview"]["year_level"] == "Year 1"
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    after = db.execute(
        text(
            """
            SELECT count(*)
            FROM libraryhub.academic_program_years y
            JOIN libraryhub.academic_programs p ON p.id = y.program_id
            WHERE p.code = 'ABCOM' AND y.year_level = 1
            """
        )
    ).scalar_one()
    assert after == 1


def test_confirm_academic_structure_year_only_row_fails_without_false_success(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_structure",
        educational_level=None,
        academic_year=None,
        filename="structure.csv",
        content=STRUCTURE_YEAR_ONLY_CSV,
        user_id=None,
    )
    job_id = uuid.UUID(job["id"])
    db.commit()
    with pytest.raises(ImportExportError) as exc:
        confirm_job(db, job_id, user_id=admin_id)
    assert exc.value.code == "import_not_ready"
    db.rollback()
    refreshed = db.get(DataTransferJob, job_id)
    assert refreshed is not None
    assert refreshed.status == "failed"
    assert refreshed.status != "completed"


def test_confirm_academic_structure_department_only_row_fails_without_false_success(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_structure",
        educational_level=None,
        academic_year=None,
        filename="structure.csv",
        content=STRUCTURE_DEPARTMENT_ONLY_CSV,
        user_id=None,
    )
    job_id = uuid.UUID(job["id"])
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"]
    preview = valid_tab["rows"][0]["preview"]
    assert preview.get("department") == "CLA"
    assert "grade_level" not in preview
    assert "year_level" not in preview
    assert "strand" not in preview
    db.commit()
    with pytest.raises(ImportExportError) as exc:
        confirm_job(db, job_id, user_id=admin_id)
    assert exc.value.code == "import_not_ready"
    db.rollback()
    refreshed = db.get(DataTransferJob, job_id)
    assert refreshed is not None
    assert refreshed.status == "failed"
    assert refreshed.status != "completed"


def test_confirm_academic_structure_program_without_year_fails_without_false_success(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_structure",
        educational_level=None,
        academic_year=None,
        filename="structure.csv",
        content=STRUCTURE_PROGRAM_WITHOUT_YEAR_CSV,
        user_id=None,
    )
    job_id = uuid.UUID(job["id"])
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"]
    preview = valid_tab["rows"][0]["preview"]
    assert preview.get("course_code") == "ABCOM"
    assert "year_level" not in preview
    db.commit()
    with pytest.raises(ImportExportError) as exc:
        confirm_job(db, job_id, user_id=admin_id)
    assert exc.value.code == "import_not_ready"
    db.rollback()
    refreshed = db.get(DataTransferJob, job_id)
    assert refreshed is not None
    assert refreshed.status == "failed"
    assert refreshed.status != "completed"


def test_confirm_academic_structure_unwritable_row_leaves_job_failed(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_structure",
        educational_level=None,
        academic_year=None,
        filename="structure.csv",
        content=STRUCTURE_UNKNOWN_PROGRAM_CSV,
        user_id=None,
    )
    job_id = uuid.UUID(job["id"])
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"]
    db.commit()
    with pytest.raises(ImportExportError) as exc:
        confirm_job(db, job_id, user_id=admin_id)
    assert exc.value.code == "import_not_ready"
    db.rollback()
    refreshed = db.get(DataTransferJob, job_id)
    assert refreshed is not None
    assert refreshed.status == "failed"
    assert refreshed.status != "preview"


def test_confirm_audit_details_include_completed_status(db):
    job = preview_college_job(db)
    confirm_job(db, uuid.UUID(job["id"]), user_id=admin_id)
    db.commit()
    audit = (
        db.query(AuditLog)
        .filter_by(action="imports.confirm")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.details["status"] == "completed"
    assert audit.details["dataset"] == "student_academic"
    assert "student_id" not in str(audit.details)