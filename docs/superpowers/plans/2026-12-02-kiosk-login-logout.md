# Kiosk Login and Logout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show a named Login or Logout greeting on the locked attendance station, using the name already stored on the visit.

**Architecture:** `POST /api/v1/attendance/scans` still decides `checked_in`, `checked_out`, or `unable`. After that decision, the route reads `patron_label` from the visit on the receipt. The station maps a successful result to the Login or Logout sentences and maps every failure to one help-desk sentence. The staff desk and the visit rules stay as they are.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL schema `libraryhub`, pytest, Next.js 16, React 19, Playwright.

## Global Constraints

- Work on `feat/Kiosk-attendance`. Do not start from `main`.
- Spec: `docs/superpowers/specs/2026-12-02-kiosk-login-logout-design.md`. The 2026-11-28 attendance spec still applies except where that spec says it replaces a sentence.
- Do not change `submit_scan`'s return type, the label formula in `attendance_lookup.py`, visit status rules, debounce, cookies, permissions, or staff-desk wording.
- Do not add a migration. Do not stage `apps/api/alembic/versions/20261123_0006_inventory.py`, `apps/api/alembic/versions/20261124_0007_department_koha_libraries.py`, `plan/library-attendance-kiosk.html`, `plan/Library Attendance Kiosk.html`, or `apps/web/test-results/`.
- The current uncommitted station layout in `apps/web/components/attendance/station-screen.tsx` and the kiosk keyframes in `apps/web/app/globals.css` are the base. Edit them. Do not restore the committed station.
- Ready instruction, exact: `Tap your university ID. Hold your card flat on the reader below the screen. Your entry or exit is recorded automatically.`
- Login with a label: `Welcome, {label}!` and `You have successfully logged in to the library.`
- Logout with a label: `Thank you, {label}!` and `Your library logout has been recorded successfully.`
- Login with no label: `Welcome!` Logout with no label: `Thank you!` The second sentence stays.
- Failure sentence, exact: `We couldn't record this scan. Please see the library staff at the help desk. They will sort it out with you.`
- Inactive sentence stays: `This station is not active. Please contact library staff.`
- Field label stays `ID number`. Button stays `Submit`. Section accessible name stays `Card entry`.
- A response body finishes the idempotency key. A throw with no body keeps it. Do not draw an NFC reader. Do not mask the ID.
- Kiosk clock is device-local `HH:MM:SS`, updated every second. Staff timestamps stay `Asia/Manila`.
- Seal URL is `USANT_LOGO_URL`. Alt text is `Official seal of the University of Saint Anthony`.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. If `git log -1 --format=%B` shows that trailer, remove it with the `commit-tree` procedure in `.cursor/rules/strip-cursor-coauthor.mdc`. Do not amend. Do not use `--no-verify`.

## File structure

- `apps/api/app/schemas/attendance.py` — `ScanOut` gains optional `patron_label`.
- `apps/api/app/api/routes/attendance.py` — the scan route attaches the stored label and omits nulls.
- `apps/api/tests/api/test_attendance_http.py` — label, checkout, debounce, replay, and `unable` bodies.
- `apps/web/lib/attendance/kiosk-api.ts` — `submitKioskScan` returns `patron_label` when the JSON has it.
- `apps/web/components/attendance/station-screen.tsx` — greetings, focus, queued scan, seal, and clock.
- `apps/web/app/globals.css` — already holds the kiosk keyframes; commit it with the station that uses them.
- `apps/web/tests/attendance-station.spec.ts` — browser coverage for the eleven checks.

Run API tests from `apps/api`. Run Playwright from `apps/web`.

---

### Task 1: Return the stored label on a successful scan

**Files:**
- Modify: `apps/api/app/schemas/attendance.py`
- Modify: `apps/api/app/api/routes/attendance.py`
- Test: `apps/api/tests/api/test_attendance_http.py`

**Interfaces:**
- Consumes: `submit_scan(...) -> str` with values `checked_in`, `checked_out`, or `unable`. A success receipt has `visit_id`. `AttendanceVisit.patron_label` is `str | None`.
- Produces: `ScanOut` JSON. Success with a non-empty label is `{ "result": "checked_in" | "checked_out", "patron_label": "<label>" }`. `unable`, and a success whose label is null or blank, is `{ "result": "<result>" }` with no `patron_label` key.

