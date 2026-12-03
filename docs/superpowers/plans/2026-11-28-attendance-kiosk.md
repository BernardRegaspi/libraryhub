# Attendance Kiosk Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a staff member activate a locked station where a student types a Koha card number to check in, and types it again to check out, with the visit stored in PostgreSQL.

**Architecture:** A new `attendance` domain in the FastAPI monolith uses the existing exact Koha `cardnumber` search, then decides the transition in one PostgreSQL transaction. The locked page is a Next.js route outside `StaffShell`, authenticated by a separate `libraryhub_kiosk` cookie. Staff pages stay in the existing shell and use the staff session.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL schema `libraryhub`, pytest, Next.js 16, React 19, existing shadcn/ui, node:test, Playwright.

## Global Constraints

- The typed value is the Koha `cardnumber`. Zero matches and more than one match are the same kiosk refusal.
- Check-in requires patron status `active`. `expired` and `restricted` with no open visit are refused. An open visit in this department can still be checked out.
- Derive status from the Koha row: `restricted` true, else `expired` true, else `active`. Do not call `desk_patron`. Do not load loans or balances.
- If Koha does not answer, write no receipt and no visit. HTTP 503, code `attendance_unavailable`, message `Unable to record attendance. Try again.`
- No `attendance_credentials` table. Do not store, log, export, or return the card number.
- One open visit per `koha_patron_id` where status is `active` or `needs_review`. Same department checks out. Another department writes `attendance_exceptions` and leaves the visit open.
- A forgotten checkout does not get an invented `check_out_at`.
- `libraryhub_kiosk` is HttpOnly. `libraryhub_kiosk_csrf` is not. Both are `SameSite=Lax`, `Secure` outside development, path `/`. Activation clears `libraryhub_session` and `libraryhub_csrf`.
- Staff routes read only `libraryhub_session`. Scan, heartbeat, session, and unlock read only `libraryhub_kiosk`.
- `ATTENDANCE_DEBOUNCE_SECONDS` defaults to 3. `ATTENDANCE_STALE_AFTER_HOURS` defaults to 12. `ATTENDANCE_KIOSK_SESSION_HOURS` defaults to 14. Heartbeats do not move `expires_at`.
- Timestamps used for visits and receipts come from PostgreSQL `clock_timestamp()`.
- Staff pages format timestamps in `Asia/Manila`. Duration is computed, not stored.
- Kiosk copy is exactly: `Enter your ID number to check in or check out.` / `Checked in` / `Checked out` / `Unable to process this ID. Please contact library staff.` / `Unable to record attendance. Try again.` / `This station is not active. Please contact library staff.`
- Do not add NFC, a mock reader, an offline queue, Module 24 charts, or OS kiosk configuration.
- Corrections apply only to `active` and `needs_review` visits. `completed` visits are not reopened.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. If the environment appends one, remove it with the repository `commit-tree` procedure. Do not amend.

## File structure

- `apps/api/alembic/versions/20261128_0008_attendance.py` creates tables, indexes, and permission grants. Revision `20261128_0008`, down revision `20261120_0005`.
- `apps/api/app/models/attendance.py` is the SQLAlchemy mapping.
- `apps/api/app/services/attendance_lookup.py` turns a card number into a patron id, label, and status.
- `apps/api/app/services/attendance_scans.py` performs the transition.
- `apps/api/app/services/attendance_kiosk.py` activates, loads, heartbeats, and unlocks a station session.
- `apps/api/app/services/attendance_admin.py` lists, corrects, exports, and registers devices.
- `apps/api/app/api/routes/attendance.py` is the HTTP boundary.
- `apps/web/app/(app)/attendance/page.tsx` is the staff desk.
- `apps/web/app/(kiosk)/attendance/station/page.tsx` is the locked station.

Run API tests from `apps/api`. Run web unit tests from `apps/web`.

---

### Task 1: Attendance schema and permissions

**Files:**
- Create: `apps/api/alembic/versions/20261128_0008_attendance.py`
- Test: `apps/api/tests/api/test_attendance_schema.py`

**Interfaces:**
- Consumes: schema `libraryhub`, roles already seeded by `20261116_0002`
- Produces: tables `attendance_devices`, `attendance_kiosk_sessions`, `attendance_visits`, `attendance_events`, `attendance_scan_receipts`, `attendance_exceptions`, `attendance_corrections`; partial unique indexes `uq_attendance_kiosk_one_active` and `uq_attendance_visits_one_open`

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run the test**

Run: `pytest tests/api/test_attendance_schema.py -v` from `apps/api`

Expected: FAIL because the tables are absent, or the permission query returns an empty set.

- [ ] **Step 3: Add the migration**

Create `apps/api/alembic/versions/20261128_0008_attendance.py`.

- `revision = "20261128_0008"`
- `down_revision = "20261120_0005"`
- `SCHEMA = "libraryhub"`
- UUID primary keys with `server_default=sa.text("gen_random_uuid()")`
- `TIMESTAMPTZ` columns with `server_default=sa.text("now()")` only for `created_at` and `updated_at`
- Check constraints:
  - devices `status in ('active', 'revoked')`
  - kiosk sessions `status in ('active', 'unlocked', 'revoked', 'expired')`
  - visits `visit_status in ('active', 'completed', 'needs_review', 'corrected')`
  - events `event_type in ('check_in', 'check_out')`
  - receipts `result in ('checked_in', 'checked_out', 'unable')`
  - corrections `correction_type in ('flag_review', 'close', 'adjust_time')`
