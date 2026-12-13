# Kiosk Automatic Logout and Group Session Limits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close open library visits at 5:00 PM Asia/Manila or when the stored student or faculty/staff session limit expires, whichever comes first, and show a 12-hour kiosk clock.

**Architecture:** FastAPI owns the close. Each visit stores the group and limit captured at check-in. A closer writes the scheduled `check_out_at`, a `check_out` event, and audit `attendance.auto_logout`. The closer runs about every 60 seconds in the API process and again at the start of scan and heartbeat. Scans at or after 5:00 PM return `library_closed` and leave the locked station active. Library Administrator and Super Administrator edit the two group limits on a Session limits tab.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL schema `libraryhub`, pytest, Next.js 16, React 19, shadcn Select, Playwright, node:test.

## Global Constraints

- Work on `feat/attendance-reports`. Do not start from `main`.
- Spec: `docs/superpowers/specs/2026-12-12-kiosk-auto-logout-design.md`. The 2026-11-28 attendance spec and the 2026-12-02 login-logout spec still apply except the sentences that spec replaces.
- Closing time is 17:00:00 `Asia/Manila` on the visit's check-in day. A visit still open after midnight uses that same check-in day.
- Default group limit is none. Allowed limits are `null`, `4`, and `5`.
- Store the scheduled checkout instant. Do not store the later time when the closer actually runs.
- Automatic logout closes visits only. Do not expire, unlock, or revoke the kiosk session at 5:00 PM.
- Do not add Celery or another worker.
- Do not add Module 24 analytics screens.
- Koha stays REST-only through `apps/api/app/integrations/koha/`. Do not put Koha or database credentials in `NEXT_PUBLIC_*`.
- Card numbers stay out of responses, receipts, and audit `details`.
- Staff timestamps stay `Asia/Manila`. The kiosk clock stays on the device's local time.
- Closed-library copy, exact: `The library is closed.` and `Students and faculty were logged out automatically. Please see library staff if you need help.`
- Invalid limit copy, exact: `Choose no limit, 4 hours, or 5 hours.`
- Permission code: `attendance.session_limits.manage`. Grant it only to Library Administrator and Super Administrator.
- Before editing Next.js files, look for `node_modules/next/dist/docs/` from `apps/web` and follow any deprecation notices. If that folder is missing, follow the existing App Router files in this repo.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. If `git log -1 --format=%B` shows that trailer, remove it with the `commit-tree` procedure in `.cursor/rules/strip-cursor-coauthor.mdc`. Do not amend. Do not use `--no-verify`.
- Run API tests from `apps/api`. Run Playwright and `npm test` from `apps/web`. PostgreSQL must be reachable and migrated to head before API tests.

## File structure

- Create: `apps/api/alembic/versions/20261212_0011_kiosk_session_limits.py` — table, visit columns, receipt result, permission grants.
- Modify: `apps/api/app/models/attendance.py` — `AttendanceSessionLimit`, visit columns, receipt constraint.
- Create: `apps/api/app/services/attendance_clock.py` — database clock and Manila scheduled end.
- Create: `apps/api/app/services/attendance_close.py` — `close_due_visits`.
- Create: `apps/api/app/services/attendance_groups.py` — Koha category to student or faculty/staff, and the stored limit.
- Modify: `apps/api/app/services/attendance_lookup.py` — keep `category_id` on `ResolvedPatron`.
- Modify: `apps/api/app/services/attendance_scans.py` — store group and limit, close due visits, return `library_closed`.
- Modify: `apps/api/app/services/attendance_kiosk.py` — heartbeat still only updates `last_seen_at`. The route calls the closer first.
- Create: `apps/api/app/services/attendance_limits.py` — read and write the two group limits.
- Modify: `apps/api/app/schemas/attendance.py` — `library_closed`, session-limit bodies.
- Modify: `apps/api/app/api/routes/attendance.py` — closer on scan and heartbeat, session-limit routes.
- Modify: `apps/api/app/main.py` — 60-second closer loop.
- Modify: `apps/api/tests/api/test_attendance_schema.py` — new table and permission grants.
- Create: `apps/api/tests/unit/test_attendance_close.py`
- Create: `apps/api/tests/unit/test_attendance_groups.py`
- Modify: `apps/api/tests/unit/test_attendance_scans.py`
- Modify: `apps/api/tests/unit/test_attendance_lookup.py`
- Modify: `apps/api/tests/api/test_attendance_http.py`
- Create: `apps/api/tests/api/test_attendance_limits.py`
- Modify: `apps/web/lib/attendance/kiosk-api.ts`
- Modify: `apps/web/components/attendance/station-screen.tsx`
- Modify: `apps/web/lib/attendance/tabs.ts`
- Modify: `apps/web/lib/attendance/tabs.test.ts`
- Modify: `apps/web/lib/attendance/types.ts`
- Create: `apps/web/lib/attendance/session-limits.ts`
- Modify: `apps/web/components/attendance/attendance-desk.tsx`
- Modify: `apps/web/tests/attendance-station.spec.ts`
- Create: `apps/web/tests/attendance-desk.spec.ts`
- Modify: `apps/web/playwright.config.ts`
- Modify: `docs/superpowers/specs/2026-11-28-attendance-kiosk-design.md`
- Modify: `docs/superpowers/specs/2026-12-02-kiosk-login-logout-design.md`

---

### Task 1: Add session-limit tables, visit columns, and the manage permission

**Files:**
- Create: `apps/api/alembic/versions/20261212_0011_kiosk_session_limits.py`
- Modify: `apps/api/app/models/attendance.py`
- Test: `apps/api/tests/api/test_attendance_schema.py`

**Interfaces:**
- Consumes: Alembic head `20261209_0010`. Existing `attendance_visits` and `attendance_scan_receipts`.
- Produces: table `libraryhub.attendance_session_limits` with rows `student` and `faculty_staff`, both `limit_hours` null. `AttendanceVisit.patron_group` and `AttendanceVisit.session_limit_hours`. Receipt results include `library_closed`. Permission `attendance.session_limits.manage` granted to Library Administrator and Super Administrator only.