- [ ] **Step 1: Write the failing tests**

In `apps/api/tests/api/test_attendance_http.py`, add this import and client, then replace `test_scan_checked_in_body_has_no_patron` with the four tests below.

```python
from app.core.config import get_settings


class SequenceKoha:
    def __init__(self, responses):
        self._responses = list(responses)

    def search_patrons(self, params, embed=None):
        return self._responses.pop(0)
```

```python
def _kiosk(auth_client, db):
    token, csrf = _activate(auth_client, db)
    auth_client.cookies.clear()
    auth_client.cookies.set("libraryhub_kiosk", token)
    auth_client.cookies.set("libraryhub_kiosk_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def _scan(auth_client, headers, cardnumber, key):
    return auth_client.post(
        "/api/v1/attendance/scans",
        json={"cardnumber": cardnumber, "idempotency_key": str(key)},
        headers=headers,
    )


def test_scan_checked_in_returns_patron_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    response = _scan(auth_client, headers, "S-100", uuid.uuid4())
    assert response.status_code == 200
    assert response.json() == {"result": "checked_in", "patron_label": "Ada Cruz"}
    assert "S-100" not in response.text
    assert '"8"' not in response.text


def test_checkout_returns_the_label_stored_on_the_visit(auth_client, db, monkeypatch):
    monkeypatch.setenv("ATTENDANCE_DEBOUNCE_SECONDS", "0")
    get_settings.cache_clear()
    headers = _kiosk(auth_client, db)
    client = SequenceKoha(
        [
            [{"patron_id": 8, "preferred_name": "Alex"}],
            [{"patron_id": 8, "preferred_name": "Alexandra", "surname": "Cruz"}],
        ]
    )
    monkeypatch.setattr("app.api.routes.attendance.get_koha_client", lambda: client)
    try:
        opened = _scan(auth_client, headers, "S-100", uuid.uuid4())
        closed = _scan(auth_client, headers, "S-100", uuid.uuid4())
    finally:
        get_settings.cache_clear()
    assert opened.json() == {"result": "checked_in", "patron_label": "Alex"}
    assert closed.json() == {"result": "checked_out", "patron_label": "Alex"}


def test_debounce_returns_the_original_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    first = _scan(auth_client, headers, "S-100", uuid.uuid4())
    second = _scan(auth_client, headers, "S-100", uuid.uuid4())
    assert first.json() == second.json() == {
        "result": "checked_in",
        "patron_label": "Ada Cruz",
    }
    assert db.query(AttendanceVisit).filter_by(koha_patron_id="8").count() == 1


def test_replay_returns_the_stored_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([{"patron_id": 8, "firstname": "Ada", "surname": "Cruz"}]),
    )
    key = uuid.uuid4()
    first = _scan(auth_client, headers, "S-100", key)
    second = _scan(auth_client, headers, "S-100", key)
    assert first.json() == second.json() == {
        "result": "checked_in",
        "patron_label": "Ada Cruz",
    }
    assert db.query(AttendanceVisit).filter_by(koha_patron_id="8").count() == 1


def test_unable_scan_omits_patron_label(auth_client, db, monkeypatch):
    headers = _kiosk(auth_client, db)
    monkeypatch.setattr(
        "app.api.routes.attendance.get_koha_client",
        lambda: FakeKoha([]),
    )
    response = _scan(auth_client, headers, "NOPE", uuid.uuid4())
    assert response.status_code == 200
    assert response.json() == {"result": "unable"}
```

Do not edit `test_kiosk_cookie_cannot_list_patrons`, `test_staff_cookie_cannot_scan`, or the existing 503 and 429 tests.

- [ ] **Step 2: Run the tests to verify they fail**

Run from `apps/api`:

```powershell
pytest tests/api/test_attendance_http.py::test_scan_checked_in_returns_patron_label tests/api/test_attendance_http.py::test_checkout_returns_the_label_stored_on_the_visit tests/api/test_attendance_http.py::test_debounce_returns_the_original_label tests/api/test_attendance_http.py::test_replay_returns_the_stored_label tests/api/test_attendance_http.py::test_unable_scan_omits_patron_label -v
```