- Foreign keys: devices and visits and sessions point at `library_departments`; staff actor columns point at `app_users` with `ON DELETE SET NULL`; visit device columns point at `attendance_devices`; events, receipts, exceptions, and corrections point at `attendance_visits` where the spec names `visit_id`
- `attendance_devices.device_code` is `String(64)` and unique
- `attendance_kiosk_sessions.token_hash` is `String(64)` and unique
- `attendance_scan_receipts.idempotency_key` is a UUID and unique
- `attendance_corrections.reason` is non-null `Text`
- `attendance_corrections.original_values` and `corrected_values` are JSONB
- Partial unique indexes, using the same `postgresql_where` form as `20261123_0006`:
  - `uq_attendance_kiosk_one_active` on `attendance_kiosk_sessions.device_id` where `status = 'active'`
  - `uq_attendance_visits_one_open` on `attendance_visits.koha_patron_id` where `visit_status IN ('active', 'needs_review')`
- Ordinary indexes: visits `(department_id, check_in_at)` and `(visit_status, check_in_at)`; events `(visit_id)`; receipts `(device_id, created_at)`; exceptions `(department_id)` and `(open_department_id)`
- Insert the eight permission codes with module `attendance` using `INSERT ... WHERE NOT EXISTS`, matching `20261120_0005_circulation.py`
- Grant Librarian the five codes in the test. Grant Department Head, Library Administrator, and Super Administrator all eight. Grant Auditor `attendance.records.view` only. Do not grant Student.
- `downgrade()` drops the seven tables and deletes those role grants and permission rows.

Column lists:

`attendance_devices`: `id`, `name` String(160), `device_code`, `department_id`, `location` String(255), `status`, `last_seen_at` nullable, `registered_by` nullable, `registered_at`, `revoked_at` nullable, `created_at`, `updated_at`.

`attendance_kiosk_sessions`: `id`, `device_id`, `department_id`, `token_hash`, `csrf_token_hash` String(64), `status`, `activated_by` nullable, `activated_at`, `expires_at`, `unlocked_by` nullable, `unlocked_at` nullable, `revoked_at` nullable, `created_at`.

`attendance_visits`: `id`, `koha_patron_id` String(64), `patron_label` String(255) nullable, `department_id`, `location` String(255), `check_in_device_id`, `check_out_device_id` nullable, `check_in_at`, `check_out_at` nullable, `visit_status`, `created_at`, `updated_at`.

`attendance_events`: `id`, `visit_id`, `koha_patron_id` String(64), `device_id`, `department_id`, `event_type`, `event_at`, `created_at`.

`attendance_scan_receipts`: `id`, `idempotency_key`, `device_id`, `result`, `visit_id` nullable, `koha_patron_id` String(64) nullable, `created_at`.

`attendance_exceptions`: `id`, `visit_id`, `koha_patron_id` String(64), `open_department_id`, `device_id`, `department_id`, `created_at`.

`attendance_corrections`: `id`, `visit_id`, `corrected_by` nullable, `correction_type`, `reason`, `original_values`, `corrected_values`, `created_at`.

- [ ] **Step 4: Apply and re-run**

Run from `apps/api`:

```powershell
alembic upgrade head
pytest tests/api/test_attendance_schema.py -v
```

Expected: both tests PASS.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/alembic/versions/20261128_0008_attendance.py apps/api/tests/api/test_attendance_schema.py
git commit -F .git/COMMIT_MSG.txt
```

Message: `Add attendance tables and the role grants for the kiosk slice.`

---

### Task 2: Models and settings

**Files:**
- Create: `apps/api/app/models/attendance.py`
- Modify: `apps/api/alembic/env.py`
- Modify: `apps/api/app/core/config.py`
- Test: `apps/api/tests/unit/test_attendance_models.py`

**Interfaces:**
- Consumes: Task 1 tables
- Produces: classes `AttendanceDevice`, `AttendanceKioskSession`, `AttendanceVisit`, `AttendanceEvent`, `AttendanceScanReceipt`, `AttendanceException`, `AttendanceCorrection`; settings `attendance_debounce_seconds`, `attendance_stale_after_hours`, `attendance_kiosk_session_hours`

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_models.py -v` from `apps/api`

Expected: FAIL with `ImportError` for `app.models.attendance`.

- [ ] **Step 3: Add the model module and settings**

Map each Task 1 column onto the class of the same table name in schema `libraryhub`. Follow `app/models/identity.py`: `Mapped[...]`, `mapped_column`, UUID primary keys, timezone-aware datetimes. Add the same check constraints as the migration.

In `apps/api/alembic/env.py`, under the identity import, add:

```python
import app.models.attendance  # noqa: F401
```

In `Settings`, add:

```python
attendance_debounce_seconds: int = Field(
    default=3, validation_alias="ATTENDANCE_DEBOUNCE_SECONDS"
)
attendance_stale_after_hours: int = Field(
    default=12, validation_alias="ATTENDANCE_STALE_AFTER_HOURS"
)
attendance_kiosk_session_hours: int = Field(
    default=14, validation_alias="ATTENDANCE_KIOSK_SESSION_HOURS"
)
```

- [ ] **Step 4: Re-run**

Run: `pytest tests/unit/test_attendance_models.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Map attendance tables and add the kiosk timing settings.`

---

### Task 3: Card-number lookup

**Files:**
- Create: `apps/api/app/services/attendance_lookup.py`
- Test: `apps/api/tests/unit/test_attendance_lookup.py`

**Interfaces:**
- Consumes: `validate_scan_value` from `app.services.circulation_lookup`; `KohaError` from `app.integrations.koha.exceptions`
- Produces:
  - `class ResolvedPatron` with `koha_patron_id: str`, `patron_label: str | None`, `status: str`
  - `class AttendanceLookupError(Exception)` with `reason: str` in `malformed`, `unknown`, `ambiguous`, `unavailable`
  - `resolve_cardnumber(client, cardnumber: str) -> ResolvedPatron`

