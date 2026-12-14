# Attendance kiosk

Date: 2026-11-28
Status: approved

## Purpose

Record a student's physical visit to one of the five library departments. A staff member activates a registered station. The student types their Koha card number to check in, and types it again to check out. The server decides which of those happened. Attendance is stored in PostgreSQL. It does not create a Koha circulation transaction, and it does not create or edit a Koha patron.

This is the first attendance slice. NFC hardware, a stored card credential, and operating-system kiosk lockdown are later slices. Module 24 analytics is a later slice. The visit rows defined here are the source for that module.

## Decisions

- The typed value is the Koha `cardnumber`. The attendance service uses the existing exact cardnumber lookup. Zero matches and more than one match are the same refusal on the kiosk.
- Check-in requires the mapped patron status `active`. `expired` and `restricted` patrons with no open visit are refused. A patron who already has an open visit in this department can check out even if their status is no longer `active`.
- The kiosk calls Koha only to read that patron. If Koha does not answer, the visit is not recorded.
- There is no `attendance_credentials` table in this slice. The visit stores `koha_patron_id` and a staff-only name snapshot. The card number is not stored, logged, exported, or returned.
- One student has at most one open visit across all five departments. A later submit in that same department checks them out, including at another station in the department. A submit in a different department is refused, the open visit stays open, and staff get an exception row.
- A forgotten checkout is closed automatically at 5:00 PM Asia/Manila, or earlier when the stored group session limit expires, as specified in docs/superpowers/specs/2026-12-12-kiosk-auto-logout-design.md. While a visit remains open, staff lists show it as stale after 12 hours.
- The locked station uses a separate `libraryhub_kiosk` cookie. Activation clears the staff cookies. The kiosk cookie is not a staff session.
- Anyone who knows a card number can record a visit for that patron. That risk is accepted until a later NFC slice. The number is visible while it is being typed. The field clears when the request is sent.
- `ATTENDANCE_DEBOUNCE_SECONDS` defaults to 3. `ATTENDANCE_STALE_AFTER_HOURS` defaults to 12. `ATTENDANCE_KIOSK_SESSION_HOURS` defaults to 14. The session does not extend itself.
- Timestamps are PostgreSQL `clock_timestamp()` values. Staff pages format them in `Asia/Manila`, the same zone the circulation desk uses for due dates. Duration is computed from the two timestamps when both exist. It is not stored.
- A browser page does not lock the operating system. This slice does not ship Windows Assigned Access or ChromeOS kiosk configuration.

## Permissions

The next Alembic revision inserts these codes in module `attendance` and grants them as follows.

| Code | Librarian | Department Head | Library Administrator | Super Administrator | Auditor |
|---|---|---|---|---|---|
| `attendance.records.view` | yes | yes | yes | yes | yes |
| `attendance.kiosk.access` | yes | yes | yes | yes | no |
| `attendance.kiosk.activate` | yes | yes | yes | yes | no |
| `attendance.kiosk.unlock` | yes | yes | yes | yes | no |
| `attendance.devices.view` | yes | yes | yes | yes | no |
| `attendance.devices.manage` | no | yes | yes | yes | no |
| `attendance.records.correct` | no | yes | yes | yes | no |
| `attendance.records.export` | no | yes | yes | yes | no |

Student receives none of these. `attendance.analytics.view` is not added in this slice.

Staff lists and activation use the session's active department, the same rule as inventory. A null active department must select a department before attendance data or activation is available. A global role can switch department. A librarian assigned to one department cannot open another department's visits or unlock that department's station.

## Data model

The revision creates the tables below in schema `libraryhub`. Primary keys are UUIDs. Timestamps are `TIMESTAMPTZ`. The downgrade drops the tables and removes the permission grants.

### `attendance_devices`

A station registered to one department. Columns: `name`, `device_code` (unique, not a secret), `department_id`, `location`, `status` (`active` or `revoked`), `last_seen_at`, `registered_by`, `registered_at`, `revoked_at`, `created_at`, `updated_at`.

### `attendance_kiosk_sessions`

One locked session for one device. Columns: `device_id`, `department_id` copied from the device at activation, `token_hash` (unique), `csrf_token_hash`, `status` (`active`, `unlocked`, `revoked`, or `expired`), `activated_by`, `activated_at`, `expires_at`, `unlocked_by`, `unlocked_at`, `revoked_at`, `created_at`.