Expected: the four success tests FAIL because the body is `{"result": "checked_in"}` or `{"result": "checked_out"}` with no `patron_label`. `test_unable_scan_omits_patron_label` may already pass.

- [ ] **Step 3: Add the optional field**

In `apps/api/app/schemas/attendance.py`, replace `ScanOut` with:

```python
class ScanOut(BaseModel):
    result: Literal["checked_in", "checked_out", "unable"]
    patron_label: str | None = None
```

- [ ] **Step 4: Read the label from the visit on the receipt**

In `apps/api/app/api/routes/attendance.py`, add `AttendanceScanReceipt` to the attendance model import.

Add this helper above `scan_route`. Do not change `submit_scan`.

```python
def _scan_response(db: Session, *, idempotency_key: uuid.UUID, result: str) -> ScanOut:
    label: str | None = None
    if result in ("checked_in", "checked_out"):
        receipt = (
            db.query(AttendanceScanReceipt)
            .filter_by(idempotency_key=idempotency_key)
            .one()
        )
        if receipt.visit_id is not None:
            visit = db.query(AttendanceVisit).filter_by(id=receipt.visit_id).one()
            if isinstance(visit.patron_label, str) and visit.patron_label.strip():
                label = visit.patron_label
    return ScanOut(result=result, patron_label=label)
```

Change the scan decorator and the success return:

```python
@router.post("/scans", response_model=ScanOut, response_model_exclude_none=True)
def scan_route(body: ScanIn, request: Request, db: DbSession) -> ScanOut:
    kiosk = _load_kiosk_session(request, db)
    _assert_kiosk_csrf(request, kiosk)
    device = db.query(AttendanceDevice).filter_by(id=kiosk.device_id).one()
    try:
        result = submit_scan(
            db,
            device=device,
            cardnumber=body.cardnumber,
            idempotency_key=body.idempotency_key,
            client=get_koha_client(),
        )
    except ScanRateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "rate_limited", "message": _UNABLE},
        ) from exc
    except AttendanceUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "attendance_unavailable", "message": _UNABLE},
        ) from exc
    return _scan_response(db, idempotency_key=body.idempotency_key, result=result)
```

Leave `_UNABLE` and the 429 and 503 envelopes as they are. Do not edit `attendance_lookup.py`.

- [ ] **Step 5: Run the tests to verify they pass**

Run the same pytest command from Step 2.

Expected: 5 passed.

Then run the whole HTTP file so the cookie, 503, and 429 tests still pass:

```powershell
pytest tests/api/test_attendance_http.py -v
```

Expected: all tests in that file pass.

- [ ] **Step 6: Commit**

From the repo root:

```powershell
$msg = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($msg, "Return the stored patron label on a successful attendance scan.`n")
git add -- apps/api/app/schemas/attendance.py apps/api/app/api/routes/attendance.py apps/api/tests/api/test_attendance_http.py
git commit -F $msg -- apps/api/app/schemas/attendance.py apps/api/app/api/routes/attendance.py apps/api/tests/api/test_attendance_http.py
Remove-Item -Force $msg
git log -1 --format=%B
```

Expected subject: `Return the stored patron label on a successful attendance scan.` If the Cursor co-author trailer is present, strip it with the repository procedure. Do not amend.

---

### Task 2: Greet the student and keep the next scan ready

**Files:**
- Modify: `apps/web/lib/attendance/kiosk-api.ts`
- Modify: `apps/web/components/attendance/station-screen.tsx`
- Modify: `apps/web/app/globals.css` (commit the existing kiosk keyframes with this task; do not rewrite them)
- Test: `apps/web/tests/attendance-station.spec.ts`

**Interfaces:**
- Consumes: `submitKioskScan(cardnumber: string, idempotencyKey: string)`. A 200 body is `{ result: "checked_in" | "checked_out" | "unable", patron_label?: string }`. A non-OK response throws `KioskApiError`. A network failure throws a plain `Error`.
- Produces: the station copy, focus, and queue behavior below. Task 3 adds the seal, the seconds clock, and the full-viewport root.

- [ ] **Step 1: Write the failing browser tests**

Replace `apps/web/tests/attendance-station.spec.ts` with:

```typescript
import { expect, test, type Page } from "@playwright/test";