- [ ] **Step 1: Write the failing test**

```python
import pytest

from app.integrations.koha.exceptions import KohaError
from app.services.attendance_lookup import AttendanceLookupError, resolve_cardnumber


class FakeKoha:
    def __init__(self, rows=None, error=None):
        self._rows = rows or []
        self._error = error

    def search_patrons(self, params, embed=None):
        if self._error:
            raise self._error
        return self._rows


def test_one_active_patron_hides_the_card_number():
    patron = resolve_cardnumber(
        FakeKoha(
            rows=[
                {
                    "patron_id": 8,
                    "preferred_name": "",
                    "firstname": "Ada",
                    "surname": "Cruz",
                    "cardnumber": "S-100",
                    "expired": False,
                    "restricted": False,
                }
            ]
        ),
        "  S-100 ",
    )
    assert patron.koha_patron_id == "8"
    assert patron.patron_label == "Ada Cruz"
    assert patron.status == "active"
    assert "S-100" not in repr(patron)


def test_restricted_and_expired_status():
    restricted = resolve_cardnumber(
        FakeKoha(rows=[{"patron_id": 1, "firstname": "A", "surname": "B", "restricted": True}]),
        "R1",
    )
    expired = resolve_cardnumber(
        FakeKoha(rows=[{"patron_id": 2, "firstname": "C", "surname": "D", "expired": True}]),
        "E1",
    )
    assert restricted.status == "restricted"
    assert expired.status == "expired"


def test_unknown_ambiguous_malformed_and_koha_down():
    with pytest.raises(AttendanceLookupError) as unknown:
        resolve_cardnumber(FakeKoha(rows=[]), "NOPE")
    with pytest.raises(AttendanceLookupError) as ambiguous:
        resolve_cardnumber(FakeKoha(rows=[{"patron_id": 1}, {"patron_id": 2}]), "DUP")
    with pytest.raises(AttendanceLookupError) as malformed:
        resolve_cardnumber(FakeKoha(), "bad\nid")
    with pytest.raises(AttendanceLookupError) as down:
        resolve_cardnumber(FakeKoha(error=KohaError("down")), "S-100")
    assert unknown.value.reason == "unknown"
    assert ambiguous.value.reason == "ambiguous"
    assert malformed.value.reason == "malformed"
    assert down.value.reason == "unavailable"
```

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_lookup.py -v`

Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement the lookup**

`resolve_cardnumber` calls `validate_scan_value`. A `CirculationError` becomes `AttendanceLookupError("malformed")`. The search uses the same query shape as `patron_by_card`:

```python
rows = client.search_patrons(
    {"q": json.dumps({"cardnumber": trimmed}), "_per_page": 5}
)
```

A `KohaError` becomes `AttendanceLookupError("unavailable")`. Empty rows are `unknown`. More than one row is `ambiguous`. The label uses preferred name when it is a non-empty string, otherwise first name, then a space and surname. Missing name parts are omitted. No name parts produces `patron_label=None`. Status is `restricted` when `restricted is True`, else `expired` when `expired is True`, else `active`. `koha_patron_id` is `str(row["patron_id"])`. The returned object has no card number attribute.

- [ ] **Step 4: Re-run**

Run: `pytest tests/unit/test_attendance_lookup.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Resolve a typed card number to a Koha patron without storing the number.`

---

### Task 4: Check-in transaction

**Files:**
- Create: `apps/api/app/services/attendance_scans.py`
- Test: `apps/api/tests/unit/test_attendance_scans.py`

**Interfaces:**
- Consumes: `resolve_cardnumber`, `AttendanceDevice`, `AttendanceVisit`, `AttendanceEvent`, `AttendanceScanReceipt`, `AuditLog`
- Produces:
  - `class AttendanceUnavailable(Exception)`
  - `submit_scan(db, *, device: AttendanceDevice, cardnumber: str, idempotency_key: uuid.UUID, client) -> str`
  - return values `checked_in`, `checked_out`, `unable`

- [ ] **Step 1: Write the failing check-in tests**

Use `COLLEGE` from `LibraryDepartment`. Create an active `AttendanceDevice` named `Front desk` with code `college-front` and location `Entrance`. Use `FakeKoha` from Task 3, imported by copying the class into this test file.

```python
def test_first_submit_checks_in_once(db):
    device = _device(db)
    patron = {"patron_id": 8, "firstname": "Ada", "surname": "Cruz", "expired": False, "restricted": False}
    key = uuid.uuid4()
    result = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=key, client=FakeKoha([patron]))
    again = submit_scan(db, device=device, cardnumber="S-100", idempotency_key=key, client=FakeKoha([patron]))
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
        db, device=device, cardnumber="NOPE", idempotency_key=uuid.uuid4(), client=FakeKoha([])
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
            client=FakeKoha(error=KohaError("down")),
        )
    assert db.query(AttendanceVisit).count() == 0
    assert db.query(AttendanceScanReceipt).count() == 0
```

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_scans.py -v`

Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement check-in**

`submit_scan` does this, in order:

1. Load a receipt with this `idempotency_key`. If it exists, return `receipt.result` and do not call Koha.
2. Read `clock_timestamp()` from PostgreSQL into `now`.
3. Count receipts for `device.id` with `created_at >= now - 60 seconds`. If the count is 120 or more, raise `AttendanceUnavailable` only when the caller is the HTTP layer. For this task, raise a new `ScanRateLimited` exception. The unit tests above do not hit the limit.
4. `db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _lock_key(f"scan:{idempotency_key}")})`. `_lock_key` takes the first 8 bytes of SHA-256 and `int.from_bytes(..., "big", signed=True)`.
5. Read the receipt again. Return it if present.
6. Call `resolve_cardnumber`. `unavailable` raises `AttendanceUnavailable` before any insert. `malformed`, `unknown`, and `ambiguous` commit an `unable` receipt and an `AuditLog` action `attendance.scan.rejected` with `reason_code` set to that reason, module `attendance`, `entity_type` `attendance_device`, `entity_id` the device id. Include `koha_patron_id` only when a patron was resolved. Return `unable`.
7. Lock `_lock_key(f"patron:{patron.koha_patron_id}")`.
8. If the patron status is not `active`, commit `unable` with reason `inactive` and the patron id. Return `unable`.
9. Insert an `AttendanceVisit` with status `active`, the label, department, location, check-in device, and `check_in_at=now`. Insert an event `check_in`. Insert a receipt `checked_in`. Audit `attendance.scan.checked_in` with visit id and patron id. Commit. Return `checked_in`.

Do not put `cardnumber` in the audit details or the log call.

- [ ] **Step 4: Re-run**

Run: `pytest tests/unit/test_attendance_scans.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Record one check-in for an active card number.`

---

### Task 5: Checkout, debounce, and the other department

**Files:**
- Modify: `apps/api/app/services/attendance_scans.py`
- Modify: `apps/api/tests/unit/test_attendance_scans.py`

**Interfaces:**
- Consumes: `submit_scan` from Task 4
- Produces: the same `submit_scan` signature, now covering checkout and refusal

- [ ] **Step 1: Add the failing tests**

```python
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
    now = db.execute(text("SELECT clock_timestamp()")).scalar_one()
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
```

`_device` accepts `code` for the department code and `device_code` for the station code. Import `text` from SQLAlchemy, plus `AttendanceScanReceipt` and `ScanRateLimited`, in this test module.

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_scans.py -v`

Expected: the five new tests FAIL. The Task 4 tests still PASS.

- [ ] **Step 3: Extend `submit_scan` after the patron lock**

Read the open visit for this `koha_patron_id` with status `active` or `needs_review`. Then apply the first match:

1. A receipt for this patron with result `checked_in` or `checked_out` and `created_at >= now - debounce seconds`: insert a receipt for the new key that copies that result and visit id. Do not insert an event. Return that result.
2. No open visit and status is not `active`: `unable`, reason `inactive`.
3. No open visit and status is `active`: the Task 4 check-in.
4. Open visit department equals the device department: set `check_out_at=now`, `check_out_device_id`, status `completed`, insert event `check_out`, receipt `checked_out`, audit `attendance.scan.checked_out`. This includes `needs_review`.
5. Otherwise insert `AttendanceException` and an `unable` receipt with reason `cross_department`. Do not change the visit.

On `IntegrityError` from the open-visit unique index, `db.rollback()` and call `submit_scan` once more. The retry goes through the receipt and debounce checks, so it must not create a second open visit. Do not recurse more than once. Pass a private `_retry=False` flag.

Keep the idempotency short-circuit before the rate-limit count. `ScanRateLimited` is raised only after that short-circuit, before Koha.

- [ ] **Step 4: Re-run**

Run: `pytest tests/unit/test_attendance_scans.py tests/unit/test_attendance_lookup.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Check out in the same department and refuse a visit that is open elsewhere.`

---

### Task 6: Kiosk session

**Files:**
- Create: `apps/api/app/services/attendance_kiosk.py`
- Test: `apps/api/tests/unit/test_attendance_kiosk.py`

**Interfaces:**
- Consumes: `AttendanceDevice`, `AttendanceKioskSession`, `verify_password` from `app.services.passwords`, `hash_secret` and `new_secret` from `app.services.tokens`, `_departments_for_user` and `_user_assignments` from `app.services.auth`
- Produces:
  - `activate_kiosk(db, *, user_id: UUID, device_id: UUID, active_department_id: UUID) -> tuple[str, str, AttendanceKioskSession]`
  - `load_kiosk(db, raw_token: str | None) -> AttendanceKioskSession`
  - `heartbeat(db, session: AttendanceKioskSession) -> None`
  - `unlock_kiosk(db, *, session: AttendanceKioskSession | None, username: str, password: str, ip_address: str | None) -> tuple[str, str]`
  - `KioskError(status_code: int, code: str, message: str)`

- [ ] **Step 1: Write the failing tests**

```python
def test_activate_replaces_the_previous_session_and_stores_a_hash(db):
    user = add_user(db, username="ada", email="ada@usant.edu.ph", display_name="Ada",
                    password="local-secret", role_name="Librarian", department_code="COLLEGE")
    db.query(UserSession).delete()
    device = _device(db, user)
    first_token, _csrf, first = activate_kiosk(db, user_id=user.id, device_id=device.id, active_department_id=device.department_id)
    second_token, _csrf2, second = activate_kiosk(db, user_id=user.id, device_id=device.id, active_department_id=device.department_id)
    db.refresh(first)
    assert first.status == "revoked"
    assert second.status == "active"
    assert second.token_hash == hash_secret(second_token)
    assert second.token_hash != second_token
    assert load_kiosk(db, second_token).id == second.id


def test_expired_session_cannot_load(db):
    user, device, token, session = _activated(db)
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    with pytest.raises(KioskError) as exc:
        load_kiosk(db, token)
    assert exc.value.code == "kiosk_inactive"
    db.refresh(session)
    assert session.status == "expired"


def test_wrong_password_keeps_the_session(db):
    user, device, token, session = _activated(db)
    with pytest.raises(KioskError) as exc:
        unlock_kiosk(db, session=session, username="ada", password="wrong", ip_address=None)
    assert exc.value.status_code == 401
    assert exc.value.message == "Those credentials are not valid."
    db.refresh(session)
    assert session.status == "active"
    assert db.query(AuditLog).filter_by(action="attendance.kiosk.unlock_failed").count() == 1


