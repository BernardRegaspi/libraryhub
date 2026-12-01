import uuid

import pytest

from app.integrations.koha.exceptions import KohaError
from app.models.attendance import (
    AttendanceDevice,
    AttendanceEvent,
    AttendanceScanReceipt,
    AttendanceVisit,
)
from app.models.identity import AuditLog, LibraryDepartment
from app.services.attendance_scans import AttendanceUnavailable, submit_scan


class FakeKoha:
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    def search_patrons(self, params, embed=None):
        if self._error:
            raise self._error
        return self._rows


def _device(db):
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
    return device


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
