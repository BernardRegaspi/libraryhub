# Central Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `/dashboard` placeholder with a department-scoped operational overview whose counts come from Koha and whose recent activity comes from Library Hub circulation requests.

**Architecture:** `GET /api/v1/dashboard` reads the session department, counts Koha collections with `_per_page=1` and `X-Total-Count`, and reads the latest six completed `circulation_requests`. A rejected Koha filter omits that metric. The page is one TanStack Query view inside the existing staff shell. Attendance, announcements, open/closed hours, and latency are not part of the payload or the page.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL schema `libraryhub`, pytest, httpx, Next.js 16, React 19, TanStack Query 5, Recharts 3, shadcn/ui, Hugeicons, Tailwind CSS 4.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-06-dashboard-design.md`.
- Implement on the current branch. Do not create a branch in this plan.
- Route: `GET /api/v1/dashboard`. Query `range` is `today`, `7d`, `14d`, or `30d`. Omitted means `14d`. Any other value is HTTP 422, code `invalid_range`, message `Choose today, 7 days, 14 days, or 30 days.`
- Query `refresh=true` skips the cache read and stores the new payload. Default is false.
- Department scope is the session `active_department_id`. There is no department query parameter.
- Empty session department is system-wide only when `can_select_all_departments` is true. Otherwise HTTP 403, code `department_required`, message `Select a department to view this dashboard.`
- Missing `dashboard.view` uses HTTP 403, code `permission_denied`, message `You do not have permission for this action.`
- Database failure after authentication is HTTP 503, code `dashboard_unavailable`, message `The dashboard is unavailable. Try again.`
- Koha outage is HTTP 200. Koha-backed blocks are null. Activity remains. Koha status is `unavailable`.
- A blank `koha_branchcode` does not call Koha. Koha status is `not_checked`.
- Counts use one Koha request per metric, `_per_page` of 1, and `X-Total-Count`. Do not follow pages.
- Checkout probes run in this order: active loans, overdue, then the first series day. A `library_id` rejection on active loans skips overdue and the series.
- Cache is process-local, 60 seconds, keyed by scope, range, and Manila date. Do not cache `unavailable`, 403, 422, or 503.
- Timezone is `Asia/Manila`. Do not describe cached figures as live.
- Do not add `lucide-react`. Dashboard icons use Hugeicons.
- Do not read attendance tables, attendance routes, or NFC data. The response has no attendance, visit, announcement, hours, or latency fields.
- Do not add PostgreSQL tables or change `circulation_requests`.
- Exact copy: Koha alert `Koha is not responding. Library Hub activity is still shown. Koha metrics are hidden until the next successful check.` Unmapped notice `This department has no Koha branch mapping. Koha metrics stay hidden until a branch code is set.` Empty activity `No circulation activity for this scope.` Empty chart `No checkouts in this range.` Source line starts `Source: Koha · checked `.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. After each commit, run `git log -1 --format=%B`. If that trailer is present, remove it with the `commit-tree` procedure in `.cursor/rules/strip-cursor-coauthor.mdc`. Do not amend. Do not use `--no-verify`.

## File structure

- `apps/api/app/services/dashboard_range.py` — range allowlist and Manila day windows.
- `apps/api/app/services/dashboard_counts.py` — one Koha count and the metrics assembly.
- `apps/api/app/services/dashboard.py` — activity query, cache, and `get_dashboard`.
- `apps/api/app/schemas/dashboard.py` — response model.
- `apps/api/app/api/dependencies/session.py` — `require_dashboard_permission`.
- `apps/api/app/api/routes/dashboard.py` — HTTP route.
- `apps/api/app/api/routes/__init__.py` and `apps/api/app/main.py` — router registration.
- `apps/api/tests/unit/test_dashboard_range.py` — windows.
- `apps/api/tests/unit/test_dashboard_counts.py` — Koha probes.
- `apps/api/tests/api/test_dashboard_http.py` — auth, activity, cache.
- `apps/web/lib/dashboard/types.ts` — payload types.
- `apps/web/lib/dashboard/blocks.ts` — which blocks render.
- `apps/web/lib/dashboard/blocks.test.ts` — view-model tests.
- `apps/web/components/ui/chart.tsx`, `badge.tsx`, `alert.tsx` — generated shadcn components.
- `apps/web/components/dashboard/dashboard-screen.tsx` — the page view.
- `apps/web/components/layout/module-frame.tsx` — optional children.
- `apps/web/app/(app)/dashboard/page.tsx` — gate plus the screen.
- `apps/web/package.json` — test script includes `lib/dashboard/*.test.ts`.

Run API tests from `apps/api`. Run web tests from `apps/web`.

---

### Task 1: Manila range windows

**Files:**
- Create: `apps/api/app/services/dashboard_range.py`
- Test: `apps/api/tests/unit/test_dashboard_range.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `parse_range(raw: str | None) -> str`. `window_dates(range_key: str, today: date) -> list[date]`. `day_bounds_iso(day: date) -> tuple[str, str]`. `MANILA = ZoneInfo("Asia/Manila")`.

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/unit/test_dashboard_range.py`:

```python
from datetime import UTC, date, datetime

import pytest

from app.services.dashboard_range import MANILA, day_bounds_iso, parse_range, window_dates


def test_omitted_range_is_fourteen_days():
    assert parse_range(None) == "14d"


def test_known_ranges_pass_through():
    assert parse_range("today") == "today"
    assert parse_range("7d") == "7d"
    assert parse_range("30d") == "30d"


def test_unknown_range_is_rejected():
    with pytest.raises(ValueError):
        parse_range("90d")


def test_windows_are_inclusive_and_oldest_first():
    today = date(2026, 12, 6)
    assert window_dates("today", today) == [today]
    assert window_dates("7d", today)[0] == date(2026, 11, 30)
    assert window_dates("7d", today)[-1] == today
    assert len(window_dates("14d", today)) == 14
    assert window_dates("14d", today)[0] == date(2026, 11, 23)
    thirty = window_dates("30d", today)
    assert len(thirty) == 30
    assert thirty[0] == date(2026, 11, 7)
    assert thirty[-1] == today


def test_day_bounds_are_manila_midnights():
    start, end = day_bounds_iso(date(2026, 12, 6))
    assert start == "2026-12-06T00:00:00+08:00"
    assert end == "2026-12-07T00:00:00+08:00"


def test_utc_evening_is_the_next_manila_date():
    now = datetime(2026, 12, 6, 16, 30, tzinfo=UTC)
    manila_day = now.astimezone(MANILA).date()
    assert manila_day == date(2026, 12, 7)
```

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/api`: `pytest tests/unit/test_dashboard_range.py -v`

Expected: FAIL with `ModuleNotFoundError` for `app.services.dashboard_range`.

- [ ] **Step 3: Write the implementation**

Create `apps/api/app/services/dashboard_range.py`:

```python
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

MANILA = ZoneInfo("Asia/Manila")
_LENGTHS = {"today": 1, "7d": 7, "14d": 14, "30d": 30}


def parse_range(raw: str | None) -> str:
    if raw is None:
        return "14d"
    if raw not in _LENGTHS:
        raise ValueError(raw)
    return raw


def window_dates(range_key: str, today: date) -> list[date]:
    count = _LENGTHS[range_key]
    start = today - timedelta(days=count - 1)
    return [start + timedelta(days=offset) for offset in range(count)]


def day_bounds_iso(day: date) -> tuple[str, str]:
    start = datetime(day.year, day.month, day.day, tzinfo=MANILA)
    end = start + timedelta(days=1)
    return start.isoformat(), end.isoformat()
```

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/api`: `pytest tests/unit/test_dashboard_range.py -v`

Expected: PASS, 6 tests.

- [ ] **Step 5: Commit**

```powershell
$msg = "Add Manila windows for the dashboard range.`n"
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg)
git add -- apps/api/app/services/dashboard_range.py apps/api/tests/unit/test_dashboard_range.py
git commit -F $path
Remove-Item -Force $path
git log -1 --format=%B
```

If the Cursor trailer is present, remove it with the procedure in Global Constraints.

---

### Task 2: Koha count assembly

**Files:**
- Create: `apps/api/app/services/dashboard_counts.py`
- Test: `apps/api/tests/unit/test_dashboard_counts.py`

**Interfaces:**
- Consumes: `window_dates`, `day_bounds_iso` from `app.services.dashboard_range`. `build_patron_query` from `app.integrations.koha.patron_query`. `KohaError` and `KohaRequestError` from `app.integrations.koha.exceptions`.
- Produces: `CountOutcome` with `value: int | None` and `kind: str` (`ok`, `rejected`, or `failed`). `count_collection(client, path: str, params: dict) -> CountOutcome`. `build_koha_metrics(client, *, scope: str, branch: str | None, departments: list[dict], range_key: str, today: date) -> dict`.

`build_koha_metrics` returns `snapshots`, `circulation`, `comparison`, and `status`. `scope` is `department` or `all`. Each department dict has `id`, `name`, `code`, and `branch` (`str | None`).

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/unit/test_dashboard_counts.py`:

```python
import json
from datetime import date

import httpx

from app.integrations.koha.exceptions import KohaConnectionError, KohaRequestError
from app.services.dashboard_counts import build_koha_metrics, count_collection

TODAY = date(2026, 12, 6)


class FakeKoha:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get_json(self, path, params=None, **kwargs):
        params = params or {}
        self.calls.append((path, params))
        return self.handler(path, params)


def _count(total):
    return [], httpx.Headers({"X-Total-Count": str(total)})


def _paths(client):
    return [path for path, _params in client.calls]


def test_count_reads_the_total_header_and_forces_one_row():
    client = FakeKoha(lambda path, params: _count(12))
    outcome = count_collection(client, "/items", {"q": "{}"})
    assert outcome.kind == "ok"
    assert outcome.value == 12
    assert client.calls[0][1]["_per_page"] == 1
    assert "_page" not in client.calls[0][1]


def test_missing_total_is_rejected():
    client = FakeKoha(lambda path, params: ([], httpx.Headers()))
    outcome = count_collection(client, "/items", {})
    assert outcome.kind == "rejected"
    assert outcome.value is None


def _raise_request(path, params):
    raise KohaRequestError(400, [], None)


def _raise_connection(path, params):
    raise KohaConnectionError()


def test_request_error_is_rejected_and_connection_error_fails():
    rejected = FakeKoha(_raise_request)
    failed = FakeKoha(_raise_connection)
    assert count_collection(rejected, "/holds", {}).kind == "rejected"
    assert count_collection(failed, "/holds", {}).kind == "failed"


def test_unmapped_department_does_not_call_koha():
    client = FakeKoha(lambda path, params: _count(1))
    metrics = build_koha_metrics(
        client,
        scope="department",
        branch=None,
        departments=[],
        range_key="14d",
        today=TODAY,
    )
    assert client.calls == []
    assert metrics["status"] == "not_checked"
    assert metrics["snapshots"] == {
        "items": None,
        "active_loans": None,
        "overdue_loans": None,
        "open_holds": None,
        "patrons": None,
    }
    assert metrics["circulation"] is None
    assert metrics["comparison"] is None


def test_department_counts_use_branch_filters():
    def handler(path, params):
        if path == "/items":
            return _count(10)
        if path == "/patrons":
            return _count(4)
        if path == "/holds":
            return _count(2)
        if path == "/checkouts" and "checkout_date" not in params.get("q", "") and "due_date" not in params.get("q", ""):
            return _count(3)
        return _count(1)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="department",
        branch="UCL",
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["status"] == "connected"
    assert metrics["snapshots"]["items"] == 10
    assert metrics["snapshots"]["patrons"] == 4
    assert metrics["snapshots"]["active_loans"] == 3
    assert metrics["snapshots"]["open_holds"] == 2
    assert metrics["circulation"]["total"] == 1
    assert metrics["circulation"]["days"] == [{"date": "2026-12-06", "checkouts": 1}]
    assert metrics["comparison"] is None
    item_query = json.loads(client.calls[0][1]["q"])
    assert item_query == {"home_library_id": "UCL"}
    assert client.calls[0][0] == "/items"
    patron_query = json.loads(next(params["q"] for path, params in client.calls if path == "/patrons"))
    assert patron_query == {"library_id": "UCL"}
    loan_calls = [params for path, params in client.calls if path == "/checkouts"]
    assert "checked_in" not in loan_calls[0]
    assert json.loads(loan_calls[0]["q"]) == {"library_id": "UCL"}
    assert json.loads(loan_calls[1]["q"]) == {
        "-and": [{"library_id": "UCL"}, {"due_date": {"<": "2026-12-06"}}]
    }
    series_query = json.loads(loan_calls[2]["q"])
    assert series_query["-and"][0] == {"library_id": "UCL"}
    assert series_query["-and"][1]["checkout_date"]["-between"][0] == "2026-12-06T00:00:00+08:00"


def test_rejected_library_filter_skips_overdue_and_the_series():
    def handler(path, params):
        if path == "/checkouts":
            raise KohaRequestError(400, ["library_id"], None)
        return _count(5)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="department",
        branch="UCL",
        departments=[],
        range_key="14d",
        today=TODAY,
    )
    assert metrics["status"] == "degraded"
    assert metrics["snapshots"]["active_loans"] is None
    assert metrics["snapshots"]["overdue_loans"] is None
    assert metrics["circulation"] is None
    assert _paths(client).count("/checkouts") == 1


def test_rejected_first_series_day_stops():
    def handler(path, params):
        if path == "/checkouts" and "checkout_date" in params.get("q", ""):
            raise KohaRequestError(400, ["checkout_date"], None)
        return _count(2)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="7d",
        today=TODAY,
    )
    assert metrics["circulation"] is None
    assert metrics["status"] == "degraded"
    series_calls = [
        params for path, params in client.calls if path == "/checkouts" and "checkout_date" in params.get("q", "")
    ]
    assert len(series_calls) == 1


def test_rejected_holds_leave_the_other_counts():
    def handler(path, params):
        if path == "/holds":
            raise KohaRequestError(400, ["status"], None)
        return _count(6)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["snapshots"]["open_holds"] is None
    assert metrics["snapshots"]["items"] == 6
    assert metrics["status"] == "degraded"
    assert len([path for path, _params in client.calls if path == "/holds"]) == 1


def test_all_connection_failures_are_unavailable():
    client = FakeKoha(lambda path, params: (_ for _ in ()).throw(KohaConnectionError()))
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["status"] == "unavailable"
    assert all(value is None for value in metrics["snapshots"].values())
    assert metrics["circulation"] is None
    assert metrics["comparison"] is None


def test_comparison_keeps_loan_bars_when_overdue_is_rejected():
    departments = [
        {"id": "a", "name": "Alpha", "code": "A", "branch": "AAA"},
        {"id": "b", "name": "Beta", "code": "B", "branch": None},
    ]

    def handler(path, params):
        query = params.get("q", "")
        if path == "/checkouts" and "due_date" in query and "library_id" in query:
            raise KohaRequestError(400, ["due_date"], None)
        if path == "/checkouts" and "AAA" in query and "checkout_date" not in query and "due_date" not in query:
            return _count(8)
        return _count(1)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=departments,
        range_key="today",
        today=TODAY,
    )
    assert metrics["comparison"] == [
        {
            "department_id": "a",
            "name": "Alpha",
            "code": "A",
            "branch_mapped": True,
            "active_loans": 8,
            "overdue_loans": None,
        },
        {
            "department_id": "b",
            "name": "Beta",
            "code": "B",
            "branch_mapped": False,
            "active_loans": None,
            "overdue_loans": None,
        },
    ]
    overdue_probes = [
        params
        for path, params in client.calls
        if path == "/checkouts" and "due_date" in params.get("q", "") and "AAA" in params.get("q", "")
    ]
    assert len(overdue_probes) == 1


def test_rejected_department_loan_filter_omits_comparison():
    departments = [
        {"id": "a", "name": "Alpha", "code": "A", "branch": "AAA"},
        {"id": "c", "name": "Gamma", "code": "C", "branch": "CCC"},
    ]

    def handler(path, params):
        query = params.get("q", "")
        if path == "/checkouts" and "library_id" in query and "checkout_date" not in query and "due_date" not in query:
            raise KohaRequestError(400, ["library_id"], None)
        return _count(1)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=departments,
        range_key="today",
        today=TODAY,
    )
    assert metrics["comparison"] is None
    scoped = [
        params
        for path, params in client.calls
        if path == "/checkouts" and "library_id" in params.get("q", "")
    ]
    assert len(scoped) == 1
```

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/api`: `pytest tests/unit/test_dashboard_counts.py -v`

Expected: FAIL with `ModuleNotFoundError` for `app.services.dashboard_counts`.

- [ ] **Step 3: Write the implementation**

Create `apps/api/app/services/dashboard_counts.py`:

```python
import json
from dataclasses import dataclass
from datetime import date

from app.integrations.koha.exceptions import KohaError, KohaRequestError
from app.integrations.koha.patron_query import build_patron_query
from app.services.dashboard_range import day_bounds_iso, window_dates


@dataclass(frozen=True)
class CountOutcome:
    value: int | None
    kind: str


def count_collection(client, path: str, params: dict) -> CountOutcome:
    query = {**params, "_per_page": 1}
    query.pop("_page", None)
    try:
        _body, headers = client.get_json(path, query)
    except KohaRequestError:
        return CountOutcome(None, "rejected")
    except KohaError:
        return CountOutcome(None, "failed")
    total = headers.get("X-Total-Count")
    if total is None or not str(total).isdigit():
        return CountOutcome(None, "rejected")
    return CountOutcome(int(str(total)), "ok")


def _clause(branch: str | None, extra: dict | None) -> dict | None:
    parts: list[dict] = []
    if branch:
        parts.append({"library_id": branch})
    if extra:
        parts.append(extra)
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return {"-and": parts}


def _with_query(params: dict, clause: dict | None) -> dict:
    if clause is None:
        return params
    return {**params, "q": json.dumps(clause)}


def _item_params(branch: str | None) -> dict:
    params: dict = {}
    if branch:
        params["q"] = json.dumps({"home_library_id": branch})
    return params


def _patron_params(branch: str | None) -> dict:
    params: dict = {}
    clause = build_patron_query("", library_id=branch) if branch else None
    if clause:
        params["q"] = json.dumps(clause)
    return params


def _checkout_params(branch: str | None, extra: dict | None = None) -> dict:
    return _with_query({}, _clause(branch, extra))


def _status(outcomes: list[CountOutcome]) -> str:
    if not outcomes:
        return "not_checked"
    if all(item.kind == "failed" for item in outcomes):
        return "unavailable"
    if any(item.kind != "ok" for item in outcomes):
        return "degraded"
    return "connected"


def _empty_snapshots() -> dict:
    return {
        "items": None,
        "active_loans": None,
        "overdue_loans": None,
        "open_holds": None,
        "patrons": None,
    }


def _series(client, outcomes: list[CountOutcome], branch: str | None, range_key: str, today: date):
    days = []
    for day in window_dates(range_key, today):
        start, end = day_bounds_iso(day)
        outcome = count_collection(
            client,
            "/checkouts",
            _checkout_params(branch, {"checkout_date": {"-between": [start, end]}}),
        )
        outcomes.append(outcome)
        if outcome.kind != "ok":
            return None
        days.append({"date": day.isoformat(), "checkouts": outcome.value})
    return {"total": sum(day["checkouts"] for day in days), "days": days}


def _comparison_rows(departments: list[dict], loans: dict, overdue: dict | None) -> list[dict]:
    ordered = sorted(departments, key=lambda row: row["name"])
    rows = []
    for row in ordered:
        mapped = bool(row["branch"])
        rows.append(
            {
                "department_id": str(row["id"]),
                "name": row["name"],
                "code": row["code"],
                "branch_mapped": mapped,
                "active_loans": loans.get(row["id"]) if mapped else None,
                "overdue_loans": None if overdue is None or not mapped else overdue.get(row["id"]),
            }
        )
    return rows


def _comparison(client, outcomes: list[CountOutcome], departments: list[dict], today: date, system_overdue_rejected: bool):
    mapped = [row for row in departments if row["branch"]]
    if not mapped:
        return _comparison_rows(departments, {}, None if system_overdue_rejected else {})
    loans: dict = {}
    for row in mapped:
        outcome = count_collection(client, "/checkouts", _checkout_params(row["branch"]))
        outcomes.append(outcome)
        if outcome.kind != "ok":
            return None
        loans[row["id"]] = outcome.value
    overdue: dict | None
    if system_overdue_rejected:
        overdue = None
    else:
        overdue = {}
        due = {"due_date": {"<": today.isoformat()}}
        for row in mapped:
            outcome = count_collection(client, "/checkouts", _checkout_params(row["branch"], due))
            outcomes.append(outcome)
            if outcome.kind != "ok":
                overdue = None
                break
            overdue[row["id"]] = outcome.value
    return _comparison_rows(departments, loans, overdue)


def build_koha_metrics(
    client,
    *,
    scope: str,
    branch: str | None,
    departments: list[dict],
    range_key: str,
    today: date,
) -> dict:
    snapshots = _empty_snapshots()
    if scope == "department" and not branch:
        return {
            "snapshots": snapshots,
            "circulation": None,
            "comparison": None,
            "status": "not_checked",
        }
    outcomes: list[CountOutcome] = []
    library = branch if scope == "department" else None
    items = count_collection(client, "/items", _item_params(library))
    patrons = count_collection(client, "/patrons", _patron_params(library))
    loans = count_collection(client, "/checkouts", _checkout_params(library))
    outcomes.extend([items, patrons, loans])
    if items.kind == "ok":
        snapshots["items"] = items.value
    if patrons.kind == "ok":
        snapshots["patrons"] = patrons.value
    overdue_rejected = False
    circulation = None
    if loans.kind == "ok":
        snapshots["active_loans"] = loans.value
        due = {"due_date": {"<": today.isoformat()}}
        overdue = count_collection(client, "/checkouts", _checkout_params(library, due))
        outcomes.append(overdue)
        overdue_rejected = overdue.kind != "ok"
        if overdue.kind == "ok":
            snapshots["overdue_loans"] = overdue.value
        circulation = _series(client, outcomes, library, range_key, today)
    holds = count_collection(
        client,
        "/holds",
        {"q": json.dumps({"status": {"-not_in": ["filled", "cancelled"]}})},
    )
    outcomes.append(holds)
    if holds.kind == "ok":
        snapshots["open_holds"] = holds.value
    comparison = None
    if scope == "all" and loans.kind == "ok":
        comparison = _comparison(client, outcomes, departments, today, overdue_rejected)
    return {
        "snapshots": snapshots,
        "circulation": circulation,
        "comparison": comparison,
        "status": _status(outcomes),
    }
```

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/api`: `pytest tests/unit/test_dashboard_counts.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
$msg = "Count dashboard metrics with one Koha request each.`n"
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg)
git add -- apps/api/app/services/dashboard_counts.py apps/api/tests/unit/test_dashboard_counts.py
git commit -F $path
Remove-Item -Force $path
git log -1 --format=%B
```

If the Cursor trailer is present, remove it with the procedure in Global Constraints.

---

### Task 3: Dashboard route, activity, and cache

**Files:**
- Create: `apps/api/app/services/dashboard.py`
- Create: `apps/api/app/schemas/dashboard.py`
- Create: `apps/api/app/api/routes/dashboard.py`
- Create: `apps/api/tests/api/test_dashboard_http.py`
- Modify: `apps/api/app/api/dependencies/session.py`
- Modify: `apps/api/app/api/routes/__init__.py`
- Modify: `apps/api/app/main.py`

**Interfaces:**
- Consumes: `build_koha_metrics`, `parse_range`, `window_dates`, `MANILA`, `require` pattern from `require_circulation_permission`, `establish_session` and `add_user` from `apps/api/tests/api/test_auth.py`.
- Produces: `get_dashboard(db, client, *, active_department_id, can_select_all, range_raw, refresh, now, clock) -> dict`. `clear_dashboard_cache() -> None`. `GET /api/v1/dashboard`.

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/api/test_dashboard_http.py`:

```python
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.models.circulation import CirculationRequest
from app.models.identity import LibraryDepartment
from app.services.dashboard import clear_dashboard_cache
from tests.api.test_auth import add_user, establish_session

pytestmark = pytest.mark.usefixtures("_clear_cache")


@pytest.fixture
def _clear_cache():
    clear_dashboard_cache()
    yield
    clear_dashboard_cache()


class FakeKoha:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get_json(self, path, params=None, **kwargs):
        params = params or {}
        self.calls.append((path, params))
        return self.handler(path, params)


def _count(total="4"):
    return [], httpx.Headers({"X-Total-Count": total})


def _ok_handler(path, params):
    return _count("4")


def _install(monkeypatch, handler):
    client = FakeKoha(handler)
    monkeypatch.setattr(
        "app.api.routes.dashboard.KohaClient",
        lambda settings: client,
    )
    return client


def _librarian(db, auth_client, username="ada"):
    user = add_user(
        db,
        username=username,
        email=f"{username}@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="COLLEGE",
    )
    establish_session(auth_client, db, username)
    return user


def test_dashboard_requires_permission(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    add_user(
        db,
        username="student",
        email="student@usant.edu.ph",
        display_name="Student User",
        password="local-secret",
        role_name="Student",
        department_code=None,
    )
    establish_session(auth_client, db, "student")
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"


def test_librarian_without_a_department_is_told_to_select_one(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    add_user(
        db,
        username="ada",
        email="ada@usant.edu.ph",
        display_name="Ada Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code=None,
    )
    establish_session(auth_client, db, "ada")
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 403
    assert response.json()["detail"] == {
        "code": "department_required",
        "message": "Select a department to view this dashboard.",
    }


def test_invalid_range_is_422(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)
    response = auth_client.get("/api/v1/dashboard", params={"range": "90d"})
    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "Choose today, 7 days, 14 days, or 30 days."


def test_department_dashboard_hides_patron_ids_and_limits_activity(auth_client, db, monkeypatch):
    client = _install(monkeypatch, _ok_handler)
    user = _librarian(db, auth_client)
    other = add_user(
        db,
        username="ben",
        email="ben@usant.edu.ph",
        display_name="Ben Cruz",
        password="local-secret",
        role_name="Librarian",
        department_code="JHS",
    )
    now = datetime.now(UTC)
    for index in range(7):
        db.add(
            CirculationRequest(
                id=uuid.uuid4(),
                user_id=user.id,
                action="checkout",
                status="completed",
                patron_id=1000 + index,
                result={"cardnumber": "S-SECRET"},
                created_at=now - timedelta(minutes=index),
                updated_at=now - timedelta(minutes=index),
            )
        )
    db.add(
        CirculationRequest(
            id=uuid.uuid4(),
            user_id=other.id,
            action="checkin",
            status="completed",
            patron_id=42,
            result={"cardnumber": "S-OTHER"},
            created_at=now,
            updated_at=now,
        )
    )
    db.commit()
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["range"] == "14d"
    assert body["timezone"] == "Asia/Manila"
    assert body["department"]["name"] == "College Library"
    assert body["department"]["branch_mapped"] is True
    assert body["postgres"]["status"] == "healthy"
    assert body["koha"]["status"] == "connected"
    assert len(body["activity"]) == 6
    assert {item["action"] for item in body["activity"]} == {"checkout"}
    assert body["activity"][0]["actor_name"] == "Ada Cruz"
    encoded = response.text
    assert "S-SECRET" not in encoded
    assert "patron_id" not in encoded
    assert "attendance" not in body
    assert "visits" not in body
    assert set(body["activity"][0]) == {"id", "action", "occurred_at", "actor_name"}
    assert "library_id" in client.calls[2][1]["q"]
    assert "_per_page" in client.calls[0][1]


def test_blank_branch_skips_koha(auth_client, db, monkeypatch):
    client = _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)
    department = db.query(LibraryDepartment).filter_by(code="COLLEGE").one()
    department.koha_branchcode = None
    db.commit()
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["koha"]["status"] == "not_checked"
    assert body["koha"]["checked_at"] is None
    assert body["department"]["branch_mapped"] is False
    assert all(value is None for value in body["snapshots"].values())
    assert client.calls == []


def test_unreachable_koha_keeps_activity(auth_client, db, monkeypatch):
    from app.integrations.koha.exceptions import KohaConnectionError

    def handler(path, params):
        raise KohaConnectionError()

    _install(monkeypatch, handler)
    user = _librarian(db, auth_client)
    now = datetime.now(UTC)
    db.add(
        CirculationRequest(
            id=uuid.uuid4(),
            user_id=user.id,
            action="renew",
            status="completed",
            patron_id=1,
            result={},
            created_at=now,
            updated_at=now,
        )
    )
    db.commit()
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["koha"]["status"] == "unavailable"
    assert body["circulation"] is None
    assert body["comparison"] is None
    assert body["activity"][0]["action"] == "renew"
    assert body["activity"][0]["actor_name"] == "Ada Cruz"


def test_cache_skips_a_second_koha_round_until_refresh(auth_client, db, monkeypatch):
    client = _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)
    first = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert first.status_code == 200
    called = len(client.calls)
    second = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert second.status_code == 200
    assert len(client.calls) == called
    refreshed = auth_client.get("/api/v1/dashboard", params={"range": "today", "refresh": "true"})
    assert refreshed.status_code == 200
    assert len(client.calls) > called


def test_unavailable_koha_is_not_cached(auth_client, db, monkeypatch):
    from app.integrations.koha.exceptions import KohaConnectionError

    def handler(path, params):
        raise KohaConnectionError()

    client = _install(monkeypatch, handler)
    _librarian(db, auth_client)
    auth_client.get("/api/v1/dashboard", params={"range": "today"})
    called = len(client.calls)
    auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert len(client.calls) > called


def test_super_administrator_receives_comparison(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    establish_session(auth_client, db, "m.reyes")
    response = auth_client.get("/api/v1/dashboard", params={"range": "today"})
    assert response.status_code == 200
    body = response.json()
    assert body["department"] == {
        "id": None,
        "name": "All departments",
        "branch_mapped": True,
    }
    expected_names = [
        row.name
        for row in db.query(LibraryDepartment)
        .filter_by(is_active=True)
        .order_by(LibraryDepartment.name)
        .all()
    ]
    assert [row["name"] for row in body["comparison"]] == expected_names
    assert all(row["branch_mapped"] is True for row in body["comparison"])
    assert all(row["active_loans"] == 4 for row in body["comparison"])


def test_database_failure_is_503(auth_client, db, monkeypatch):
    _install(monkeypatch, _ok_handler)
    _librarian(db, auth_client)

    def explode(*args, **kwargs):
        raise SQLAlchemyError("down")

    monkeypatch.setattr("app.services.dashboard.recent_activity", explode)
    response = auth_client.get("/api/v1/dashboard")
    assert response.status_code == 503
    assert response.json()["detail"]["message"] == "The dashboard is unavailable. Try again."
```

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/api`: `pytest tests/api/test_dashboard_http.py -v`

Expected: FAIL with `ModuleNotFoundError` for `app.services.dashboard` or a missing route 404.

- [ ] **Step 3: Write the implementation**

Add to `apps/api/app/api/dependencies/session.py`:

```python
_DASHBOARD_PERMISSION_DENIED = HTTPException(
    status_code=403,
    detail={
        "code": "permission_denied",
        "message": "You do not have permission for this action.",
    },
)


def require_dashboard_permission(
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
) -> tuple[CurrentUserOut, UserSession]:
    raw_token = request.cookies.get("libraryhub_session")
    try:
        payload, session_row = load_session(db, raw_token, request=request)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    if "dashboard.view" not in payload.permissions:
        raise _DASHBOARD_PERMISSION_DENIED
    return payload, session_row
```

Create `apps/api/app/services/dashboard.py`:

```python
import time
import uuid
from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.circulation import CirculationRequest
from app.models.identity import AppUser, LibraryDepartment, UserRoleAssignment
from app.services.dashboard_counts import build_koha_metrics
from app.services.dashboard_range import MANILA, parse_range, window_dates

_TTL_SECONDS = 60.0
_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}


class DashboardError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def clear_dashboard_cache() -> None:
    _CACHE.clear()


def _cache_get(key: tuple[str, str, str], now_seconds: float) -> dict | None:
    hit = _CACHE.get(key)
    if hit is None:
        return None
    stored, payload = hit
    if now_seconds - stored > _TTL_SECONDS:
        del _CACHE[key]
        return None
    return payload


def _cache_put(key: tuple[str, str, str], payload: dict, now_seconds: float) -> None:
    if payload["koha"]["status"] == "unavailable":
        return
    _CACHE[key] = (now_seconds, payload)


def recent_activity(db: Session, department_id: uuid.UUID | None) -> list[dict]:
    query = (
        db.query(CirculationRequest, AppUser)
        .outerjoin(AppUser, CirculationRequest.user_id == AppUser.id)
        .filter(CirculationRequest.status == "completed")
    )
    if department_id is not None:
        assigned = db.query(UserRoleAssignment.user_id).filter(
            UserRoleAssignment.department_id == department_id
        )
        query = query.filter(CirculationRequest.user_id.in_(assigned))
    rows = query.order_by(CirculationRequest.updated_at.desc()).limit(6).all()
    activity = []
    for request, user in rows:
        activity.append(
            {
                "id": str(request.id),
                "action": request.action,
                "occurred_at": request.updated_at,
                "actor_name": user.display_name if user is not None else "Staff",
            }
        )
    return activity


def _active_departments(db: Session) -> list[dict]:
    rows = (
        db.query(LibraryDepartment)
        .filter(LibraryDepartment.is_active.is_(True))
        .order_by(LibraryDepartment.name)
        .all()
    )
    departments = []
    for row in rows:
        branch = (row.koha_branchcode or "").strip() or None
        departments.append(
            {
                "id": str(row.id),
                "name": row.name,
                "code": row.code,
                "branch": branch,
            }
        )
    return departments


def get_dashboard(
    db: Session,
    client,
    *,
    active_department_id: uuid.UUID | None,
    can_select_all: bool,
    range_raw: str | None,
    refresh: bool,
    now: datetime,
    clock,
) -> dict:
    try:
        range_key = parse_range(range_raw)
    except ValueError as exc:
        raise DashboardError(
            422,
            "invalid_range",
            "Choose today, 7 days, 14 days, or 30 days.",
        ) from exc
    today = now.astimezone(MANILA).date()
    if active_department_id is None:
        if not can_select_all:
            raise DashboardError(
                403,
                "department_required",
                "Select a department to view this dashboard.",
            )
        scope = "all"
        scope_key = "all"
        department = {"id": None, "name": "All departments", "branch_mapped": True}
        branch = None
        activity_department = None
        departments: list[dict] = []
    else:
        row = db.get(LibraryDepartment, active_department_id)
        if row is None:
            raise DashboardError(
                403,
                "department_required",
                "Select a department to view this dashboard.",
            )
        branch = (row.koha_branchcode or "").strip() or None
        scope = "department"
        scope_key = str(row.id)
        department = {
            "id": str(row.id),
            "name": row.name,
            "branch_mapped": branch is not None,
        }
        activity_department = row.id
        departments = []
    key = (scope_key, range_key, today.isoformat())
    if not refresh:
        cached = _cache_get(key, clock())
        if cached is not None:
            return cached
    if scope == "all":
        departments = _active_departments(db)
    try:
        activity = recent_activity(db, activity_department)
    except SQLAlchemyError as exc:
        raise DashboardError(
            503,
            "dashboard_unavailable",
            "The dashboard is unavailable. Try again.",
        ) from exc
    metrics = build_koha_metrics(
        client,
        scope=scope,
        branch=branch,
        departments=departments,
        range_key=range_key,
        today=today,
    )
    dates = window_dates(range_key, today)
    payload = {
        "generated_at": now,
        "timezone": "Asia/Manila",
        "range": range_key,
        "range_start": dates[0].isoformat(),
        "range_end": dates[-1].isoformat(),
        "department": department,
        "koha": {
            "status": metrics["status"],
            "checked_at": None if metrics["status"] == "not_checked" else now,
        },
        "postgres": {"status": "healthy", "checked_at": now},
        "snapshots": metrics["snapshots"],
        "circulation": metrics["circulation"],
        "comparison": metrics["comparison"],
        "activity": activity,
    }
    _cache_put(key, payload, clock())
    return payload
```

Create `apps/api/app/schemas/dashboard.py`:

```python
from datetime import date, datetime

from pydantic import BaseModel


class DepartmentOut(BaseModel):
    id: str | None
    name: str
    branch_mapped: bool


class StatusOut(BaseModel):
    status: str
    checked_at: datetime | None


class SnapshotsOut(BaseModel):
    items: int | None
    active_loans: int | None
    overdue_loans: int | None
    open_holds: int | None
    patrons: int | None


class CirculationDay(BaseModel):
    date: date
    checkouts: int


class CirculationOut(BaseModel):
    total: int
    days: list[CirculationDay]


class ComparisonRow(BaseModel):
    department_id: str
    name: str
    code: str
    branch_mapped: bool
    active_loans: int | None
    overdue_loans: int | None


class ActivityRow(BaseModel):
    id: str
    action: str
    occurred_at: datetime
    actor_name: str


class DashboardOut(BaseModel):
    generated_at: datetime
    timezone: str
    range: str
    range_start: date
    range_end: date
    department: DepartmentOut
    koha: StatusOut
    postgres: StatusOut
    snapshots: SnapshotsOut
    circulation: CirculationOut | None
    comparison: list[ComparisonRow] | None
    activity: list[ActivityRow]
```

Create `apps/api/app/api/routes/dashboard.py`:

```python
import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies.session import require_dashboard_permission
from app.core.config import get_settings
from app.database.session import get_db_session
from app.integrations.koha.client import KohaClient
from app.schemas.auth import CurrentUserOut
from app.models.identity import UserSession
from app.schemas.dashboard import DashboardOut
from app.services.dashboard import DashboardError, get_dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardOut)
def read_dashboard(
    db: Annotated[Session, Depends(get_db_session)],
    user_and_session: Annotated[tuple[CurrentUserOut, UserSession], Depends(require_dashboard_permission)],
    range_key: Annotated[str | None, Query(alias="range")] = None,
    refresh: bool = False,
) -> dict:
    _payload, session_row = user_and_session
    try:
        return get_dashboard(
            db,
            KohaClient(get_settings()),
            active_department_id=session_row.active_department_id,
            can_select_all=_payload.can_select_all_departments,
            range_raw=range_key,
            refresh=refresh,
            now=datetime.now(UTC),
            clock=time.monotonic,
        )
    except DashboardError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
```

Export `dashboard_router` from `apps/api/app/api/routes/__init__.py` and call `app.include_router(dashboard_router, prefix=settings.api_v1_prefix)` in `create_app`.

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/api`: `pytest tests/api/test_dashboard_http.py tests/unit/test_dashboard_counts.py tests/unit/test_dashboard_range.py -v`

Expected: PASS. If PostgreSQL is not reachable, the HTTP tests skip and the unit tests still pass. Do not mark the task done while the HTTP tests are skipped. Start PostgreSQL and rerun them.

- [ ] **Step 5: Commit**

```powershell
$msg = "Serve the dashboard from Koha counts and Library Hub activity.`n"
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg)
git add -- apps/api/app/services/dashboard.py apps/api/app/schemas/dashboard.py apps/api/app/api/routes/dashboard.py apps/api/app/api/dependencies/session.py apps/api/app/api/routes/__init__.py apps/api/app/main.py apps/api/tests/api/test_dashboard_http.py
git commit -F $path
Remove-Item -Force $path
git log -1 --format=%B
```

If the Cursor trailer is present, remove it with the procedure in Global Constraints.

---

### Task 4: Web view model

**Files:**
- Create: `apps/web/lib/dashboard/types.ts`
- Create: `apps/web/lib/dashboard/blocks.ts`
- Create: `apps/web/lib/dashboard/blocks.test.ts`
- Modify: `apps/web/package.json` test script

**Interfaces:**
- Consumes: the JSON shape from `DashboardOut`.
- Produces: `DashboardPayload`. `dashboardBlocks(payload: DashboardPayload): DashboardBlock[]`. `snapshotCards(payload: DashboardPayload): SnapshotCard[]`. `showQuickActions(payload: DashboardPayload, permissions: string[]): boolean`. `RANGE_OPTIONS`.

`DashboardBlock` is `"koha-alert" | "unmapped" | "snapshots" | "source" | "circulation" | "circulation-empty" | "comparison" | "activity" | "status"`.

- [ ] **Step 1: Write the failing test**

Create `apps/web/lib/dashboard/blocks.test.ts`:

```typescript
import assert from "node:assert/strict";
import test from "node:test";

import {
  dashboardBlocks,
  showQuickActions,
  snapshotCards,
} from "./blocks.ts";
import type { DashboardPayload } from "./types.ts";

function payload(overrides: Partial<DashboardPayload> = {}): DashboardPayload {
  return {
    generated_at: "2026-12-06T02:00:00Z",
    timezone: "Asia/Manila",
    range: "14d",
    range_start: "2026-11-23",
    range_end: "2026-12-06",
    department: { id: "dept", name: "College Library", branch_mapped: true },
    koha: { status: "connected", checked_at: "2026-12-06T02:00:00Z" },
    postgres: { status: "healthy", checked_at: "2026-12-06T02:00:00Z" },
    snapshots: {
      items: 10,
      active_loans: 4,
      overdue_loans: null,
      open_holds: 2,
      patrons: 8,
    },
    circulation: {
      total: 3,
      days: [{ date: "2026-12-06", checkouts: 3 }],
    },
    comparison: null,
    activity: [],
    ...overrides,
  };
}

test("connected payload shows the present metrics and hides null cards", () => {
  const view = payload();
  assert.deepEqual(dashboardBlocks(view), [
    "snapshots",
    "source",
    "circulation",
    "activity",
    "status",
  ]);
  assert.deepEqual(
    snapshotCards(view).map((card) => card.key),
    ["items", "active_loans", "open_holds", "patrons"],
  );
  assert.equal(dashboardBlocks(view).includes("attendance" as never), false);
});

test("a zero series stays on the page", () => {
  const blocks = dashboardBlocks(
    payload({
      circulation: {
        total: 0,
        days: [{ date: "2026-12-06", checkouts: 0 }],
      },
    }),
  );
  assert.equal(blocks.includes("circulation-empty"), true);
  assert.equal(blocks.includes("circulation"), false);
});

test("unavailable koha keeps activity and drops koha blocks", () => {
  const blocks = dashboardBlocks(
    payload({
      koha: { status: "unavailable", checked_at: "2026-12-06T02:00:00Z" },
      snapshots: {
        items: null,
        active_loans: null,
        overdue_loans: null,
        open_holds: null,
        patrons: null,
      },
      circulation: null,
      comparison: null,
    }),
  );
  assert.deepEqual(blocks, ["koha-alert", "activity", "status"]);
});

test("an unmapped department shows the notice and not the koha alert", () => {
  const blocks = dashboardBlocks(
    payload({
      department: { id: "dept", name: "College Library", branch_mapped: false },
      koha: { status: "not_checked", checked_at: null },
      snapshots: {
        items: null,
        active_loans: null,
        overdue_loans: null,
        open_holds: null,
        patrons: null,
      },
      circulation: null,
    }),
  );
  assert.equal(blocks.includes("unmapped"), true);
  assert.equal(blocks.includes("koha-alert"), false);
  assert.equal(blocks.includes("snapshots"), false);
});

test("comparison replaces quick actions", () => {
  const withComparison = payload({
    comparison: [
      {
        department_id: "a",
        name: "Alpha",
        code: "A",
        branch_mapped: true,
        active_loans: 2,
        overdue_loans: 1,
      },
    ],
  });
  assert.equal(dashboardBlocks(withComparison).includes("comparison"), true);
  assert.equal(
    showQuickActions(withComparison, ["circulation.view"]),
    false,
  );
  assert.equal(showQuickActions(payload(), ["circulation.view"]), true);
  assert.equal(showQuickActions(payload(), ["dashboard.view"]), false);
});
```

Add `lib/dashboard/*.test.ts` to the `test` script in `apps/web/package.json`.

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/web`: `node --test lib/dashboard/blocks.test.ts`

Expected: FAIL because `./blocks.ts` does not exist.

- [ ] **Step 3: Write the implementation**

Create `apps/web/lib/dashboard/types.ts` with `DashboardPayload` matching the test, plus:

```typescript
export type RangeKey = "today" | "7d" | "14d" | "30d";

export const RANGE_OPTIONS: { value: RangeKey; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "7d", label: "Last 7 days" },
  { value: "14d", label: "Last 14 days" },
  { value: "30d", label: "Last 30 days" },
];
```

Create `apps/web/lib/dashboard/blocks.ts`:

```typescript
import type { DashboardPayload } from "./types.ts";

export type DashboardBlock =
  | "koha-alert"
  | "unmapped"
  | "snapshots"
  | "source"
  | "circulation"
  | "circulation-empty"
  | "comparison"
  | "activity"
  | "status";

export type SnapshotKey =
  | "items"
  | "active_loans"
  | "overdue_loans"
  | "open_holds"
  | "patrons";

export type SnapshotCard = {
  key: SnapshotKey;
  label: string;
  value: number;
};

const SNAPSHOT_LABELS: { key: SnapshotKey; label: string }[] = [
  { key: "items", label: "Items in collection" },
  { key: "active_loans", label: "Active loans" },
  { key: "overdue_loans", label: "Overdue loans" },
  { key: "open_holds", label: "Open holds" },
  { key: "patrons", label: "Registered patrons" },
];

const QUICK_PERMISSIONS = [
  "circulation.view",
  "patrons.view",
  "inventory.view",
  "reports.view",
];

export function snapshotCards(payload: DashboardPayload): SnapshotCard[] {
  const cards: SnapshotCard[] = [];
  for (const item of SNAPSHOT_LABELS) {
    const value = payload.snapshots[item.key];
    if (value !== null) {
      cards.push({ key: item.key, label: item.label, value });
    }
  }
  return cards;
}

export function dashboardBlocks(payload: DashboardPayload): DashboardBlock[] {
  const blocks: DashboardBlock[] = [];
  if (payload.koha.status === "unavailable") {
    blocks.push("koha-alert");
  }
  if (payload.department.id !== null && !payload.department.branch_mapped) {
    blocks.push("unmapped");
  }
  if (snapshotCards(payload).length > 0) {
    blocks.push("snapshots", "source");
  }
  if (payload.circulation !== null) {
    blocks.push(payload.circulation.total === 0 ? "circulation-empty" : "circulation");
  }
  if (payload.comparison !== null) {
    blocks.push("comparison");
  }
  blocks.push("activity", "status");
  return blocks;
}

export function showQuickActions(
  payload: DashboardPayload,
  permissions: string[],
): boolean {
  if (payload.comparison !== null) {
    return false;
  }
  return QUICK_PERMISSIONS.some((code) => permissions.includes(code));
}
```

The test imports `./blocks.ts` with the `.ts` suffix because the existing catalog test imports `./group-titles.ts`. Keep that suffix.

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/web`: `npm test`

Expected: PASS, including the new dashboard tests and the existing lib tests.

- [ ] **Step 5: Commit**

```powershell
$msg = "Decide which dashboard blocks render from the payload.`n"
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg)
git add -- apps/web/lib/dashboard/types.ts apps/web/lib/dashboard/blocks.ts apps/web/lib/dashboard/blocks.test.ts apps/web/package.json
git commit -F $path
Remove-Item -Force $path
git log -1 --format=%B
```

If the Cursor trailer is present, remove it with the procedure in Global Constraints.

---

### Task 5: Dashboard screen

**Files:**
- Create: `apps/web/components/ui/chart.tsx`
- Create: `apps/web/components/ui/badge.tsx`
- Create: `apps/web/components/ui/alert.tsx`
- Create: `apps/web/components/dashboard/dashboard-screen.tsx`
- Modify: `apps/web/components/layout/module-frame.tsx`
- Modify: `apps/web/app/(app)/dashboard/page.tsx`

**Interfaces:**
- Consumes: `dashboardBlocks`, `snapshotCards`, `showQuickActions`, `RANGE_OPTIONS`, `fetchApi`, `ModuleFrame`, `Card`, `Button`, `Select`, `Skeleton`.
- Produces: `DashboardScreen` with props `title: string`, `description: string`, `permissions: string[]`, `departmentId: string | null`.

- [ ] **Step 1: Add the shadcn components**

Run from `apps/web`:

```powershell
npx shadcn add chart badge alert --yes
```

Expected: `components/ui/chart.tsx`, `components/ui/badge.tsx`, and `components/ui/alert.tsx` exist. Do not change `components.json`. Do not install `lucide-react`. If the generator imports a missing icon, switch that import to an icon already exported by `@hugeicons/core-free-icons`.

- [ ] **Step 2: Let ModuleFrame render children**

In `apps/web/components/layout/module-frame.tsx`, add `children?: ReactNode` to `ModuleFrameProps` and render `{children}` after the actions row. Leave the placeholder sentence behind `!hideModuleSentence`, so pages that omit children stay unchanged.

- [ ] **Step 3: Write the screen**

Create `apps/web/components/dashboard/dashboard-screen.tsx` as a client component.

Query:

```typescript
const query = useQuery({
  queryKey: ["dashboard", departmentId, range, refreshToken],
  queryFn: () =>
    fetchApi<DashboardPayload>(
      `/dashboard?range=${range}${refreshToken > 0 ? "&refresh=true" : ""}`,
    ),
});
```

`range` starts at `"14d"`. Changing the select sets `range` and resets `refreshToken` to `0`, and the query key change shows skeletons because `placeholderData` is not set. Refresh increments `refreshToken` and does not clear the current data: pass `placeholderData: (previous) => previous` only when the range and department are unchanged. Implement that with a ref of the last fetched key. When the key's range or department differs, do not keep the previous payload.

Header actions inside `ModuleFrame`, in this order:

1. `Select` bound to `RANGE_OPTIONS`.
2. `Button` labeled `Refresh`, disabled while `query.isFetching`.
3. Outline `Button` `Search catalog` linking to `/catalog` when `permissions` includes `catalog.view`.
4. Outline `Button` `Circulation desk` linking to `/circulation` when `permissions` includes `circulation.view`.

Use the existing `Button` `render={<Link href="..." />}` pattern from `apps/web/app/(app)/dashboard/page.tsx`. Set `hideModuleSentence`.

Body, using `dashboardBlocks`:

- `koha-alert`: `Alert` with the exact Koha sentence from Global Constraints.
- `unmapped`: the exact unmapped sentence.
- `snapshots`: a grid from this map, one column per card up to five, two columns below the large breakpoint:

```typescript
const SNAPSHOT_GRID = {
  1: "grid grid-cols-1 gap-4",
  2: "grid grid-cols-2 gap-4",
  3: "grid grid-cols-2 gap-4 lg:grid-cols-3",
  4: "grid grid-cols-2 gap-4 lg:grid-cols-4",
  5: "grid grid-cols-2 gap-4 lg:grid-cols-5",
} as const;
```

Each card shows a Hugeicons icon, the value from `snapshotCards`, and the label. Icons: `BookOpen01Icon`, `ArrowReloadHorizontalIcon`, `Alert02Icon`, `Bookmark01Icon`, `IdentityCardIcon`, in snapshot order.

- `source`: `Source: Koha · checked {time}` where `{time}` is `generated_at` formatted with `Asia/Manila`.
- `circulation` and `circulation-empty`: a `Card` titled `Circulation`. Description includes the department name, `range_start`, and `range_end`. The range total is the card's secondary figure. `circulation-empty` shows `No checkouts in this range.` The other state shows `ChartContainer` and a Recharts `BarChart`:

```tsx
<BarChart data={payload.circulation.days} accessibilityLayer>
  <XAxis
    dataKey="date"
    interval={payload.range === "30d" ? 4 : 0}
    tickFormatter={(value) =>
      new Intl.DateTimeFormat("en-US", {
        timeZone: "Asia/Manila",
        month: "short",
        day: "numeric",
      }).format(new Date(`${value}T00:00:00+08:00`))
    }
  />
  <YAxis allowDecimals={false} width={32} />
  <ChartTooltip
    content={
      <ChartTooltipContent
        labelFormatter={(value) => String(value)}
      />
    }
  />
  <Bar dataKey="checkouts" fill="var(--color-checkouts)" isAnimationActive={false} />
</BarChart>
```

Chart config: `{ checkouts: { label: "Checkouts", color: "var(--chart-1)" } }`. The tooltip value is the checkout count. Bars do not navigate.

- `comparison`: horizontal stacked bars for rows with `branch_mapped` true. Series `active_loans` is always drawn for those rows. Series `overdue_loans` is drawn only when at least one mapped row has a number. Do not convert null overdue to zero. List `branch_mapped === false` rows under the chart by name, with no bar. Legend labels are `Active loans` and `Overdue loans`, and the overdue legend is absent when that series is absent. `isAnimationActive={false}`.
- When `showQuickActions` is true, render links `Checkout / check-in` (`/circulation`, `circulation.view`), `Patron lookup` (`/patrons`, `patrons.view`), `Inventory` (`/inventory`, `inventory.view`), and `Reports` (`/reports`, `reports.view`).
- `activity`: up to the returned rows. Label `checkout` as `Checkout`, `checkin` as `Check-in`, and `renew` as `Renew`. Show `actor_name` and the Manila time. An empty list uses the exact empty sentence.
- `status`: Koha label `Connected`, `Partial`, `Unavailable`, or `Not checked` for `connected`, `degraded`, `unavailable`, and `not_checked`. PostgreSQL label `Healthy`. `Partial` uses `Badge`. A `Details` link to `/integrations` renders only when `permissions` includes `integrations.view`.

While `query.isPending`, show three `Skeleton` blocks and do not show the empty sentences. When `query.isError`, show an `Alert` with `error.message` and a `Retry` button that calls `query.refetch()`. A successful payload replaces that alert.

The lower grid is `grid gap-5 lg:grid-cols-3`. Comparison or quick actions uses `lg:col-span-2`. Activity is the remaining column. Below the large breakpoint the sections stack.

- [ ] **Step 4: Point the page at the screen**

Keep `manilaHour`, `dashboardTitle`, `overviewDepartmentName`, and `dashboardDescription` in `apps/web/app/(app)/dashboard/page.tsx`. Delete `dashboardActions`. The page component becomes:

```tsx
export default async function DashboardPage() {
  const gate = await gatePage("dashboard.view");
  if (gate.denied) {
    return <AccessDenied roleName={gate.roleName} />;
  }

  const { me } = gate;
  const now = new Date();

  return (
    <DashboardScreen
      title={dashboardTitle(me.user.display_name, now)}
      description={dashboardDescription(me, now)}
      permissions={me.permissions}
      departmentId={me.active_department_id}
    />
  );
}
```

Import `DashboardScreen` from `@/components/dashboard/dashboard-screen`. Remove the unused `Link` and `Button` imports.

- [ ] **Step 5: Verify the web project**

Run from `apps/web`:

```powershell
npm test
npx tsc --noEmit
npm run lint
npm run build
```

Expected: tests pass, `tsc` prints no errors, lint exits 0, and the production build finishes. Fix only dashboard type or lint errors from this task.

- [ ] **Step 6: Check the page in the browser**

With the API and web dev servers running, sign in as a super administrator and as a department librarian.

- Desktop, tablet, and a narrow mobile width: the shell sidebar still navigates, and the dashboard sections stack on the narrow width.
- The preset changes the request `range` and the chart labels.
- Refresh sends `refresh=true`.
- A populated payload shows only cards whose values are numbers.
- An unmapped department shows the mapping sentence and Koha `Not checked`.
- A Koha failure shows the exact Koha alert, activity, and no snapshot numbers.
- A zero circulation series shows `No checkouts in this range.`
- The page has no attendance, visit, announcement, hours, or latency content.
- Catalog and Circulation links appear only for those permissions.

- [ ] **Step 7: Commit**

```powershell
$msg = "Show the operational dashboard in the staff shell.`n"
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg)
git add -- apps/web/components/ui/chart.tsx apps/web/components/ui/badge.tsx apps/web/components/ui/alert.tsx apps/web/components/dashboard/dashboard-screen.tsx apps/web/components/layout/module-frame.tsx apps/web/app/(app)/dashboard/page.tsx
git commit -F $path
Remove-Item -Force $path
git log -1 --format=%B
```

Also add any files the shadcn generator changed for those three components. Do not add unrelated files. If the Cursor trailer is present, remove it with the procedure in Global Constraints.
