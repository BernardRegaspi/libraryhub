import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceDevice, AttendanceEvent, AttendanceVisit
from app.models.identity import AuditLog, LibraryDepartment
from app.services.attendance_clock import library_is_closed, scheduled_visit_end
from app.services.attendance_close import close_due_visits
from app.services.attendance_scans import lock_patron

MANILA = ZoneInfo("Asia/Manila")


def test_no_limit_ends_at_five_pm_on_the_check_in_day():
    check_in = datetime(2026, 12, 12, 10, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, None)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_four_hour_limit_from_ten_am_ends_at_two_pm():
    check_in = datetime(2026, 12, 12, 10, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, 4)
    assert end == datetime(2026, 12, 12, 14, 0, tzinfo=MANILA)
    assert reason == "session_limit"


def test_four_hour_limit_from_two_pm_ends_at_five_pm():
    check_in = datetime(2026, 12, 12, 14, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, 4)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_equal_limit_and_closing_uses_closing_time():
    check_in = datetime(2026, 12, 12, 13, 0, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, 4)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_overnight_visit_keeps_the_check_in_day_closing_time():
    check_in = datetime(2026, 12, 12, 16, 50, tzinfo=MANILA)
    end, reason = scheduled_visit_end(check_in, None)
    assert end == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert reason == "closing_time"


def test_library_is_closed_at_five_pm():
    assert library_is_closed(datetime(2026, 12, 12, 17, 0, tzinfo=MANILA))
    assert not library_is_closed(datetime(2026, 12, 12, 16, 59, 59, tzinfo=MANILA))


def _device(db):
    department = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    device = AttendanceDevice(
        name="Front desk",
        device_code=f"close-{uuid.uuid4().hex[:8]}",
        department_id=department.id,
        location="Entrance",
        status="active",
    )
    db.add(device)
    db.commit()
    return device


def _visit(db, device, *, check_in_at, status="active", limit=None, group=None, patron="8"):
    visit = AttendanceVisit(
        koha_patron_id=patron,
        patron_label="Ada Cruz",
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=check_in_at,
        visit_status=status,
        patron_group=group,
        session_limit_hours=limit,
    )
    db.add(visit)
    db.commit()
    return visit


def test_no_limit_visit_closes_at_five_when_closer_runs_at_five_oh_one(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 1, tzinfo=MANILA),
    )
    closed = close_due_visits(db)
    db.refresh(visit)
    event = db.query(AttendanceEvent).filter_by(visit_id=visit.id, event_type="check_out").one()
    audit = db.query(AuditLog).filter_by(action="attendance.auto_logout").one()
    assert closed == 1
    assert visit.visit_status == "completed"
    assert visit.check_out_at == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert event.event_at == visit.check_out_at
    assert event.device_id == device.id
    assert audit.details["reason"] == "closing_time"
    assert "cardnumber" not in audit.details
    assert "S-100" not in str(audit.details)


def test_student_four_hour_visit_closes_at_two_pm(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        limit=4,
        group="student",
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 14, 0, tzinfo=MANILA),
    )
    close_due_visits(db)
    db.refresh(visit)
    audit = db.query(AuditLog).filter_by(action="attendance.auto_logout").one()
    assert visit.check_out_at == datetime(2026, 12, 12, 14, 0, tzinfo=MANILA)
    assert audit.details["reason"] == "session_limit"


def test_faculty_visit_uses_the_stored_faculty_limit(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        limit=5,
        group="faculty_staff",
        patron="9",
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 14, 0, tzinfo=MANILA),
    )
    assert close_due_visits(db) == 0
    db.refresh(visit)
    assert visit.visit_status == "active"
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 15, 0, tzinfo=MANILA),
    )
    close_due_visits(db)
    db.refresh(visit)
    assert visit.check_out_at == datetime(2026, 12, 12, 15, 0, tzinfo=MANILA)


def test_overnight_visit_closes_at_the_check_in_day_five_pm(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 16, 50, tzinfo=MANILA),
        patron="10",
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 13, 9, 0, tzinfo=MANILA),
    )
    close_due_visits(db)
    db.refresh(visit)
    assert visit.check_out_at == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)


def test_needs_review_visit_becomes_completed(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        status="needs_review",
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    close_due_visits(db)
    db.refresh(visit)
    assert visit.visit_status == "completed"
    from app.services.attendance_admin import exception_view

    body = exception_view(db, department_id=device.department_id)
    assert str(visit.id) not in {row["id"] for row in body["visits"]}


def test_completed_visit_is_left_alone(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        status="completed",
    )
    visit.check_out_at = datetime(2026, 12, 12, 11, 0, tzinfo=MANILA)
    db.commit()
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 1, tzinfo=MANILA),
    )
    assert close_due_visits(db) == 0
    db.refresh(visit)
    assert visit.check_out_at == datetime(2026, 12, 12, 11, 0, tzinfo=MANILA)


def test_second_closer_does_not_write_a_second_checkout(db, monkeypatch):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 1, tzinfo=MANILA),
    )
    assert close_due_visits(db) == 1
    assert close_due_visits(db) == 0
    assert db.query(AttendanceEvent).filter_by(visit_id=visit.id, event_type="check_out").count() == 1


@pytest.mark.parametrize("other_status", ["completed", "corrected"])
def test_overlapping_session_does_not_rewrite_closed_visit(db, monkeypatch, other_status):
    device = _device(db)
    visit = _visit(
        db,
        device,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        patron=f"overlap-{other_status}",
    )
    visit_id = visit.id
    device_id = device.id
    department_id = device.department_id
    patron_id = visit.koha_patron_id
    other_checkout = datetime(2026, 12, 12, 11, 30, tzinfo=MANILA)
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 1, tzinfo=MANILA),
    )

    def lock_then_close_on_other_session(session, koha_patron_id):
        lock_patron(session, koha_patron_id)
        other = Session(
            bind=session.connection(),
            autoflush=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            other_visit = other.query(AttendanceVisit).filter_by(id=visit_id).one()
            other_visit.visit_status = other_status
            other_visit.check_out_at = other_checkout
            other.add(
                AttendanceEvent(
                    visit_id=visit_id,
                    koha_patron_id=patron_id,
                    device_id=device_id,
                    department_id=department_id,
                    event_type="check_out",
                    event_at=other_checkout,
                )
            )
            other.commit()
        finally:
            other.close()

    monkeypatch.setattr(
        "app.services.attendance_close.lock_patron",
        lock_then_close_on_other_session,
    )
    closed = close_due_visits(db)
    db.expire_all()
    stored = db.query(AttendanceVisit).filter_by(id=visit_id).one()
    events = (
        db.query(AttendanceEvent)
        .filter_by(visit_id=visit_id, event_type="check_out")
        .all()
    )
    assert closed == 0
    assert stored.visit_status == other_status
    assert stored.check_out_at == other_checkout
    assert len(events) == 1
    assert events[0].event_at == other_checkout
