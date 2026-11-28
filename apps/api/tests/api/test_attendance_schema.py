from sqlalchemy import text

from app.models.identity import Permission, Role, RolePermission


CODES = {
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.kiosk.activate",
    "attendance.kiosk.unlock",
    "attendance.devices.view",
    "attendance.devices.manage",
    "attendance.records.correct",
    "attendance.records.export",
}


def _granted(db, role_name: str) -> set[str]:
    rows = (
        db.query(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .filter(Role.name == role_name, Permission.code.in_(CODES))
        .all()
    )
    return {code for (code,) in rows}


def test_attendance_tables_and_open_visit_index(db):
    tables = {
        row[0]
        for row in db.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'libraryhub' AND table_name LIKE 'attendance_%'"
            )
        )
    }
    assert tables == {
        "attendance_devices",
        "attendance_kiosk_sessions",
        "attendance_visits",
        "attendance_events",
        "attendance_scan_receipts",
        "attendance_exceptions",
        "attendance_corrections",
    }
    index = db.execute(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_attendance_visits_one_open'")
    ).scalar_one()
    assert "UNIQUE" in index
    assert "koha_patron_id" in index
    assert "active" in index
    assert "needs_review" in index


def test_attendance_permission_grants(db):
    librarian = _granted(db, "Librarian")
    head = _granted(db, "Department Head")
    admin = _granted(db, "Library Administrator")
    super_admin = _granted(db, "Super Administrator")
    auditor = _granted(db, "Auditor")
    student = _granted(db, "Student")
    assert librarian == {
        "attendance.records.view",
        "attendance.kiosk.access",
        "attendance.kiosk.activate",
        "attendance.kiosk.unlock",
        "attendance.devices.view",
    }
    assert head == CODES
    assert admin == CODES
    assert super_admin == CODES
    assert auditor == {"attendance.records.view"}
    assert student == set()