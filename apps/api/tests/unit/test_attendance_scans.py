import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.config import get_settings
from app.integrations.koha.exceptions import KohaError
from app.models.attendance import (
    AttendanceDevice,
    AttendanceEvent,
    AttendanceException,
    AttendanceScanReceipt,
    AttendanceSessionLimit,
    AttendanceVisit,
)
from app.models.identity import AuditLog, LibraryDepartment
from app.services import attendance_scans
from app.services.attendance_scans import (
    AttendanceUnavailable,
    ScanRateLimited,
    submit_scan,
)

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
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    def search_patrons(self, params, embed=None):
        if self._error:
            raise self._error
        return self._rows


class GroupKoha(FakeKoha):
    def list_patron_categories(self):
        return [{"patron_category_id": "ST", "name": "Student"}]


def _device(db, code="COLLEGE", device_code="college-front"):
    department = db.query(LibraryDepartment).filter_by(code=code).one()
    device = AttendanceDevice(
        name="Front desk",
        device_code=device_code,
        department_id=department.id,
        location="Entrance",
        status="active",
    )
    db.add(device)
    db.commit()
    return device


def test_check_in_stores_the_student_limit(db):
    device = _device(db, device_code="college-limit")
    row = db.query(AttendanceSessionLimit).filter_by(group_key="student").one()
    row.limit_hours = 4
    db.commit()
    submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=uuid.uuid4(),
        client=GroupKoha(
            [
                {
                    "patron_id": 8,
                    "firstname": "Ada",
                    "surname": "Cruz",
                    "category_id": "ST",
                }
            ]
        ),
    )
    visit = db.query(AttendanceVisit).one()
    assert visit.patron_group == "student"
    assert visit.session_limit_hours == 4
    row.limit_hours = 5
    db.commit()
    db.refresh(visit)
    assert visit.session_limit_hours == 4


def test_first_submit_checks_in_once(db):
    device = _device(db)
    patron = {
        "patron_id": 8,
        "firstname": "Ada",
        "surname": "Cruz",
        "expired": False,
        "restricted": False,
    }
    key = uuid.uuid4()
    result = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=key,
        client=FakeKoha([patron]),
    )
    again = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=key,
        client=FakeKoha([patron]),
    )
    visit = db.query(AttendanceVisit).one()
    assert result == again == "checked_in"
    assert visit.visit_status == "active"
    assert visit.koha_patron_id == "8"
    assert visit.patron_label == "Ada Cruz"
    assert visit.location == "Entrance"
    assert visit.check_out_at is None
    assert db.query(AttendanceEvent).count() == 1
    assert db.query(AttendanceScanReceipt).count() == 1
    blob = " ".join(str(row.details) for row in db.query(AuditLog).all())
    assert "S-100" not in blob


def test_unknown_card_writes_unable_without_a_visit(db):
    device = _device(db)
    result = submit_scan(
        db,
        device=device,
        cardnumber="NOPE",
        idempotency_key=uuid.uuid4(),
        client=FakeKoha([]),
    )
    assert result == "unable"
    assert db.query(AttendanceVisit).count() == 0
    audit = db.query(AuditLog).filter_by(action="attendance.scan.rejected").one()
    assert audit.details["reason_code"] == "unknown"
    assert "patron" not in audit.details


def test_koha_failure_writes_nothing(db):
    device = _device(db)
    with pytest.raises(AttendanceUnavailable):
        submit_scan(
            db,
            device=device,
            cardnumber="S-100",
            idempotency_key=uuid.uuid4(),
            client=FakeKoha(error=KohaError()),
        )
    assert db.query(AttendanceVisit).count() == 0
    assert db.query(AttendanceScanReceipt).count() == 0


def test_second_submit_in_the_same_department_checks_out(db, monkeypatch):
    monkeypatch.setenv("ATTENDANCE_DEBOUNCE_SECONDS", "0")
    get_settings.cache_clear()
    device = _device(db)
    patron = {"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}
    submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([patron]))
    result = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([patron]))
    visit = db.query(AttendanceVisit).one()
    assert result == "checked_out"
    assert visit.visit_status == "completed"
    assert visit.check_out_at is not None
    assert db.query(AttendanceEvent).count() == 2
    get_settings.cache_clear()


def test_debounce_does_not_check_out_a_double_submit(db):
    device = _device(db)
    patron = {"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}
    first = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([patron]))
    second = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([patron]))
    assert first == second == "checked_in"
    assert db.query(AttendanceVisit).filter_by(visit_status="active").count() == 1
    assert db.query(AttendanceEvent).count() == 1
    assert db.query(AttendanceScanReceipt).count() == 2


def test_other_department_keeps_the_visit_open(db, monkeypatch):
    monkeypatch.setenv("ATTENDANCE_DEBOUNCE_SECONDS", "0")
    get_settings.cache_clear()
    college = _device(db)
    graduate = _device(db, code="GRADUATE", device_code="grad-front")
    patron = {"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}
    submit_scan(db, device=college, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([patron]))
    result = submit_scan(db, device=graduate, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([patron]))
    visit = db.query(AttendanceVisit).one()
    exception = db.query(AttendanceException).one()
    assert result == "unable"
    assert visit.visit_status == "active"
    assert visit.check_out_at is None
    assert exception.open_department_id == college.department_id
    assert exception.department_id == graduate.department_id
    get_settings.cache_clear()


def test_expired_patron_can_check_out_but_cannot_check_in(db, monkeypatch):
    monkeypatch.setenv("ATTENDANCE_DEBOUNCE_SECONDS", "0")
    get_settings.cache_clear()
    device = _device(db)
    active = {"patron_id": 8, "firstname": "Ada", "surname": "Cruz", "expired": False}
    submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([active]))
    expired = {"patron_id": 8, "firstname": "Ada", "surname": "Cruz", "expired": True}
    checked_out = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([expired]))
    refused = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=FakeKoha([expired]))
    assert checked_out == "checked_out"
    assert refused == "unable"
    assert db.query(AttendanceVisit).filter_by(visit_status="active").count() == 0
    get_settings.cache_clear()


