# Koha patron authentication

Date: 2026-12-06
Status: approved in conversation, pending spec review

## Purpose

People sign in to Library Hub with their Koha patron username or card number and their Koha password. Library Hub does not keep a second password. A session stays in place until the person logs out, the Library Hub account is suspended, or Koha reports that patron expired or debarred. A Koha login does not grant librarian or administrator access.

This slice replaces these rules in `docs/superpowers/specs/2026-11-16-staff-shell-session-design.md`:

- Sign-in compares a username or email with an Argon2id hash in `user_credentials`.
- A session lasts 12 hours and ends after 30 minutes without a request.
- Seed requires `LIBRARYHUB_BOOTSTRAP_PASSWORD` and stores a password hash.
- The login screen offers a disabled University SSO button and a local account.

Role names, department scope, CSRF, HttpOnly session cookies, and FastAPI as the authorization authority stay as they are. The attendance kiosk device cookie keeps `attendance_kiosk_session_hours`. OIDC, password reset, MFA, profile settings, invitations, and a suspend control stay out of this slice.

## Authentication

The browser posts `{ "username", "password" }` to `POST /api/v1/auth/login`. `username` is the Koha userid or card number. The password is not written to PostgreSQL, logs, audit `details`, or browser storage.

The existing failure limit remains: five failures for the same trimmed, lowercased identifier in fifteen minutes return HTTP 429 and “Sign-in is temporarily paused. Try again later.” An unreachable Koha host is not one of those failures.

Library Hub then uses the existing staff client-credentials token.

1. Confirm the password-validation path against the configured host’s OpenAPI document, and record that path in `docs/koha-integration.md`. The Koha 25.06 contract this code targets is `POST /api/v1/auth/password/validation` with JSON `{ "username", "password" }` and HTTP 204 on success. If the live document names other JSON properties, the call uses those names.
2. HTTP 204 means the password matched. HTTP 400 or 401 from that route means the credentials are invalid. The handler does not try the password grant after a 400 or 401.
3. HTTP 404 or 403 from that route means this client cannot use it. The API then calls `POST /oauth/token` with `grant_type=password`, the same username and password, and the staff client id and secret. A token response is success. The access token is discarded and is not logged, stored, or sent to the browser. A rejected password grant means the credentials are invalid.
4. If Koha cannot be reached, or both mechanisms fail before a yes-or-no answer, the login returns HTTP 503 and “The sign-in service is unavailable.” Library Hub does not query Koha’s database and does not read password hashes.

After a valid password, the API loads patrons with exact Koha queries, the same `q` JSON form the circulation card lookup uses, with `_per_page` of 2:

- `{ "userid": "<identifier>" }`
- `{ "cardnumber": "<identifier>" }`

The identifier is trimmed and not lowercased for the Koha query. Zero rows from both queries, more than one row from either query, or two different `patron_id` values is a failed login. No Library Hub user is created. One `patron_id` is required. Later status checks call `GET /patrons/{patron_id}` with that same id.

Account status uses the patron directory’s clock, today in `Asia/Manila`:

- `expiry_date` before today is expired.
- `debarred` on or after today is restricted.
- A Library Hub user with `status` other than `active` is suspended.

Expired, restricted, and suspended logins return HTTP 401 and “This library account cannot sign in. Ask the library for help.” The audit reason is `expired`, `restricted`, or `suspended`. Any other rejection, including an unknown patron and an ambiguous match, returns HTTP 401 and “Those credentials are not valid.” Audit reasons include `invalid_password`, `ambiguous_patron`, and `unknown_patron`. Audit `details` store the identifier and the reason, and never the password.

## Identity

The Library Hub user is the row linked by `auth_identities` where `provider` is `koha` and `provider_subject` is the Koha `patron_id` as text. `koha_borrowernumber` stores the same value. Name and email never select or merge a user.

A missing link creates one `app_users` row with `status` `active`:

- Username is the Koha `userid` when that value is non-empty, at most 64 characters, and unused. Otherwise it is `koha-{patron_id}` truncated to 64 characters.
- Email is the Koha email when it contains `@` and no other user has it. Otherwise it is `koha-{patron_id}@users.libraryhub.invalid`.
- Display name uses the attendance label rule: a non-empty `preferred_name`, otherwise first name and surname with a blank part skipped. When both are blank, the display name is the username.

