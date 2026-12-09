# Koha Patron Authentication Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sign people in with a Koha patron userid or card number and the Koha password, keep that session until they log out or the account is blocked, and let a super administrator assign one role.

**Architecture:** The existing staff Koha client validates the password, then loads one patron by exact `userid` or `cardnumber`. Library Hub links `auth_identities.provider = koha` to that `patron_id` and opens the current cookie session. `load_session` no longer applies the 30-minute idle cutoff. It renews a 400-day cookie and rechecks Koha when the last check is older than 15 minutes. Other modules keep their sessions through a test helper that inserts the session row, because `POST /auth/login` no longer accepts a Library Hub password.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL schema `libraryhub`, pytest, httpx MockTransport, Next.js 16, React 19, Playwright.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-06-koha-patron-auth-design.md`. It replaces the local-password, 12-hour, and 30-minute-idle rules in `docs/superpowers/specs/2026-11-16-staff-shell-session-design.md`.
- Implement on branch `feat/koha-patron-auth`, created from `dev` before Task 1.
- Browser posts `{ "username", "password" }` to `POST /api/v1/auth/login`. `username` is the Koha userid or card number.
- Invalid credentials message, exact: `Those credentials are not valid.`
- Blocked account message, exact: `This library account cannot sign in. Ask the library for help.`
- Rate limit message, exact: `Sign-in is temporarily paused. Try again later.`
- Unavailable message, exact: `The sign-in service is unavailable.`
- Own-role message, exact: `You cannot change your own role.`
- Welcome sentence, exact: `You are signed in. A librarian still needs to assign your access.`
- Staff gate sentence, exact: `Only a super administrator can assign roles.`
- Login copy, exact: eyebrow `Koha sign-in`, title `Welcome back`, line `Use your Koha username or card number and password.`, labels `Username or card number` and `Password`, submit `Sign in`.
- `SESSION_MAX_AGE_SECONDS` is `400 * 24 * 60 * 60`. `PATRON_RECHECK_SECONDS` is `15 * 60`.
- Do not store the password, the password grant token, or either value in logs, audit `details`, PostgreSQL, or browser storage.
- Do not query Koha MariaDB and do not read password hashes.
- Do not add OIDC, password reset, MFA, invitations, profile settings, or a suspend control.
- Do not drop `idle_expires_at`. Write it equal to `expires_at`.
- The kiosk device cookie stays on `attendance_kiosk_session_hours` (14).
- `KOHA_STUDENT_CATEGORIES` is a comma-separated list of category ids. Empty means no automatic Student role. It never assigns another role.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. If `git log -1 --format=%B` shows that trailer, remove it with the `commit-tree` procedure in `.cursor/rules/strip-cursor-coauthor.mdc`. Do not amend. Do not use `--no-verify`.

## File structure

- `apps/api/alembic/versions/20261206_0009_koha_patron_auth.py` — merges the two Alembic heads and adds `patron_checked_at` plus the identity unique constraint.
- `apps/api/app/models/identity.py` — `UserSession.patron_checked_at`.
- `apps/api/app/core/config.py` — `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID`, `KOHA_STUDENT_CATEGORIES`.
- `apps/api/app/integrations/koha/client.py` — password validation and password grant, status codes only.
- `apps/api/app/integrations/koha/authentication.py` — one patron, block reason, `authenticate_patron`.
- `apps/api/app/services/auth.py` — Koha login, 400-day session, no idle cutoff, patron recheck.
- `apps/api/app/services/staff_roles.py` — list users and replace one role.
- `apps/api/app/api/routes/auth.py` — 503 mapping stays on `AuthError`; logout clears the renew flag.
- `apps/api/app/api/routes/staff.py` — `GET /staff/users`, `PUT /staff/users/{id}/role`.
- `apps/api/app/main.py` — cookie renewal middleware and the staff router.
- `apps/api/app/scripts/seed.py` — patron id link, no password.
- `apps/api/app/services/attendance_kiosk.py` — unlock uses `authenticate_patron`.
- `apps/api/tests/api/test_auth.py` — Koha login coverage and `establish_session`.
- `apps/web/components/auth/login-form.tsx` — Koha form.
- `apps/web/lib/auth/landing.ts` — post-login path.
- `apps/web/app/(app)/welcome/page.tsx` — signed-in account with no module.
- `apps/web/components/staff/role-assignment.tsx` and `apps/web/app/(app)/staff/page.tsx` — one-role assignment.
- `docs/koha-integration.md` and `.env.example` — the new settings and the Koha password call.

Run API tests from `apps/api`. Run Playwright from `apps/web`.

---

### Task 1: Schema and settings

**Files:**
- Create: `apps/api/alembic/versions/20261206_0009_koha_patron_auth.py`
- Modify: `apps/api/app/models/identity.py`
- Modify: `apps/api/app/core/config.py`
- Modify: `.env.example`
- Test: `apps/api/tests/unit/test_koha_auth_settings.py`

**Interfaces:**
- Consumes: Alembic heads `20261124_0007` and `20261128_0008`.
- Produces: `UserSession.patron_checked_at: datetime | None`. `Settings.bootstrap_koha_patron_id: str` from `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID`, default `""`. `Settings.koha_student_categories: str` from `KOHA_STUDENT_CATEGORIES`, default `""`.

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/unit/test_koha_auth_settings.py`:

```python
from app.core.config import Settings
from app.models.identity import UserSession


def test_koha_auth_settings_default_blank(monkeypatch):
    monkeypatch.delenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", raising=False)
    monkeypatch.delenv("KOHA_STUDENT_CATEGORIES", raising=False)
    settings = Settings(_env_file=None)
    assert settings.bootstrap_koha_patron_id == ""
    assert settings.koha_student_categories == ""


def test_koha_auth_settings_read_the_environment(monkeypatch):
    monkeypatch.setenv("LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID", "42")
    monkeypatch.setenv("KOHA_STUDENT_CATEGORIES", "ST, GS")
    settings = Settings(_env_file=None)
    assert settings.bootstrap_koha_patron_id == "42"
    assert settings.koha_student_categories == "ST, GS"


def test_user_session_has_patron_checked_at():
    assert "patron_checked_at" in UserSession.__table__.columns
```