const INSTRUCTION =
  "Tap your university ID. Hold your card flat on the reader below the screen. Your entry or exit is recorded automatically.";
const HELP =
  "We couldn't record this scan. Please see the library staff at the help desk. They will sort it out with you.";
const LOGIN_DETAIL = "You have successfully logged in to the library.";
const LOGOUT_DETAIL = "Your library logout has been recorded successfully.";

async function activeStation(page: Page) {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      json: {
        active: true,
        library_name: "USANT Library",
        department_name: "College Library",
        location: "Entrance",
        device_name: "Front desk",
        expires_at: "2026-11-28T18:00:00+08:00",
        can_submit: true,
      },
    }),
  );
  await page.route("**/api/v1/attendance/kiosk/heartbeat", (route) =>
    route.fulfill({ status: 204 }),
  );
}

test("an active station focuses the field and logs in by name", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postDataJSON() as { cardnumber: string };
    expect(body.cardnumber).toBe("S-100");
    await route.fulfill({
      json: { result: "checked_in", patron_label: "Ada Cruz" },
    });
  });

  await page.goto("/attendance/station");
  await expect(page.getByRole("navigation", { name: "Staff" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open menu" })).toHaveCount(0);
  await expect(page.getByText("Library Hub")).toHaveCount(0);
  await expect(page.getByText("USANT Library")).toBeVisible();
  await expect(page.getByText("College Library")).toBeVisible();
  await expect(page.getByText("Entrance")).toBeVisible();
  await expect(page.getByText(INSTRUCTION)).toBeVisible();
  const field = page.getByLabel("ID number");
  await expect(field).toBeFocused();
  await page.keyboard.type("S-100");
  await expect(field).toHaveValue("S-100");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Welcome, Ada Cruz!", { exact: true })).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toBeVisible();
  await expect(field).toHaveValue("");
  await expect(field).toBeFocused();
  await expect(page.getByRole("button", { name: "Staff" })).toBeVisible();
  await expect(
    page.getByText(
      "This kiosk records library entry and exit only. It does not handle book loans.",
    ),
  ).toBeVisible();
});

test("a login with no label says Welcome", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "checked_in" } }),
  );
  await page.goto("/attendance/station");
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Welcome!", { exact: true })).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toBeVisible();
});

test("a logout uses the label from the scan", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({
      json: { result: "checked_out", patron_label: "Ada Cruz" },
    }),
  );
  await page.goto("/attendance/station");
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Thank you, Ada Cruz!", { exact: true })).toBeVisible();
  await expect(page.getByText(LOGOUT_DETAIL)).toBeVisible();
});

test("a dead session offers staff sign-in and no unlock form", async ({ page }) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      status: 401,
      json: { detail: { code: "kiosk_inactive" } },
    }),
  );
  await page.goto("/attendance/station");
  await expect(
    page.getByText("This station is not active. Please contact library staff."),
  ).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Staff" })).toHaveAttribute(
    "href",
    "/login?next=%2Fattendance",
  );
});

test("refusal and a failed request use the help-desk sentence", async ({ page }) => {
  await activeStation(page);
  await page.goto("/attendance/station");

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "unable" } }),
  );
  await page.getByLabel("ID number").fill("NOPE");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText(HELP)).toBeVisible();
  await expect(page.getByText("Welcome!", { exact: true })).toHaveCount(0);

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: { code: "attendance_unavailable" } },
    }),
  );
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText(HELP)).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toHaveCount(0);
});

test("a scan that fails without a body reuses the idempotency key", async ({ page }) => {
  await activeStation(page);
  const keys: string[] = [];
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postDataJSON() as { idempotency_key: string };
    keys.push(body.idempotency_key);
    if (keys.length === 1) {
      await route.abort("failed");
      return;
    }
    await route.fulfill({
      json: {
        result: keys.length === 2 ? "checked_in" : "checked_out",
        patron_label: "Ada Cruz",
      },
    });
  });

  await page.goto("/attendance/station");
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText(HELP)).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toHaveCount(0);

  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Welcome, Ada Cruz!", { exact: true })).toBeVisible();

  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Thank you, Ada Cruz!", { exact: true })).toBeVisible();

  expect(keys).toHaveLength(3);
  expect(keys[0]).toBe(keys[1]);
  expect(keys[2]).not.toBe(keys[1]);
});