A later login for the same patron id returns that user. It refreshes `display_name` when the Koha label is non-empty. It replaces a placeholder email when Koha now has an email that no other user holds. It does not change the username, and it does not take another user’s email.

New Koha users do not get a `user_credentials` row. Sign-in and kiosk unlock do not read `user_credentials`. Existing password hashes may remain. They are not accepted.

When the user has no role assignment, and the patron’s `category_id` is listed in `KOHA_STUDENT_CATEGORIES`, the login assigns the Student role with a null department. The setting is a comma-separated list of category ids, trimmed, case-sensitive, and empty by default. Any other category leaves the new user with no permissions. A user who already has a role assignment is unchanged by this setting.

## Bootstrap

`LIBRARYHUB_BOOTSTRAP_PASSWORD` is not read. Seed requires `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID`. A blank value exits with status 1 and writes nothing.

Seed ensures one super administrator linked to that patron id:

- The existing `m.reyes` user is kept when present: username `m.reyes`, email `m.reyes@usant.edu.ph`, display name `Maria Reyes`, status `active`, global Super Administrator assignment.
- When that user is absent, seed creates that same user and assignment, and does not create a password hash.
- Seed ensures an `auth_identities` row with `provider` `koha`, `provider_subject` and `koha_borrowernumber` set to the patron id, pointing at that user.
- When that patron id already points at a different user, seed exits with status 1 and does not move the link.

The first Koha login for that patron id reuses this user.

## Sessions

`SESSION_MAX_AGE_SECONDS` is 400 days. That is the persistent-cookie ceiling the browser will keep. Login sets `expires_at` and both cookie `Max-Age` values to that lifetime. `idle_expires_at` is stored equal to `expires_at` so the existing column stays filled. `load_session` does not treat it as a deadline.

Every accepted `load_session` sets `expires_at` to 400 days from now and sets `request.state.renew_libraryhub_session`. Middleware then rewrites `libraryhub_session` and `libraryhub_csrf` with the same values and the 400-day `Max-Age`, using the current `HttpOnly`, `SameSite=lax`, and `Secure` rules. Logout clears the flag before it deletes the cookies, so the middleware does not put them back.

`load_session` still rejects a missing token, an unknown hash, a `revoked_at` value, an `expires_at` in the past, and a user whose status is not `active`. A suspended user still revokes the session on that request.

`user_sessions.patron_checked_at` records the last successful Koha status read. Login sets it. When it is null or older than 15 minutes, `load_session` reads `GET /patrons/{patron_id}` for the linked Koha id. An expired or restricted patron, or a missing patron, revokes the session and returns 401 with the account message. A timeout, a connection error, or an HTTP 5xx leaves the session in place and leaves `patron_checked_at` unchanged. A successful read sets `patron_checked_at` to now.

Logout is unchanged: CSRF required, `revoked_at` set, `auth.logout` audited, both cookies cleared, HTTP 204. The app layout still sends a missing user to `/login`.

The kiosk device cookie and `attendance_kiosk_sessions` lifetime stay on `attendance_kiosk_session_hours`. The staff session created by a successful unlock uses this 400-day user-session lifetime.

## Kiosk unlock

`unlock_kiosk` validates the typed username and password with the same Koha check as login, including the exact patron lookup and the expired, restricted, and suspended results. It then loads the Library Hub user linked to that patron id. A patron with no Library Hub user fails unlock and does not create a user. The existing permission check, department check, failure limit, and kiosk error strings stay. The password is not stored in the unlock audit row.

## Login screen

The live page remains `apps/web/app/(auth)/login/page.tsx` and `apps/web/components/auth/login-form.tsx`. The brand panel stays. `apps/web/components/login-form.tsx` stays unused.

The disabled SSO button and the local-account divider are removed. The form shows:

- Eyebrow: “Koha sign-in”
- Title: “Welcome back”
- Line: “Use your Koha username or card number and password.”
- Labels: “Username or card number” and “Password”
- A show/hide control named “Show password” or “Hide password”
- Submit: “Sign in”

The fields and the button are disabled while the request is in flight. The Argon2id footer is removed.

A person who is already signed in and opens `/login` goes to the landing page below. After success, `next` is used only when it is a `STAFF_NAV` href and the account has that permission. Otherwise the destination is the first `STAFF_NAV` item the account can open. A student with only `student.view` lands on `/student`. A librarian with `dashboard.view` lands on `/dashboard`. An account with no permitted nav item lands on `/welcome`.

