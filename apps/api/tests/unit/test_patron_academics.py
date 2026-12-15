import pytest
from time import sleep

from app.models.academic import PatronAcademicRecord
from app.schemas.academic import AcademicWrite
from app.services.academic_catalog import AcademicError
from app.services.patron_academics import (
    matching_patron_ids,
    overlay_for_patron,
    overlays_for_patrons,
    save_overlay,
)


def _clear_academic_overlays(db) -> None:
    """Hide committed overlays for this test; db fixture rollback restores them."""
    db.query(PatronAcademicRecord).delete()
    db.flush()


def _college_write(
    *,
    department: str = "CLA",
    course_code: str = "ABCOM",
    year_level: int = 1,
) -> AcademicWrite:
    return AcademicWrite(
        educational_level="COLLEGE",
        department=department,
        course_code=course_code,
        year_level=year_level,
    )


def _save_college(
    db,
    patron_id: int,
    student_number: str,
    *,
    department: str = "CLA",
    course_code: str = "ABCOM",
    year_level: int = 1,
) -> dict:
    result = save_overlay(
        db,
        patron_id=patron_id,
        student_number=student_number,
        payload=_college_write(
            department=department,
            course_code=course_code,
            year_level=year_level,
        ),
        user_id=None,
    )
    db.commit()
    return result


def _save_shs(db, patron_id: int, student_number: str, *, strand: str = "STEM") -> dict:
    result = save_overlay(
        db,
        patron_id=patron_id,
        student_number=student_number,
        payload=AcademicWrite(
            educational_level="SHS",
            department="SHS",
            grade_level="Grade 11",
            strand=strand,
        ),
        user_id=None,
    )
    db.commit()
    return result


def test_save_overlay_round_trip(db):
    _clear_academic_overlays(db)
    saved = save_overlay(
        db,
        patron_id=17333,
        student_number="202621671",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()
    loaded = overlay_for_patron(db, 17333)
    assert loaded["student_number"] == "202621671"
    assert loaded["course_code"] == "ABCOM"
    assert loaded["course_name"] == "Bachelor of Arts in Communication"
    assert saved["year_level"] == 1


def test_missing_overlay_is_none(db):
    assert overlay_for_patron(db, 1) is None


def test_overlays_for_patrons_batch_load(db):
    _save_college(db, 88001, "SN-88001", year_level=1)
    _save_college(db, 88002, "SN-88002", department="COA", course_code="BSA", year_level=2)
    assert overlays_for_patrons(db, []) == {}
    loaded = overlays_for_patrons(db, [88002, 88099, 88001])
    assert set(loaded) == {88001, 88002}
    assert loaded[88001]["course_code"] == "ABCOM"
    assert loaded[88002]["course_code"] == "BSA"


def test_matching_patron_ids_filter_academic_level(db):
    _clear_academic_overlays(db)
    _save_college(db, 88101, "SN-88101")
    _save_shs(db, 88102, "SN-88102")
    assert matching_patron_ids(db, academic_level="COLLEGE") == [88101]
    assert matching_patron_ids(db, academic_level="SHS") == [88102]


def test_matching_patron_ids_filter_academic_department(db):
    _clear_academic_overlays(db)
    _save_college(db, 88201, "SN-88201", department="CLA")
    _save_college(db, 88202, "SN-88202", department="COA", course_code="BSA")
    assert matching_patron_ids(db, academic_department="CLA") == [88201]
    assert matching_patron_ids(db, academic_department="COA") == [88202]


def test_matching_patron_ids_filter_program_code(db):
    _clear_academic_overlays(db)
    _save_college(db, 88301, "SN-88301", course_code="ABCOM")
    _save_college(db, 88302, "SN-88302", department="COA", course_code="BSA")
    assert matching_patron_ids(db, program_code="ABCOM") == [88301]
    assert matching_patron_ids(db, program_code="BSA") == [88302]


def test_matching_patron_ids_filter_strand(db):
    _clear_academic_overlays(db)
    _save_shs(db, 88401, "SN-88401", strand="STEM")
    _save_shs(db, 88402, "SN-88402", strand="HUMSS")
    assert matching_patron_ids(db, strand="STEM") == [88401]
    assert matching_patron_ids(db, strand="HUMSS") == [88402]


def test_matching_patron_ids_year_or_grade_int_and_digit_string(db):
    _clear_academic_overlays(db)
    _save_college(db, 88501, "SN-88501", year_level=1)
    _save_college(db, 88502, "SN-88502", year_level=2)
    ids = matching_patron_ids(db, year_or_grade=1)
    assert ids == [88501]
    assert matching_patron_ids(db, year_or_grade="1") == [88501]
    assert matching_patron_ids(db, year_or_grade=2) == [88502]


def test_matching_patron_ids_year_or_grade_grade_code(db):
    _clear_academic_overlays(db)
    _save_shs(db, 88601, "SN-88601")
    _save_college(db, 88602, "SN-88602", year_level=1)
    assert matching_patron_ids(db, year_or_grade="Grade 11") == [88601]
    assert matching_patron_ids(db, year_or_grade=1) == [88602]


def test_save_overlay_student_number_conflict(db):
    _save_college(db, 88701, "SN-SHARED")
    with pytest.raises(AcademicError) as exc:
        save_overlay(
            db,
            patron_id=88702,
            student_number="SN-SHARED",
            payload=_college_write(),
            user_id=None,
        )
    assert exc.value.status_code == 409
    assert exc.value.code == "academic_conflict"


def test_save_overlay_caregiving_needs_department_review(db):
    saved = save_overlay(
        db,
        patron_id=88801,
        student_number="SN-CG-88801",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            course_code="CAREGIVING-II",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()
    assert saved["needs_department_review"] is True
    assert saved["course_code"] == "CAREGIVING-II"
    assert saved["department"] is None


def test_save_overlay_sets_updated_at_on_insert_and_update(db):
    save_overlay(
        db,
        patron_id=88901,
        student_number="SN-88901",
        payload=_college_write(year_level=1),
        user_id=None,
    )
    db.commit()
    row = (
        db.query(PatronAcademicRecord)
        .filter_by(koha_patron_id="88901")
        .one()
    )
    first_updated = row.updated_at
    assert first_updated is not None

    sleep(0.02)
    save_overlay(
        db,
        patron_id=88901,
        student_number="SN-88901",
        payload=_college_write(year_level=2),
        user_id=None,
    )
    db.commit()
    db.refresh(row)
    assert row.updated_at >= first_updated
    assert row.year_level == 2