A partial unique index allows one row per device where `status = 'active'`.

### `attendance_visits`

One physical visit. Columns: `koha_patron_id` (string), `patron_label` (staff-only snapshot, nullable), `department_id`, `location`, `check_in_device_id`, `check_out_device_id` (nullable), `check_in_at`, `check_out_at` (nullable), `visit_status` (`active`, `completed`, `needs_review`, or `corrected`), `created_at`, `updated_at`.

`patron_label` is the patron's preferred name, or first name, plus surname, taken from the lookup that opened the visit. If both name parts are missing, the column is null and staff lists show the patron id.

A partial unique index on `koha_patron_id` covers rows whose status is `active` or `needs_review`.

Allowed status changes:

- `active` → `completed` on a same-department check-out
- `active` → `needs_review` when staff flag it
- `active` or `needs_review` → `corrected` when staff close it or set a checkout time
- `completed` and `corrected` do not change

### `attendance_events`

Append-only check-in and check-out rows. Columns: `visit_id`, `koha_patron_id`, `device_id`, `department_id`, `event_type` (`check_in` or `check_out`), `event_at`, `created_at`. No card number.

### `attendance_scan_receipts`

One row per completed decision, keyed by a unique `idempotency_key`. Columns: `device_id`, `result` (`checked_in`, `checked_out`, or `unable`), `visit_id` (nullable), `koha_patron_id` (nullable), `created_at`. Receipts are not visit history. Module 24 counts visits and events, not receipts.

Koha failures and database rollbacks do not insert a receipt, so the same key can be retried.

### `attendance_exceptions`

A refused cross-department submit. Columns: `visit_id`, `koha_patron_id`, `open_department_id`, `device_id`, `department_id` (the station that refused), `created_at`. No card number. Stale visits are not copied here.

### `attendance_corrections`

Append-only. Columns: `visit_id`, `corrected_by`, `correction_type` (`flag_review`, `close`, or `adjust_time`), `reason` (required text), `original_values` (JSONB), `corrected_values` (JSONB), `created_at`. JSON contains status and timestamps only.

### Indexes

Besides the unique indexes above: visits by `(department_id, check_in_at)` and `(visit_status, check_in_at)`; events by `visit_id`; receipts by `(device_id, created_at)`; exceptions by `department_id` and `open_department_id`.

## Kiosk session

Cookies match the staff session: `SameSite=Lax`, `Secure` outside development, path `/`. `libraryhub_kiosk` is HttpOnly. `libraryhub_kiosk_csrf` is not. `max_age` is the 14-hour session life.

Activation requires `attendance.kiosk.activate` and an active device in the staff member's active department. In one transaction the server marks any active session on that device `revoked`, inserts the new session, sets the kiosk cookies, and clears `libraryhub_session` and `libraryhub_csrf`. The browser opens `/attendance/station`.

A session can scan only when its status is `active`, `expires_at` is in the future, and the device is `active`. The first request after expiry sets the status to `expired`. Revoking a device revokes its active session.

The locked page sends a heartbeat every 60 seconds while the session is active. The heartbeat updates `attendance_devices.last_seen_at` and does not move `expires_at`.

Unlock is a username and password posted from the station page. The password check is the existing staff password check. A wrong password uses the existing sign-in failure message, writes `attendance.kiosk.unlock_failed`, and leaves the kiosk session active. A right password without `attendance.kiosk.unlock`, or without access to the device's department, gets the existing permission-denied response and also leaves the kiosk session active. Success sets the session to `unlocked`, records the staff member and time, clears the kiosk cookies, issues a new staff session, and opens `/attendance`.

Staff routes read only `libraryhub_session`. Scan, heartbeat, session, and unlock read only `libraryhub_kiosk`. A kiosk cookie on patrons, circulation, catalog, or any other staff route is an anonymous request.

Refresh with a valid kiosk cookie stays on the station page and does not restore a staff session. A missing, expired, or revoked session shows “This station is not active. Please contact library staff.” Staff sign-in on that screen goes to the existing login page with `next=/attendance`. It does not revive the kiosk session.

Five failed unlock attempts for one username within 15 minutes return 429. The count is taken from `audit_logs`. The password is never stored or logged.

## Check-in and check-out

