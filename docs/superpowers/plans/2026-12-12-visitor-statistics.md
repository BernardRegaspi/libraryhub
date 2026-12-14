# Visitor Statistics Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only Visitor statistics page at `/analytics` that shows live attendance totals, charts, rankings, records, and exports for the staff shell's department scope.

**Architecture:** FastAPI reads `attendance_visits` and applies Manila date membership, completed-duration rules, and department scope from the session. The browser calls only `/api/v1/attendance/analytics`. Koha is used only to classify older visits whose `patron_group` is null. The page does not write visits, and `/attendance` stays the operations desk.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL schema `libraryhub`, openpyxl, pytest, Next.js 16, React 19, shadcn Select and Sheet, Recharts via `components/ui/chart.tsx`, Playwright, node:test.

## Global Constraints

- Work on `feat/attendance-reports`. Do not start from `main`.
- Spec: `docs/superpowers/specs/2026-12-12-visitor-statistics-design.md`. The user approved that spec on 2026-12-12.
- Page path is `/analytics`. Sidebar group is Insights. Label is `Visitor statistics`. Permission is `attendance.analytics.view`.
- Grant `attendance.analytics.view` to Department Head, Library Administrator, Super Administrator, and Auditor. Do not grant it to Librarian or Student.
- Records, student detail, most-active tables, and report previews that include `patron_label` or `koha_patron_id` also require `attendance.records.view`.
- CSV and Excel also require `attendance.records.export`. Auditor can read rankings and cannot export.
- FastAPI is the control. Hiding a nav item is not the control. Missing permission returns 403 with code `permission_denied`.
- The browser does not send a department id. A `department_id` query value is ignored. Scope comes from `active_department_id`. When that is null, include only departments on `CurrentUserOut.departments`.
- Date membership is the `Asia/Manila` calendar date of `check_in_at`. An overnight stay counts once on the check-in day.
- Active students ignore the selected date range. They include `active` and `needs_review` in the current department and location scope.
- Completed duration requires `check_out_at`. A kiosk auto-close counts, using the stored `check_out_at`. A `corrected` visit with no checkout counts as a visit and stays out of hours. `active` and `needs_review` stay out of hours.
- Analytics cards, in order: Active students, Total visits, Unique visitors, Completed hours. Do not add Peak hour, Peak day, Open / stale, or Average duration cards.
- Duration bands: under 30 minutes, 30 to 60 minutes, 1 to 2 hours, 2 to 4 hours, over 4 hours. An exact boundary falls in the higher band. Exactly 4 hours is over 4 hours.
- Most-active grouping uses stored `patron_group`. Null groups are classified from Koha with the existing category rule. If Koha cannot answer, return stored-group rows and set `omitted_older_visits` true.
- Invalid custom dates return 422 with code `invalid_range` and message `Choose a start date and an end date within 366 days.`
- Database errors return 503 with code `attendance_unavailable` and message `Attendance is unavailable. Try again.`
- Koha failure on rankings does not fail summary or charts.
- Card numbers stay out of responses, exports, and audit `details`.
- Export audit action is `attendance.export`. Details hold the filters and `row_count`.
- No new attendance table, Redis cache, rollup job, PDF, term filter, masking, or visit correction from this page.
- Do not change kiosk screens, session limits, or Attendance desk tabs.
- Koha stays REST-only through `apps/api/app/integrations/koha/`. Do not put Koha or database credentials in `NEXT_PUBLIC_*`.
- Staff timestamps stay `Asia/Manila`. New UI copy uses no em dash.
- Before editing Next.js files, look for `node_modules/next/dist/docs/` from `apps/web` and follow any deprecation notices. If that folder is missing, follow the existing App Router files in this repo.
- Before the first UI task, ask the user whether antislop applies during the work or after it is done. Do not start UI tasks until that answer is recorded.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. If `git log -1 --format=%B` shows that trailer, remove it with the `commit-tree` procedure in `.cursor/rules/strip-cursor-coauthor.mdc`. Do not amend. Do not use `--no-verify`.
- Run API tests from `apps/api`. Run Playwright and `npm test` from `apps/web`. PostgreSQL must be reachable and migrated to head before API tests.
- Next.js allows one `next dev` per `apps/web`. If port 3000 already has `next dev`, do not start a second `next dev` for Playwright. Build, then start `next start` on the Playwright port.

## File structure

- Create: `apps/api/alembic/versions/20261212_0012_attendance_analytics.py` — permission row and role grants.
- Modify: `apps/api/tests/api/test_attendance_schema.py` — analytics permission grants.
- Create: `apps/api/app/services/attendance_analytics.py` — date range, scope, metrics, charts, rankings, records, reports, exports.
- Create: `apps/api/app/schemas/attendance_analytics.py` — export body.
- Create: `apps/api/app/api/routes/attendance_analytics.py` — `/attendance/analytics` routes.
- Modify: `apps/api/app/main.py` — include the analytics router.
- Create: `apps/api/tests/unit/test_attendance_analytics.py` — metric, ranking, and report rules.
- Create: `apps/api/tests/api/test_attendance_analytics.py` — permission, scope, 422, and export HTTP tests.
- Modify: `apps/web/lib/auth/nav.ts` — Insights item.
- Modify: `apps/web/middleware.ts` — protect `/analytics`.
- Create: `apps/web/lib/auth/nav.test.ts` — sidebar permission.
- Create: `apps/web/app/(app)/analytics/page.tsx` — gate and screen.
- Create: `apps/web/lib/attendance/analytics-api.ts` — fetch helpers.
- Create: `apps/web/lib/attendance/analytics-range.ts` — preset labels and query strings.
- Create: `apps/web/lib/attendance/analytics-range.test.ts`
- Create: `apps/web/components/analytics/visitor-statistics.tsx` — page areas.
- Create: `apps/web/tests/visitor-statistics.spec.ts`
- Modify: `apps/web/playwright.config.ts` — visitor-statistics project.

---

### Task 1: Grant the analytics permission

**Files:**
- Create: `apps/api/alembic/versions/20261212_0012_attendance_analytics.py`
- Test: `apps/api/tests/api/test_attendance_schema.py`

**Interfaces:**
- Consumes: Alembic head `20261212_0011`. Existing roles and `libraryhub.permissions`.
- Produces: permission `attendance.analytics.view` in module `attendance`, granted to Department Head, Library Administrator, Super Administrator, and Auditor.

- [ ] **Step 1: Write the failing grant test**

Add this test at the end of `apps/api/tests/api/test_attendance_schema.py`. Leave the existing `CODES` set unchanged.

```python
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
```

