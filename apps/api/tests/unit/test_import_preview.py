import json
import uuid

import pytest

from app.integrations.koha.exceptions import KohaAuthError, KohaConnectionError, KohaTimeoutError
from app.schemas.academic import AcademicWrite
from app.services.import_export import ImportExportError, create_preview_job, apply_mapping
from app.services.patron_academics import overlay_for_patron, save_overlay

COLLEGE_CSV = (
    "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
    "202621671,Añes,Francis Jeff,Selga,Male,1,ABCOM,Bachelor of Arts in Communication\n"
).encode("utf-8")

UNKNOWN_PROGRAM_CSV = (
    "Student No.,Year Level,Program Code,Program Name\n"
    "202621671,1,NOTAREAL,Fake Program\n"
).encode("utf-8")

DEPARTMENTS_CSV = (
    "code,name,educational_level\n"
    "TESTDEPT,Test Department,COLLEGE\n"
).encode("utf-8")


class FakeKoha:
    def __init__(self, *, by_card: dict[str, list[dict]] | None = None) -> None:
        self._by_card = by_card or {}
        self.search_calls: list[dict] = []

    def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
        self.search_calls.append(params)
        query = json.loads(params["q"])
        cards = _query_cardnumbers(query)
        rows: list[dict] = []
        for card in cards:
            rows.extend(self._by_card.get(card, []))
        return rows


def _query_cardnumbers(query: dict) -> list[str]:
    if "cardnumber" in query:
        return [str(query["cardnumber"]).strip()]
    branches = query.get("-or")
    if isinstance(branches, list):
        return [
            str(branch["cardnumber"]).strip()
            for branch in branches
            if isinstance(branch, dict) and branch.get("cardnumber")
        ]
    return []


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


def test_preview_looks_up_cardnumbers_in_batches(db):
    lines = ["Student No.,Year Level,Program Code,Program Name"]
    by_card: dict[str, list[dict]] = {}
    for index in range(1, 102):
        card = f"C{index:05d}"
        lines.append(f"{card},1,ABCOM,Bachelor of Arts in Communication")
        if index == 101:
            continue
        patrons = [{"patron_id": 80000 + index, "cardnumber": card}]
        if index == 50:
            patrons.append({"patron_id": 90050, "cardnumber": card})
        by_card[card] = patrons
    client = FakeKoha(by_card=by_card)
    job = create_preview_job(
        db,
        client=client,
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college-batch.csv",
        content=("\n".join(lines) + "\n").encode("utf-8"),
        user_id=None,
    )
    assert len(client.search_calls) <= 2
    assert job["counts"]["valid"] == 99
    assert job["counts"]["unmatched"] == 1
    assert job["counts"]["conflicts"] == 1


def test_preview_does_not_write_overlay(db):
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
    db.commit()
    assert job["counts"]["matched"] == 1
    assert overlay_for_patron(db, 17333) is None


def test_unknown_program_is_invalid(db):
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college.csv",
        content=UNKNOWN_PROGRAM_CSV,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["missing_academic_information"] == 0


def test_preview_counts_include_successfully_written_rows(db):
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
    db.commit()
    assert job["counts"]["successfully_written_rows"] == 0


def test_matched_row_with_existing_overlay_classified_update(db):
    save_overlay(
        db,
        patron_id=17333,
        student_number="202621671",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=2,
        ),
        user_id=None,
    )
    db.commit()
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
    db.commit()
    assert job["counts"]["to_update"] == 1