`POST /api/v1/attendance/scans` takes `cardnumber` and `idempotency_key` (UUID). The kiosk CSRF cookie is required. The card number is trimmed and must be 1–64 characters with no C0 or DEL controls. The client clock is ignored.

If `idempotency_key` already has a receipt, return that result before the rate limit and before Koha.

Otherwise count `attendance_scan_receipts` for the device in the last 60 seconds. At 120 or more, return 429 and do not insert a row, call Koha, or write a visit.

The remaining work is one transaction:

1. Lock on a hash of the idempotency key so two deliveries of one submit cannot both miss the receipt.
2. Read the receipt again. If it now exists, return it.
3. Look up the card number. A Koha error aborts with no receipt. The HTTP status is 503 and the code is `attendance_unavailable`.
4. When the lookup returns one patron, take a transaction advisory lock on that patron id, then read the open visit. The second of two overlapping submits runs only after the first commits, then applies the debounce rule below.
Use the first matching step from 5 through 9 and skip the rest.

5. No match, more than one match, or a status other than `active` when no visit is open: result `unable`, reason code `unknown`, `ambiguous`, or `inactive`. Commit a receipt and an audit row. `inactive` means `expired` or `restricted`.
6. A `checked_in` or `checked_out` receipt for this patron newer than the debounce window: insert a receipt for the new key with that same result. Do not add an event.
7. No open visit and status `active`: insert an `active` visit, a `check_in` event, and a `checked_in` receipt.
8. Open visit in this device's department, including `needs_review`: set `check_out_at`, set status `completed`, set `check_out_device_id`, insert a `check_out` event and a `checked_out` receipt.
9. Open visit in another department: insert an exception and an `unable` receipt with reason code `cross_department`. Leave the visit as it is.

Audit `details` include the reason code and, when one patron was resolved, `koha_patron_id`. They do not include the card number.

A unique-index conflict rolls back and the handler runs the transaction once more. The retry must not create a second open visit. If the winning visit is still inside the debounce window, the result is the original check-in.

The response body is `{ "result": "checked_in" | "checked_out" | "unable" }`. Business refusals are HTTP 200. The station shows “Checked in”, “Checked out”, or “Unable to process this ID. Please contact library staff.” A 429, a 503, or a network failure shows “Unable to record attendance. Try again.” The station does not show the card number, the name, or a loan. The submit button stays disabled until that response, and one submit uses one new idempotency key.

`patron_label` is written only on check-in.

## Corrections

`POST /api/v1/attendance/visits/{visit_id}/corrections` requires `attendance.records.correct` and department access to the visit. The visit must be `active` or `needs_review`. `reason` is required and must be non-empty.

- `flag_review` sets `needs_review`. `check_out_at` stays null.
- `close` sets `corrected`. `check_out_at` stays null.
- `adjust_time` requires a `check_out_at` after `check_in_at` and not after the database clock. Status becomes `corrected`.

The correction row stores the previous and new status and timestamps. The visit's `check_in_at` is not overwritten.

## Staff API

All of these use the staff cookie and the staff CSRF cookie on writes. Lists are limited to the active department. Pagination follows the existing allowlist pattern. Sort fields are an allowlist.

- `GET /api/v1/attendance/devices` and `POST /api/v1/attendance/devices` (`name`, `device_code`, `location`). Manage permission for create. View permission for the list.
- `POST /api/v1/attendance/devices/{device_id}/revoke`
- `POST /api/v1/attendance/kiosk/activate` with `device_id`
- `GET /api/v1/attendance/visits` with filters `status`, `device_id`, `patron_id`, `check_in_from`, `check_in_to`
- `GET /api/v1/attendance/visits/active`
- `GET /api/v1/attendance/visits/{visit_id}` including its events and corrections
- `GET /api/v1/attendance/exceptions` for the active department. The body has `visits` and `cross_department`. `visits` contains open visits in that department whose status is `needs_review`, or whose age is at least `ATTENDANCE_STALE_AFTER_HOURS`. Each visit includes `stale`, which is computed and does not change the status. A cross-department row is included when `department_id` or `open_department_id` is the active department.
- `POST /api/v1/attendance/visits/export` requires `attendance.records.export` and the staff CSRF cookie. It writes audit action `attendance.export`. The CSV matches the current history filter. Columns: patron label, patron id, department, location, check-in, check-out, duration in seconds or blank, status, check-in device, check-out device. No card number.

Kiosk routes:

- `GET /api/v1/attendance/kiosk/session` returns the department name, location, device name, session expiry, and whether the session can accept a submit. It does not return a reader-connected flag.
- `POST /api/v1/attendance/kiosk/heartbeat`
- `POST /api/v1/attendance/scans`
- `POST /api/v1/attendance/kiosk/unlock`

## Screens

The staff shell gains one Library item, Attendance, at `/attendance`, gated by `attendance.records.view`. Tabs follow the circulation desk. Active, History, and Exceptions require `attendance.records.view`. Devices requires `attendance.devices.view`. Kiosk requires `attendance.kiosk.access`. A tab is omitted when its permission is missing.

- **Active.** Open visits in this department: name snapshot or patron id, check-in time, device, location, elapsed time, and a Stale badge after 12 hours.
- **History.** The visit list with the filters above. A patron control reuses patron search and then sets `patron_id`. There is no card-number field. Export sits on this tab.
- **Exceptions.** Stale open visits, `needs_review` visits, and cross-department refusals.
- **Devices.** Register and revoke stations for the active department. The table shows name, code, location, status, and last seen.
- **Kiosk.** Devices in the active department and whether each has an active locked session. Activate replaces that device's active session.

Correction is a dialog on a visit. It asks for the correction type and a reason, and it lists earlier corrections for that visit.

The locked station is `app/(kiosk)/attendance/station/page.tsx`, URL `/attendance/station`. Its layout does not render `StaffShell`. The page shows the library name, the device's department and location, and the sentence “Enter your ID number to check in or check out.” One field is labeled “ID number.” Submit sends the value and clears the field. The status line reads “Station online” when the session request succeeds and “Station offline” when it does not. After a decision, the status line shows “Checked in”, “Checked out”, “Unable to process this ID. Please contact library staff.”, or “Unable to record attendance. Try again.”, then returns to the empty field.

While the kiosk session is active, a **Staff** button reveals a username and password form and posts it to the unlock route. It is not a link to the dashboard, the catalog, or patrons. When the session is missing, expired, or revoked, that button goes to the existing login page instead. The unlock form is not shown, because there is no kiosk session to revoke. The inactive page has no other navigation.

Empty, loading, error, and permission-denied states use the existing staff frame and table patterns.

## Audit

Write `audit_logs` rows for activation, unlock, failed unlock, device registration, device revocation, each committed scan result, corrections, exports, and permission denials on these routes. `details` may contain device id, visit id, department id, result, and reason code. It must not contain the card number, the password, the session token, or the CSRF token. Scan handlers must not log the request body.

## Tests

API tests use the existing fake Koha client.

- An active card number with no open visit creates one check-in and one event. The next submit in that department creates one checkout.
- The same idempotency key returns the stored result and does not add a visit or an event. A second key inside the debounce window does the same.
- Two concurrent submits leave one open visit. A unique conflict does not become an immediate checkout inside the debounce window.
- A submit in another department does not change the open visit and writes one exception.
- Unknown, ambiguous, expired, and restricted card numbers do not create a visit. An expired patron with an open visit in this department can check out.
- A Koha failure returns 503, writes no visit, and is not `checked_in` or `checked_out`.
- Responses, receipts, and audit `details` contain no card number.
- A kiosk cookie cannot call a staff route. A staff cookie cannot call the scan route.
- Activation, unlock, revoke, correction, export, and another department's visit list enforce the permissions in the table above.
- A correction without a reason is rejected. The correction row keeps the previous `check_in_at`.
- A bad unlock password leaves the kiosk session `active`. An expired session cannot scan.

Browser tests open `/attendance/station` with a kiosk session: no staff sidebar, the field clears on submit, and the status line shows “Checked in”, “Checked out”, “Unable to process this ID. Please contact library staff.”, or “Unable to record attendance. Try again.” The Staff control is a password form while the session is active, and a link to the existing login page when it is not. A staff URL without a staff cookie does not render the staff shell. Refresh keeps the station page.

## Outside this slice

- NFC readers, Web NFC, keyboard-wedge capture, and a credential hash table.
- Treating a development control or a typed number as proof that a reader works.
- An offline queue.
- Module 24 charts and aggregates.
- Operating-system assigned access. IT still has to lock the browser and the desktop on the real machine. Passing these tests does not mean the computer is locked.
- Reopening a `completed` visit. A mistaken checkout waits for a later correction design.