def test_librarian_without_the_device_department_cannot_unlock(db):
    user, device, token, session = _activated(db)
    other = add_user(db, username="bob", email="bob@usant.edu.ph", display_name="Bob",
                     password="local-secret", role_name="Librarian", department_code="GRADUATE")
    with pytest.raises(KioskError) as exc:
        unlock_kiosk(db, session=session, username="bob", password="local-secret", ip_address=None)
    assert exc.value.status_code == 403
    db.refresh(session)
    assert session.status == "active"


def test_heartbeat_does_not_extend_the_session(db):
    _user, device, token, session = _activated(db)
    expires = session.expires_at
    heartbeat(db, session)
    db.refresh(device)
    db.refresh(session)
    assert device.last_seen_at is not None
    assert session.expires_at == expires


def test_sixth_failed_unlock_is_rate_limited(db):
    _user, _device_row, _token, session = _activated(db)
    for _ in range(5):
        with pytest.raises(KioskError) as exc:
            unlock_kiosk(db, session=session, username="ada", password="wrong", ip_address=None)
        assert exc.value.status_code == 401
    with pytest.raises(KioskError) as limited:
        unlock_kiosk(db, session=session, username="ada", password="wrong", ip_address=None)
    assert limited.value.status_code == 429


def test_unlock_issues_a_staff_secret_and_closes_the_kiosk(db):
    user, device, token, session = _activated(db)
    raw_token, raw_csrf = unlock_kiosk(db, session=session, username="ada", password="local-secret", ip_address=None)
    db.refresh(session)
    assert session.status == "unlocked"
    assert session.unlocked_by == user.id
    staff = db.query(UserSession).filter_by(token_hash=hash_secret(raw_token)).one()
    assert staff.user_id == user.id
    assert raw_csrf
```

Import `add_user` from `tests.api.test_auth`. Define `_activated` in this test file as `add_user` for Ada, `_device` for College, then `activate_kiosk`, and return `(user, device, token, session)`.

`activate_kiosk` in the test passes `active_department_id`. Add that keyword to the signature.

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_kiosk.py -v`

Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement the session service**

`activate_kiosk` requires the device to be `active` and `device.department_id == active_department_id`. Otherwise raise `KioskError(403, "department_forbidden", "That department is outside your assignment.")`. Mark every `active` session for that device `revoked` with `revoked_at=clock_timestamp()`. Insert the new session with `expires_at` equal to that timestamp plus `attendance_kiosk_session_hours`. Store only hashes. Audit `attendance.kiosk.activate`. Commit once so the partial unique index is not violated.

`load_kiosk` hashes the cookie. Missing, revoked, unlocked, or a revoked device raises `KioskError(401, "kiosk_inactive", "This station is not active. Please contact library staff.")`. When `expires_at` is in the past, set status `expired` and raise the same error.

`heartbeat` sets `device.last_seen_at` from `clock_timestamp()` and does not change `expires_at`.

`unlock_kiosk` counts `attendance.kiosk.unlock_failed` rows whose `details["username"]` matches the stripped lowercase username and whose `created_at` is within 15 minutes. At 5, raise `KioskError(429, "rate_limited", "Sign-in is temporarily paused. Try again later.")`. Find the user by lowercase username or email, the same order as `login`. Verify the password with `verify_password`. Unknown user, bad password, and suspended user all raise `KioskError(401, "invalid_credentials", "Those credentials are not valid.")` and write `attendance.kiosk.unlock_failed` with a reason code and no password. A valid user without `attendance.kiosk.unlock`, or whose `_departments_for_user` list does not contain the session department, raises `KioskError(403, "permission_denied", "You do not have permission for this action.")` and does not change the kiosk row. Success sets the kiosk session to `unlocked`, writes `unlocked_by` and `unlocked_at`, inserts a `UserSession` with the same 12-hour expiry and 30-minute idle window as `login`, audits `attendance.kiosk.unlock` and `auth.login.success`, and commits once. Return the raw staff token and raw CSRF token.

- [ ] **Step 4: Re-run**

Run: `pytest tests/unit/test_attendance_kiosk.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Open and close a kiosk session without keeping the staff cookie.`

---

### Task 7: Devices, visits, corrections, and export

**Files:**
- Create: `apps/api/app/services/attendance_admin.py`
- Test: `apps/api/tests/unit/test_attendance_admin.py`

**Interfaces:**
- Consumes: attendance models, `get_settings`
- Produces:
  - `register_device(db, *, user_id, department_id, name, device_code, location) -> AttendanceDevice`
  - `revoke_device(db, *, user_id, device_id, department_id) -> None`
  - `list_visits(db, *, department_id, status, device_id, patron_id, check_in_from, check_in_to, page, per_page) -> tuple[list[AttendanceVisit], int]`
  - `list_active(db, *, department_id) -> list[AttendanceVisit]`
  - `exception_view(db, *, department_id) -> dict`
  - `correct_visit(db, *, user_id, visit_id, department_id, correction_type, reason, check_out_at) -> AttendanceVisit`
  - `export_csv(db, *, department_id, filters: dict) -> str`

- [ ] **Step 1: Write the failing tests**