def test_one_hundred_twenty_first_scan_does_not_call_koha(db):
    device = _device(db)
    now = OPEN_AT
    for index in range(120):
        db.add(
            AttendanceScanReceipt(
                idempotency_key=uuid.uuid4(),
                device_id=device.id,
                result="unable",
                created_at=now,
            )
        )
    db.commit()

    class Boom:
        def search_patrons(self, params, embed=None):
            raise AssertionError("Koha was called")

    with pytest.raises(ScanRateLimited):
        submit_scan(db, device=device, cardnumber="S-100", idempotency_key=uuid.uuid4(), client=Boom())
    assert db.query(AttendanceVisit).count() == 0


def test_scan_at_five_pm_returns_library_closed(db, monkeypatch):
    device = _device(db, device_code="college-closed")
    monkeypatch.setattr(
        "app.services.attendance_scans.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    result = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=uuid.uuid4(),
        client=FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    assert result == "library_closed"
    assert db.query(AttendanceVisit).count() == 0
    receipt = db.query(AttendanceScanReceipt).one()
    assert receipt.result == "library_closed"
    assert receipt.koha_patron_id == "8"


def test_scan_at_five_closes_an_open_visit_then_returns_library_closed(db, monkeypatch):
    device = _device(db, device_code="college-closed-open")
    visit = AttendanceVisit(
        koha_patron_id="8",
        patron_label="Ada Cruz",
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
        visit_status="active",
    )
    db.add(visit)
    db.commit()
    monkeypatch.setattr(
        "app.services.attendance_scans.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    result = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=uuid.uuid4(),
        client=FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    db.refresh(visit)
    assert result == "library_closed"
    assert visit.visit_status == "completed"
    assert visit.check_out_at == datetime(2026, 12, 12, 17, 0, tzinfo=MANILA)
    assert db.query(AttendanceVisit).count() == 1


def test_library_closed_debounce_and_replay_write_no_visit(db, monkeypatch):
    device = _device(db, device_code="college-closed-debounce")
    now = datetime(2026, 12, 12, 17, 5, tzinfo=MANILA)
    monkeypatch.setattr("app.services.attendance_scans.attendance_now", lambda _db: now)
    monkeypatch.setattr("app.services.attendance_close.attendance_now", lambda _db: now)
    key = uuid.uuid4()
    client = FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}])
    first = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=key, client=client)
    replay = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=key, client=client)
    second = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=uuid.uuid4(),
        client=client,
    )
    assert first == replay == second == "library_closed"
    assert db.query(AttendanceVisit).count() == 0
    assert db.query(AttendanceScanReceipt).count() == 2


def test_submit_scan_relocks_after_close_due_visits(db, monkeypatch):
    device = _device(db, device_code="college-relock")
    events = []
    real_lock = attendance_scans._lock
    real_close = attendance_scans._close_due_visits

    def lock(session, name):
        events.append(("lock", name))
        return real_lock(session, name)

    def close(session):
        events.append(("close",))
        return real_close(session)

    monkeypatch.setattr(attendance_scans, "_lock", lock)
    monkeypatch.setattr(attendance_scans, "_close_due_visits", close)
    key = uuid.uuid4()
    result = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=key,
        client=FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    assert result == "checked_in"
    close_at = events.index(("close",))
    assert ("lock", f"scan:{key}") in events[close_at + 1 :]


def test_closed_library_relocks_patron_after_second_closer(db, monkeypatch):
    device = _device(db, device_code="college-closed-relock")
    monkeypatch.setattr(
        "app.services.attendance_scans.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
    )
    events = []
    real_lock = attendance_scans._lock
    real_close = attendance_scans._close_due_visits

    def lock(session, name):
        events.append(("lock", name))
        return real_lock(session, name)

    def close(session):
        events.append(("close",))
        return real_close(session)

    monkeypatch.setattr(attendance_scans, "_lock", lock)
    monkeypatch.setattr(attendance_scans, "_close_due_visits", close)
    result = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=uuid.uuid4(),
        client=FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    assert result == "library_closed"
    second_close_at = [i for i, event in enumerate(events) if event == ("close",)][1]
    assert ("lock", "patron:8") in events[second_close_at + 1 :]


def test_receipt_written_while_closer_runs_is_returned(db, monkeypatch):
    device = _device(db, device_code="college-closer-receipt")
    key = uuid.uuid4()
    real_close = attendance_scans._close_due_visits

    def close_then_receipt(session):
        real_close(session)
        session.add(
            AttendanceScanReceipt(
                idempotency_key=key,
                device_id=device.id,
                result="unable",
                koha_patron_id="8",
                created_at=OPEN_AT,
            )
        )
        session.commit()

    monkeypatch.setattr(attendance_scans, "_close_due_visits", close_then_receipt)
    result = submit_scan(
        db,
        device=device,
        cardnumber="S-100",
        idempotency_key=key,
        client=FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    assert result == "unable"
    assert db.query(AttendanceVisit).count() == 0
    assert db.query(AttendanceScanReceipt).count() == 1
