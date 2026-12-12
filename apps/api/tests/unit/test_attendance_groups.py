from app.models.attendance import AttendanceSessionLimit
from app.services.attendance_groups import limit_hours_for, patron_group_for


class CategoryKoha:
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    def list_patron_categories(self):
        if self._error:
            raise self._error
        return self._rows


def test_student_name_maps_to_student():
    client = CategoryKoha([{"patron_category_id": "ST", "name": "College Student"}])
    assert patron_group_for(client, "ST") == "student"


def test_faculty_staff_teacher_names_map_to_faculty_staff():
    client = CategoryKoha(
        [
            {"patron_category_id": "FAC", "name": "Faculty"},
            {"patron_category_id": "STF", "name": "Library Staff"},
            {"patron_category_id": "TCH", "name": "Teacher"},
        ]
    )
    assert patron_group_for(client, "FAC") == "faculty_staff"
    assert patron_group_for(client, "STF") == "faculty_staff"
    assert patron_group_for(client, "TCH") == "faculty_staff"


def test_unknown_or_unreadable_category_is_unclassified():
    assert patron_group_for(CategoryKoha([{"patron_category_id": "XX", "name": "Guest"}]), "XX") is None
    assert patron_group_for(CategoryKoha(error=RuntimeError("down")), "ST") is None
    assert patron_group_for(object(), "ST") is None


def test_limit_hours_reads_the_group_row(db):
    row = db.query(AttendanceSessionLimit).filter_by(group_key="student").one()
    row.limit_hours = 4
    db.commit()
    assert limit_hours_for(db, "student") == 4
    assert limit_hours_for(db, None) is None