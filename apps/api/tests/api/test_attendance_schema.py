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
        "attendance_session_limits",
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


def test_session_limit_rows_start_with_no_limit(db):
    rows = {
        row[0]: row[1]
        for row in db.execute(
            text(
                "SELECT group_key, limit_hours FROM libraryhub.attendance_session_limits"
            )
        )
    }
    assert rows == {"student": None, "faculty_staff": None}


def test_visit_limit_columns_exist(db):
    columns = {
        row[0]
        for row in db.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'libraryhub' AND table_name = 'attendance_visits'"
            )
        )
    }
    assert "patron_group" in columns
    assert "session_limit_hours" in columns


def test_scan_receipt_allows_library_closed(db):
    check = db.execute(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'ck_attendance_scan_receipts_result'"
        )
    ).scalar_one()
    assert "library_closed" in check


def test_session_limit_permission_grants(db):
    def granted(role_name: str) -> bool:
        row = (
            db.query(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .filter(
                Role.name == role_name,
                Permission.code == "attendance.session_limits.manage",
            )
            .one_or_none()
        )
        return row is not None

    assert granted("Library Administrator")
    assert granted("Super Administrator")
    assert not granted("Librarian")
    assert not granted("Department Head")
    assert not granted("Auditor")
    assert not granted("Student")


def test_analytics_permission_grants(db):
    def granted(role_name: str) -> bool:
        row = (
            db.query(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .filter(
                Role.name == role_name,
                Permission.code == "attendance.analytics.view",
            )
            .one_or_none()
        )
        return row is not None

    assert granted("Department Head")
    assert granted("Library Administrator")
    assert granted("Super Administrator")
    assert granted("Auditor")
    assert not granted("Librarian")
    assert not granted("Student")