- [ ] **Step 2: Run the test and confirm it fails**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_schema.py::test_analytics_permission_grants -v`

Expected: FAIL because the permission row is missing.

- [ ] **Step 3: Add the migration**

Create `apps/api/alembic/versions/20261212_0012_attendance_analytics.py`:

```python
"""Attendance analytics permission.

Revision ID: 20261212_0012
Revises: 20261212_0011
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_0012"
down_revision: Union[str, Sequence[str], None] = "20261212_0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"
CODE = "attendance.analytics.view"
GRANT_ROLES = (
    "Department Head",
    "Library Administrator",
    "Super Administrator",
    "Auditor",
)


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.permissions (id, code, module, description)
            SELECT gen_random_uuid(), :code, 'attendance', 'View visitor statistics'
            WHERE NOT EXISTS (
                SELECT 1 FROM {SCHEMA}.permissions WHERE code = :code
            )
            """
        ),
        {"code": CODE},
    )
    for role_name in GRANT_ROLES:
        bind.execute(
            sa.text(
                f"""
                INSERT INTO {SCHEMA}.role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM {SCHEMA}.roles r
                CROSS JOIN {SCHEMA}.permissions p
                WHERE r.name = :role_name AND p.code = :code
                AND NOT EXISTS (
                    SELECT 1 FROM {SCHEMA}.role_permissions rp
                    WHERE rp.role_id = r.id AND rp.permission_id = p.id
                )
                """
            ),
            {"role_name": role_name, "code": CODE},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            f"""
            DELETE FROM {SCHEMA}.role_permissions rp
            USING {SCHEMA}.permissions p
            WHERE rp.permission_id = p.id AND p.code = :code
            """
        ),
        {"code": CODE},
    )
    bind.execute(
        sa.text(f"DELETE FROM {SCHEMA}.permissions WHERE code = :code"),
        {"code": CODE},
    )
```

- [ ] **Step 4: Migrate and rerun the test**

Run: `cd apps/api && python -m alembic upgrade head`

Run: `cd apps/api && python -m pytest tests/api/test_attendance_schema.py::test_analytics_permission_grants -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/alembic/versions/20261212_0012_attendance_analytics.py apps/api/tests/api/test_attendance_schema.py
@"
Grant visitor statistics access to the analytics roles.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 2: Compute Manila ranges and visit metrics

**Files:**
- Create: `apps/api/app/services/attendance_analytics.py`
- Test: `apps/api/tests/unit/test_attendance_analytics.py`

**Interfaces:**
- Consumes: `AttendanceVisit`, `attendance_now`, `ATTENDANCE_STALE_AFTER_HOURS`.
- Produces:
  - `AnalyticsError(status_code, code, message)`
  - `resolve_range(preset, start, end, as_of) -> tuple[datetime, datetime]` half-open Manila bounds
  - `duration_band(seconds: int) -> str` returning `under_30`, `30_to_60`, `1_to_2`, `2_to_4`, or `over_4`
  - `completed_seconds(visit) -> int | None`
  - `summarize_visits(visits, *, as_of, stale_after_hours) -> dict` with `total_visits`, `unique_visitors`, `completed_seconds`, `average_seconds`, `median_seconds`

- [ ] **Step 1: Write the failing metric tests**

Create `apps/api/tests/unit/test_attendance_analytics.py`:

```python
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.services.attendance_analytics import (
    AnalyticsError,
    completed_seconds,
    duration_band,
    resolve_range,
    summarize_visits,
)

MANILA = ZoneInfo("Asia/Manila")
AS_OF = datetime(2026, 12, 12, 15, 0, tzinfo=MANILA)


def _visit(**overrides):
    values = {
        "koha_patron_id": "9",
        "check_in_at": datetime(2026, 12, 11, 23, 30, tzinfo=MANILA),
        "check_out_at": datetime(2026, 12, 12, 1, 0, tzinfo=MANILA),
        "visit_status": "completed",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_today_range_is_the_manila_calendar_day():
    start, end = resolve_range("today", None, None, AS_OF)
    assert start == datetime(2026, 12, 12, 0, 0, tzinfo=MANILA)
    assert end == datetime(2026, 12, 13, 0, 0, tzinfo=MANILA)


def test_this_week_starts_monday():
    start, end = resolve_range("this_week", None, None, AS_OF)
    assert start == datetime(2026, 12, 7, 0, 0, tzinfo=MANILA)
    assert end == datetime(2026, 12, 13, 0, 0, tzinfo=MANILA)


def test_custom_range_longer_than_366_days_is_rejected():
    with pytest.raises(AnalyticsError) as caught:
        resolve_range("custom", "2025-01-01", "2026-12-12", AS_OF)
    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_range"
    assert caught.value.message == "Choose a start date and an end date within 366 days."


def test_overnight_visit_counts_once_and_keeps_duration_after_midnight():
    visit = _visit()
    summary = summarize_visits([visit], as_of=AS_OF, stale_after_hours=12)
    assert summary["total_visits"] == 1
    assert summary["unique_visitors"] == 1
    assert summary["completed_seconds"] == 90 * 60


def test_open_and_corrected_without_checkout_stay_out_of_hours():
    open_visit = _visit(check_out_at=None, visit_status="active")
    corrected = _visit(
        koha_patron_id="10",
        check_out_at=None,
        visit_status="corrected",
    )
    summary = summarize_visits(
        [open_visit, corrected],
        as_of=AS_OF,
        stale_after_hours=12,
    )
    assert summary["total_visits"] == 2
    assert summary["completed_seconds"] == 0
    assert summary["average_seconds"] is None
    assert summary["median_seconds"] is None
    assert completed_seconds(open_visit) is None


def test_kiosk_checkout_counts_as_completed_hours():
    visit = _visit(
        check_in_at=datetime(2026, 12, 12, 13, 0, tzinfo=MANILA),
        check_out_at=datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
        visit_status="completed",
    )
    assert completed_seconds(visit) == 4 * 60 * 60


def test_exact_duration_boundaries_use_the_higher_band():
    assert duration_band(30 * 60) == "30_to_60"
    assert duration_band(60 * 60) == "1_to_2"
    assert duration_band(2 * 60 * 60) == "2_to_4"
    assert duration_band(4 * 60 * 60) == "over_4"
    assert duration_band(30 * 60 - 1) == "under_30"
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_analytics.py -v`

Expected: FAIL with import error for `app.services.attendance_analytics`.

- [ ] **Step 3: Implement the range and metric helpers**

Create `apps/api/app/services/attendance_analytics.py` with these functions. Use `zoneinfo.ZoneInfo("Asia/Manila")`. Parse custom dates with `date.fromisoformat`. Inclusive custom length is `(end - start).days + 1`. Reject a missing custom date, an end before the start, and a length over 366 with `AnalyticsError(422, "invalid_range", "Choose a start date and an end date within 366 days.")`. Unknown presets use the same error.

`resolve_range` returns `[start, end)`:

- `today`: Manila midnight of `as_of` through the next midnight
- `yesterday`: the previous Manila day
- `this_week`: Monday of the Manila week containing `as_of`, through the midnight after `as_of`'s Manila date
- `this_month`: the first of the Manila month through the midnight after `as_of`'s Manila date
- `custom`: midnight of `start` through the midnight after `end`

`completed_seconds` returns `None` when `check_out_at` is missing. Otherwise return `int((check_out_at - check_in_at).total_seconds())`.

`duration_band`:

```python
def duration_band(seconds: int) -> str:
    if seconds < 30 * 60:
        return "under_30"
    if seconds < 60 * 60:
        return "30_to_60"
    if seconds < 2 * 60 * 60:
        return "1_to_2"
    if seconds < 4 * 60 * 60:
        return "2_to_4"
    return "over_4"
```

`summarize_visits` counts every visit passed in, counts distinct `koha_patron_id`, sums completed seconds, and sets average and median to `None` when no visit has a completed duration. Median is the middle value of the sorted completed seconds. For an even count, use the average of the two middle values. Do not query PostgreSQL in this helper. The HTTP summary may later replace the median with `percentile_cont(0.5)` only if the unit result and the SQL result are asserted equal for the same fixture. Prefer computing the median in Python from the completed durations so the unit test and the route share one rule.