test("an ID typed during a scan is sent when the response arrives", async ({ page }) => {
  await activeStation(page);
  const bodies: { cardnumber: string; idempotency_key: string }[] = [];
  let releaseFirst: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => {
    releaseFirst = resolve;
  });
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postDataJSON() as {
      cardnumber: string;
      idempotency_key: string;
    };
    bodies.push(body);
    if (bodies.length === 1) {
      await gate;
      await route.fulfill({
        json: { result: "checked_in", patron_label: "Ada Cruz" },
      });
      return;
    }
    await route.fulfill({
      json: { result: "checked_out", patron_label: "Bea Santos" },
    });
  });

  await page.goto("/attendance/station");
  const field = page.getByLabel("ID number");
  await field.fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Checking your ID")).toBeVisible();
  await field.fill("S-200");
  releaseFirst?.();
  await expect(page.getByText("Thank you, Bea Santos!", { exact: true })).toBeVisible();
  await expect(page.getByText("Welcome, Ada Cruz!", { exact: true })).toHaveCount(0);
  expect(bodies.map((body) => body.cardnumber)).toEqual(["S-100", "S-200"]);
  expect(bodies[0]?.idempotency_key).not.toBe(bodies[1]?.idempotency_key);
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run from `apps/web`:

```powershell
npx playwright test tests/attendance-station.spec.ts
```

Expected: the active-station test FAIL because the old instruction is still on the page. The dead-session test can pass.

- [ ] **Step 3: Return the label from the kiosk client**

In `apps/web/lib/attendance/kiosk-api.ts`, add this type next to `ScanResult`:

```typescript
export type ScanOutcome = {
  result: ScanResult;
  patron_label?: string;
};
```

Change `submitKioskScan` so its return type is `Promise<ScanOutcome>` and the success return is:

```typescript
  return (await response.json()) as ScanOutcome;
```

Leave `KioskApiError` as a throw only after a response body. A failed `fetch` stays a plain throw.

- [ ] **Step 4: Replace the station copy, focus, and queue**

Edit the current `apps/web/components/attendance/station-screen.tsx`. Keep the header, keypad, footer, staff dialog, inactive page, and ID well classes. Apply the following changes.

Replace the copy constants and the stage types:

```typescript
const INSTRUCTION =
  "Tap your university ID. Hold your card flat on the reader below the screen. Your entry or exit is recorded automatically.";
const INACTIVE = "This station is not active. Please contact library staff.";
const HELP =
  "We couldn't record this scan. Please see the library staff at the help desk. They will sort it out with you.";
const LOGIN_DETAIL = "You have successfully logged in to the library.";
const LOGOUT_DETAIL = "Your library logout has been recorded successfully.";

type StationPhase = "loading" | "active" | "inactive" | "offline";
type StatusMessage = "Station online" | "Station offline";
type Stage =
  | { kind: "ready" }
  | { kind: "processing" }
  | {
      kind: "result";
      tone: "login" | "logout" | "help";
      headline: string;
      detail?: string;
      time: string;
    };

function greeting(prefix: "Welcome" | "Thank you", label: string | undefined): string {
  const name = label?.trim();
  return name ? `${prefix}, ${name}!` : `${prefix}!`;
}

function localStamp(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
```

Delete `scanResultMessage`, `UNABLE_ID`, and `UNABLE_RECORD`. Keep `manilaClock` until Task 3. `manilaTime` can be deleted once the stamp uses `localStamp`.

Add refs beside `scanKey`:

```typescript
  const fieldRef = useRef<HTMLInputElement>(null);
  const cardRef = useRef("");
  const inFlight = useRef(false);
  const sendScanRef = useRef<(value: string) => Promise<void>>(async () => {});

  function replaceCard(value: string) {
    cardRef.current = value;
    setCardnumber(value);
  }
```