- [ ] **Step 2: Run the test**

Run from `apps/api`: `pytest tests/unit/test_koha_auth_settings.py -v`

Expected: FAIL. `Settings` has no `bootstrap_koha_patron_id`. `patron_checked_at` is missing.

- [ ] **Step 3: Add the column, the constraint, and the settings**

In `UserSession`, after `last_seen_at`:

```python
patron_checked_at: Mapped[datetime | None] = mapped_column(
    DateTime(timezone=True),
    nullable=True,
)
```

In `Settings`, after `koha_api_timeout`:

```python
bootstrap_koha_patron_id: str = Field(
    default="",
    validation_alias="LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID",
)
koha_student_categories: str = Field(
    default="",
    validation_alias="KOHA_STUDENT_CATEGORIES",
)
```

Create the revision. `down_revision` is the tuple of both current heads. `upgrade` adds the nullable timestamp and the unique constraint. `downgrade` drops the constraint first, then the column.

```python
"""Koha patron auth session check and identity uniqueness.

Revision ID: 20261206_0009
Revises: 20261124_0007, 20261128_0008
Create Date: 2026-12-06
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261206_0009"
down_revision: Union[str, Sequence[str], None] = ("20261124_0007", "20261128_0008")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "libraryhub"


def upgrade() -> None:
    op.add_column(
        "user_sessions",
        sa.Column("patron_checked_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_auth_identities_provider_subject",
        "auth_identities",
        ["provider", "provider_subject"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_auth_identities_provider_subject",
        "auth_identities",
        schema=SCHEMA,
        type_="unique",
    )
    op.drop_column("user_sessions", "patron_checked_at", schema=SCHEMA)
```

In `.env.example`, under the bootstrap comment, add:

```text
# Koha patron id for the seeded super administrator. Sign-in does not use LIBRARYHUB_BOOTSTRAP_PASSWORD.
LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID=
# Comma-separated Koha category ids that receive the Student role when the user has no role yet.
KOHA_STUDENT_CATEGORIES=
```

Leave `LIBRARYHUB_BOOTSTRAP_PASSWORD=` in the file.

- [ ] **Step 4: Run the test**

Run: `pytest tests/unit/test_koha_auth_settings.py -v`

Expected: PASS. Then run `alembic upgrade head` from `apps/api` against the local database. Expected: one head, revision `20261206_0009`.

- [ ] **Step 5: Commit**

Subject: `Add the Koha patron auth session column and settings.`

---

### Task 2: Give other modules a session that does not call login

**Files:**
- Modify: `apps/api/tests/api/test_auth.py`
- Modify: `apps/api/tests/api/test_catalog_http.py`
- Modify: `apps/api/tests/api/test_patrons_http.py`
- Modify: `apps/api/tests/api/test_circulation_http.py`
- Modify: `apps/api/tests/api/test_inventory_http.py`
- Modify: `apps/api/tests/api/test_attendance_http.py`
- Modify: `apps/api/tests/api/test_saved_searches.py` only if it posts `/auth/login`

**Interfaces:**
- Consumes: `add_user` in `tests/api/test_auth.py`. `_user_assignments` and `_initial_active_department_id` in `app.services.auth`.
- Produces: `establish_session(client, db, username: str) -> None`. It inserts one unrevoked `UserSession` for that username, sets `libraryhub_session` and `libraryhub_csrf` on the test client, and does not call Koha.

- [ ] **Step 1: Add the helper and switch the module tests**

Add this import block and function to `apps/api/tests/api/test_auth.py`:

```python
from datetime import UTC, datetime, timedelta

from sqlalchemy import func

from app.services.auth import _initial_active_department_id, _user_assignments
from app.services.tokens import hash_secret, new_secret


def establish_session(client, db, username: str) -> None:
    user = db.query(AppUser).filter(func.lower(AppUser.username) == username.lower()).one()
    assignments = _user_assignments(db, user.id)
    now = datetime.now(UTC)
    raw_token = new_secret()
    raw_csrf = new_secret()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_secret(raw_token),
            csrf_token_hash=hash_secret(raw_csrf),
            active_department_id=_initial_active_department_id(db, assignments),
            expires_at=now + timedelta(days=400),
            idle_expires_at=now + timedelta(days=400),
            last_seen_at=now,
            patron_checked_at=now,
        )
    )
    db.commit()
    client.cookies.set("libraryhub_session", raw_token)
    client.cookies.set("libraryhub_csrf", raw_csrf)
```

Replace each module `_login` with:

```python
from tests.api.test_auth import add_user, csrf_headers, establish_session


def _login(client, db, username: str) -> None:
    establish_session(client, db, username)
```

Update every call from `_login(client, username)` to `_login(client, db, username)`. In `test_attendance_http.py`, replace `_login_librarian`'s `POST /auth/login` with `establish_session(auth_client, db, "ada")`, and replace the three direct `POST /auth/login` calls in `test_correction_without_a_reason_returns_422`, `test_missing_attendance_permission_is_audited`, and `test_duplicate_device_code_returns_409` with `establish_session(auth_client, db, "<that username>")`. Keep the cookie assertions in the permission-denied test: read `libraryhub_session` and `libraryhub_csrf` after `establish_session`.

Do not change `test_auth.py` login calls in this task. Those still use the local password until Task 5.

- [ ] **Step 2: Run the module HTTP tests**

Run from `apps/api`:

```text
pytest tests/api/test_catalog_http.py tests/api/test_patrons_http.py tests/api/test_circulation_http.py tests/api/test_inventory_http.py tests/api/test_attendance_http.py tests/api/test_saved_searches.py -q
```