Also add `hours_from_seconds(seconds: int) -> float` returning `round(seconds / 3600, 2)`.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_analytics.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_analytics.py apps/api/tests/unit/test_attendance_analytics.py
@"
Count visitor statistics on the Manila check-in day.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 3: Serve summary and charts

**Files:**
- Modify: `apps/api/app/services/attendance_analytics.py`
- Create: `apps/api/app/api/routes/attendance_analytics.py`
- Modify: `apps/api/app/main.py`
- Test: `apps/api/tests/api/test_attendance_analytics.py`

**Interfaces:**
- Consumes: Task 2 helpers. `require_attendance_permission` from `app.api.routes.attendance`. `CurrentUserOut.departments` and `active_department_id`.
- Produces:
  - `scope_department_ids(payload) -> list[uuid.UUID]`
  - `load_summary(db, *, department_ids, location, preset, start, end) -> dict`
  - `load_charts(db, *, department_ids, location, preset, start, end) -> dict`
  - `GET /api/v1/attendance/analytics/summary`
  - `GET /api/v1/attendance/analytics/charts`

Summary JSON:

```json
{
  "as_of": "2026-12-12T15:00:00+08:00",
  "active_students": 1,
  "total_visits": 2,
  "unique_visitors": 2,
  "completed_hours": 1.5,
  "locations": ["Entrance"]
}
```

`locations` is the distinct visit locations in department scope, ordered by name. It ignores the date range and the current location filter.

Charts JSON:

```json
{
  "empty": false,
  "range_label": "Today",
  "hours": [{"hour": 0, "check_ins": 0}],
  "weekdays": [{"weekday": "Monday", "visits": 0}],
  "duration_bands": [{"band": "under_30", "label": "Under 30 minutes", "visits": 0}],
  "breakdown_grouping": "location",
  "breakdown": [{"key": "Entrance", "label": "Entrance", "visits": 1, "active_open": 1}]
}
```

When the range has no in-range visits, `empty` is true and the four series are empty lists. When the shell department is All departments, `breakdown_grouping` is `department` and each row uses the department name. Otherwise `breakdown_grouping` is `location`.

Active students count open visits in scope and location, with no date filter. `as_of` is `attendance_now(db)` formatted in `Asia/Manila`.

- [ ] **Step 1: Write the failing HTTP tests**

Create `apps/api/tests/api/test_attendance_analytics.py`. Insert visits directly. Create one device per department. Use these helpers:

```python
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from app.models.attendance import AttendanceDevice, AttendanceVisit
from app.models.identity import LibraryDepartment
from tests.api.test_auth import add_user, establish_session

PASSWORD = "local-secret"
MANILA = ZoneInfo("Asia/Manila")


def _login(auth_client, db, *, username, role_name, department_code):
    add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name=username,
        password=PASSWORD,
        role_name=role_name,
        department_code=department_code,
    )
    establish_session(auth_client, db, username)


def _device(db, department_code, location):
    department = db.query(LibraryDepartment).filter_by(code=department_code).one()
    device = AttendanceDevice(
        name=f"{department_code} desk",
        device_code=f"{department_code.lower()}-{uuid.uuid4().hex[:8]}",
        department_id=department.id,
        location=location,
        status="active",
        registered_at=datetime(2026, 12, 12, 8, 0, tzinfo=MANILA),
    )
    db.add(device)
    db.flush()
    return device


def _visit(db, device, **overrides):
    values = {
        "koha_patron_id": "9",
        "patron_label": "Bea Santos",
        "department_id": device.department_id,
        "location": device.location,
        "check_in_device_id": device.id,
        "check_in_at": datetime(2026, 12, 12, 9, 0, tzinfo=MANILA),
        "check_out_at": datetime(2026, 12, 12, 10, 30, tzinfo=MANILA),
        "visit_status": "completed",
        "patron_group": "student",
    }
    values.update(overrides)
    visit = AttendanceVisit(**values)
    db.add(visit)
    db.flush()
    return visit
```

Tests:

```python
def test_librarian_cannot_read_summary(auth_client, db):
    _login(auth_client, db, username="ada", role_name="Librarian", department_code="COLLEGE")
    response = auth_client.get("/api/v1/attendance/analytics/summary?preset=today")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_department_head_summary_ignores_department_query(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    shs = _device(db, "SHS", "Gate")
    _visit(db, college)
    _visit(db, shs, koha_patron_id="11", patron_label="Other")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today", "department_id": str(shs.department_id)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_visits"] == 1
    assert body["unique_visitors"] == 1
    assert body["completed_hours"] == 1.5


def test_active_students_ignore_the_selected_range(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        check_in_at=datetime(2026, 12, 1, 9, 0, tzinfo=MANILA),
        check_out_at=None,
        visit_status="needs_review",
    )
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    assert response.json()["active_students"] == 1
    assert response.json()["total_visits"] == 0


def test_invalid_custom_range_returns_422(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "custom", "start": "2026-12-12", "end": "2026-12-01"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_range"
    assert response.json()["detail"]["message"] == (
        "Choose a start date and an end date within 366 days."
    )


def test_empty_charts_do_not_draw_a_series(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/charts",
        params={"preset": "today"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["empty"] is True
    assert body["hours"] == []
    assert body["weekdays"] == []
    assert body["duration_bands"] == []
    assert body["breakdown"] == []
```

Freeze the analytics clock in these tests with a fixture that monkeypatches `app.services.attendance_analytics.attendance_now` to return `datetime(2026, 12, 12, 15, 0, tzinfo=MANILA)`. Import `attendance_now` into the analytics service from `app.services.attendance_clock`.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py -v`

Expected: FAIL with 404 because the routes are missing.

- [ ] **Step 3: Implement summary, charts, and routes**

Add to `attendance_analytics.py`:

```python
def scope_department_ids(payload) -> list:
    if payload.active_department_id is not None:
        return [payload.active_department_id]
    return [department.id for department in payload.departments]
```

Query visits with `AttendanceVisit.department_id.in_(department_ids)`. If `department_ids` is empty, return zero counts and an empty chart payload. Apply `location` with an exact match when the query value is a non-empty string. In-range visits use `check_in_at >= start` and `check_in_at < end`.

`load_charts` builds 24 hour buckets from the Manila hour of `check_in_at`, seven weekday buckets from Monday through Sunday, and the five duration bands from completed-duration visits only. Peak ties are not cards. The hourly series still lists every hour when the range has visits.

Create `apps/api/app/api/routes/attendance_analytics.py`:

```python
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.routes.attendance import require_attendance_permission
from app.database.session import get_db_session
from app.models.identity import UserSession
from app.schemas.auth import CurrentUserOut
from app.services.attendance_analytics import (
    AnalyticsError,
    load_charts,
    load_summary,
    scope_department_ids,
)

router = APIRouter(prefix="/attendance/analytics", tags=["attendance"])
DbSession = Annotated[Session, Depends(get_db_session)]
AnalyticsUser = Annotated[
    tuple[CurrentUserOut, UserSession],
    Depends(require_attendance_permission("attendance.analytics.view")),
]


def _raise_analytics(exc: AnalyticsError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    ) from exc


def _unavailable() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={
            "code": "attendance_unavailable",
            "message": "Attendance is unavailable. Try again.",
        },
    )


