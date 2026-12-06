# Koha login role grant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Koha login that finds no Library Hub role assigns Student or Library Administrator so the account does not land on the welcome page.

**Architecture:** `login` in `apps/api/app/services/auth.py` already creates the Library Hub user and, only on that first insert, assigns Student when `category_id` is listed in `KOHA_STUDENT_CATEGORIES`. Move that decision to a helper that runs for every successful login, including an account that already exists, and only when `user_role_assignments` has zero rows. A listed student category still gets Student. Every other category, including `ADMIN` and a blank category, gets Library Administrator with a null department. An existing assignment is left alone. `landingPath` already sends `dashboard.view` to `/dashboard` and an empty permission list to `/welcome`, so the web change is a regression test only.

**Tech Stack:** FastAPI, SQLAlchemy, pytest, Next.js landing helper, `node --test`.

## Global Constraints

- `KOHA_STUDENT_CATEGORIES` stays a comma-separated list of Koha `category_id` values, trimmed, case-sensitive, and empty by default.
- A listed category assigns the existing Student role. Every other `category_id`, including `ADMIN` and a missing or blank value, assigns Library Administrator.
- Both assignments use `department_id` null and `assigned_by` null. Do not create a department. Do not assign Super Administrator.
- Run the grant only when that user has zero `user_role_assignments` rows. A Librarian, Student, or Super Administrator already saved stays that role.
- Do not change `role_permissions`. Student keeps `catalog.view` and `student.view`. `test_student_category_grants_student_view_only` must keep asserting `set(body["permissions"]) == {"catalog.view", "student.view"}`.
- Do not change `landingPath` or the welcome sentence. A permission list that includes `dashboard.view` already returns `/dashboard`. A list of only `student.view` already returns `/student`. The stored Student role also has `catalog.view`, so a real student login’s first staff nav match is `/catalog`. Do not remove `catalog.view` to force `/student`.
- Route permission checks, CSRF, and the Staff & Roles super-administrator requirement stay as they are.
- Koha remains REST-only. No MariaDB access.

---

### Task 1: Grant a role when the login has none

**Files:**
- Modify: `apps/api/app/services/auth.py` (helper next to `_student_categories`, call site in `login` around the current student-only block)
- Modify: `apps/api/tests/api/test_koha_login.py` (replace `test_faculty_category_grants_no_permissions`, add the tests below)
- Modify: `docs/superpowers/specs/2026-12-06-koha-patron-auth-design.md` (replace the two sentences this spec supersedes)
- Test: `apps/api/tests/api/test_koha_login.py`

**Interfaces:**
- Consumes: `_student_categories(raw: str) -> set[str]`, `get_settings().koha_student_categories`, `Role`, `UserRoleAssignment`, patron dict field `category_id`.
- Produces: `_grant_role_if_missing(db: Session, user: AppUser, category_id: str) -> None`. Later tasks do not call it. Login calls it once after the new-or-existing user branch and before `_user_assignments`.

- [ ] **Step 1: Write the failing tests**

Replace `test_faculty_category_grants_no_permissions` in `apps/api/tests/api/test_koha_login.py` with the five tests below. Leave `test_student_category_grants_student_view_only` and `test_librarian_does_not_gain_student_view_from_category` unchanged.

```python
def _role_name(body: dict) -> str:
    return body["assignments"][0]["role"]["name"]


def test_admin_category_grants_library_administrator(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "ADMIN"
    koha_fake.patron["patron_id"] = 11
    koha_fake.patron["userid"] = "bernard"
    response = login(auth_client, "bernard")
    assert response.status_code == 200
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    assert body["assignments"][0]["department_id"] is None
    assert "dashboard.view" in body["permissions"]
    assert "student.view" not in body["permissions"]
    assert body["can_select_all_departments"] is True


def test_other_category_grants_library_administrator(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "FAC"
    koha_fake.patron["patron_id"] = 10
    koha_fake.patron["userid"] = "fac10"
    response = login(auth_client, "fac10")
    assert response.status_code == 200
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    assert "dashboard.view" in body["permissions"]
    assert "student.view" not in body["permissions"]


def test_blank_category_grants_library_administrator(auth_client, db, koha_fake, monkeypatch):
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = ""
    koha_fake.patron["patron_id"] = 12
    koha_fake.patron["userid"] = "blank12"
    response = login(auth_client, "blank12")
    assert response.status_code == 200
    assert _role_name(response.json()) == "Library Administrator"


def test_existing_user_without_role_receives_library_administrator(
    auth_client, db, koha_fake, monkeypatch
):
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST")
    get_settings.cache_clear()
    user = AppUser(
        username="bernard",
        email="bernard@usant.edu.ph",
        display_name="Bernard",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider="koha",
            provider_subject="13",
            koha_borrowernumber="13",
        )
    )
    db.commit()
    koha_fake.patron["category_id"] = "ADMIN"
    koha_fake.patron["patron_id"] = 13
    koha_fake.patron["userid"] = "bernard"
    response = login(auth_client, "bernard")
    assert response.status_code == 200
    body = response.json()
    assert _role_name(body) == "Library Administrator"
    assert body["assignments"][0]["department_id"] is None
    assignment = db.query(UserRoleAssignment).filter_by(user_id=user.id).one()
    assert assignment.department_id is None
    assert assignment.assigned_by is None


def test_empty_student_categories_grant_admin_category(
    auth_client, db, koha_fake, monkeypatch
):
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    get_settings.cache_clear()
    koha_fake.patron["category_id"] = "ADMIN"
    koha_fake.patron["patron_id"] = 14
    koha_fake.patron["userid"] = "admin14"
    response = login(auth_client, "admin14")
    assert response.status_code == 200
    assert _role_name(response.json()) == "Library Administrator"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run from `apps/api`:

```powershell
python -m pytest tests/api/test_koha_login.py::test_admin_category_grants_library_administrator tests/api/test_koha_login.py::test_other_category_grants_library_administrator tests/api/test_koha_login.py::test_blank_category_grants_library_administrator tests/api/test_koha_login.py::test_existing_user_without_role_receives_library_administrator tests/api/test_koha_login.py::test_empty_student_categories_grant_admin_category -v
```

Expected: FAIL. New patrons other than a student category still return `permissions == []` and `assignments == []`. The existing patron with no role also returns no assignment. `test_admin_category_grants_library_administrator` fails on `_role_name` with an index error because `assignments` is empty.

- [ ] **Step 3: Grant the missing role**

Add this helper in `apps/api/app/services/auth.py` immediately after `_student_categories`:

```python
def _grant_role_if_missing(db: Session, user: AppUser, category_id: str) -> None:
    has_roles = (
        db.query(UserRoleAssignment).filter_by(user_id=user.id).count() > 0
    )
    if has_roles:
        return
    role_name = (
        "Student"
        if category_id in _student_categories(get_settings().koha_student_categories)
        else "Library Administrator"
    )
    role = db.query(Role).filter_by(name=role_name).one()
    db.add(
        UserRoleAssignment(
            user_id=user.id,
            role_id=role.id,
            department_id=None,
            assigned_by=None,
        )
    )