- [ ] **Step 1: Write the failing schema tests**

In `apps/api/tests/api/test_attendance_schema.py`, add `"attendance_session_limits"` to the expected table set. Add these tests at the end of the file. Keep the existing `CODES` set unchanged so Department Head is not expected to receive the new permission.

```python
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
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_schema.py -v`

Expected: FAIL because `attendance_session_limits` is missing and the new permission is absent.

- [ ] **Step 3: Write the migration and models**

Create `apps/api/alembic/versions/20261212_0011_kiosk_session_limits.py`:

```python
"""Kiosk session limits and automatic logout columns.

Revision ID: 20261212_0011
Revises: 20261209_0010
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0011"
down_revision: Union[str, Sequence[str], None] = "20261209_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
UUID = postgresql.UUID(as_uuid=True)
CODE = "attendance.session_limits.manage"
GRANT_ROLES = ("Library Administrator", "Super Administrator")


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "attendance_session_limits",
        sa.Column("group_key", sa.String(32), primary_key=True),
        sa.Column("limit_hours", sa.Integer(), nullable=True),
        sa.Column("updated_by", UUID, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "group_key in ('student', 'faculty_staff')",
            name="ck_attendance_session_limits_group_key",
        ),
        sa.CheckConstraint(
            "limit_hours is null or limit_hours in (4, 5)",
            name="ck_attendance_session_limits_limit_hours",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            [f"{SCHEMA}.app_users.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA,
    )
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.attendance_session_limits (group_key, limit_hours)
            VALUES ('student', NULL), ('faculty_staff', NULL)
            """
        )
    )
    op.add_column(
        "attendance_visits",
        sa.Column("patron_group", sa.String(32), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "attendance_visits",
        sa.Column("session_limit_hours", sa.Integer(), nullable=True),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_attendance_visits_patron_group",
        "attendance_visits",
        "patron_group is null or patron_group in ('student', 'faculty_staff')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_attendance_visits_session_limit_hours",
        "attendance_visits",
        "session_limit_hours is null or session_limit_hours in (4, 5)",
        schema=SCHEMA,
    )
    op.drop_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        "result in ('checked_in', 'checked_out', 'unable', 'library_closed')",
        schema=SCHEMA,
    )
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.permissions (id, code, module, description)
            SELECT gen_random_uuid(), '{CODE}', 'attendance', 'Manage attendance session limits'
            WHERE NOT EXISTS (
                SELECT 1 FROM {SCHEMA}.permissions WHERE code = '{CODE}'
            )
            """
        )
    )
    for role_name in GRANT_ROLES:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = :role_name AND p.code = '{CODE}'
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
                """
            ),
            {"role_name": role_name},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            DELETE FROM {SCHEMA}.role_permissions rp
            USING {SCHEMA}.permissions p
            WHERE rp.permission_id = p.id AND p.code = '{CODE}'
            """
        )
    )
    bind.execute(sa.text(f"DELETE FROM {SCHEMA}.permissions WHERE code = '{CODE}'"))
    op.drop_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        schema=SCHEMA,
        type_="check",
    )
    op.create_check_constraint(
        "ck_attendance_scan_receipts_result",
        "attendance_scan_receipts",
        "result in ('checked_in', 'checked_out', 'unable')",
        schema=SCHEMA,
    )
    op.drop_constraint(
        "ck_attendance_visits_session_limit_hours",
        "attendance_visits",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_constraint(
        "ck_attendance_visits_patron_group",
        "attendance_visits",
        schema=SCHEMA,
        type_="check",
    )
    op.drop_column("attendance_visits", "session_limit_hours", schema=SCHEMA)
    op.drop_column("attendance_visits", "patron_group", schema=SCHEMA)
    op.drop_table("attendance_session_limits", schema=SCHEMA)
```

In `apps/api/app/models/attendance.py`, import `Integer`. Change the receipt check to:

```python
"result in ('checked_in', 'checked_out', 'unable', 'library_closed')"
```

Add to `AttendanceVisit`:

```python
patron_group: Mapped[str | None] = mapped_column(String(32), nullable=True)
session_limit_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

Add these check constraints to `AttendanceVisit.__table_args__` before the schema dict:

```python
CheckConstraint(
    "patron_group is null or patron_group in ('student', 'faculty_staff')",
    name="ck_attendance_visits_patron_group",
),
CheckConstraint(
    "session_limit_hours is null or session_limit_hours in (4, 5)",
    name="ck_attendance_visits_session_limit_hours",
),
```

Add the model:

```python
class AttendanceSessionLimit(Base):
    __tablename__ = "attendance_session_limits"
    __table_args__ = (
        CheckConstraint(
            "group_key in ('student', 'faculty_staff')",
            name="ck_attendance_session_limits_group_key",
        ),
        CheckConstraint(
            "limit_hours is null or limit_hours in (4, 5)",
            name="ck_attendance_session_limits_limit_hours",
        ),
        {"schema": _SCHEMA},
    )

    group_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    limit_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{_SCHEMA}.app_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
```

- [ ] **Step 4: Migrate and rerun the schema tests**

Run: `cd apps/api && python -m alembic upgrade head`

Expected: upgrade applies `20261212_0011`.

Run: `cd apps/api && python -m pytest tests/api/test_attendance_schema.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/alembic/versions/20261212_0011_kiosk_session_limits.py apps/api/app/models/attendance.py apps/api/tests/api/test_attendance_schema.py
@"
Add session-limit storage and the manage permission.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

If the Cursor trailer is present, strip it with the workspace `commit-tree` procedure. Do not amend.

---

### Task 2: Compute the scheduled visit end

**Files:**
- Create: `apps/api/app/services/attendance_clock.py`
- Test: `apps/api/tests/unit/test_attendance_close.py`

**Interfaces:**
- Consumes: `AttendanceVisit.check_in_at`, `AttendanceVisit.session_limit_hours`.
- Produces: `attendance_now(db) -> datetime`. `scheduled_visit_end(check_in_at, session_limit_hours) -> tuple[datetime, str]` where the reason is `closing_time` or `session_limit`. `library_is_closed(now) -> bool`.