```python
def test_close_requires_a_reason_and_keeps_check_in(db):
    visit = _open_visit(db)
    with pytest.raises(AdminError) as exc:
        correct_visit(db, user_id=visit.registered_by, visit_id=visit.id, department_id=visit.department_id,
                      correction_type="close", reason="  ", check_out_at=None)
    assert exc.value.status_code == 422
    corrected = correct_visit(db, user_id=_staff(db).id, visit_id=visit.id, department_id=visit.department_id,
                              correction_type="close", reason="Left without tapping", check_out_at=None)
    assert corrected.visit_status == "corrected"
    assert corrected.check_out_at is None
    row = db.query(AttendanceCorrection).one()
    assert row.original_values["check_in_at"] == corrected.check_in_at.isoformat()


def test_adjust_time_rejects_a_future_checkout(db):
    visit = _open_visit(db)
    future = datetime.now(UTC) + timedelta(days=1)
    with pytest.raises(AdminError):
        correct_visit(db, user_id=_staff(db).id, visit_id=visit.id, department_id=visit.department_id,
                      correction_type="adjust_time", reason="Observed", check_out_at=future)


def test_exception_view_marks_a_twelve_hour_visit_stale(db):
    visit = _open_visit(db)
    visit.check_in_at = datetime.now(UTC) - timedelta(hours=13)
    db.commit()
    body = exception_view(db, department_id=visit.department_id)
    assert body["visits"][0]["stale"] is True
    assert body["visits"][0]["visit_status"] == "active"


def test_export_omits_the_card_number(db):
    visit = _open_visit(db)
    csv_text = export_csv(db, department_id=visit.department_id, filters={})
    assert "S-100" not in csv_text
    assert visit.koha_patron_id in csv_text
    assert db.query(AuditLog).filter_by(action="attendance.export").count() == 1
```

`_open_visit` creates a device and an active visit for patron `8` with label `Ada Cruz`. It does not set a card number column because there is not one.

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_admin.py -v`

Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement the admin service**

`correct_visit` loads the visit and requires `visit.department_id == department_id`. Empty stripped `reason` raises `AdminError(422, "reason_required", "A reason is required.")`. Status other than `active` or `needs_review` raises `AdminError(409, "visit_closed", "That visit can no longer be corrected.")`. `flag_review` sets `needs_review`. `close` sets `corrected` and leaves `check_out_at` null. `adjust_time` requires `check_out_at` after `check_in_at` and not after `clock_timestamp()`, then sets `corrected`. The correction JSON stores `visit_status`, `check_in_at`, and `check_out_at` before and after, using `isoformat`. `check_in_at` on the visit is not assigned. Audit `attendance.correction`.

`exception_view` returns `{"visits": [...], "cross_department": [...]}`. `visits` are open visits in the department that are `needs_review` or whose `check_in_at` is at least `attendance_stale_after_hours` old. `stale` is true only for the age rule. `cross_department` includes exceptions whose `department_id` or `open_department_id` is the active department.

`export_csv` writes a header `patron_label,koha_patron_id,department,location,check_in_at,check_out_at,duration_seconds,status,check_in_device,check_out_device`. Duration is blank when `check_out_at` is null, otherwise the integer seconds between the timestamps. Audit `attendance.export` with the filter keys and the row count.

`revoke_device` sets the device `revoked` and every active session on it `revoked`.

Lists reject a `per_page` outside 1–20 and a page outside 1–10000, matching the circulation list bounds, with `AdminError(422, "invalid_search", "That search is not valid.")`.

- [ ] **Step 4: Re-run**

Run: `pytest tests/unit/test_attendance_admin.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Let staff correct an open visit and export the department history.`

---

### Task 8: HTTP routes

**Files:**
- Create: `apps/api/app/schemas/attendance.py`
- Create: `apps/api/app/api/routes/attendance.py`
- Modify: `apps/api/app/api/routes/__init__.py`
- Modify: `apps/api/app/main.py`
- Test: `apps/api/tests/api/test_attendance_http.py`

**Interfaces:**
- Consumes: `submit_scan`, `ScanRateLimited`, `AttendanceUnavailable`, `activate_kiosk`, `load_kiosk`, `heartbeat`, `unlock_kiosk`, admin functions
- Produces: the paths in the spec under `/api/v1/attendance/`

- [ ] **Step 1: Write the failing HTTP tests**

Use `auth_client`, `add_user`, and a `FakeKoha` monkeypatched onto the route's Koha client factory. The factory in the route is `get_koha_client`. Patch `app.api.routes.attendance.get_koha_client`.

```python
def test_kiosk_cookie_cannot_list_patrons(auth_client, db):
    token = _activate(auth_client, db)
    auth_client.cookies.clear()
    auth_client.cookies.set("libraryhub_kiosk", token)
    response = auth_client.get("/api/v1/patrons")
    assert response.status_code == 401


def test_staff_cookie_cannot_scan(auth_client, db):
    _login_librarian(auth_client, db)
    response = auth_client.post(
        "/api/v1/attendance/scans",
        json={"cardnumber": "S-100", "idempotency_key": str(uuid.uuid4())},
    )
    assert response.status_code == 401


