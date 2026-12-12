import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from app.models.attendance import AttendanceCorrection, AttendanceDevice, AttendanceVisit
from app.models.identity import AppUser, AuditLog, LibraryDepartment
from app.services.attendance_admin import AdminError, correct_visit, exception_view, export_csv
from app.services.attendance_scans import submit_scan
from tests.api.test_auth import add_user

MANILA = ZoneInfo("Asia/Manila")
OPEN_AT = datetime(2026, 12, 12, 10, 0, tzinfo=MANILA)


class _MorningClock:
    def __init__(self, start):
        self._start = start
        self._wall = datetime.now(MANILA)

    def __call__(self, _db):
        return self._start + (datetime.now(MANILA) - self._wall)


@pytest.fixture(autouse=True)
def _open_library_clock(monkeypatch):
    clock = _MorningClock(OPEN_AT)
    monkeypatch.setattr("app.services.attendance_scans.attendance_now", clock)
    monkeypatch.setattr("app.services.attendance_close.attendance_now", clock)


class FakeKoha:
    def search_patrons(self, params, embed=None):
        return [
            {
                "patron_id": 8,
                "firstname": "Ada",
                "surname": "Cruz",
                "expired": False,
                "restricted": False,
            }
        ]


def _staff(db):
    existing = db.query(AppUser).filter_by(username="ada").one_or_none()
    if existing is not None:
        return existing
    return add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )


def _open_visit(db):
    user = _staff(db)
    department = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    now = db.execute(text("SELECT clock_timestamp()")).scalar_one()
    device = AttendanceDevice(
        name="Front desk",
        device_code=f"college-{uuid.uuid4().hex[:8]}",
        department_id=department.id,
        location="Entrance",
        status="active",
        registered_by=user.id,
        registered_at=now,
    )
    db.add(device)
    db.commit()
    submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=uuid.uuid4(),
        client=FakeKoha(),
    )
    visit = db.query(AttendanceVisit).one()
    visit.registered_by = user.id
    return visit


def test_close_requires_a_reason_and_keeps_check_in(db):
    visit = _open_visit(db)
    with pytest.raises(AdminError) as exc:
        correct_visit(
            db,
            user_id=visit.registered_by,
            visit_id=visit.id,
            department_id=visit.department_id,
            correction_type="close",
            reason="  ",
            check_out_at=None,
        )
    assert exc.value.status_code == 422
    corrected = correct_visit(
        db,
        user_id=_staff(db).id,
        visit_id=visit.id,
        department_id=visit.department_id,
        correction_type="close",
        reason="Left without tapping",
        check_out_at=None,
    )
    assert corrected.visit_status == "corrected"
    assert corrected.check_out_at is None
    row = db.query(AttendanceCorrection).one()
    assert row.original_values["check_in_at"] == corrected.check_in_at.isoformat()


def test_adjust_time_rejects_a_future_checkout(db):
    visit = _open_visit(db)
    future = datetime.now(UTC) + timedelta(days=1)
    with pytest.raises(AdminError):
        correct_visit(
            db,
            user_id=_staff(db).id,
            visit_id=visit.id,
            department_id=visit.department_id,
            correction_type="adjust_time",
            reason="Observed",
            check_out_at=future,
        )


def test_exception_view_marks_a_twelve_hour_visit_stale(db):
    visit = _open_visit(db)
    visit.check_in_at = datetime.now(UTC) - timedelta(hours=13)
    db.commit()
    body = exception_view(db, department_id=visit.department_id)
    assert body["visits"][0]["stale"] is True
    assert body["visits"][0]["visit_status"] == "active"


def test_exception_view_marks_a_needs_review_visit_stale(db):
    visit = _open_visit(db)
    visit.visit_status = "needs_review"
    visit.check_in_at = datetime.now(UTC) - timedelta(hours=13)
    db.commit()
    body = exception_view(db, department_id=visit.department_id)
    assert body["visits"][0]["stale"] is True
    assert body["visits"][0]["visit_status"] == "needs_review"


def test_export_omits_the_card_number(db):
    visit = _open_visit(db)
    staff = _staff(db)
    csv_text = export_csv(
        db,
        user_id=staff.id,
        department_id=visit.department_id,
        filters={},
    )
    assert "S-100" not in csv_text
    assert visit.koha_patron_id in csv_text
    audit = db.query(AuditLog).filter_by(action="attendance.export").one()
    assert audit.user_id == staff.id
    assert "S-100" not in str(audit.details)