- [ ] **Step 1: Write the failing unit tests**

Create `apps/api/tests/unit/test_attendance_close.py`:

```python
from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.attendance_clock import library_is_closed, scheduled_visit_end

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
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_close.py -v`

Expected: FAIL with `ModuleNotFoundError` or import error for `attendance_clock`.

- [ ] **Step 3: Write the clock helpers**

Create `apps/api/app/services/attendance_clock.py`:

```python
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

MANILA = ZoneInfo("Asia/Manila")


def attendance_now(db: Session) -> datetime:
    return db.execute(text("SELECT clock_timestamp()")).scalar_one()


def _as_manila(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=MANILA)
    return value.astimezone(MANILA)


def scheduled_visit_end(
    check_in_at: datetime,
    session_limit_hours: int | None,
) -> tuple[datetime, str]:
    local = _as_manila(check_in_at)
    closing = datetime(local.year, local.month, local.day, 17, 0, 0, tzinfo=MANILA)
    if session_limit_hours in (4, 5):
        limit_end = _as_manila(check_in_at) + timedelta(hours=session_limit_hours)
        if limit_end < closing:
            return limit_end, "session_limit"
    return closing, "closing_time"


def library_is_closed(now: datetime) -> bool:
    local = _as_manila(now)
    closing = datetime(local.year, local.month, local.day, 17, 0, 0, tzinfo=MANILA)
    return local >= closing
```

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_close.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_clock.py apps/api/tests/unit/test_attendance_close.py
@"
Compute the scheduled attendance visit end in Manila time.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 3: Close due visits at the scheduled instant

**Files:**
- Create: `apps/api/app/services/attendance_close.py`
- Modify: `apps/api/tests/unit/test_attendance_close.py`

**Interfaces:**
- Consumes: `attendance_now`, `scheduled_visit_end`, `lock_patron` from `attendance_scans`.
- Produces: `close_due_visits(db: Session) -> int`. Each closed visit is `completed`, `check_out_at` equals the scheduled end, one `check_out` event uses `check_in_device_id`, and audit action `attendance.auto_logout` stores `visit_id`, `koha_patron_id`, `department_id`, and `reason`.

- [ ] **Step 1: Add the failing close tests**

Append to `apps/api/tests/unit/test_attendance_close.py`:

```python
import uuid

from sqlalchemy import text

from app.models.attendance import AttendanceDevice, AttendanceEvent, AttendanceVisit
from app.models.identity import AuditLog, LibraryDepartment
from app.services.attendance_close import close_due_visits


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
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_close.py -v`

Expected: FAIL because `close_due_visits` is not defined.

- [ ] **Step 3: Write the closer**

Create `apps/api/app/services/attendance_close.py`:

```python
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceEvent, AttendanceVisit
from app.models.identity import AuditLog
from app.services.attendance_clock import attendance_now, scheduled_visit_end
from app.services.attendance_scans import lock_patron


def close_due_visits(db: Session) -> int:
    now = attendance_now(db)
    open_ids = [
        row.id
        for row in db.query(AttendanceVisit.id)
        .filter(AttendanceVisit.visit_status.in_(("active", "needs_review")))
        .all()
    ]
    closed = 0
    for visit_id in open_ids:
        visit = db.query(AttendanceVisit).filter_by(id=visit_id).one_or_none()
        if visit is None:
            continue
        lock_patron(db, visit.koha_patron_id)
        visit = (
            db.query(AttendanceVisit)
            .filter_by(id=visit_id)
            .with_for_update()
            .one()
        )
        if visit.visit_status not in ("active", "needs_review"):
            db.commit()
            continue
        end, reason = scheduled_visit_end(visit.check_in_at, visit.session_limit_hours)
        if now < end:
            db.commit()
            continue
        visit.check_out_at = end
        visit.visit_status = "completed"
        db.add(
            AttendanceEvent(
                visit_id=visit.id,
                koha_patron_id=visit.koha_patron_id,
                device_id=visit.check_in_device_id,
                department_id=visit.department_id,
                event_type="check_out",
                event_at=end,
            )
        )
        db.add(
            AuditLog(
                action="attendance.auto_logout",
                module="attendance",
                entity_type="attendance_visit",
                entity_id=str(visit.id),
                details={
                    "visit_id": str(visit.id),
                    "koha_patron_id": visit.koha_patron_id,
                    "department_id": str(visit.department_id),
                    "reason": reason,
                },
            )
        )
        db.commit()
        closed += 1
    return closed
```

Remove the unused `text` import from the test file if you added it.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_close.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_close.py apps/api/tests/unit/test_attendance_close.py
@"
Close due attendance visits at the scheduled checkout time.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 4: Store the patron group and limit at check-in

**Files:**
- Create: `apps/api/app/services/attendance_groups.py`
- Modify: `apps/api/app/services/attendance_lookup.py`
- Modify: `apps/api/app/services/attendance_scans.py`
- Modify: `apps/api/tests/unit/test_attendance_lookup.py`
- Create: `apps/api/tests/unit/test_attendance_groups.py`
- Modify: `apps/api/tests/unit/test_attendance_scans.py`

**Interfaces:**
- Consumes: Koha `category_id`, `KohaClient.list_patron_categories()`, `AttendanceSessionLimit`.
- Produces: `ResolvedPatron.category_id: str | None`. `patron_group_for(client, category_id) -> str | None`. `limit_hours_for(db, group) -> int | None`. Check-in writes `patron_group` and `session_limit_hours`. A missing or unreadable category leaves both columns null. Existing FakeKoha clients without `list_patron_categories` still check in.

- [ ] **Step 1: Write the failing tests**

In `apps/api/tests/unit/test_attendance_lookup.py`, add `category_id` to the successful patron row and assert `patron.category_id == "ST"`.

Create `apps/api/tests/unit/test_attendance_groups.py`:

```python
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
```

In `apps/api/tests/unit/test_attendance_scans.py`, add:

```python
from app.models.attendance import AttendanceSessionLimit


class GroupKoha(FakeKoha):
    def list_patron_categories(self):
        return [{"patron_category_id": "ST", "name": "Student"}]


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
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_lookup.py tests/unit/test_attendance_groups.py tests/unit/test_attendance_scans.py::test_check_in_stores_the_student_limit -v`

Expected: FAIL because `category_id`, `patron_group_for`, and stored visit limits are missing.

- [ ] **Step 3: Write group lookup and store it on check-in**

Create `apps/api/app/services/attendance_groups.py`:

```python
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceSessionLimit


def patron_group_for(client, category_id: str | None) -> str | None:
    if not category_id:
        return None
    reader = getattr(client, "list_patron_categories", None)
    if reader is None:
        return None
    try:
        rows = reader()
    except Exception:
        return None
    for row in rows:
        if str(row.get("patron_category_id") or "") != category_id:
            continue
        name = row.get("name")
        if not isinstance(name, str):
            return None
        folded = name.casefold()
        if "student" in folded:
            return "student"
        if "faculty" in folded or "staff" in folded or "teacher" in folded:
            return "faculty_staff"
        return None
    return None


def limit_hours_for(db: Session, group: str | None) -> int | None:
    if group not in ("student", "faculty_staff"):
        return None
    row = db.query(AttendanceSessionLimit).filter_by(group_key=group).one_or_none()
    if row is None:
        return None
    if row.limit_hours in (4, 5):
        return row.limit_hours
    return None
```

In `ResolvedPatron`, add `category_id: str | None`. In `resolve_cardnumber`, set:

```python
category = row.get("category_id")
category_id = str(category).strip() if category is not None and str(category).strip() else None
```

and pass `category_id=category_id`.

Change `_check_in` so it accepts `client` and stores the group and limit captured at check-in:

```python
from app.services.attendance_groups import limit_hours_for, patron_group_for

def _check_in(
    db: Session,
    *,
    device: AttendanceDevice,
    patron: ResolvedPatron,
    idempotency_key: uuid.UUID,
    now: datetime,
    client,
) -> None:
    group = patron_group_for(client, patron.category_id)
    limit = limit_hours_for(db, group)
    visit = AttendanceVisit(
        koha_patron_id=patron.koha_patron_id,
        patron_label=patron.patron_label,
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=now,
        visit_status="active",
        patron_group=group,
        session_limit_hours=limit,
    )
```

Keep the existing event, receipt, and audit writes. Update the `_check_in(...)` call in `submit_scan` to pass `client=client`.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_lookup.py tests/unit/test_attendance_groups.py tests/unit/test_attendance_scans.py -v`

Expected: PASS. Existing scan tests still pass because a FakeKoha without categories leaves the new columns null.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_groups.py apps/api/app/services/attendance_lookup.py apps/api/app/services/attendance_scans.py apps/api/tests/unit/test_attendance_lookup.py apps/api/tests/unit/test_attendance_groups.py apps/api/tests/unit/test_attendance_scans.py
@"
Store the patron group and session limit when a visit opens.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 5: Return library_closed after 5:00 PM and close due visits on scan

**Files:**
- Modify: `apps/api/app/services/attendance_scans.py`
- Modify: `apps/api/app/schemas/attendance.py`
- Modify: `apps/api/app/api/routes/attendance.py`
- Modify: `apps/api/tests/unit/test_attendance_scans.py`
- Modify: `apps/api/tests/api/test_attendance_http.py`

**Interfaces:**
- Consumes: `close_due_visits`, `attendance_now`, `library_is_closed`.
- Produces: `submit_scan` may return `library_closed`. `ScanOut.result` includes `library_closed`. The scan route calls `close_due_visits` before `submit_scan`. A closer exception on scan becomes HTTP 503 `attendance_unavailable`. `_scan_response` never attaches `patron_label` for `library_closed`. Debounce includes `library_closed`.

- [ ] **Step 1: Write the failing scan tests**

In `apps/api/app/schemas/attendance.py`, the current `ScanOut` rejects `library_closed`. Add unit coverage in `apps/api/tests/unit/test_attendance_scans.py`:

```python
from datetime import datetime
from zoneinfo import ZoneInfo

MANILA = ZoneInfo("Asia/Manila")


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
```

In `apps/api/tests/api/test_attendance_http.py`, add an HTTP test that activates a kiosk, monkeypatches both clocks to 17:00 Manila, posts a scan, and asserts:

```python
assert response.status_code == 200
assert response.json() == {"result": "library_closed"}
assert "patron_label" not in response.json()
session = auth_client.get("/api/v1/attendance/kiosk/session")
assert session.status_code == 200
assert session.json()["active"] is True
```

Use the existing `_kiosk` helper. Keep the kiosk cookies on the client.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_scans.py tests/api/test_attendance_http.py -v`

Expected: FAIL because scans still check in after 5:00 PM.

- [ ] **Step 3: Implement closed-library scans**

In `submit_scan`, replace `clock_timestamp()` with `attendance_now(db)`. After the patron lock and before debounce, call `close_due_visits(db)`. Then reload `now = attendance_now(db)`.

Include `"library_closed"` in `_debounced_receipt`'s `result.in_` tuple.

After debounce, if `library_is_closed(now)`:

```python
visit = _open_visit(db, patron.koha_patron_id)
db.add(
    AttendanceScanReceipt(
        idempotency_key=idempotency_key,
        device_id=device.id,
        result="library_closed",
        visit_id=visit.id if visit is not None else None,
        koha_patron_id=patron.koha_patron_id,
        created_at=now,
    )
)
db.commit()
return "library_closed"
```

Call `close_due_visits` again immediately before that closed-library branch so an open visit is completed first. If a visit is still open after that closer pass, still return `library_closed` only after `close_due_visits` has returned. Do not open a new visit.

A scan before 17:00 keeps the current check-in and check-out path after the closer has run. If the closer already completed the visit, `_open_visit` is empty and the scan is a new login.

In `ScanOut`:

```python
result: Literal["checked_in", "checked_out", "unable", "library_closed"]
```