Replace `showTransientStatus` with a function that only stores a result stage for 4 seconds:

```typescript
  const showResult = useCallback(
    (next: Extract<Stage, { kind: "result" }>) => {
      clearStatusTimer();
      setStage(next);
      statusTimer.current = setTimeout(() => {
        setStage({ kind: "ready" });
        statusTimer.current = null;
        fieldRef.current?.focus();
      }, 4000);
    },
    [clearStatusTimer],
  );
```

Focus the field whenever the station is active:

```typescript
  useEffect(() => {
    if (phase === "active") {
      fieldRef.current?.focus();
    }
  }, [phase, stage]);
```

Assign `sendScanRef.current` inside the component so a waiting ID can call it:

```typescript
  sendScanRef.current = async (raw: string) => {
    const value = raw.trim();
    if (!value || inFlight.current) {
      return;
    }
    inFlight.current = true;
    clearStatusTimer();
    replaceCard("");
    setStage({ kind: "processing" });
    if (scanKey.current === null) {
      scanKey.current = crypto.randomUUID();
    }
    const idempotencyKey = scanKey.current;
    try {
      const outcome = await submitKioskScan(value, idempotencyKey);
      scanKey.current = null;
      const waiting = cardRef.current.trim();
      if (waiting) {
        inFlight.current = false;
        await sendScanRef.current(waiting);
        return;
      }
      if (outcome.result === "checked_in") {
        showResult({
          kind: "result",
          tone: "login",
          headline: greeting("Welcome", outcome.patron_label),
          detail: LOGIN_DETAIL,
          time: localStamp(new Date()),
        });
      } else if (outcome.result === "checked_out") {
        showResult({
          kind: "result",
          tone: "logout",
          headline: greeting("Thank you", outcome.patron_label),
          detail: LOGOUT_DETAIL,
          time: localStamp(new Date()),
        });
      } else {
        showResult({
          kind: "result",
          tone: "help",
          headline: HELP,
          time: localStamp(new Date()),
        });
      }
    } catch (error) {
      if (error instanceof KioskApiError) {
        scanKey.current = null;
        const waiting = cardRef.current.trim();
        if (waiting) {
          inFlight.current = false;
          await sendScanRef.current(waiting);
          return;
        }
      }
      showResult({
        kind: "result",
        tone: "help",
        headline: HELP,
        time: localStamp(new Date()),
      });
    } finally {
      inFlight.current = false;
      fieldRef.current?.focus();
    }
  };

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    void sendScanRef.current(cardRef.current);
  }
```

A throw that is not `KioskApiError` keeps `scanKey`. A 200, 429, or 503 clears it before any waiting ID is sent, so the waiting ID receives a new key. Do not send the waiting ID after a throw.

Remove the paragraph `The number printed on your library card.` Leave the visible heading `ID number`.

Point the input and the keypad at `replaceCard`. Remove `disabled={submitting}` from the input and the keypad keys so characters can accumulate during a request. Delete the `submitting` state. Disable Submit only when `cardnumber.trim() === ""`. `inFlight` is what stops a second request. Leave the 60-second heartbeat effect, the staff dialog, and the inactive page unchanged.

```tsx
<Input
  ref={fieldRef}
  id="kiosk-cardnumber"
  value={cardnumber}
  onChange={(event) => replaceCard(event.target.value)}
  autoComplete="off"
  autoFocus
  placeholder="ID number"
  className="h-20 rounded-2xl border-maroon-700/15 bg-parchment text-center font-mono text-3xl tracking-wide text-ink placeholder:text-ink/40"
/>
```

Keypad `onClick` becomes:

```tsx
onClick={() =>
  replaceCard(
    key === "clear"
      ? ""
      : key === "back"
        ? cardRef.current.slice(0, -1)
        : (cardRef.current + key).slice(0, 64),
  )
}
```

Replace `StagePanel` so a login or logout result renders the stamp, the headline, and the detail. The stamp text stays `In` or `Out` and is `aria-hidden`. The headline is the `h1` with `role="status"`. A help result renders only `HELP` as that status. The ready branch still renders `INSTRUCTION` in the large display heading. The processing branch still says `Checking your ID`.