`/welcome` sits in the existing app shell. It requires a signed-in user and no module permission. The navigation is empty. The page reads: “You are signed in. A librarian still needs to assign your access.” It does not use the Access denied card. Opening a module the account cannot use still shows Access denied.

## Roles

`GET /api/v1/staff/users` and `PUT /api/v1/staff/users/{user_id}/role` require a global Super Administrator assignment. `staff.view` alone is not enough. The write requires the existing CSRF check.

The list accepts `q`, `limit`, and `offset`. `q` is a case-insensitive substring of display name or username. `limit` defaults to 25 and must be from 1 to 100. `offset` defaults to 0 and must be 0 or greater. Rows are ordered by display name, then username. The response is `{ "items", "total" }`. Each item includes `id`, `display_name`, `username`, `status`, and the current assignments as role name plus department id, code, and name.

The put body is `{ "role_id", "department_id" }`. `department_id` is required for Department Head and Librarian and must be an active department. It must be null for Super Administrator, Library Administrator, Auditor, and Student. The call replaces that user’s assignments with one row, `assigned_by` set to the actor. The actor cannot change their own role. That response is HTTP 403 and “You cannot change your own role.” Another caller without Super Administrator receives HTTP 403 `permission_denied`. The audit action is `auth.role_change`, with the target user, role name, and department id.

`/staff` still uses `gatePage("staff.view")`. A signed-in super administrator sees the list, a search box, paging, and one role control per row. Department Head and Librarian show a department control. Other roles do not. Saving sends the put above. A Library Administrator who can open the page sees “Only a super administrator can assign roles.” and no form. The page does not create users, send invitations, change passwords, or suspend accounts.

## Schema and configuration

Alembic revision `20261206_0009` revises both current heads, `("20261124_0007", "20261128_0008")`. It adds:

- `user_sessions.patron_checked_at`, timezone-aware timestamp, nullable
- a unique constraint on `auth_identities (provider, provider_subject)`. If duplicate pairs already exist, the migration stops. It does not merge those rows.

Settings and `.env.example`:

- `LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID`
- `KOHA_STUDENT_CATEGORIES`
- `LIBRARYHUB_BOOTSTRAP_PASSWORD` remains in the example file with a note that sign-in does not use it

`docs/koha-integration.md` records the password-validation call, the password-grant fallback, the rule that the staff client must be allowed to call the chosen route, and that patron passwords and tokens are not stored.

## Tests

API tests use the existing fake Koha transport. They do not call the live host.

- A 204 validation and one patron create the session cookies and one linked user.
- The same patron signs in again as the same user.
- A rejected password returns the invalid-credentials message, and the password is absent from the response and the audit row.
- Expired, debarred, and suspended accounts return the account message, with the specific audit reason.
- Two patron rows, and a Koha email already used by someone else, do not attach to the other account. The email case still creates the new user with the placeholder email.
- `KOHA_STUDENT_CATEGORIES=ST` grants only `student.view`. Another category grants nothing. An existing Librarian assignment stays.
- The bootstrap patron id reuses the super administrator. A blank patron id exits. A patron id linked to someone else exits without moving the link.
- A stored Library Hub password does not sign anyone in.
- A session last seen hours ago is still accepted, and `expires_at` moves forward to 400 days. Logout, suspension, and a later debarred patron each revoke it. An unreachable Koha during the recheck leaves the session.
- Logout still requires CSRF. The following `/auth/me` is 401.
- A super administrator can save Librarian plus one department, cannot change their own role, and a Library Administrator receives `permission_denied`. The role change is audited.
- Kiosk unlock accepts the linked librarian’s Koha password and rejects a patron who has no Library Hub user. The kiosk device lifetime setting stays 14 hours.

`apps/web/tests/login.spec.ts` follows the attendance Playwright style and routes the login API. It checks the Koha labels, the show/hide control, a disabled submit while the request is in flight, and the two error messages.

## Out of scope

OIDC, password reset, MFA, profile settings, invitations, and suspending an account from the Staff page. Dropping `idle_expires_at`. Changing the kiosk device session. Reading Koha password hashes or MariaDB. Mapping a Koha category to any role other than Student.