@router.get("/summary")
def summary_route(
    user: AnalyticsUser,
    db: DbSession,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    try:
        return load_summary(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc


@router.get("/charts")
def charts_route(
    user: AnalyticsUser,
    db: DbSession,
    preset: Annotated[str, Query()] = "today",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    location: Annotated[str | None, Query()] = None,
) -> dict:
    payload, _session_row = user
    try:
        return load_charts(
            db,
            department_ids=scope_department_ids(payload),
            location=location,
            preset=preset,
            start=start,
            end=end,
        )
    except AnalyticsError as exc:
        _raise_analytics(exc)
    except SQLAlchemyError as exc:
        raise _unavailable() from exc
```

Do not declare a `department_id` query parameter.

In `apps/api/app/main.py`, import the analytics router and add:

```python
app.include_router(attendance_analytics_router, prefix=settings.api_v1_prefix)
```

Place that include beside the existing attendance router.

- [ ] **Step 4: Run the HTTP tests**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py tests/unit/test_attendance_analytics.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_analytics.py apps/api/app/api/routes/attendance_analytics.py apps/api/app/main.py apps/api/tests/api/test_attendance_analytics.py
@"
Serve visitor summary and chart totals from attendance visits.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 4: Rank the most active students and faculty

**Files:**
- Modify: `apps/api/app/services/attendance_analytics.py`
- Modify: `apps/api/app/api/routes/attendance_analytics.py`
- Modify: `apps/api/tests/unit/test_attendance_analytics.py`
- Modify: `apps/api/tests/api/test_attendance_analytics.py`

**Interfaces:**
- Consumes: `patron_group_for` category rule from `app.services.attendance_groups`. `KohaClient.get_patron` and `KohaClient.list_patron_categories`.
- Produces: `load_rankings(db, *, department_ids, location, preset, start, end, group, client) -> dict` and `GET /api/v1/attendance/analytics/rankings`.

Rankings JSON:

```json
{
  "group": "student",
  "omitted_older_visits": false,
  "most_visits": [
    {
      "rank": 1,
      "patron_label": "Bea Santos",
      "koha_patron_id": "9",
      "visit_count": 2,
      "completed_hours": 1.5
    }
  ],
  "most_hours": []
}
```

Each list has at most 10 rows. Most visits sorts by visit count, then completed hours, then patron id. Most hours sorts by completed hours, then visit count, then patron id. Patron id comparison is the string value, ascending.

A stored `student` or `faculty_staff` group is used without calling Koha. A null group calls `client.get_patron(int(koha_patron_id))`, reads `category_id`, then applies the same casefold rule as `patron_group_for`. If the patron id is not an integer, treat the visit as unclassified. If `get_patron` or the category list raises, set `omitted_older_visits` true and leave that null-group visit out. Unclassified categories stay out of both groups.

The route also requires `attendance.records.view`. A caller with analytics permission and without records permission receives 403. Query `group` must be `student` or `faculty_staff`. Any other value returns 422 `invalid_range` only for dates. For a bad group, return 422 with code `invalid_group` and message `Choose students or faculty and staff.`

- [ ] **Step 1: Write the failing ranking tests**

Add to the unit test file a fake client:

```python
class FakeKoha:
    def __init__(self, patrons, categories, error=None):
        self.patrons = patrons
        self.categories = categories
        self.error = error
        self.patron_calls = 0

    def get_patron(self, patron_id, *, embed=None):
        self.patron_calls += 1
        if self.error:
            raise self.error
        return self.patrons[patron_id]

    def list_patron_categories(self):
        if self.error:
            raise self.error
        return self.categories
```

Add these tests to `apps/api/tests/api/test_attendance_analytics.py`. Monkeypatch `app.api.routes.attendance_analytics.get_koha_client` to return the fake client.

```python
def test_ranking_uses_stored_group_without_koha(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group="student")
    db.commit()
    client = FakeKoha({}, [], error=RuntimeError("koha down"))
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["omitted_older_visits"] is False
    assert body["most_visits"][0]["koha_patron_id"] == "9"
    assert client.patron_calls == 0


def test_ranking_classifies_null_group_from_koha(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group=None)
    db.commit()
    client = FakeKoha(
        {9: {"patron_id": 9, "category_id": "ST"}},
        [{"patron_category_id": "ST", "name": "College Student"}],
    )
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert response.status_code == 200
    assert response.json()["most_visits"][0]["koha_patron_id"] == "9"


def test_ranking_leaves_guest_out_of_both_groups(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_group=None)
    db.commit()
    client = FakeKoha(
        {9: {"patron_id": 9, "category_id": "G"}},
        [{"patron_category_id": "G", "name": "Guest"}],
    )
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    students = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    faculty = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "faculty_staff"},
    )
    assert students.json()["most_visits"] == []
    assert faculty.json()["most_visits"] == []