In `scan_route`, before `submit_scan`:

```python
from app.services.attendance_close import close_due_visits

try:
    close_due_visits(db)
except Exception as exc:
    raise HTTPException(
        status_code=503,
        detail={"code": "attendance_unavailable", "message": _UNABLE},
    ) from exc
```

`_scan_response` already attaches a label only for `checked_in` and `checked_out`. Leave that rule.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_scans.py tests/api/test_attendance_http.py -v`

Expected: PASS. Existing debounce, unlock, and staff-cookie tests still pass.

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_scans.py apps/api/app/schemas/attendance.py apps/api/app/api/routes/attendance.py apps/api/tests/unit/test_attendance_scans.py apps/api/tests/api/test_attendance_http.py
@"
Refuse new kiosk visits after the library closes.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 6: Run the closer on heartbeat and every 60 seconds

**Files:**
- Modify: `apps/api/app/api/routes/attendance.py`
- Modify: `apps/api/app/main.py`
- Modify: `apps/api/tests/api/test_attendance_http.py`
- Modify: `apps/api/tests/unit/test_attendance_kiosk.py`

**Interfaces:**
- Consumes: `close_due_visits(db) -> int`, `get_session_factory()`.
- Produces: heartbeat route calls the closer, then `heartbeat`. A closer failure is logged and heartbeat still returns 204. `create_app` starts a background loop that sleeps 60 seconds, opens a session, calls `close_due_visits`, and closes the session. The loop does not use Celery.

- [ ] **Step 1: Write the failing heartbeat test**

In `apps/api/tests/api/test_attendance_http.py`:

```python
def test_heartbeat_closes_a_due_visit(auth_client, db, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.models.attendance import AttendanceVisit

    headers = _kiosk(auth_client, db)
    device = db.query(AttendanceDevice).one()
    visit = AttendanceVisit(
        koha_patron_id="8",
        patron_label="Ada Cruz",
        department_id=device.department_id,
        location=device.location,
        check_in_device_id=device.id,
        check_in_at=datetime(2026, 12, 12, 10, 0, tzinfo=ZoneInfo("Asia/Manila")),
        visit_status="active",
    )
    db.add(visit)
    db.commit()
    monkeypatch.setattr(
        "app.services.attendance_close.attendance_now",
        lambda _db: datetime(2026, 12, 12, 17, 1, tzinfo=ZoneInfo("Asia/Manila")),
    )
    response = auth_client.post("/api/v1/attendance/kiosk/heartbeat", headers=headers)
    db.refresh(visit)
    assert response.status_code == 204
    assert visit.visit_status == "completed"
    assert visit.check_out_at == datetime(2026, 12, 12, 17, 0, tzinfo=ZoneInfo("Asia/Manila"))
```

Import `AttendanceDevice` in that test module if it is not already imported.

- [ ] **Step 2: Run the test and confirm it fails**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_http.py::test_heartbeat_closes_a_due_visit -v`

Expected: FAIL because the visit stays `active`.

- [ ] **Step 3: Call the closer from heartbeat and start the loop**

In `kiosk_heartbeat_route`:

```python
import logging

logger = logging.getLogger(__name__)

@router.post("/kiosk/heartbeat", status_code=204)
def kiosk_heartbeat_route(request: Request, db: DbSession) -> None:
    kiosk = _load_kiosk_session(request, db)
    try:
        close_due_visits(db)
    except Exception:
        logger.exception("attendance closer failed during heartbeat")
    heartbeat(db, kiosk)
```

In `apps/api/app/main.py`, add a lifespan:

```python
import asyncio
from contextlib import asynccontextmanager

from app.database.session import get_session_factory
from app.services.attendance_close import close_due_visits

@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = asyncio.Event()

    async def _loop() -> None:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=60)
                break
            except TimeoutError:
                db = get_session_factory()()
                try:
                    close_due_visits(db)
                except Exception:
                    logger.exception("attendance closer failed")
                finally:
                    db.close()

    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        stop.set()
        await task

def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
```

Keep the rest of `create_app` unchanged. The first closer pass waits 60 seconds so tests that construct `TestClient` do not race the loop. Scan and heartbeat still close due visits immediately.

- [ ] **Step 4: Run the heartbeat and kiosk tests**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_http.py tests/unit/test_attendance_kiosk.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/api/routes/attendance.py apps/api/app/main.py apps/api/tests/api/test_attendance_http.py
@"
Run the attendance closer on heartbeat and on a one-minute loop.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 7: Add the session-limit API

**Files:**
- Create: `apps/api/app/services/attendance_limits.py`
- Modify: `apps/api/app/schemas/attendance.py`
- Modify: `apps/api/app/api/routes/attendance.py`
- Create: `apps/api/tests/api/test_attendance_limits.py`

**Interfaces:**
- Consumes: `AttendanceSessionLimit`, `require_attendance_permission("attendance.session_limits.manage")`, staff CSRF.
- Produces: `GET /api/v1/attendance/session-limits` and `PUT /api/v1/attendance/session-limits`. GET body keys: `student_limit_hours`, `faculty_limit_hours`, `updated_at`, `updated_by`. PUT rejects any value other than `null`, `4`, or `5` with HTTP 422 `invalid_limit`. Librarian and Department Head receive 403.

- [ ] **Step 1: Write the failing API tests**

Create `apps/api/tests/api/test_attendance_limits.py`:

```python
from app.models.identity import AuditLog
from tests.api.test_auth import add_user, csrf_headers, establish_session

PASSWORD = "local-secret"


def _login(auth_client, db, *, username, role_name):
    add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name=username,
        password=PASSWORD,
        role_name=role_name,
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, username)


def test_admin_reads_default_limits(auth_client, db):
    _login(auth_client, db, username="libadmin", role_name="Library Administrator")
    response = auth_client.get("/api/v1/attendance/session-limits")
    assert response.status_code == 200
    assert response.json() == {
        "student_limit_hours": None,
        "faculty_limit_hours": None,
        "updated_at": None,
        "updated_by": None,
    }


def test_admin_saves_both_limits(auth_client, db):
    _login(auth_client, db, username="libadmin", role_name="Library Administrator")
    response = auth_client.put(
        "/api/v1/attendance/session-limits",
        json={"student_limit_hours": 4, "faculty_limit_hours": 5},
        headers=csrf_headers(auth_client),
    )
    body = response.json()
    assert response.status_code == 200
    assert body["student_limit_hours"] == 4
    assert body["faculty_limit_hours"] == 5
    assert body["updated_at"] is not None
    assert body["updated_by"] is not None
    audit = db.query(AuditLog).filter_by(action="attendance.session_limits.update").one()
    assert audit.details["student_limit_hours"] == 4
    assert "cardnumber" not in (audit.details or {})


def test_librarian_and_head_cannot_manage_limits(auth_client, db):
    _login(auth_client, db, username="ada", role_name="Librarian")
    assert auth_client.get("/api/v1/attendance/session-limits").status_code == 403
    auth_client.cookies.clear()
    _login(auth_client, db, username="head", role_name="Department Head")
    assert auth_client.get("/api/v1/attendance/session-limits").status_code == 403
    put = auth_client.put(
        "/api/v1/attendance/session-limits",
        json={"student_limit_hours": 4, "faculty_limit_hours": None},
        headers=csrf_headers(auth_client),
    )
    assert put.status_code == 403


def test_invalid_limit_is_rejected(auth_client, db):
    _login(auth_client, db, username="libadmin", role_name="Library Administrator")
    for value in (3, 6):
        response = auth_client.put(
            "/api/v1/attendance/session-limits",
            json={"student_limit_hours": value, "faculty_limit_hours": None},
            headers=csrf_headers(auth_client),
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "invalid_limit"
        assert response.json()["detail"]["message"] == "Choose no limit, 4 hours, or 5 hours."
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_limits.py -v`

Expected: FAIL with 404.

- [ ] **Step 3: Write the service, schema, and routes**

Add to `apps/api/app/schemas/attendance.py`:

```python
class SessionLimitsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_limit_hours: int | None
    faculty_limit_hours: int | None


class SessionLimitsOut(BaseModel):
    student_limit_hours: int | None
    faculty_limit_hours: int | None
    updated_at: datetime | None
    updated_by: UUID | None
```

Create `apps/api/app/services/attendance_limits.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceSessionLimit
from app.models.identity import AuditLog
from app.services.attendance_clock import attendance_now

_INVALID = "Choose no limit, 4 hours, or 5 hours."


class LimitError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _valid(value: int | None) -> bool:
    return value is None or value in (4, 5)


def read_limits(db: Session) -> dict:
    student = db.query(AttendanceSessionLimit).filter_by(group_key="student").one()
    faculty = db.query(AttendanceSessionLimit).filter_by(group_key="faculty_staff").one()
    updated_at = student.updated_at.isoformat() if student.updated_at else None
    updated_by = str(student.updated_by) if student.updated_by else None
    return {
        "student_limit_hours": student.limit_hours,
        "faculty_limit_hours": faculty.limit_hours,
        "updated_at": updated_at,
        "updated_by": updated_by,
    }


def write_limits(
    db: Session,
    *,
    user_id: uuid.UUID,
    student_limit_hours: int | None,
    faculty_limit_hours: int | None,
) -> dict:
    if not _valid(student_limit_hours) or not _valid(faculty_limit_hours):
        raise LimitError(422, "invalid_limit", _INVALID)
    now = attendance_now(db)
    student = db.query(AttendanceSessionLimit).filter_by(group_key="student").one()
    faculty = db.query(AttendanceSessionLimit).filter_by(group_key="faculty_staff").one()
    student.limit_hours = student_limit_hours
    faculty.limit_hours = faculty_limit_hours
    student.updated_by = user_id
    faculty.updated_by = user_id
    student.updated_at = now
    faculty.updated_at = now
    db.add(
        AuditLog(
            user_id=user_id,
            action="attendance.session_limits.update",
            module="attendance",
            entity_type="attendance_session_limits",
            details={
                "student_limit_hours": student_limit_hours,
                "faculty_limit_hours": faculty_limit_hours,
            },
        )
    )
    db.commit()
    return read_limits(db)
```

`read_limits` returns JSON-ready values. `updated_at` is an ISO string or `null`. `updated_by` is a UUID string or `null`. Both GET and PUT routes return that dict. Do not wrap the dict in `SessionLimitsOut` if that would turn `updated_at` into a datetime object.

Add routes:

```python
@router.get("/session-limits")
def get_session_limits_route(
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.session_limits.manage")),
    ],
    db: DbSession,
) -> dict:
    del user
    return read_limits(db)


@router.put("/session-limits")
def put_session_limits_route(
    body: SessionLimitsIn,
    request: Request,
    user: Annotated[
        tuple[CurrentUserOut, UserSession],
        Depends(require_attendance_permission("attendance.session_limits.manage")),
    ],
    db: DbSession,
) -> dict:
    payload, session_row = user
    _assert_staff_csrf(request, session_row)
    try:
        return write_limits(
            db,
            user_id=payload.user.id,
            student_limit_hours=body.student_limit_hours,
            faculty_limit_hours=body.faculty_limit_hours,
        )
    except LimitError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "attendance_unavailable",
                "message": "Attendance is unavailable. Try again.",
            },
        ) from exc
```

Catch `LimitError` before the broad 503 handler so 422 is not rewritten.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_limits.py tests/api/test_attendance_schema.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_limits.py apps/api/app/schemas/attendance.py apps/api/app/api/routes/attendance.py apps/api/tests/api/test_attendance_limits.py
@"
Let library administrators read and save group session limits.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 8: Show the 12-hour kiosk clock and the closed-library message

**Files:**
- Modify: `apps/web/lib/attendance/kiosk-api.ts`
- Modify: `apps/web/components/attendance/station-screen.tsx`
- Modify: `apps/web/tests/attendance-station.spec.ts`

**Interfaces:**
- Consumes: scan JSON `{ "result": "library_closed" }`.
- Produces: `ScanResult` includes `library_closed`. Clock text matches `/^\d{1,2}:\d{2}:\d{2} (AM|PM)$/`. Closed-library stage uses the two approved sentences and the existing 4-second result timer.

- [ ] **Step 1: Write the failing browser tests**

In `apps/web/tests/attendance-station.spec.ts`, replace the clock assertion:

```typescript
await expect(clock).toHaveText(/^\d{1,2}:\d{2}:\d{2} (AM|PM)$/);
```

Add:

```typescript
test("a closed library scan shows the automatic logout sentences", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "library_closed" } }),
  );
  await page.goto("/attendance/station");
  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("The library is closed.", { exact: true })).toBeVisible();
  await expect(
    page.getByText(
      "Students and faculty were logged out automatically. Please see library staff if you need help.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Staff" })).toBeVisible();
});
```

- [ ] **Step 2: Run the station tests and confirm they fail**

Run: `cd apps/web && npx playwright test tests/attendance-station.spec.ts`

Expected: FAIL on the clock pattern and the missing closed-library sentences.

- [ ] **Step 3: Update the kiosk client and station**

In `apps/web/lib/attendance/kiosk-api.ts`:

```typescript
export type ScanResult = "checked_in" | "checked_out" | "unable" | "library_closed";
```

In `station-screen.tsx`, replace `localClock`:

```typescript
function localClock(date: Date): { time: string; day: string } {
  const pad = (value: number) => String(value).padStart(2, "0");
  const hours = date.getHours();
  const hour12 = hours % 12 === 0 ? 12 : hours % 12;
  const suffix = hours >= 12 ? "PM" : "AM";
  const time = `${hour12}:${pad(date.getMinutes())}:${pad(date.getSeconds())} ${suffix}`;
  const day = new Intl.DateTimeFormat("en-PH", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(date);
  return { time, day };
}
```

Add constants:

```typescript
const CLOSED_TITLE = "The library is closed.";
const CLOSED_DETAIL =
  "Students and faculty were logged out automatically. Please see library staff if you need help.";
```

Extend the result tone union with `"closed"`. In `sendScan`, before the help fallback:

```typescript
} else if (outcome.result === "library_closed") {
  showResult({
    kind: "result",
    tone: "closed",
    headline: CLOSED_TITLE,
    detail: CLOSED_DETAIL,
    time: localStamp(new Date()),
  });
} else {
```

Keep the existing 4-second timer, field clear, and Staff control. Do not change unlock.

- [ ] **Step 4: Run the station tests and confirm they pass**

Run: `cd apps/web && npx playwright test tests/attendance-station.spec.ts`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/web/lib/attendance/kiosk-api.ts apps/web/components/attendance/station-screen.tsx apps/web/tests/attendance-station.spec.ts
@"
Show a 12-hour kiosk clock and the closed-library scan message.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 9: Add the Session limits desk tab

**Files:**
- Modify: `apps/web/lib/attendance/tabs.ts`
- Modify: `apps/web/lib/attendance/tabs.test.ts`
- Modify: `apps/web/lib/attendance/types.ts`
- Create: `apps/web/lib/attendance/session-limits.ts`
- Modify: `apps/web/components/attendance/attendance-desk.tsx`
- Create: `apps/web/tests/attendance-desk.spec.ts`
- Modify: `apps/web/playwright.config.ts`

**Interfaces:**
- Consumes: `GET/PUT /api/v1/attendance/session-limits`, `attendance.session_limits.manage`.
- Produces: tab id `limits`, label `Session limits`. The panel has two shadcn Selects and a Save button that PUTs both values. Users without the permission do not see the tab.

- [ ] **Step 1: Write the failing tab and browser tests**

In `apps/web/lib/attendance/tabs.test.ts`:

```typescript
test("library administrator sees session limits", () => {
  const labels = attendanceTabs([
    "attendance.records.view",
    "attendance.session_limits.manage",
  ]).map((tab) => tab.label);
  assert.equal(labels.includes("Session limits"), true);
});

test("librarian does not see session limits", () => {
  const labels = attendanceTabs([
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.devices.view",
  ]).map((tab) => tab.label);
  assert.equal(labels.includes("Session limits"), false);
});
```

Create `apps/web/tests/attendance-desk.spec.ts` with a stub server on port `8802`, modeled on `apps/web/tests/labels.spec.ts`. The stub answers:

- `GET /api/v1/auth/me` with a `CurrentUser` whose permissions are set per test
- `GET /api/v1/attendance/visits/active` with `{ "items": [] }`
- `GET /api/v1/attendance/session-limits` with `{ "student_limit_hours": null, "faculty_limit_hours": null, "updated_at": null, "updated_by": null }`
- `PUT /api/v1/attendance/session-limits` records the JSON body and returns the saved values

Add cookie `libraryhub_session=playwright-attendance-session` for `127.0.0.1`.

Tests:

```typescript
test("session limits tab is absent without manage permission", async ({ page }) => {
  await openDesk(page, ["attendance.records.view"]);
  await expect(page.getByRole("button", { name: "Session limits" })).toHaveCount(0);
});

test("save sends both selected session limits", async ({ page }) => {
  await openDesk(page, [
    "attendance.records.view",
    "attendance.session_limits.manage",
  ]);
  await page.getByRole("button", { name: "Session limits" }).click();
  await page.getByLabel("Students").click();
  await page.getByRole("option", { name: "4 hours" }).click();
  await page.getByLabel("Faculty / staff").click();
  await page.getByRole("option", { name: "5 hours" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  expect(savedBody).toEqual({
    student_limit_hours: 4,
    faculty_limit_hours: 5,
  });
});
```

Give each Select an accessible name `Students` or `Faculty / staff`.

In `apps/web/playwright.config.ts`, add an `attendance-desk` project that starts Next on port `3004` with `API_PROXY_TARGET=http://127.0.0.1:8802`, matching the labels project pattern. Ignore `attendance-desk.spec.ts` in the default project.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/web && npm test`

Expected: FAIL because `Session limits` is missing from `attendanceTabs`.

Run: `cd apps/web && npx playwright test tests/attendance-desk.spec.ts`

Expected: FAIL because the tab and stub project are missing.

- [ ] **Step 3: Add the tab, client, and panel**

In `tabs.ts`, extend `AttendanceTabId` with `"limits"` and append:

```typescript
{
  id: "limits",
  label: "Session limits",
  permission: "attendance.session_limits.manage",
},
```

Add to `types.ts`:

```typescript
export type AttendanceSessionLimits = {
  student_limit_hours: 4 | 5 | null;
  faculty_limit_hours: 4 | 5 | null;
  updated_at: string | null;
  updated_by: string | null;
};
```

Create `apps/web/lib/attendance/session-limits.ts`:

```typescript
import { fetchApi } from "@/lib/api";

import type { AttendanceSessionLimits } from "./types";

export function fetchSessionLimits(): Promise<AttendanceSessionLimits> {
  return fetchApi<AttendanceSessionLimits>("/attendance/session-limits");
}

export function saveSessionLimits(body: {
  student_limit_hours: 4 | 5 | null;
  faculty_limit_hours: 4 | 5 | null;
}): Promise<AttendanceSessionLimits> {
  return fetchApi<AttendanceSessionLimits>("/attendance/session-limits", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
```

In `attendance-desk.tsx`, add `SessionLimitsPanel`. Load with `fetchSessionLimits`. Show `Loading session limits…` while loading, `ErrorAlert` on failure, and `Not saved yet.` when `updated_at` is null. Otherwise show `Last updated {formatAttendanceTimestamp(updated_at)}`.

Each card uses the existing Select components:

```tsx
<Select
  value={studentLimit}
  onValueChange={(value) => {
    if (value === "none" || value === "4" || value === "5") {
      setStudentLimit(value);
    }
  }}
>
  <SelectTrigger className="w-full" aria-label="Students">
    <SelectValue />
  </SelectTrigger>
  <SelectContent>
    <SelectItem value="none">No limit</SelectItem>
    <SelectItem value="4">4 hours</SelectItem>
    <SelectItem value="5">5 hours</SelectItem>
  </SelectContent>
</Select>
```

Map `"none"` to `null` on save. Render the panel when `tab === "limits"`.

- [ ] **Step 4: Run the unit and browser tests**

Run: `cd apps/web && npm test`

Expected: PASS

Run: `cd apps/web && npx playwright test tests/attendance-desk.spec.ts tests/attendance-station.spec.ts`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/web/lib/attendance/tabs.ts apps/web/lib/attendance/tabs.test.ts apps/web/lib/attendance/types.ts apps/web/lib/attendance/session-limits.ts apps/web/components/attendance/attendance-desk.tsx apps/web/tests/attendance-desk.spec.ts apps/web/playwright.config.ts
@"
Add the Session limits tab for library administrators.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 10: Align the older kiosk specs and run the attendance suite

**Files:**
- Modify: `docs/superpowers/specs/2026-11-28-attendance-kiosk-design.md`
- Modify: `docs/superpowers/specs/2026-12-02-kiosk-login-logout-design.md`

**Interfaces:**
- Consumes: the replacement sentences in `docs/superpowers/specs/2026-12-12-kiosk-auto-logout-design.md`.
- Produces: the older specs no longer tell an implementer to leave a forgotten checkout open or to format the kiosk clock as `HH:MM:SS`.

- [ ] **Step 1: Replace the superseded sentences**

In `docs/superpowers/specs/2026-11-28-attendance-kiosk-design.md`, replace:

`A forgotten checkout does not receive an invented checkout time. The visit stays open. Staff lists show it as stale after 12 hours.`

with:

`A forgotten checkout is closed automatically at 5:00 PM Asia/Manila, or earlier when the stored group session limit expires, as specified in docs/superpowers/specs/2026-12-12-kiosk-auto-logout-design.md. While a visit remains open, staff lists show it as stale after 12 hours.`

In `docs/superpowers/specs/2026-12-02-kiosk-login-logout-design.md`, replace the clock sentence with:

`The clock is the device’s local time, formatted h:MM:SS AM or h:MM:SS PM, and it updates every second.`

Replace the scan-body examples so a closed-library result is `{ "result": "library_closed" }` with no `patron_label`. Replace the clock browser check with the 12-hour pattern from the 2026-12-12 spec.

- [ ] **Step 2: Run the full attendance verification**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_close.py tests/unit/test_attendance_groups.py tests/unit/test_attendance_scans.py tests/unit/test_attendance_lookup.py tests/unit/test_attendance_kiosk.py tests/unit/test_attendance_admin.py tests/api/test_attendance_http.py tests/api/test_attendance_schema.py tests/api/test_attendance_limits.py -v`

Expected: PASS

Run: `cd apps/api && python -m ruff check app tests`

Expected: no errors.

Run: `cd apps/web && npm test && npm run typecheck && npm run lint`

Expected: PASS

Run: `cd apps/web && npx playwright test tests/attendance-station.spec.ts tests/attendance-desk.spec.ts`

Expected: PASS

- [ ] **Step 3: Commit**

```powershell
git add docs/superpowers/specs/2026-11-28-attendance-kiosk-design.md docs/superpowers/specs/2026-12-02-kiosk-login-logout-design.md
@"
Point the earlier kiosk specs at automatic logout and the 12-hour clock.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

## Spec coverage

- Visit-only auto-close, station stays active: Tasks 3, 5, 6, 8
- 5:00 PM Manila, group limits, earlier of the two, scheduled instant: Tasks 2, 3
- Limit change applies to the next visit: Task 4
- Group lookup and unclassified fallback: Task 4
- `library_closed` scan, debounce, replay: Task 5
- Closer on scan, heartbeat, and 60-second loop: Tasks 5, 6
- Session limit API, permission, 422, audit: Tasks 1, 7
- Session limits tab and shadcn Selects: Task 9
- 12-hour clock: Task 8
- Tests listed in the spec: Tasks 1 through 10
- Overnight close and `needs_review` completion: Tasks 2, 3
- Older spec sentences: Task 10
