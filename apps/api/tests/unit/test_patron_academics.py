from app.schemas.academic import AcademicWrite
from app.services.patron_academics import overlay_for_patron, save_overlay


def test_save_overlay_round_trip(db):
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