def test_duplicate_student_number_in_job(db):
    content = (
        "Student No.,Year Level,Program Code\n"
        "202621671,1,ABCOM\n"
        "202621671,1,ABCOM\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="dup.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["duplicate"] == 1


def test_unmatched_when_no_koha_patron(db):
    job = create_preview_job(
        db,
        client=FakeKoha(by_card={}),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college.csv",
        content=COLLEGE_CSV,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["unmatched"] == 1


def test_koha_unavailable_raises_patrons_unavailable(db):
    class FailingKoha:
        def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
            raise KohaConnectionError

    with pytest.raises(ImportExportError) as exc:
        create_preview_job(
            db,
            client=FailingKoha(),
            dataset="student_academic",
            educational_level="COLLEGE",
            academic_year=None,
            filename="college.csv",
            content=COLLEGE_CSV,
            user_id=None,
        )
    assert exc.value.status_code == 503
    assert exc.value.code == "patrons_unavailable"


@pytest.mark.parametrize("koha_exc", [KohaTimeoutError, KohaAuthError])
def test_koha_timeout_or_auth_raises_patrons_unavailable(db, koha_exc):
    class FailingKoha:
        def search_patrons(self, params: dict, *, embed: str | None = None) -> list[dict]:
            raise koha_exc()

    with pytest.raises(ImportExportError) as exc:
        create_preview_job(
            db,
            client=FailingKoha(),
            dataset="student_academic",
            educational_level="COLLEGE",
            academic_year=None,
            filename="college.csv",
            content=COLLEGE_CSV,
            user_id=None,
        )
    assert exc.value.status_code == 503
    assert exc.value.code == "patrons_unavailable"
    assert exc.value.message == "Patron records are unavailable. Try again."
    assert overlay_for_patron(db, 17333) is None


CAREGIVING_PROGRAM_CSV = (
    "code,name,educational_level\n"
    "CAREGIVING-II,Caregiving NC II,COLLEGE\n"
).encode("utf-8")

ABCOM_PROGRAM_NO_DEPT_CSV = (
    "code,name,educational_level,department\n"
    "ABCOM,Bachelor of Arts in Communication,COLLEGE,\n"
).encode("utf-8")


def test_academic_programs_caregiving_blank_department_preview_valid(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_programs",
        educational_level=None,
        academic_year=None,
        filename="programs.csv",
        content=CAREGIVING_PROGRAM_CSV,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["valid"] == 1
    assert job["counts"]["invalid"] == 0
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"][0]["preview"]["code"] == "CAREGIVING-II"
    assert valid_tab["rows"][0]["preview"].get("department") is None


def test_academic_programs_other_program_blank_department_invalid(db):
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_programs",
        educational_level=None,
        academic_year=None,
        filename="programs.csv",
        content=ABCOM_PROGRAM_NO_DEPT_CSV,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["valid"] == 0
    invalid_tab = next(tab for tab in job["tabs"] if tab["key"] == "invalid")
    dept_errors = [
        err for err in invalid_tab["rows"][0]["errors"] if err.get("field") == "department"
    ]
    assert dept_errors


def test_catalog_department_preview_does_not_write_catalog(db):
    before = db.execute(
        __import__("sqlalchemy").text(
            "SELECT count(*) FROM libraryhub.academic_departments WHERE code = 'TESTDEPT'"
        )
    ).scalar_one()
    job = create_preview_job(
        db,
        client=FakeKoha(),
        dataset="academic_departments",
        educational_level=None,
        academic_year=None,
        filename="depts.csv",
        content=DEPARTMENTS_CSV,
        user_id=None,
    )
    db.commit()
    after = db.execute(
        __import__("sqlalchemy").text(
            "SELECT count(*) FROM libraryhub.academic_departments WHERE code = 'TESTDEPT'"
        )
    ).scalar_one()
    assert after == before
    assert job["counts"]["processed"] == 1
    assert job["status"] == "preview"


def test_koha_multiple_patrons_same_cardnumber_is_conflict(db):
    client = FakeKoha(
        by_card={
            "202621671": [
                {"patron_id": 1, "cardnumber": "202621671"},
                {"patron_id": 2, "cardnumber": "202621671"},
            ]
        }
    )
    job = create_preview_job(
        db,
        client=client,
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college.csv",
        content=COLLEGE_CSV,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 1
    assert job["counts"]["matched"] == 0


def test_conflicting_academic_signatures_for_one_student_number(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,ABCOM,Bachelor of Arts in Communication\n"
        "202621671,2,ABCOM,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="conflict.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 2
    assert job["counts"]["duplicate"] == 0


def test_invalid_rows_same_student_different_academic_values_are_conflict(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,NOTAREAL,Fake Program\n"
        "202621671,2,NOTAREAL,Fake Program\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="invalid-conflict.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 2
    assert job["counts"]["duplicate"] == 0
    assert job["counts"]["invalid"] == 0


def test_duplicate_row_with_missing_academic_counts_missing_academic_information(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,,\n"
        "202621671,1,,\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="dup-missing.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["duplicate"] == 1
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["missing_academic_information"] == 2


def test_conflict_row_with_missing_academic_counts_missing_academic_information(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,,\n"
        "202621671,2,,\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="conflict-missing.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 2
    assert job["counts"]["missing_academic_information"] == 2


def test_caregiving_with_mapped_department_is_invalid(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name,Department\n"
        "202621671,1,CAREGIVING-II,Caregiving NC II,CLA\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="caregiving.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["matched"] == 0


def test_caregiving_without_mapped_department_previews_valid(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,CAREGIVING-II,Caregiving NC II\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="caregiving.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["matched"] == 1
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"][0]["preview"]["needs_department_review"] is True


def test_missing_course_code_counts_missing_academic_not_invalid_only(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,,\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="missing.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["missing_academic_information"] == 1


def test_grade_school_preview_derives_department(db):
    content = (
        "Student No.,Grade Level\n"
        "202621671,Grade 3\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="GRADE",
        academic_year=None,
        filename="grade.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    valid_tab = next(tab for tab in job["tabs"] if tab["key"] == "valid")
    assert valid_tab["rows"][0]["preview"]["department"] == "GRADE"


def test_upload_with_unmapped_student_header_creates_job_then_mapping_fixes(db):
    content = (
        "Learner Ref,Year Level,Program Code,Program Name\n"
        "202621671,1,ABCOM,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="unmap.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["status"] == "preview"
    assert job["counts"]["invalid"] == 1
    job_id = uuid.UUID(job["id"])
    updated = apply_mapping(
        db,
        job_id,
        mapping={
            "Learner Ref": "student_id",
            "Year Level": "year_level",
            "Program Code": "course_code",
            "Program Name": "course_name",
        },
        client=fake_koha_with_card("202621671", patron_id=17333),
    )
    db.commit()
    assert updated["counts"]["matched"] == 1


def test_invalid_row_errors_include_source_file(db):
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college.csv",
        content=UNKNOWN_PROGRAM_CSV,
        user_id=None,
    )
    db.commit()
    invalid_tab = next(tab for tab in job["tabs"] if tab["key"] == "invalid")
    errors = invalid_tab["rows"][0]["errors"]
    assert errors
    assert all(err["source_file"] == "college.csv" for err in errors)


def test_missing_student_number_does_not_count_missing_academic(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        ",1,ABCOM,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="no-id.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["missing_academic_information"] == 0


def test_invalid_rows_same_student_abcom_case_variants_are_duplicate(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,,ABCOM,Bachelor of Arts in Communication\n"
        "202621671,,abcom,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="invalid-case-dup.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["duplicate"] == 1
    assert job["counts"]["conflicts"] == 0


def test_invalid_rows_empty_program_different_names_are_conflict(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name\n"
        "202621671,1,,Program Alpha\n"
        "202621671,1,,Program Beta\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="invalid-name-conflict.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 2
    assert job["counts"]["duplicate"] == 0


def test_invalid_rows_same_student_unresolved_departments_are_conflict(db):
    content = (
        "Student No.,Year Level,Program Code,Program Name,Department\n"
        "202621671,1,NOTAREAL,Fake Program,FOO\n"
        "202621671,1,NOTAREAL,Fake Program,BAR\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="invalid-dept-conflict.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 2
    assert job["counts"]["duplicate"] == 0


def test_graduate_school_educational_level_stores_canonical_code(db):
    content = (
        "Student No.,Year Level,Program Code\n"
        "202621671,1,NOTAREAL\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="Graduate School",
        academic_year=None,
        filename="graduate.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["educational_level"] == "GRADUATE"


def test_invalid_graduate_rows_year_one_vs_digit_are_duplicate(db):
    content = (
        "Student No.,Year Level,Program Code\n"
        "202621671,Year 1,NOTAREAL\n"
        "202621671,1,NOTAREAL\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="Graduate School",
        academic_year=None,
        filename="graduate-year-dup.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["duplicate"] == 1
    assert job["counts"]["conflicts"] == 0


def test_college_row_with_grade_level_is_invalid(db):
    content = (
        "Student No.,Year Level,Program Code,Grade Level\n"
        "202621671,1,ABCOM,Grade 1\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college-grade.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["matched"] == 0
    invalid_tab = next(tab for tab in job["tabs"] if tab["key"] == "invalid")
    grade_errors = [
        err for err in invalid_tab["rows"][0]["errors"] if err.get("field") == "grade_level"
    ]
    assert grade_errors


def test_college_row_with_strand_is_invalid(db):
    content = (
        "Student No.,Year Level,Program Code,Strand\n"
        "202621671,1,ABCOM,STEM\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college-strand.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["invalid"] == 1
    assert job["counts"]["matched"] == 0
    invalid_tab = next(tab for tab in job["tabs"] if tab["key"] == "invalid")
    strand_errors = [
        err for err in invalid_tab["rows"][0]["errors"] if err.get("field") == "strand"
    ]
    assert strand_errors


def test_college_rows_same_student_different_strand_are_conflict(db):
    content = (
        "Student No.,Year Level,Program Code,Strand\n"
        "202621671,1,ABCOM,STEM\n"
        "202621671,1,ABCOM,HUMSS\n"
    ).encode("utf-8")
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college-strand-conflict.csv",
        content=content,
        user_id=None,
    )
    db.commit()
    assert job["counts"]["conflicts"] == 2
    assert job["counts"]["duplicate"] == 0


def test_apply_mapping_revalidates(db):
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        academic_year=None,
        filename="college.csv",
        content=UNKNOWN_PROGRAM_CSV,
        user_id=None,
    )
    db.commit()
    job_id = uuid.UUID(job["id"])
    updated = apply_mapping(
        db,
        job_id,
        mapping={
            "Student No.": "student_id",
            "Year Level": "year_level",
            "Program Code": "course_code",
            "Program Name": "course_name",
        },
        client=fake_koha_with_card("202621671", patron_id=17333),
    )
    db.commit()
    assert updated["counts"]["invalid"] == 1
    assert updated["id"] == job["id"]