def test_scan_checked_in_body_has_no_patron(auth_client, db, monkeypatch):
    token, csrf = _activate(auth_client, db)
    auth_client.cookies.clear()
    auth_client.cookies.set("libraryhub_kiosk", token)
    auth_client.cookies.set("libraryhub_kiosk_csrf", csrf)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    response = auth_client.post(
        "/api/v1/attendance/scans",
        json={"cardnumber": "S-100", "idempotency_key": str(uuid.uuid4())},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert response.json() == {"result": "checked_in"}
    assert "Ada" not in response.text
    assert "S-100" not in response.text


def test_activate_clears_the_staff_cookie(auth_client, db):
    _login_librarian(auth_client, db)
    device_id = _register_device(auth_client, db)
    response = auth_client.post("/api/v1/attendance/kiosk/activate", json={"device_id": device_id})
    assert response.status_code == 200
    assert response.cookies.get("libraryhub_kiosk")
    assert response.cookies.get("libraryhub_session") in (None, "")
```

Also assert a second department's visit `GET /api/v1/attendance/visits` returns an empty list for the College librarian, a correction without a reason returns 422, and a Koha failure returns 503 with code `attendance_unavailable`.

- [ ] **Step 2: Run the test**

Run: `pytest tests/api/test_attendance_http.py -v`

Expected: FAIL with 404.

- [ ] **Step 3: Add the router**

Pydantic models: `ScanIn` with `cardnumber: str` and `idempotency_key: UUID`; `ScanOut` with `result: Literal["checked_in", "checked_out", "unable"]`; `DeviceIn`; `CorrectionIn` with `correction_type`, `reason`, and optional `check_out_at`; `UnlockIn` with `username` and `password`.

Staff dependencies mirror `require_circulation_permission`: read `libraryhub_session` only, check the named permission, and require `active_department_id`. CSRF uses `assert_csrf` with header `X-CSRF-Token` and cookie `libraryhub_csrf`.

Kiosk dependencies read `libraryhub_kiosk` only through `load_kiosk`. Scan and unlock also check `libraryhub_kiosk_csrf` with `assert_csrf` against the kiosk session's `csrf_token_hash`.

Cookie writes copy `apps/api/app/api/routes/auth.py`: `secure = settings.environment != "development"`, `samesite="lax"`, `path="/"`. Kiosk `max_age` is `attendance_kiosk_session_hours * 3600`. Activation sets the two kiosk cookies and deletes the two staff cookies with `max_age=0`. Unlock deletes the kiosk cookies and sets the staff cookies.

`ScanRateLimited` and `AttendanceUnavailable` become HTTP 429 and 503. Both messages are `Unable to record attendance. Try again.` `submit_scan` results become HTTP 200 `ScanOut`.

Register the router in `app/api/routes/__init__.py` and `create_app()`.

`get_koha_client` returns the existing Koha client used by circulation. Tests patch this function.

- [ ] **Step 4: Re-run**

Run: `pytest tests/api/test_attendance_http.py tests/unit/test_attendance_scans.py tests/unit/test_attendance_kiosk.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Expose attendance scans only to the kiosk cookie.`

---

### Task 9: Staff attendance desk

**Files:**
- Create: `apps/web/lib/attendance/tabs.ts`
- Create: `apps/web/lib/attendance/tabs.test.ts`
- Create: `apps/web/lib/attendance/types.ts`
- Create: `apps/web/components/attendance/attendance-desk.tsx`
- Create: `apps/web/app/(app)/attendance/page.tsx`
- Modify: `apps/web/lib/auth/nav.ts`
- Modify: `apps/web/package.json` scripts so `npm test` also runs `lib/attendance/*.test.ts`

**Interfaces:**
- Consumes: `GET/POST /api/v1/attendance/*` staff routes, `fetchApi`, `gatePage`, `ModuleFrame`
- Produces: `/attendance?tab=active|history|exceptions|devices|kiosk`

- [ ] **Step 1: Write the failing tab test**

```typescript
import assert from "node:assert/strict";
import test from "node:test";

import { attendanceTabs } from "./tabs.ts";

test("librarian sees records and kiosk but not device registration", () => {
  const labels = attendanceTabs([
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.devices.view",
  ]).map((tab) => tab.label);
  assert.deepEqual(labels, ["Active", "History", "Exceptions", "Devices", "Kiosk"]);
});

test("auditor sees the record tabs only", () => {
  const labels = attendanceTabs(["attendance.records.view"]).map((tab) => tab.id);
  assert.deepEqual(labels, ["active", "history", "exceptions"]);
});
```

- [ ] **Step 2: Run the test**

Run from `apps/web`: `node --test lib/attendance/tabs.test.ts`

Expected: FAIL because the module is missing.

- [ ] **Step 3: Build the desk**

`attendanceTabs` returns tabs whose single permission is in the list:

| id | label | permission |
|---|---|---|
| active | Active | `attendance.records.view` |
| history | History | `attendance.records.view` |
| exceptions | Exceptions | `attendance.records.view` |
| devices | Devices | `attendance.devices.view` |
| kiosk | Kiosk | `attendance.kiosk.access` |

Add an Attendance item to `STAFF_NAV` in the Library group, href `/attendance`, permission `attendance.records.view`, using an existing Hugeicons import already used in that file.

`app/(app)/attendance/page.tsx` calls `gatePage("attendance.records.view")` and renders `AttendanceDesk`. When `me.active_department_id` is null, show the inventory "Choose a department" card and no tables.

The desk uses the circulation tab buttons and `useSearchParams`. Active lists `GET /api/v1/attendance/visits/active` with columns Name, Checked in, Device, Location, Elapsed, and a Stale badge when the API says `stale`. History uses the visit filters and a patron picker that calls the existing patron search, then displays preferred name or first name plus surname and the patron id. It does not render `cardnumber`. Choosing a row sets `patron_id`. Export is a button shown only for `attendance.records.export`. It POSTs `/api/v1/attendance/visits/export` and downloads the CSV. Exceptions renders `visits` and `cross_department`. Devices posts `{name, device_code, location}` and can revoke when the user has `attendance.devices.manage`. Kiosk lists devices and POSTs activate. The correction dialog posts `flag_review`, `close`, or `adjust_time` with a required reason. Empty, loading, and error text use the existing table patterns. Format timestamps with `Asia/Manila`.

- [ ] **Step 4: Re-run and typecheck**

Run from `apps/web`:

```powershell
node --test lib/attendance/tabs.test.ts
npm run typecheck
```

Expected: the test PASSes and typecheck exits 0.

- [ ] **Step 5: Commit**

Message: `Add the staff attendance desk inside the existing shell.`

---

### Task 10: Locked station page

**Files:**
- Create: `apps/web/lib/attendance/kiosk-api.ts`
- Create: `apps/web/components/attendance/station-screen.tsx`
- Create: `apps/web/app/(kiosk)/layout.tsx`
- Create: `apps/web/app/(kiosk)/attendance/station/page.tsx`
- Test: `apps/web/tests/attendance-station.spec.ts`
- Create: `apps/web/playwright.config.ts`
- Modify: `apps/web/package.json`

**Interfaces:**
- Consumes: `GET /api/v1/attendance/kiosk/session`, `POST /api/v1/attendance/scans`, `POST /api/v1/attendance/kiosk/heartbeat`, `POST /api/v1/attendance/kiosk/unlock`
- Produces: `/attendance/station` without `StaffShell`

- [ ] **Step 1: Write the failing browser test**

Add `@playwright/test` to `apps/web` devDependencies. `playwright.config.ts` sets `testDir: "tests"`, `baseURL: "http://127.0.0.1:3000"`, and `webServer.command` to `npm run dev` with `reuseExistingServer: true`.

```typescript
import { expect, test } from "@playwright/test";

test("an active station checks in without the staff shell", async ({ page }) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      json: {
        active: true,
        department_name: "College Library",
        location: "Entrance",
        device_name: "Front desk",
        expires_at: "2026-11-28T18:00:00+08:00",
        can_submit: true,
      },
    }),
  );
  await page.route("**/api/v1/attendance/kiosk/heartbeat", (route) => route.fulfill({ status: 204 }));
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postData() ?? "";
    expect(body).toContain("S-100");
    await route.fulfill({ json: { result: "checked_in" } });
  });

  await page.goto("/attendance/station");
  await expect(page.getByRole("navigation", { name: "Staff" })).toHaveCount(0);
  await expect(page.getByText("Enter your ID number to check in or check out.")).toBeVisible();
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Checked in")).toBeVisible();
  await expect(page.getByLabel("ID number")).toHaveValue("");
});