```tsx
function StagePanel({ stage, status }: { stage: Stage; status: StatusMessage }) {
  if (stage.kind === "processing") {
    return (
      <div className="flex flex-col items-center gap-6 px-6 py-10 text-center">
        <div
          className="size-[4.5rem] animate-spin rounded-full border-[7px] border-parchment border-t-maroon-700"
          aria-hidden="true"
        />
        <p className="font-display text-3xl font-semibold md:text-4xl">Checking your ID</p>
      </div>
    );
  }

  if (stage.kind === "result" && stage.tone !== "help") {
    const leaving = stage.tone === "logout";
    return (
      <div className="flex flex-col items-center gap-6 px-6 py-10 text-center">
        <div
          className={`kiosk-stamp inline-flex -rotate-3 flex-col items-center gap-1 rounded-2xl border-4 px-8 py-4 font-mono tracking-[0.14em] uppercase shadow-[0_0_0_3px_white,0_0_0_5px_currentColor] ${
            leaving ? "text-maroon-950" : "text-maroon-700"
          }`}
          aria-hidden="true"
        >
          <span className="text-sm font-semibold">{leaving ? "Out" : "In"}</span>
          <span className="text-5xl font-semibold tracking-normal normal-case">{stage.time}</span>
        </div>
        <h1 className="font-display text-4xl font-semibold md:text-6xl" role="status">
          {stage.headline}
        </h1>
        <p className="max-w-md text-lg text-ink/60 md:text-xl">{stage.detail}</p>
        <div className="kiosk-bar absolute bottom-0 left-0 h-1.5 w-full origin-left bg-maroon-700" />
      </div>
    );
  }

  if (stage.kind === "result") {
    return (
      <div className="flex flex-col items-center gap-5 px-6 py-10 text-center">
        <WarningMark />
        <h1 className="font-display text-3xl font-semibold text-balance md:text-5xl" role="status">
          {stage.headline}
        </h1>
        <div className="kiosk-bar absolute bottom-0 left-0 h-1.5 w-full origin-left bg-gold-400" />
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-5 px-6 py-10 text-center">
      <CardMark />
      <h1 className="font-display text-4xl font-semibold tracking-tight text-balance md:text-6xl">
        {INSTRUCTION}
      </h1>
      <p className="max-w-md text-lg text-ink/60 md:text-xl" role="status">
        {status}
      </p>
    </div>
  );
}
```

Keep the footer dot tied to `status === "Station online"`. Do not write the greeting into `status`.

`apps/web/components/ui/input.tsx` spreads its props onto the Base UI input, and React 19 includes `ref` in those props. Pass `ref={fieldRef}` on `Input`. If that ref stays null in the browser, assign `fieldRef.current = document.getElementById("kiosk-cardnumber")` after the active station renders and focus that element. Do not add a second input.

- [ ] **Step 5: Run the tests to verify they pass**

Run from `apps/web`:

```powershell
npx playwright test tests/attendance-station.spec.ts
```

Expected: 7 passed.

- [ ] **Step 6: Commit**

From the repo root. Include `globals.css` because the station uses the kiosk keyframes that are still uncommitted.