```

In `login`, delete the block that currently sits only inside the new-user branch:

```python
        has_roles = (
            db.query(UserRoleAssignment).filter_by(user_id=user.id).count() > 0
        )
        category_id = str(patron.get("category_id") or "")
        if not has_roles and category_id in _student_categories(
            get_settings().koha_student_categories
        ):
            student_role = db.query(Role).filter_by(name="Student").one()
            db.add(
                UserRoleAssignment(
                    user_id=user.id,
                    role_id=student_role.id,
                    department_id=None,
                )
            )
```

After the `if identity is not None` / `else` branches finish, and before `assignments = _user_assignments(...)`, call the helper for both new and existing users:

```python
    category_id = str(patron.get("category_id") or "").strip()
    _grant_role_if_missing(db, user, category_id)

    assignments = _user_assignments(db, user.id)
```

- [ ] **Step 4: Run the login tests**

Run from `apps/api`:

```powershell
python -m pytest tests/api/test_koha_login.py -v
```

Expected: PASS, including the four new tests, `test_student_category_grants_student_view_only`, and `test_librarian_does_not_gain_student_view_from_category`.

- [ ] **Step 5: Replace the superseded sentences**

In `docs/superpowers/specs/2026-12-06-koha-patron-auth-design.md`, replace:

`A Koha login does not grant librarian or administrator access.`

with:

`A Koha login with no Library Hub role yet receives Student or Library Administrator, as specified in docs/superpowers/specs/2026-12-06-koha-login-role-grant-design.md.`

Replace the paragraph that begins `When the user has no role assignment, and the patron’s category_id is listed in KOHA_STUDENT_CATEGORIES` with:

`When the user has no role assignment, login assigns one role as specified in docs/superpowers/specs/2026-12-06-koha-login-role-grant-design.md. A user who already has a role assignment is unchanged.`

- [ ] **Step 6: Commit**

```powershell
git add apps/api/app/services/auth.py apps/api/tests/api/test_koha_login.py docs/superpowers/specs/2026-12-06-koha-patron-auth-design.md
git commit -m "Grant Library Administrator when a Koha login has no role."
```

Follow the repo rule that strips a Cursor co-author trailer after the commit. Do not use `--no-verify`.

---

### Task 2: Lock dashboard landing for a library administrator

**Files:**
- Create: `apps/web/lib/auth/landing.test.ts`
- Modify: `apps/web/package.json` (append `lib/auth/*.test.ts` to the `test` script)
- Test: `apps/web/lib/auth/landing.test.ts`

**Interfaces:**
- Consumes: `landingPath(permissions: string[], next: string | null): string` from `apps/web/lib/auth/landing.ts`.
- Produces: no new production export. `landing.ts` stays unchanged.

- [ ] **Step 1: Write the landing test**

Create `apps/web/lib/auth/landing.test.ts`:

```ts
import assert from "node:assert/strict";
import test from "node:test";

import { landingPath } from "./landing.ts";

test("library administrator permissions land on the dashboard", () => {
  const path = landingPath(
    ["catalog.view", "dashboard.view", "staff.view"],
    null,
  );
  assert.equal(path, "/dashboard");
});
```

In `apps/web/package.json`, change the `test` script from:

```json
"test": "node --test lib/catalog/*.test.ts lib/patrons/*.test.ts lib/circulation/*.test.ts lib/attendance/*.test.ts lib/inventory/*.test.ts"
```

to:

```json
"test": "node --test lib/catalog/*.test.ts lib/patrons/*.test.ts lib/circulation/*.test.ts lib/attendance/*.test.ts lib/inventory/*.test.ts lib/auth/*.test.ts"
```

- [ ] **Step 2: Run the test**

Run from `apps/web`:

```powershell
node --import ./register-test-alias.mjs --test lib/auth/landing.test.ts
```

Expected: PASS. `landingPath` already returns the first `STAFF_NAV` href whose permission is present, and Dashboard is first. Do not edit `landing.ts` or `nav.ts`. Plain `node --test` cannot resolve the `@/` import, so the test script loads `register-test-alias.mjs` first. `npm test` uses that same import.

- [ ] **Step 3: Commit**

```powershell
git add apps/web/lib/auth/landing.test.ts apps/web/package.json
git commit -m "Lock dashboard landing for library administrator permissions."
```

Follow the repo rule that strips a Cursor co-author trailer after the commit. Do not use `--no-verify`.