test("a dead session offers staff sign-in and no unlock form", async ({ page }) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({ status: 401, json: { detail: { code: "kiosk_inactive" } } }),
  );
  await page.goto("/attendance/station");
  await expect(page.getByText("This station is not active. Please contact library staff.")).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Staff" })).toHaveAttribute("href", "/login?next=%2Fattendance");
});

test("refusal and a failed request use the station sentences", async ({ page }) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      json: {
        active: true,
        department_name: "College Library",
        location: "Entrance",
        device_name: "Front desk",
        expires_at: "2026-11-28T18:00:00+08:00",
        can_submit: true,
      },
    }),
  );
  await page.route("**/api/v1/attendance/kiosk/heartbeat", (route) => route.fulfill({ status: 204 }));
  await page.goto("/attendance/station");

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "unable" } }),
  );
  await page.getByLabel("ID number").fill("NOPE");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Unable to process this ID. Please contact library staff.")).toBeVisible();

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ status: 503, json: { detail: { code: "attendance_unavailable" } } }),
  );
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Unable to record attendance. Try again.")).toBeVisible();
});
```

- [ ] **Step 2: Run the test**

Run from `apps/web`: `npx playwright test tests/attendance-station.spec.ts`

Expected: FAIL because `/attendance/station` does not render the instruction.

- [ ] **Step 3: Build the station**

`app/(kiosk)/layout.tsx` renders `children` in a full-height `ulms` container. It does not import `StaffShell` or `getCurrentUser`.

`kiosk-api.ts` reads the cookie `libraryhub_kiosk_csrf` and sends it as `X-CSRF-Token` on POST. It does not read `libraryhub_csrf`.

`StationScreen` loads the session. While `active` is true it shows the library name, `department_name`, `location`, the instruction sentence, a field labeled `ID number`, and a `Submit` button. Submit disables the button, clears the field immediately, and posts one new UUID idempotency key. `checked_in` shows `Checked in`. `checked_out` shows `Checked out`. `unable` shows `Unable to process this ID. Please contact library staff.` A thrown request or status 429 or 503 shows `Unable to record attendance. Try again.` The status line then returns to `Station online`. A failed session request shows `Station offline`. A 401 shows the inactive sentence and a link named `Staff` to `/login?next=/attendance`. There is no password form in that state.

While the session is active, `Staff` reveals username and password inputs and posts them to `/api/v1/attendance/kiosk/unlock`. Success navigates to `/attendance`. The password input is not placed in the query string. A heartbeat fires every 60 seconds.

The page does not render a patron name, a card number after submit, or a reader-connected label.

- [ ] **Step 4: Re-run**

Run: `npx playwright test tests/attendance-station.spec.ts`

Expected: PASS.

- [ ] **Step 5: Commit**

Message: `Add the locked attendance station for typed card numbers.`

---

### Task 11: Spec coverage check

**Files:**
- Modify: none unless a previous task missed a case

- [ ] **Step 1: Run the attendance suites**

From `apps/api`:

```powershell
pytest tests/api/test_attendance_schema.py tests/unit/test_attendance_models.py tests/unit/test_attendance_lookup.py tests/unit/test_attendance_scans.py tests/unit/test_attendance_kiosk.py tests/unit/test_attendance_admin.py tests/api/test_attendance_http.py -v
```

From `apps/web`:

```powershell
node --test lib/attendance/tabs.test.ts
npx playwright test tests/attendance-station.spec.ts
```

Expected: every attendance test PASSes.

- [ ] **Step 2: Confirm the out-of-slice list is still out**

Search the diff for `web nfc`, `AttendanceCredential`, and `offline`. Expected: no matches in application code. The spec and this plan may name them only as work that was not built.

- [ ] **Step 3: Commit only if Step 2 required a fix**

Message: `Close the remaining attendance kiosk test gaps.`
