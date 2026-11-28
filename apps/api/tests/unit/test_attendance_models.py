from datetime import timedelta

from app.core.config import get_settings
from app.models.attendance import AttendanceDevice
from app.models.identity import LibraryDepartment


def test_device_round_trip(db):
    department = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    device = AttendanceDevice(
        name="Front desk",
        device_code="college-front",
        department_id=department.id,
        location="Entrance",
        status="active",
    )
    db.add(device)
    db.commit()
    found = db.query(AttendanceDevice).filter_by(device_code="college-front").one()
    assert found.location == "Entrance"
    assert found.status == "active"


def test_attendance_settings_defaults(monkeypatch):
    monkeypatch.delenv("ATTENDANCE_DEBOUNCE_SECONDS", raising=False)
    monkeypatch.delenv("ATTENDANCE_STALE_AFTER_HOURS", raising=False)
    monkeypatch.delenv("ATTENDANCE_KIOSK_SESSION_HOURS", raising=False)
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.attendance_debounce_seconds == 3
    assert settings.attendance_stale_after_hours == 12
    assert settings.attendance_kiosk_session_hours == 14
    assert timedelta(hours=settings.attendance_kiosk_session_hours) == timedelta(hours=14)
    get_settings.cache_clear()