def test_ranking_keeps_stored_rows_when_koha_fails(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9", patron_group="student")
    _visit(db, college, koha_patron_id="12", patron_label="Older", patron_group=None)
    db.commit()
    client = FakeKoha({}, [], error=RuntimeError("koha down"))
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: client,
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["omitted_older_visits"] is True
    assert [row["koha_patron_id"] for row in body["most_visits"]] == ["9"]


def test_ranking_returns_at_most_ten_rows(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    for index in range(11):
        _visit(
            db,
            college,
            koha_patron_id=str(index + 1),
            patron_label=f"Student {index + 1}",
            patron_group="student",
        )
    db.commit()
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: FakeKoha({}, []),
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert len(response.json()["most_visits"]) == 10


def test_ranking_tie_uses_hours_then_patron_id(auth_client, db, monkeypatch):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        koha_patron_id="20",
        patron_group="student",
        check_out_at=datetime(2026, 12, 12, 10, 0, tzinfo=MANILA),
    )
    _visit(
        db,
        college,
        koha_patron_id="10",
        patron_group="student",
        check_out_at=datetime(2026, 12, 12, 11, 0, tzinfo=MANILA),
    )
    db.commit()
    monkeypatch.setattr(
        "app.api.routes.attendance_analytics.get_koha_client",
        lambda: FakeKoha({}, []),
    )
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert [row["koha_patron_id"] for row in response.json()["most_visits"]] == [
        "10",
        "20",
    ]


def test_auditor_can_read_rankings_and_librarian_cannot(auth_client, db):
    _login(
        auth_client,
        db,
        username="auditor",
        role_name="Auditor",
        department_code=None,
    )
    allowed = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert allowed.status_code == 200

    auth_client.cookies.clear()
    _login(
        auth_client,
        db,
        username="ada",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    denied = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert denied.status_code == 403
```

Put the `FakeKoha` class in the API test file as well, with the same methods shown above. `get_patron` receives an int.

- [ ] **Step 2: Run the new tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py tests/unit/test_attendance_analytics.py -k ranking -v`

Expected: FAIL because `load_rankings` and the route are missing. Name the new tests with `ranking` in the test name so this command selects them.

- [ ] **Step 3: Implement rankings**

Add `classify_visit_group(visit, client, categories)` in `attendance_analytics.py`. Call `list_patron_categories` once per rankings request, and only when at least one in-range visit has a null `patron_group`. Reuse `patron_group_for` after the category list is loaded. Do not change `patron_group_for`.

Add the route with both permission checks. The analytics dependency runs first. Then, if `attendance.records.view` is absent, write the same denied audit row that `require_attendance_permission` writes and return 403. Import `get_koha_client` into `app.api.routes.attendance_analytics` and call it from the rankings route, so tests can replace `app.api.routes.attendance_analytics.get_koha_client`.

A Koha failure returns 200. It does not return 503.

- [ ] **Step 4: Run the ranking tests**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py tests/unit/test_attendance_analytics.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_analytics.py apps/api/app/api/routes/attendance_analytics.py apps/api/tests/unit/test_attendance_analytics.py apps/api/tests/api/test_attendance_analytics.py
@"
Rank the most active students and faculty from stored visit groups.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 5: List visit records and student detail

**Files:**
- Modify: `apps/api/app/services/attendance_analytics.py`
- Modify: `apps/api/app/api/routes/attendance_analytics.py`
- Modify: `apps/api/tests/api/test_attendance_analytics.py`

**Interfaces:**
- Consumes: Task 3 scope and range helpers. `get_settings().attendance_stale_after_hours`.
- Produces:
  - `load_records(...) -> dict` with `items`, `page`, `per_page`, `total`, `open_count`, `stale_count`, `as_of`
  - `load_student(db, *, koha_patron_id, ...) -> dict`
  - `GET /api/v1/attendance/analytics/records`
  - `GET /api/v1/attendance/analytics/students/{koha_patron_id}`

Both routes require analytics permission and `attendance.records.view`.

Records query parameters: `preset`, `start`, `end`, `location`, `status`, `q`, `page`. `per_page` is fixed at 20. Page size outside that fixed value is not accepted because the route does not read `per_page`. `page` below 1 returns 422 `invalid_search` with message `That search is not valid.`

`q` matches `patron_label` or `koha_patron_id` with a case-insensitive contains search. `status`, when present, must be one of `active`, `completed`, `needs_review`, `corrected`.

Each item:

```json
{
  "visit_id": "uuid",
  "patron_label": "Bea Santos",
  "koha_patron_id": "9",
  "location": "Entrance",
  "check_in_at": "2026-12-12T09:00:00+08:00",
  "check_out_at": null,
  "duration_seconds": 3600,
  "duration_kind": "open",
  "visit_status": "active",
  "stale": false,
  "period_visit_count": 2,
  "period_completed_hours": 1.5
}
```

`duration_kind` is `completed` when `check_out_at` is present, `open` when the status is `active` or `needs_review`, and `none` for a corrected visit with no checkout. Open duration is `as_of - check_in_at`. Stale means the visit is open and `check_in_at` is at least the stale threshold before `as_of`. `open_count` and `stale_count` use the current department and location scope and ignore the date range, matching Active students.

Student detail returns the same period totals and the student's in-range visits for the same filters. If that patron has no visit in department scope, return 404 with code `not_found` and message `That student was not found.`

- [ ] **Step 1: Write the failing records tests**

Add these tests to `apps/api/tests/api/test_attendance_analytics.py`:

```python
def test_analytics_without_records_view_cannot_read_records(auth_client, db):
    from app.models.identity import Permission, Role, RolePermission

    _login(
        auth_client,
        db,
        username="auditor",
        role_name="Auditor",
        department_code=None,
    )
    role = db.query(Role).filter_by(name="Auditor").one()
    permission = db.query(Permission).filter_by(code="attendance.records.view").one()
    db.query(RolePermission).filter_by(
        role_id=role.id,
        permission_id=permission.id,
    ).delete()
    db.commit()

    summary = auth_client.get(
        "/api/v1/attendance/analytics/summary",
        params={"preset": "today"},
    )
    records = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today"},
    )
    rankings = auth_client.get(
        "/api/v1/attendance/analytics/rankings",
        params={"preset": "today", "group": "student"},
    )
    assert summary.status_code == 200
    assert records.status_code == 403
    assert rankings.status_code == 403


def test_records_search_matches_label_or_patron_id(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, patron_label="Bea Santos", koha_patron_id="9")
    _visit(db, college, patron_label="Carlo Reyes", koha_patron_id="44")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    by_name = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today", "q": "Bea"},
    )
    by_id = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today", "q": "44"},
    )
    assert by_name.json()["per_page"] == 20
    assert [row["koha_patron_id"] for row in by_name.json()["items"]] == ["9"]
    assert [row["koha_patron_id"] for row in by_id.json()["items"]] == ["44"]


def test_stale_open_visit_is_marked_on_records(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(
        db,
        college,
        check_in_at=datetime(2026, 12, 12, 2, 0, tzinfo=MANILA),
        check_out_at=None,
        visit_status="active",
    )
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/records",
        params={"preset": "today"},
    )
    row = response.json()["items"][0]
    assert row["duration_kind"] == "open"
    assert row["stale"] is True
    assert "cardnumber" not in row
    assert "card_number" not in row


def test_student_detail_returns_period_visits(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college, koha_patron_id="9")
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/students/9",
        params={"preset": "today"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["koha_patron_id"] == "9"
    assert len(body["visits"]) == 1
    assert "cardnumber" not in body
```

The frozen clock for these tests is `2026-12-12 15:00` Asia/Manila, so a 02:00 check-in is 13 hours old and stale.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py -k "records or student or stale" -v`

Expected: FAIL with 404.

- [ ] **Step 3: Implement records and student detail**

Order records by `check_in_at` descending, then `koha_patron_id`. Compute period visit count and completed hours per patron from the same filtered in-range visits, before pagination. Do not add a card number key.

- [ ] **Step 4: Run the records tests**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_analytics.py apps/api/app/api/routes/attendance_analytics.py apps/api/tests/api/test_attendance_analytics.py
@"
List visitor records and student visit history for analytics.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 6: Preview reports and export CSV and Excel

**Files:**
- Modify: `apps/api/app/services/attendance_analytics.py`
- Create: `apps/api/app/schemas/attendance_analytics.py`
- Modify: `apps/api/app/api/routes/attendance_analytics.py`
- Modify: `apps/api/tests/api/test_attendance_analytics.py`

**Interfaces:**
- Consumes: Tasks 2 through 5 metric functions. `openpyxl.Workbook`. `AuditLog`.
- Produces:
  - `REPORTS` mapping of id to title
  - `load_report(db, *, report_id, ...) -> dict`
  - `export_report(...) -> tuple[bytes, str, str]` content, media type, filename
  - `GET /api/v1/attendance/analytics/reports/{report_id}`
  - `POST /api/v1/attendance/analytics/exports`

Report ids and titles:

| id | title | names |
|---|---|---|
| `daily` | Daily attendance | no |
| `monthly` | Monthly attendance | no |
| `peak_hours` | Peak visiting hours | no |
| `breakdown` | Department or location attendance | no |
| `active` | Active visits | yes |
| `stale` | Stale and unclosed visits | yes |
| `student_history` | Student attendance history | yes |
| `library_hours` | Total library hours | no |
| `duration` | Average and median duration | no |

Reports whose `names` value is yes also require `attendance.records.view`. Every preview requires `attendance.analytics.view`.

Preview JSON always includes:

```json
{
  "report_id": "daily",
  "title": "Daily attendance",
  "source": "attendance_visits",
  "generated_at": "2026-12-12T15:00:00+08:00",
  "timezone": "Asia/Manila",
  "filters": {"preset": "today", "location": null},
  "inclusion": "Visits whose Manila check-in date is in the selected range.",
  "freshness": "computed_at_generation",
  "columns": ["date", "visits", "unique_visitors", "completed_hours"],
  "rows": [],
  "summary": {}
}
```

`peak_hours` summary includes `peak_hour`, `peak_date`, and `peak_weekday`. A tie uses the earlier hour, date, or weekday. `duration` summary includes `average_hours` and `median_hours`, both null when there is no completed duration. `library_hours` summary includes `completed_hours`. `active` and `stale` rows use the open-visit set and ignore the date range. `student_history` rows are the in-range visits with patron label and patron id.

Unknown report id returns 404, code `not_found`, message `That report was not found.`

Export body:

```python
class AnalyticsExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: Literal[
        "daily",
        "monthly",
        "peak_hours",
        "breakdown",
        "active",
        "stale",
        "student_history",
        "library_hours",
        "duration",
    ]
    format: Literal["csv", "xlsx"]
    preset: Literal["today", "yesterday", "this_week", "this_month", "custom"] = "today"
    start: str | None = None
    end: str | None = None
    location: str | None = None
```

`POST /exports` requires analytics permission and `attendance.records.export`, plus CSRF through `_assert_staff_csrf`. Auditor receives 403. CSV uses `text/csv`. Excel uses `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`. Filenames are `attendance-{report_id}.csv` and `attendance-{report_id}.xlsx`.

A successful export writes `AuditLog` with action `attendance.export`, module `attendance`, and details containing `report_id`, `format`, `preset`, `start`, `end`, `location`, and `row_count`. Details contain no card number. CSV and Excel row counts match the preview rows for the same filters.

- [ ] **Step 1: Write the failing report and export tests**

Add these tests to `apps/api/tests/api/test_attendance_analytics.py`:

```python
def test_daily_report_preview_has_metadata(auth_client, db):
    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college)
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/reports/daily",
        params={"preset": "today"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["title"] == "Daily attendance"
    assert body["source"] == "attendance_visits"
    assert body["timezone"] == "Asia/Manila"
    assert body["freshness"] == "computed_at_generation"
    assert body["rows"]


def test_auditor_can_preview_student_history_and_cannot_export(auth_client, db):
    from tests.api.test_auth import csrf_headers

    _login(
        auth_client,
        db,
        username="auditor",
        role_name="Auditor",
        department_code=None,
    )
    preview = auth_client.get(
        "/api/v1/attendance/analytics/reports/student_history",
        params={"preset": "today"},
    )
    export = auth_client.post(
        "/api/v1/attendance/analytics/exports",
        json={"report_id": "daily", "format": "csv", "preset": "today"},
        headers=csrf_headers(auth_client),
    )
    assert preview.status_code == 200
    assert export.status_code == 403


def test_csv_and_excel_match_preview_and_audit_has_no_card(auth_client, db):
    from io import BytesIO

    from openpyxl import load_workbook

    from app.models.identity import AuditLog
    from tests.api.test_auth import csrf_headers

    college = _device(db, "COLLEGE", "Entrance")
    _visit(db, college)
    db.commit()
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    preview = auth_client.get(
        "/api/v1/attendance/analytics/reports/daily",
        params={"preset": "today"},
    )
    csv_response = auth_client.post(
        "/api/v1/attendance/analytics/exports",
        json={"report_id": "daily", "format": "csv", "preset": "today"},
        headers=csrf_headers(auth_client),
    )
    excel_response = auth_client.post(
        "/api/v1/attendance/analytics/exports",
        json={"report_id": "daily", "format": "xlsx", "preset": "today"},
        headers=csrf_headers(auth_client),
    )
    preview_rows = len(preview.json()["rows"])
    csv_rows = len(csv_response.text.strip().splitlines()) - 1
    workbook = load_workbook(BytesIO(excel_response.content))
    excel_rows = workbook.active.max_row - 1
    assert csv_response.status_code == 200
    assert excel_response.status_code == 200
    assert csv_rows == preview_rows
    assert excel_rows == preview_rows
    audit = (
        db.query(AuditLog)
        .filter_by(action="attendance.export")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.details["row_count"] == preview_rows
    assert all("card" not in key for key in audit.details)


def test_unknown_report_returns_404(auth_client, db):
    _login(
        auth_client,
        db,
        username="head",
        role_name="Department Head",
        department_code="COLLEGE",
    )
    response = auth_client.get(
        "/api/v1/attendance/analytics/reports/term",
        params={"preset": "today"},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["message"] == "That report was not found."
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py -k "report or export" -v`

Expected: FAIL with 404.

- [ ] **Step 3: Implement previews and exports**

Build each report from the same helpers used by summary, charts, records, and rankings. Do not invent a second counting rule. Write the workbook with one header row and the preview rows. Commit the audit row in the same request after the file bytes are built.

- [ ] **Step 4: Run the analytics API tests**

Run: `cd apps/api && python -m pytest tests/api/test_attendance_analytics.py tests/unit/test_attendance_analytics.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/services/attendance_analytics.py apps/api/app/schemas/attendance_analytics.py apps/api/app/api/routes/attendance_analytics.py apps/api/tests/api/test_attendance_analytics.py
@"
Preview attendance reports and export the same rows.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 7: Add the Insights route and sidebar item

**Files:**
- Modify: `apps/web/lib/auth/nav.ts`
- Modify: `apps/web/middleware.ts`
- Create: `apps/web/lib/auth/nav.test.ts`
- Create: `apps/web/app/(app)/analytics/page.tsx`

**Interfaces:**
- Consumes: `STAFF_NAV`, `gatePage`, `AccessDenied`.
- Produces: `/analytics` gated by `attendance.analytics.view`. The page can render a placeholder heading until Task 8. The placeholder text is `Visitor statistics`.

- [ ] **Step 1: Write the failing nav test**

Create `apps/web/lib/auth/nav.test.ts`:

```typescript
import assert from "node:assert/strict";
import test from "node:test";

import { STAFF_NAV } from "./nav.ts";

test("visitor statistics is an Insights item gated by analytics view", () => {
  const item = STAFF_NAV.find((entry) => entry.href === "/analytics");
  assert.ok(item);
  assert.equal(item.group, "Insights");
  assert.equal(item.label, "Visitor statistics");
  assert.equal(item.permission, "attendance.analytics.view");
});

test("reports stays on the reports permission", () => {
  const item = STAFF_NAV.find((entry) => entry.href === "/reports");
  assert.ok(item);
  assert.equal(item.permission, "reports.view");
});
```

- [ ] **Step 2: Run the test and confirm it fails**

Run: `cd apps/web && npm test`

Expected: FAIL because `/analytics` is absent from `STAFF_NAV`.

- [ ] **Step 3: Add the nav item, middleware path, and page**

Insert the Insights item immediately before Reports in `STAFF_NAV`. Use `Chart01Icon`.

Add `"/analytics"` to the middleware matcher.

Create `apps/web/app/(app)/analytics/page.tsx`:

```tsx
export const instant = false;

import { AccessDenied, ModuleFrame } from "@/components/layout/module-frame";
import { gatePage } from "@/lib/auth/session";

export default async function AnalyticsPage() {
  const gate = await gatePage("attendance.analytics.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  return (
    <ModuleFrame
      eyebrow="Insights"
      title="Visitor statistics"
      description="Visit counts, open visits, and completed hours from attendance records."
    />
  );
}
```

- [ ] **Step 4: Run the web unit tests**

Run: `cd apps/web && npm test`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/web/lib/auth/nav.ts apps/web/lib/auth/nav.test.ts apps/web/middleware.ts "apps/web/app/(app)/analytics/page.tsx"
@"
Add the visitor statistics page to Insights.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 8: Show cards, filters, and charts

**Files:**
- Create: `apps/web/lib/attendance/analytics-range.ts`
- Create: `apps/web/lib/attendance/analytics-range.test.ts`
- Create: `apps/web/lib/attendance/analytics-api.ts`
- Create: `apps/web/components/analytics/visitor-statistics.tsx`
- Modify: `apps/web/app/(app)/analytics/page.tsx`

**Interfaces:**
- Consumes: Task 3 summary and charts JSON. `fetchApi`. shadcn Select. `ChartContainer` and Recharts `BarChart`.
- Produces: `VisitorStatistics` client screen with date Select, location Select, four cards, and four charts.

Ask the antislop timing question before this task. Match the attendance desk Select pattern. Do not add Peak hour, Peak day, Open / stale, or Average duration cards.

Date Select values: `today`, `yesterday`, `this_week`, `this_month`, `custom`. Labels: Today, Yesterday, This Week, This Month, Custom. Custom shows two date inputs. Location Select includes `all` labeled `All locations`, plus each location from the summary.

Each card, chart, and table has loading text `Loading`, empty text `No visits in this range.`, and an error with button `Try again`. A failed summary does not hide a chart that loaded. A failed chart does not clear the cards.

Chart titles:

- `Check-ins by hour`
- `Visits by weekday`
- `Visit duration`
- `Visits by department` or `Visits by location`, matching `breakdown_grouping`

Each chart shows the selected range label and a table with the same buckets. Axis labels are `Hour` and `Check-ins`, `Weekday` and `Visits`, `Duration` and `Visits`, and the grouping name with `Visits`.

Active students card helper text is `Visits open now`. Show `As of` and the summary `as_of` time formatted with `formatAttendanceTimestamp`.

- [ ] **Step 1: Write the failing range test**

Create `apps/web/lib/attendance/analytics-range.test.ts`:

```typescript
import assert from "node:assert/strict";
import test from "node:test";

import { analyticsQuery, presetLabel } from "./analytics-range.ts";

test("preset labels match the visitor statistics selects", () => {
  assert.equal(presetLabel("today"), "Today");
  assert.equal(presetLabel("this_week"), "This Week");
  assert.equal(presetLabel("this_month"), "This Month");
});

test("query string omits department and empty location", () => {
  const query = analyticsQuery({
    preset: "today",
    location: "all",
  });
  assert.equal(query, "preset=today");
  assert.equal(query.includes("department"), false);
});
```

- [ ] **Step 2: Run the test and confirm it fails**

Run: `cd apps/web && npm test`

Expected: FAIL because `analytics-range.ts` is missing.

- [ ] **Step 3: Implement the range helper, API helper, and screen**

`analyticsQuery` accepts `preset`, optional `start`, `end`, and `location`. It never adds `department_id`.

`analytics-api.ts` exports:

```typescript
export function fetchAnalyticsSummary(query: string): Promise<AnalyticsSummary> {
  return fetchApi<AnalyticsSummary>(`/attendance/analytics/summary?${query}`);
}

export function fetchAnalyticsCharts(query: string): Promise<AnalyticsCharts> {
  return fetchApi<AnalyticsCharts>(`/attendance/analytics/charts?${query}`);
}
```

Define the TypeScript types from the Task 3 JSON. The screen loads summary and charts independently. Render the four cards in the spec order. Use the existing chart container pattern from `dashboard-screen.tsx`, with `isAnimationActive={false}`.

Update the analytics page to render `VisitorStatistics` with `permissions={gate.me.permissions}` inside `Suspense`.

- [ ] **Step 4: Run unit tests and typecheck**

Run: `cd apps/web && npm test && npm run typecheck`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/web/lib/attendance/analytics-range.ts apps/web/lib/attendance/analytics-range.test.ts apps/web/lib/attendance/analytics-api.ts apps/web/components/analytics/visitor-statistics.tsx "apps/web/app/(app)/analytics/page.tsx"
@"
Show visitor totals and arrival charts on the analytics page.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 9: Add rankings, records, and the student sheet

**Files:**
- Modify: `apps/web/lib/attendance/analytics-api.ts`
- Modify: `apps/web/components/analytics/visitor-statistics.tsx`

**Interfaces:**
- Consumes: Task 4 and Task 5 JSON. `attendance.records.view`. Sheet components.
- Produces: most-active tables, Records table, and student detail sheet.

Render the most-active block and the Records area only when `permissions` includes `attendance.records.view`.

Students / Faculty-staff is a Select with values `student` and `faculty_staff`. Labels are `Students` and `Faculty / staff`.

When `omitted_older_visits` is true, show `Older visits were left out because Koha could not classify them.`

Most visits columns: Rank, Name, Patron id, Visits, Completed hours.
Most completed hours columns: Rank, Name, Patron id, Completed hours, Visits.

Records toolbar: Status Select with All statuses, Active, Completed, Needs review, and Corrected. Search input label `Student`. Page size stays 20. Previous and Next change `page`.

An open visit shows elapsed time and the word `Open`. A stale visit shows the badge `Stale`. The stale row includes a link `Review on Attendance` to `/attendance?tab=exceptions`.

Selecting a ranking row or a records row opens the same sheet. The sheet title is the student name. It shows the full patron id, period visit count, completed hours, and the visit history. It has no correction controls.

- [ ] **Step 1: Extend the API helper**

Add:

```typescript
export function fetchAnalyticsRankings(query: string): Promise<AnalyticsRankings> {
  return fetchApi<AnalyticsRankings>(`/attendance/analytics/rankings?${query}`);
}

export function fetchAnalyticsRecords(query: string): Promise<AnalyticsRecords> {
  return fetchApi<AnalyticsRecords>(`/attendance/analytics/records?${query}`);
}

export function fetchAnalyticsStudent(
  patronId: string,
  query: string,
): Promise<AnalyticsStudent> {
  return fetchApi<AnalyticsStudent>(
    `/attendance/analytics/students/${encodeURIComponent(patronId)}?${query}`,
  );
}
```

- [ ] **Step 2: Render the tables and sheet**

Keep rankings, records, and summary loads independent. A rankings error shows `Try again` in that block only. Do not call rankings or records when `attendance.records.view` is absent.

- [ ] **Step 3: Typecheck**

Run: `cd apps/web && npm run typecheck`

Expected: PASS

- [ ] **Step 4: Commit**

```powershell
git add apps/web/lib/attendance/analytics-api.ts apps/web/components/analytics/visitor-statistics.tsx
@"
Show most active visitors and the analytics records sheet.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 10: Add report preview and downloads

**Files:**
- Modify: `apps/web/lib/attendance/analytics-api.ts`
- Modify: `apps/web/components/analytics/visitor-statistics.tsx`

**Interfaces:**
- Consumes: Task 6 preview JSON and export response. `attendance.records.export`.
- Produces: report Select, metadata line, preview table, CSV and Excel buttons.

Report Select options use the nine ids and labels from the spec. Hide `student_history`, `active`, and `stale` when `attendance.records.view` is absent. Hide the download buttons when `attendance.records.export` is absent. Auditor can open the report preview and cannot see the download buttons.

The metadata line shows title, `attendance_visits`, generation time, `Asia/Manila`, the applied filters, the inclusion sentence, and `Computed at generation time.`

Download uses `fetch` with credentials and the CSRF header, the same pattern as `exportAttendanceVisits`. Save the blob with the filename from `Content-Disposition`. A failed download shows the API message and leaves the preview in place.

- [ ] **Step 1: Add preview and export helpers**

```typescript
export function fetchAnalyticsReport(
  reportId: string,
  query: string,
): Promise<AnalyticsReport> {
  return fetchApi<AnalyticsReport>(
    `/attendance/analytics/reports/${encodeURIComponent(reportId)}?${query}`,
  );
}
```

Export posts JSON `{ report_id, format, preset, start, end, location }` to `/api/v1/attendance/analytics/exports`.

- [ ] **Step 2: Render the Reports area**

The Reports area is visible to anyone who can open the page. Preview errors stay inside Reports and offer `Try again`.

- [ ] **Step 3: Typecheck**

Run: `cd apps/web && npm run typecheck`

Expected: PASS

- [ ] **Step 4: Commit**

```powershell
git add apps/web/lib/attendance/analytics-api.ts apps/web/components/analytics/visitor-statistics.tsx
@"
Preview visitor reports and download CSV or Excel.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 11: Cover page states in Playwright

**Files:**
- Create: `apps/web/tests/visitor-statistics.spec.ts`
- Modify: `apps/web/playwright.config.ts`

**Interfaces:**
- Consumes: the analytics page and a local stub of `/api/v1/auth/me` and the analytics routes.
- Produces: browser checks for sidebar visibility, loading, empty, error, and hidden downloads.

- [ ] **Step 1: Add the Playwright project**

Follow the attendance-desk project shape. Use port `3005` and stub `http://127.0.0.1:8803`. Match `visitor-statistics.spec.ts` only in that project, and ignore that spec in the default project.

If `next dev` is already running, the project command is `npx next start -p 3005` after `npm run build`, with `API_PROXY_TARGET=http://127.0.0.1:8803` and `reuseExistingServer: true`. Do not start a second `next dev`.

- [ ] **Step 2: Write the failing browser tests**

Start a stub on `127.0.0.1:8803` in the spec. The stub answers `/api/v1/auth/me` and the analytics routes. Write these tests:

```typescript
import { expect, test, type Page } from "@playwright/test";

async function setMode(page: Page, mode: string) {
  await page.context().addCookies([
    {
      name: "libraryhub_session",
      value: "playwright-analytics-session",
      domain: "127.0.0.1",
      path: "/",
    },
    {
      name: "analytics_mode",
      value: mode,
      domain: "127.0.0.1",
      path: "/",
    },
  ]);
}

test("visitor statistics link is hidden without analytics permission", async ({ page }) => {
  await setMode(page, "no-analytics");
  await page.goto("/dashboard");
  await expect(page.getByRole("link", { name: "Visitor statistics" })).toHaveCount(0);
});

test("visitor statistics page shows the heading and four cards", async ({ page }) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  await expect(page.getByRole("heading", { name: "Visitor statistics" })).toBeVisible();
  await expect(page.getByText("Active students")).toBeVisible();
  await expect(page.getByText("Total visits")).toBeVisible();
  await expect(page.getByText("Unique visitors")).toBeVisible();
  await expect(page.getByText("Completed hours")).toBeVisible();
});

test("failed summary shows the attendance error and retry", async ({ page }) => {
  await setMode(page, "summary-fail");
  await page.goto("/analytics");
  await expect(page.getByText("Attendance is unavailable. Try again.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("empty charts show the empty range sentence", async ({ page }) => {
  await setMode(page, "charts-empty");
  await page.goto("/analytics");
  await expect(page.getByText("No visits in this range.")).toBeVisible();
});

test("auditor preview hides download buttons", async ({ page }) => {
  await setMode(page, "auditor");
  await page.goto("/analytics");
  await expect(page.getByRole("button", { name: "Download CSV" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Download Excel" })).toHaveCount(0);
});

test("records viewer sees the most visits table", async ({ page }) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  await expect(page.getByRole("heading", { name: "Most visits" })).toBeVisible();
});
```

The stub reads the `analytics_mode` cookie. `head` is a Department Head with analytics, records, and export permissions. `no-analytics` omits `attendance.analytics.view`. `auditor` includes analytics and records view, and omits export. `summary-fail` returns 503 from `/summary` with code `attendance_unavailable` and message `Attendance is unavailable. Try again.` `charts-empty` returns `empty: true` and empty series. The auditor test opens the Reports area before asserting the download buttons are absent. The no-analytics user still needs `dashboard.view` so `/dashboard` can render the sidebar.

- [ ] **Step 3: Run the browser tests**

Run: `cd apps/web && npx playwright test tests/visitor-statistics.spec.ts`

Expected: PASS after the stub and page states match the assertions. If a test fails because a state is missing, fix the page, then rerun.

- [ ] **Step 4: Commit**

```powershell
git add apps/web/tests/visitor-statistics.spec.ts apps/web/playwright.config.ts apps/web/components/analytics/visitor-statistics.tsx
@"
Cover visitor statistics page states in the browser.
"@ | Set-Content -NoNewline .git/COMMIT_MSG.txt
Add-Content .git/COMMIT_MSG.txt ""
git commit -F .git/COMMIT_MSG.txt
git log -1 --format=%B
```

Strip the Cursor trailer if it appears.

---

### Task 12: Verify the analytics slice

**Files:**
- Test: the files named in Tasks 1 through 11

**Interfaces:**
- Consumes: the finished analytics routes and page.
- Produces: a verification record of the commands below. No product change unless a command fails.

- [ ] **Step 1: Run API checks**

Run: `cd apps/api && python -m ruff check app tests`

Expected: `All checks passed!`

Run: `cd apps/api && python -m pytest tests/unit/test_attendance_analytics.py tests/api/test_attendance_analytics.py tests/api/test_attendance_schema.py -v`

Expected: PASS

- [ ] **Step 2: Run web checks**

Run: `cd apps/web && npm test && npm run typecheck && npm run lint`

Expected: PASS

Run: `cd apps/web && npx playwright test tests/visitor-statistics.spec.ts`

Expected: PASS

- [ ] **Step 3: Check the live page only if the user's app is already running**

Open `http://127.0.0.1:3000/analytics` only when that server is already the user's app. Confirm the heading, the four cards, and that Attendance desk tabs are unchanged. Do not save session limits. If the page cannot be opened, record that and rely on the Playwright result.

- [ ] **Step 4: Commit only if verification required a fix**

If Step 1, 2, or 3 required a code fix, commit that fix with a message that names the failure. If nothing changed, do not create a commit.

---

## Spec coverage

- Permission grants and 403: Tasks 1, 3, 4, 6
- `/analytics` in Insights, Reports unchanged, desk unchanged: Tasks 7, 12
- Manila date membership, overnight visit, custom 366-day limit: Tasks 2, 3
- Active students ignore the date range: Task 3
- Completed hours, kiosk checkout, corrected visit without checkout: Task 2
- Duration-band boundaries: Task 2
- Four cards and four charts, no extra cards: Task 8
- Stored group, Koha fallback, omitted older visits, top 10 ties: Task 4
- Records, search, stale badge, student sheet: Tasks 5, 9
- Report ids, metadata, CSV, Excel, export audit: Tasks 6, 10
- Department query ignored: Task 3
- Librarian 403, Auditor rankings and no export: Tasks 4, 6, 11
- Loading, empty, and error states: Tasks 8, 11
- Out of scope items are excluded by the global constraints