Expected: PASS. The local login route still exists, and these tests no longer call it.

- [ ] **Step 3: Commit**

Subject: `Open test sessions without the login route.`

---

### Task 3: Koha password check and one exact patron

**Files:**
- Modify: `apps/api/app/integrations/koha/client.py`
- Modify: `apps/api/app/integrations/koha/authentication.py`
- Test: `apps/api/tests/unit/test_koha_patron_auth.py`

**Interfaces:**
- Consumes: `KohaClient._send`, `KohaClient._bearer`, `KohaClient.search_patrons`, `api_root`.
- Produces:
  - `KohaClient.validate_patron_password(self, identifier: str, password: str) -> str` returns `valid`, `invalid`, or `route_unavailable`. Connection and timeout errors propagate.
  - `KohaClient.password_grant(self, identifier: str, password: str) -> str` returns `valid` or `invalid`. A 200 body is discarded.
  - `PatronAuthError(reason: str)` with reason `invalid_password`, `unknown_patron`, `ambiguous_patron`, `expired`, `restricted`, or `unavailable`.
  - `authenticate_patron(client, identifier: str, password: str, today: date) -> dict` returns the one patron dict.

- [ ] **Step 1: Write the failing tests**

Create `apps/api/tests/unit/test_koha_patron_auth.py`. Use `httpx.MockTransport` and `Settings` the same way `tests/unit/test_koha_client.py` builds a `KohaClient`. Cover:

- `POST /auth/password/validation` 204, then one `userid` row, returns that patron and does not call the password grant.
- Validation 400 returns no patron and raises `PatronAuthError("invalid_password")`.
- Validation 404, then password-grant 200, then one `cardnumber` row, returns that patron. The test reads the grant response and asserts the token string is not stored on the client (`client._token` stays the staff token, not the grant token).
- Two different `patron_id` values across the userid and cardnumber queries raise `ambiguous_patron`.
- `expiry_date` before `today` raises `expired`. `debarred` equal to `today` raises `restricted`.
- A transport timeout raises `PatronAuthError("unavailable")`.

Use patron JSON:

```python
PATRON = {
    "patron_id": 8,
    "userid": "ada",
    "cardnumber": "S-100",
    "firstname": "Ada",
    "surname": "Cruz",
    "preferred_name": "",
    "email": "ada@usant.edu.ph",
    "category_id": "ST",
    "expiry_date": "2099-01-01",
    "debarred": None,
}
```