```powershell
$msg = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($msg, "Show login and logout greetings on the attendance station.`n")
git add -- apps/web/lib/attendance/kiosk-api.ts apps/web/components/attendance/station-screen.tsx apps/web/app/globals.css apps/web/tests/attendance-station.spec.ts
git commit -F $msg -- apps/web/lib/attendance/kiosk-api.ts apps/web/components/attendance/station-screen.tsx apps/web/app/globals.css apps/web/tests/attendance-station.spec.ts
Remove-Item -Force $msg
git log -1 --format=%B
```

Expected subject: `Show login and logout greetings on the attendance station.` Strip a Cursor co-author trailer if one was appended. Do not amend.

---

### Task 3: Use the university seal and a local seconds clock

**Files:**
- Modify: `apps/web/components/attendance/station-screen.tsx`
- Test: `apps/web/tests/attendance-station.spec.ts`

**Interfaces:**
- Consumes: the station from Task 2, `USANT_LOGO_URL` from `apps/web/lib/marketing/constants.ts`, and `next/image`. `www.usant.edu.ph/images/**` is already allowed in `apps/web/next.config.ts`.
- Produces: a full-viewport station whose header image is the homepage seal and whose clock is device-local `HH:MM:SS`.

- [ ] **Step 1: Write the failing browser tests**

Append these tests to `apps/web/tests/attendance-station.spec.ts`. `activeStation` is already in that file.

```typescript
test("the clock shows local hours, minutes, and seconds", async ({ page }) => {
  await activeStation(page);
  await page.goto("/attendance/station");
  const clock = page.getByTestId("station-clock");
  await expect(clock).toHaveText(/^\d{2}:\d{2}:\d{2}$/);
  const first = (await clock.textContent()) ?? "";
  await expect(clock).not.toHaveText(first, { timeout: 2500 });
});

test("the header uses the university seal on a cream full-screen page", async ({
  page,
}) => {
  await activeStation(page);
  await page.goto("/attendance/station");
  const seal = page.getByRole("img", {
    name: "Official seal of the University of Saint Anthony",
  });
  await expect(seal).toBeVisible();
  await expect(seal).toHaveAttribute("src", /usant_logo_new\.png/);
  const station = page.getByTestId("attendance-station");
  await expect(station).toHaveCSS("background-color", "rgb(250, 247, 241)");
  const box = await station.boundingBox();
  const viewport = page.viewportSize();
  expect(box).not.toBeNull();
  expect(viewport).not.toBeNull();
  expect(box?.height ?? 0).toBeGreaterThanOrEqual((viewport?.height ?? 0) - 1);
  await expect(page.getByRole("navigation", { name: "Staff" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open menu" })).toHaveCount(0);
});
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run from `apps/web`:

```powershell
npx playwright test tests/attendance-station.spec.ts --grep "clock shows|university seal"
```

Expected: both FAIL. The clock test fails because the current text has no seconds. The seal test fails because the header is still the book mark.

- [ ] **Step 3: Replace the clock, the mark, and the width cap**

In `station-screen.tsx`:

```typescript
import Image from "next/image";

import { USANT_LOGO_URL } from "@/lib/marketing/constants";
```

Replace `manilaClock` with:

```typescript
function localClock(date: Date): { time: string; day: string } {
  const pad = (value: number) => String(value).padStart(2, "0");
  const time = `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  const day = new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  }).format(date);
  return { time, day };
}
```

Change the clock effect from `manilaClock` and `15_000` to `localClock` and `1_000`.

On the station root, remove `mx-auto` and `max-w-[1400px]`. Add the test id and full width:

```tsx
<div
  data-testid="attendance-station"
  className="flex min-h-screen w-full flex-col gap-4 bg-cream px-4 py-4 text-ink"
>
```

Replace the book-mark span with:

```tsx
<Image
  src={USANT_LOGO_URL}
  alt="Official seal of the University of Saint Anthony"
  width={44}
  height={44}
  className="size-11 shrink-0 object-contain"
  priority
/>
```

Delete `BookMark` if nothing else references it.

Give the time node the test id and a seconds placeholder:

```tsx
<div
  data-testid="station-clock"
  className="font-mono text-2xl leading-tight font-semibold"
>
  {clock?.time ?? "--:--:--"}
</div>
```

Leave the date line under the clock. Leave staff history and export formatting on `Asia/Manila`.

- [ ] **Step 4: Run the station tests to verify they pass**

Run from `apps/web`:

```powershell
npx playwright test tests/attendance-station.spec.ts
```

Expected: 9 passed.

- [ ] **Step 5: Commit**

From the repo root:

```powershell
$msg = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($msg, "Use the university seal and a local seconds clock on the station.`n")
git add -- apps/web/components/attendance/station-screen.tsx apps/web/tests/attendance-station.spec.ts
git commit -F $msg -- apps/web/components/attendance/station-screen.tsx apps/web/tests/attendance-station.spec.ts
Remove-Item -Force $msg
git log -1 --format=%B
```

Expected subject: `Use the university seal and a local seconds clock on the station.` Strip a Cursor co-author trailer if one was appended. Do not amend.