`today` in the tests is `date(2026, 12, 6)`.

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_koha_patron_auth.py -v`

Expected: FAIL. `validate_patron_password` is missing.

- [ ] **Step 3: Implement the client methods and the orchestrator**

Add the two methods on `KohaClient`. Use `_send` directly. Do not use `post_json`, because that turns 400 and 404 into exceptions before the status can be classified. Do not log the request body. The existing `_log` line, path plus status, stays.

```python
def validate_patron_password(self, identifier: str, password: str) -> str:
    with self._http() as client:
        token = self._bearer(client)
        response = self._send(
            client,
            "POST",
            f"{api_root(self._settings.koha_base_url)}/auth/password/validation",
            "/auth/password/validation",
            content=json.dumps({"username": identifier, "password": password}),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
    if response.status_code == 204:
        return "valid"
    if response.status_code in (400, 401):
        return "invalid"
    if response.status_code in (403, 404):
        return "route_unavailable"
    if response.status_code >= 500:
        raise KohaConnectionError
    return "invalid"


def password_grant(self, identifier: str, password: str) -> str:
    with self._http() as client:
        response = self._send(
            client,
            "POST",
            f"{api_root(self._settings.koha_base_url)}/oauth/token",
            "/oauth/token",
            data={
                "grant_type": "password",
                "username": identifier,
                "password": password,
                "client_id": self._settings.koha_client_id,
                "client_secret": self._settings.koha_client_secret,
            },
        )
    if response.status_code == 200:
        return "valid"
    if response.status_code >= 500:
        raise KohaConnectionError
    return "invalid"
```

Replace the stub in `authentication.py`:

```python
import json
from datetime import date

from app.integrations.koha.exceptions import KohaConnectionError, KohaError, KohaTimeoutError


class PatronAuthError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _rows(client, field: str, identifier: str) -> list[dict]:
    return client.search_patrons({"q": json.dumps({field: identifier}), "_per_page": 2})


def block_reason(patron: dict, today: date) -> str | None:
    expiry = patron.get("expiry_date")
    if isinstance(expiry, str) and expiry < today.isoformat():
        return "expired"
    debarred = patron.get("debarred")
    if isinstance(debarred, str) and debarred >= today.isoformat():
        return "restricted"
    return None


def _one_patron(client, identifier: str) -> dict:
    by_user = _rows(client, "userid", identifier)
    by_card = _rows(client, "cardnumber", identifier)
    if len(by_user) > 1 or len(by_card) > 1:
        raise PatronAuthError("ambiguous_patron")
    ids = {row.get("patron_id") for row in by_user + by_card}
    ids.discard(None)
    if len(ids) != 1:
        raise PatronAuthError("ambiguous_patron" if ids else "unknown_patron")
    chosen = by_user[0] if by_user else by_card[0]
    if not isinstance(chosen, dict):
        raise PatronAuthError("unknown_patron")
    return chosen


def authenticate_patron(client, identifier: str, password: str, today: date) -> dict:
    trimmed = identifier.strip()
    try:
        outcome = client.validate_patron_password(trimmed, password)
        if outcome == "route_unavailable":
            outcome = client.password_grant(trimmed, password)
    except (KohaConnectionError, KohaTimeoutError, KohaError):
        raise PatronAuthError("unavailable") from None
    if outcome != "valid":
        raise PatronAuthError("invalid_password")
    patron = _one_patron(client, trimmed)
    reason = block_reason(patron, today)
    if reason is not None:
        raise PatronAuthError(reason)
    return patron
```

- [ ] **Step 4: Run the test**

Run: `pytest tests/unit/test_koha_patron_auth.py tests/unit/test_koha_client.py -q`

Expected: PASS. Existing client tests still pass.

- [ ] **Step 5: Commit**

Subject: `Validate a Koha patron password without storing it.`

---

### Task 4: Sign in with the Koha patron and map the Library Hub user

**Files:**
- Modify: `apps/api/app/services/auth.py`
- Modify: `apps/api/app/api/routes/auth.py`
- Modify: `apps/api/tests/api/test_auth.py`
- Test: `apps/api/tests/api/test_koha_login.py`

**Interfaces:**
- Consumes: `authenticate_patron`, `PatronAuthError`, `Settings.koha_student_categories`, `AuthIdentity`, `AppUser`, `UserRoleAssignment`, `Role`.
- Produces: `login(db, username, password, ip_address, koha_client, today) -> tuple[CurrentUserOut, str, str]`. The route builds `KohaClient(get_settings())` and `today` in `Asia/Manila`, and passes both in. A stored `user_credentials` row does not authenticate.

- [ ] **Step 1: Write the failing API tests**

Create `apps/api/tests/api/test_koha_login.py`. Monkeypatch `app.api.routes.auth.KohaClient` with a fake whose `validate_patron_password`, `password_grant`, and `search_patrons` match Task 3. Set `get_settings.cache_clear()` after env changes.

Assert all of these:

- Password `koha-secret` and one patron `patron_id` 8 creates one user, one `provider=koha` identity with `provider_subject == "8"` and `koha_borrowernumber == "8"`, and no `UserCredential`. The cookie `libraryhub_session` is present. Response permissions are empty when the category is `XX` and `KOHA_STUDENT_CATEGORIES` is empty.
- The second login returns the same `user.id` and still one `AppUser`.
- Validation outcome `invalid` returns 401 `Those credentials are not valid.` The body and the audit row do not contain `koha-secret`. Audit reason is `invalid_password`.
- `expiry_date` of `2000-01-01` and `debarred` of `2099-01-01` each return 401 `This library account cannot sign in. Ask the library for help.` Audit reasons are `expired` and `restricted`.
- A pre-created active user linked to patron 8, then marked `suspended`, returns the account message and audit reason `suspended`.
- Two patron rows return the invalid-credentials message, audit reason `ambiguous_patron`, and no new user.
- Patron email `m.reyes@usant.edu.ph` when that email already belongs to another user creates `koha-8@users.libraryhub.invalid` and leaves the other user in place.
- `KOHA_STUDENT_CATEGORIES=ST` on a new patron with `category_id` `ST` grants only `student.view`. Category `FAC` grants nothing. A user who already has Librarian keeps Librarian and does not gain `student.view` from the category.
- A `UserCredential` hash for `local-secret` with no Koha acceptance returns 401.
- Five invalid attempts for the same identifier, then a sixth, return 429. A fake that raises `KohaConnectionError` returns 503 `The sign-in service is unavailable.` and does not increase the failure count.

- [ ] **Step 2: Run the test**

Run: `pytest tests/api/test_koha_login.py -v`

Expected: FAIL. `login` still checks `UserCredential`.

- [ ] **Step 3: Replace `login`**

Change the signature to `login(db, username, password, ip_address, koha_client, today)`. Keep the rate-limit block. Delete the `UserCredential` lookup and the email lookup. After the rate-limit check:

```python
from datetime import date
from zoneinfo import ZoneInfo

from app.integrations.koha.authentication import PatronAuthError, authenticate_patron
from app.models.identity import AuthIdentity


def manila_today() -> date:
    return datetime.now(ZoneInfo("Asia/Manila")).date()


def _student_categories(raw: str) -> set[str]:
    return {part.strip() for part in raw.split(",") if part.strip()}


def _display_name(patron: dict, fallback: str) -> str:
    preferred = str(patron.get("preferred_name") or "").strip()
    if preferred:
        return preferred
    parts = [str(patron.get("firstname") or "").strip(), str(patron.get("surname") or "").strip()]
    label = " ".join(part for part in parts if part)
    return label or fallback
```

Map `PatronAuthError.reason` as follows. `invalid_password`, `unknown_patron`, and `ambiguous_patron` raise `AuthError(401, "invalid_credentials", "Those credentials are not valid.")`. `expired`, `restricted`, and a later suspended user raise `AuthError(401, "account_blocked", "This library account cannot sign in. Ask the library for help.")`. `unavailable` raises `AuthError(503, "koha_unavailable", "The sign-in service is unavailable.")` and does not call `_record_login_failure`.

On success, find `AuthIdentity` with `provider == "koha"` and `provider_subject == str(patron["patron_id"])`. When it exists, load that user. When the user status is not `active`, record `suspended` and raise the account error. Refresh `display_name` when the Koha label is non-empty. If `email` is `koha-{id}@users.libraryhub.invalid` and the Koha email contains `@` and is unused, replace it.

When the identity is missing, create the user. Username is `str(patron.get("userid") or "").strip()[:64]` when that value is non-empty and unused, otherwise `f"koha-{patron_id}"[:64]`. Email is the Koha email when it contains `@` and is unused, otherwise `f"koha-{patron_id}@users.libraryhub.invalid"`. Add `AuthIdentity(provider="koha", provider_subject=str(patron_id), koha_borrowernumber=str(patron_id))`. Do not add `UserCredential`.

If that user has no `UserRoleAssignment` and `str(patron.get("category_id") or "")` is in `_student_categories(get_settings().koha_student_categories)`, add the Student role with `department_id=None`.

Then create `UserSession` with `expires_at` and `idle_expires_at` set to `now + timedelta(seconds=SESSION_MAX_AGE_SECONDS)`, and `patron_checked_at=now`. `SESSION_MAX_AGE_SECONDS = 400 * 24 * 60 * 60`.

The route passes the client and the date:

```python
from zoneinfo import ZoneInfo
from datetime import datetime

from app.integrations.koha.client import KohaClient
from app.services.auth import manila_today


payload, raw_token, raw_csrf = login_service(
    db,
    body.username,
    body.password,
    ip_address,
    KohaClient(get_settings()),
    manila_today(),
)
```

`auth.py` route catches `AuthError` as it does now, including status 503.

In `test_auth.py`, stop posting a local password:

- Delete `test_login_by_username_and_email_stores_only_the_token_hash`. Email is not a Koha identifier. `test_koha_login.py` covers the session cookie.
- Delete `test_login_failures_share_one_message_and_audit_the_reason` and `test_sixth_login_attempt_is_rate_limited`. `test_koha_login.py` covers both.
- `test_me_requires_a_live_session` uses `establish_session`. Remove the idle-expiry arrangement. Task 5 adds the idle and absolute-expiry cases.
- `test_suspended_user_session_is_revoked_on_next_request`, `test_logout_and_department_change_require_csrf`, `test_super_administrator_can_select_all_departments`, `test_librarian_cannot_select_another_department`, `test_library_administrator_can_clear_active_department`, and `test_auditor_can_clear_active_department` call `establish_session` instead of `POST /auth/login`. Their CSRF and department assertions stay.

- [ ] **Step 4: Run the tests**

Run: `pytest tests/api/test_koha_login.py tests/api/test_auth.py tests/api/test_catalog_http.py tests/api/test_attendance_http.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Sign in with a Koha patron id instead of a local password.`

---

### Task 5: Remove the idle cutoff and renew the session

**Files:**
- Modify: `apps/api/app/services/auth.py`
- Modify: `apps/api/app/api/routes/auth.py`
- Modify: `apps/api/app/main.py`
- Modify: `apps/api/app/api/dependencies/session.py`
- Modify: `apps/api/app/api/routes/attendance.py`
- Modify: `apps/api/app/api/routes/circulation.py`
- Test: `apps/api/tests/api/test_koha_login.py`

**Interfaces:**
- Consumes: `SESSION_MAX_AGE_SECONDS`, `UserSession.patron_checked_at`, `KohaClient.get_patron`.
- Produces: `load_session(db, raw_token, request=None, koha_client=None, today=None)`. On success it sets `request.state.renew_libraryhub_session = True` when `request` is present, and moves `expires_at` forward by `SESSION_MAX_AGE_SECONDS`. `logout` sets that flag back to `False` before the response is returned. Middleware rewrites both cookies only when the flag is true.

- [ ] **Step 1: Add the failing session tests**

In `test_koha_login.py`, after a successful Koha login:

Name the tests `test_old_idle_deadline_stays_signed_in`, `test_absolute_expiry_revokes`, `test_debarred_recheck_revokes`, `test_unreachable_recheck_keeps_the_session`, and `test_logout_does_not_renew_the_cookie`.

- `test_old_idle_deadline_stays_signed_in`: set `last_seen_at` and `idle_expires_at` to yesterday. `GET /auth/me` is 200, and the new `expires_at` is more than 399 days ahead.
- `test_absolute_expiry_revokes`: set `expires_at` to one second ago. `GET /auth/me` is 401 and `revoked_at` is set.
- `test_debarred_recheck_revokes`: set `patron_checked_at` to 16 minutes ago and make `get_patron` return `debarred` of today. `GET /auth/me` is 401.
- `test_unreachable_recheck_keeps_the_session`: set `patron_checked_at` to 16 minutes ago and make `get_patron` raise `KohaConnectionError`. `GET /auth/me` is 200 and `patron_checked_at` stays at the old value.
- `test_logout_does_not_renew_the_cookie`: logout with the CSRF header returns 204, and the following `GET /auth/me` is 401. The logout `Set-Cookie` for `libraryhub_session` does not use a `Max-Age` greater than 0.

- [ ] **Step 2: Run the test**

Run: `pytest tests/api/test_koha_login.py -v -k "idle_deadline or absolute_expiry or debarred_recheck or unreachable_recheck or logout_does_not"`

Expected: FAIL. Idle expiry still returns 401.

- [ ] **Step 3: Change `load_session`, logout, and the middleware**

In `load_session`, delete the branch that revokes when `idle_expires_at <= now`. Keep the `expires_at <= now` revoke. Keep the suspended revoke.

After the session is accepted:

```python
session_row.expires_at = now + timedelta(seconds=SESSION_MAX_AGE_SECONDS)
session_row.idle_expires_at = session_row.expires_at
session_row.last_seen_at = now
identity = (
    db.query(AuthIdentity)
    .filter_by(user_id=session_row.user_id, provider="koha")
    .one_or_none()
)
if identity is not None and (
    session_row.patron_checked_at is None
    or session_row.patron_checked_at <= now - timedelta(seconds=PATRON_RECHECK_SECONDS)
):
    client = koha_client if koha_client is not None else KohaClient(get_settings())
    check_day = today if today is not None else manila_today()
    try:
        patron = client.get_patron(int(identity.provider_subject))
    except KohaNotFound:
        patron = None
        unreachable = False
    except KohaError:
        patron = None
        unreachable = True
    else:
        unreachable = False
    if unreachable:
        db.commit()
    else:
        reason = None if patron is None else block_reason(patron, check_day)
        if patron is None or reason is not None:
            session_row.revoked_at = now
            db.commit()
            raise AuthError(401, "account_blocked", "This library account cannot sign in. Ask the library for help.")
        session_row.patron_checked_at = now
        db.commit()
else:
    db.commit()
if request is not None:
    request.state.renew_libraryhub_session = True
```

Import `block_reason` from `app.integrations.koha.authentication`. Import `KohaError` and `KohaNotFound` from `app.integrations.koha.exceptions`. `PATRON_RECHECK_SECONDS = 15 * 60`. `KohaNotFound` is handled before `KohaError` because it is a subclass. A timeout, a connection error, and an HTTP 5xx keep the session. A missing patron revokes it.

`logout` takes `request`. After `load_session`, set `request.state.renew_libraryhub_session = False` before commit. The route passes `request`.

Every current `load_session(db, raw_token)` call in `auth.py`, `dependencies/session.py`, `attendance.py`, and `circulation.py` passes `request`. `attendance.py` `unlock_kiosk_route` passes `request` into the `load_session` call it already makes after unlock.

In `create_app`, after the request-id middleware:

```python
@app.middleware("http")
async def renew_libraryhub_session(request: Request, call_next):
    response = await call_next(request)
    if not getattr(request.state, "renew_libraryhub_session", False):
        return response
    secure = get_settings().environment != "development"
    base = {
        "max_age": SESSION_MAX_AGE_SECONDS,
        "path": "/",
        "samesite": "lax",
        "secure": secure,
    }
    token = request.cookies.get("libraryhub_session")
    csrf = request.cookies.get("libraryhub_csrf")
    if token:
        response.set_cookie("libraryhub_session", token, httponly=True, **base)
    if csrf:
        response.set_cookie("libraryhub_csrf", csrf, httponly=False, **base)
    return response
```

`_set_staff_cookies` in `attendance.py` already uses `SESSION_MAX_AGE_SECONDS`. Leave the kiosk cookie on `hours * 3600`.

- [ ] **Step 4: Run the tests**

Run: `pytest tests/api/test_koha_login.py tests/api/test_auth.py tests/api/test_attendance_http.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Keep the Library Hub session until logout or a blocked patron.`

---

### Task 6: Link the bootstrap super administrator to a Koha patron

**Files:**
- Modify: `apps/api/app/scripts/seed.py`
- Modify: `apps/api/tests/api/test_seed.py`

**Interfaces:**
- Consumes: `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID`. `m.reyes` may already exist.
- Produces: `seed_bootstrap(db)` exits 1 when the patron id is blank or already linked to a different user. Otherwise the super administrator has a `koha` identity for that id and no new password hash.

- [ ] **Step 1: Replace the seed tests**

Replace `test_seed_requires_the_bootstrap_password` so it deletes `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID` and expects `SystemExit` code 1. `LIBRARYHUB_BOOTSTRAP_PASSWORD` is not set.

Replace `test_seed_creates_maria_once` so it sets `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID` to `42`. Assert one `m.reyes` user, no `UserCredential`, and one identity with `provider == "koha"`, `provider_subject == "42"`, and `koha_borrowernumber == "42"`. Call seed twice and still expect one user.

Add `test_seed_refuses_to_move_a_patron_link`. Create another user linked to patron `42`, set the env var to `42`, and expect `SystemExit` code 1. That other user still owns the identity.

- [ ] **Step 2: Run the test**

Run: `pytest tests/api/test_seed.py -v`

Expected: FAIL. Seed still requires the password.

- [ ] **Step 3: Rewrite `seed_bootstrap`**

Read `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID` with `os.environ.get`. Blank exits 1 before touching `db`. When `db` is `None`, return after that check.

Look up `AuthIdentity` for `provider=koha` and `provider_subject` equal to the patron id. If it points at a user whose username is not `m.reyes`, exit 1. If `m.reyes` is missing, create the user, the global Super Administrator assignment, and no credential, using the existing username, email, and display name. Ensure the koha identity points at `m.reyes`. If `m.reyes` already exists, do not change the display name, email, or role. Do not read `LIBRARYHUB_BOOTSTRAP_PASSWORD`.

- [ ] **Step 4: Run the test**

Run: `pytest tests/api/test_seed.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Link the seeded super administrator to a Koha patron id.`

---

### Task 7: Unlock the kiosk with the Koha password

**Files:**
- Modify: `apps/api/app/services/attendance_kiosk.py`
- Modify: `apps/api/app/api/routes/attendance.py`
- Modify: `apps/api/tests/unit/test_attendance_kiosk.py`
- Test: `apps/api/tests/unit/test_attendance_kiosk.py`

**Interfaces:**
- Consumes: `authenticate_patron(client, identifier, password, today) -> dict`.
- Produces: `unlock_kiosk(..., koha_client, today)`. The linked Library Hub user is the `koha` identity for `patron_id`. A patron with no identity raises the existing invalid-credentials kiosk error and creates no user. The kiosk error strings stay as they are.

- [ ] **Step 1: Adjust the kiosk unit tests**

Stop calling `verify_password`. Build a fake with `validate_patron_password` returning `valid` only for password `koha-secret`, `search_patrons` returning one patron whose `userid` is `ada` and `patron_id` is `8`, and `password_grant` returning `invalid`.

In `add_user` for the unlocking librarian, also add:

```python
db.add(AuthIdentity(
    user_id=user.id,
    provider="koha",
    provider_subject="8",
    koha_borrowernumber="8",
))
```

Pass the fake and `date(2026, 12, 6)` into `unlock_kiosk`. A wrong password still records `invalid_password` and does not store `koha-secret` in the audit row. A valid password for patron 9, with no identity, raises `KioskError` 401 and does not add an `AppUser`. The successful unlock still returns a staff token whose `UserSession.expires_at` is about 400 days ahead. Assert `get_settings().attendance_kiosk_session_hours == 14` remains true in the existing settings test.

- [ ] **Step 2: Run the test**

Run: `pytest tests/unit/test_attendance_kiosk.py -v`

Expected: FAIL. `unlock_kiosk` does not accept `koha_client`.

- [ ] **Step 3: Change `unlock_kiosk`**

Add parameters `koha_client` and `today`. Delete the `UserCredential` lookup and the username/email user query. Call `authenticate_patron`. Map `invalid_password`, `unknown_patron`, and `ambiguous_patron` to the existing invalid-credentials kiosk error and audit reason `invalid_password` or `unknown_patron`. Map `expired` and `restricted` to that same kiosk error with those audit reasons. Map `unavailable` to `KioskError(503, "koha_unavailable", "The sign-in service is unavailable.")`. There is no existing 503 kiosk error. Invalid, unknown, ambiguous, expired, and restricted results use `KioskError(401, "invalid_credentials", _INVALID_CREDENTIALS)`.

Load the user from the koha identity. If none, audit `unknown_patron` and raise the invalid-credentials error. Then keep the status, permission, and department checks already in the function. The new `UserSession` uses `SESSION_MAX_AGE_SECONDS` for both expiry columns and sets `patron_checked_at` to now.

The route passes `get_koha_client()` and `manila_today()`.

- [ ] **Step 4: Run the test**

Run: `pytest tests/unit/test_attendance_kiosk.py tests/api/test_attendance_http.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Unlock the kiosk with the linked Koha patron password.`

---

### Task 8: Let a super administrator assign one role

**Files:**
- Create: `apps/api/app/services/staff_roles.py`
- Create: `apps/api/app/api/routes/staff.py`
- Create: `apps/api/app/schemas/staff.py`
- Modify: `apps/api/app/api/routes/__init__.py`
- Modify: `apps/api/app/main.py`
- Test: `apps/api/tests/api/test_staff_roles.py`

**Interfaces:**
- Consumes: `load_session`, `assert_csrf`, global role name `Super Administrator`.
- Produces:
  - `GET /api/v1/staff/users?q&limit&offset` returns `{ "items": [...], "total": n }`.
  - `PUT /api/v1/staff/users/{user_id}/role` body `{ "role_id": uuid, "department_id": uuid | null }`.
  - Each item has `id`, `display_name`, `username`, `status`, and `assignments`, each assignment having `role_name`, `department_id`, `department_code`, `department_name`.

- [ ] **Step 1: Write the failing tests**

`establish_session` as the super administrator `m.reyes` and as a Library Administrator. Cover:

- Library Administrator `GET` and `PUT` return 403 `permission_denied`.
- Super administrator list with `q=ada` returns the Ada row and not Maria. `limit=0` and `limit=101` return 422. Default order is display name.
- `PUT` Librarian plus the College department replaces any previous assignments with that one row, `assigned_by` is the actor, and the audit action is `auth.role_change`. The details include the role name and department id, and no password.
- `PUT` Student with a department id returns 422. `PUT` Librarian with `department_id` null returns 422.
- `PUT` of the actor's own id returns 403 and `You cannot change your own role.` The actor's assignment is unchanged.
- Missing CSRF on `PUT` returns 403 `csrf_failed`.

- [ ] **Step 2: Run the test**

Run: `pytest tests/api/test_staff_roles.py -v`

Expected: FAIL. The route does not exist.

- [ ] **Step 3: Implement the service and the route**

`require_super_administrator` loads the session, then checks a global Super Administrator assignment. Otherwise raise `AuthError(403, "permission_denied", "You do not have permission for this action.")`.

List query uses `func.lower(display_name).contains(q.lower())` or the same for username, after stripping `q`. Reject `limit` outside 1..100 and `offset < 0` with `AuthError(422, "invalid_query", "Those list settings are not valid.")`. Order by `display_name`, then `username`.

Replace assignments inside one transaction: delete existing `UserRoleAssignment` rows for the target, insert one. Department Head and Librarian require an active department. Super Administrator, Library Administrator, Auditor, and Student require `department_id is None`. The actor id comparison happens before the delete.

Register `staff_router` in `main.py` on `settings.api_v1_prefix`.

- [ ] **Step 4: Run the test**

Run: `pytest tests/api/test_staff_roles.py tests/api/test_auth.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Let a super administrator assign one role.`

---

### Task 9: Update the login screen and the landing path

**Files:**
- Create: `apps/web/lib/auth/landing.ts`
- Create: `apps/web/app/(app)/welcome/page.tsx`
- Modify: `apps/web/components/auth/login-form.tsx`
- Modify: `apps/web/components/auth/login-form.tsx` caller stays `apps/web/app/(auth)/login/page.tsx`
- Test: `apps/web/tests/login.spec.ts`

**Interfaces:**
- Consumes: `STAFF_NAV`, `fetchApi`, `CurrentUser.permissions`.
- Produces: `landingPath(permissions: string[], next: string | null): string`. It returns `next` when that href is in `STAFF_NAV` and the permission is held. Otherwise the first allowed `STAFF_NAV` href. Otherwise `/welcome`.

- [ ] **Step 1: Write the failing Playwright test**

Create `apps/web/tests/login.spec.ts` in the style of `attendance-station.spec.ts`. Route `**/api/v1/auth/login`.

- The page shows `Koha sign-in`, `Welcome back`, `Use your Koha username or card number and password.`, and the two labels. It does not show `University SSO` or `Argon2id`.
- The password field starts as `type=password`. The button named `Show password` switches it to `text` and its name becomes `Hide password`.
- Submit posts `{ username: "ada", password: "koha-secret" }`. While the routed response is delayed, the submit button is disabled.
- A 401 body `{ "detail": { "code": "invalid_credentials", "message": "Those credentials are not valid." } }` shows that message.
- A 401 body with `This library account cannot sign in. Ask the library for help.` shows that message.
- A 200 body whose permissions are `["student.view"]` navigates to `/student`. Mock `**/api/v1/auth/me` with the same permissions so the destination layout can render, or assert `page.url()` contains `/student` after `waitForURL`.
- A 200 body with `permissions: []` navigates to `/welcome`, and the page shows `You are signed in. A librarian still needs to assign your access.`

- [ ] **Step 2: Run the test**

Run from `apps/web`: `npx playwright test tests/login.spec.ts`

Expected: FAIL. The form still says `Staff sign-in`.

- [ ] **Step 3: Implement the form, the path, and the welcome page**

`landing.ts`:

```typescript
import { STAFF_NAV } from "@/lib/auth/nav";

export function landingPath(permissions: string[], next: string | null): string {
  if (next) {
    const requested = STAFF_NAV.find((entry) => entry.href === next);
    if (requested && permissions.includes(requested.permission)) {
      return requested.href;
    }
  }
  const first = STAFF_NAV.find((entry) => permissions.includes(entry.permission));
  return first?.href ?? "/welcome";
}
```

`login-form.tsx` removes the SSO button, the separator, and the Argon2id paragraph. Add `showPassword` state. The password input `type` is `showPassword ? "text" : "password"`. The toggle is a `Button` `type="button"` with `aria-pressed` and the accessible name `Show password` or `Hide password`. Disable the inputs and the submit button while `submitting` is true. On success, `window.location.assign(landingPath(me.permissions, searchParams.get("next")))`.

`welcome/page.tsx` is a server page under `(app)`. It does not call `gatePage`. It renders the sentence in a centered paragraph. The layout already redirects a missing user to `/login`. Do not edit `apps/web/components/login-form.tsx`.

- [ ] **Step 4: Run the test**

Run: `npx playwright test tests/login.spec.ts`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Show Koha credentials on the login screen.`

---

### Task 10: Build the Staff & roles assignment screen

**Files:**
- Create: `apps/web/components/staff/role-assignment.tsx`
- Modify: `apps/web/app/(app)/staff/page.tsx`
- Test: `apps/web/tests/staff-roles.spec.ts`

**Interfaces:**
- Consumes: `GET /api/v1/staff/users`, `PUT /api/v1/staff/users/{id}/role`, `fetchApi`, `CurrentUser.assignments`.
- Produces: a list and one save control per row for a super administrator. A Library Administrator sees only the gate sentence.

- [ ] **Step 1: Write the failing Playwright test**

Route `/api/v1/auth/me` and `/api/v1/staff/users`. A super administrator fixture includes role name `Super Administrator` and permission `staff.view`. The list returns Ada with no assignments and the College department available from `GET /api/v1/auth/me` `departments`.

- The page shows Ada and a role select.
- Choosing Librarian shows a department select. Choosing Student hides it.
- Save sends `PUT` with the Librarian role id and the College department id.
- A Library Administrator `/auth/me` shows `Only a super administrator can assign roles.` and no role select.

- [ ] **Step 2: Run the test**

Run: `npx playwright test tests/staff-roles.spec.ts`

Expected: FAIL. The page is still the placeholder frame.

- [ ] **Step 3: Implement the screen**

`staff/page.tsx` still calls `gatePage("staff.view")`. When `me.assignments` has no role named `Super Administrator`, render `ModuleFrame` and the sentence `Only a super administrator can assign roles.` When it does, render `<RoleAssignment me={me} />`.

The client component loads `/staff/users?q=&limit=25&offset=0`, shows a search box that refetches with `q`, and shows the display name, username, and current role. The role select lists the six role names from a `GET` the page already has... The list payload does not include every role. Add `roles` to the `GET /staff/users` response in this task: `{ "id", "name" }[]` for the six system roles, and `departments` for active departments `{ "id", "code", "name" }`. Extend the Task 8 response in `staff_roles.py` and add one assertion in `test_staff_roles.py` that `roles` contains `Librarian` and `departments` contains `COLLEGE`.

Department Head and Librarian show the department select. Save calls `PUT` with `role_id` and `department_id`. Show the API error message when the save fails. Do not add a suspend control, a password field, or an invite form.

- [ ] **Step 4: Run the tests**

Run from `apps/api`: `pytest tests/api/test_staff_roles.py -q`

Run from `apps/web`: `npx playwright test tests/staff-roles.spec.ts`

Expected: PASS.

- [ ] **Step 5: Commit**

Subject: `Assign one role from the Staff and roles page.`

---

### Task 11: Record the Koha password call

**Files:**
- Modify: `docs/koha-integration.md`
- Modify: `docs/superpowers/specs/2026-12-06-koha-patron-auth-design.md` only if a task changed a sentence. Do not reopen approved behavior.

**Interfaces:**
- Consumes: the implemented `POST /auth/password/validation` and password-grant fallback.
- Produces: a short section a later reader can use without the spec.

- [ ] **Step 1: Add the section**

Under Patrons in `docs/koha-integration.md`, add:

```markdown
## Patron sign-in

Library Hub sign-in sends the userid or card number and the password to Koha from the API server. The staff client calls `POST /api/v1/auth/password/validation` and treats HTTP 204 as a match. HTTP 400 or 401 is a rejected password. HTTP 404 or 403 means this client cannot use that route, and the API then calls `POST /oauth/token` with `grant_type=password`. That token is discarded. The password, the grant token, and Koha password hashes are not stored. After a match, Library Hub loads one patron with an exact `userid` or `cardnumber` query and keeps the session in PostgreSQL.
```

If the configured host's OpenAPI document was fetched during this work and the path or JSON properties differ, replace those two sentences with the confirmed path and property names. If the host was not reachable, leave the 25.06 contract above and add one sentence: `The configured host OpenAPI document was not read in this change.`

- [ ] **Step 2: Commit**

Subject: `Document Koha patron password validation.`

---

## Self-review

Spec coverage:

- Password validation, password-grant fallback, and no hash reads: Task 3 and Task 4.
- Exact patron match, expired, debarred, suspended, ambiguous, email collision, student category, preserved librarian role: Task 4.
- Bootstrap patron id: Task 6.
- 400-day renewal, no idle cutoff, 15-minute Koha recheck, logout: Task 5.
- Kiosk unlock and the 14-hour device setting: Task 7.
- Login copy, show/hide password, landing path, welcome page: Task 9.
- Super-administrator role assignment: Task 8 and Task 10.
- Other modules keep working: Task 2.
- Docs and env example: Task 1 and Task 11.

Out of scope stays out of every task: OIDC, password reset, MFA, invitations, suspend, dropping `idle_expires_at`, and mapping a category to a role other than Student.
