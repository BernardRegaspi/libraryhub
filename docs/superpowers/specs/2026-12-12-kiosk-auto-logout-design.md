# Kiosk automatic logout and group session limits

Date: 2026-12-12
Status: approved

## Purpose

Close an open library visit when the library reaches 5:00 PM, or when that patron group's session limit expires, whichever comes first. Library Administrator and Super Administrator set one limit for all students and one limit for all faculty and staff. The locked station stays active. The station clock uses 12-hour time.

This slice changes visit close rules, adds group session limits, adds a closed-library scan result, and changes the kiosk clock. It does not unlock the station at closing time, and it does not change debounce, staff unlock, or card-number privacy.

It replaces these sentences in `docs/superpowers/specs/2026-11-28-attendance-kiosk-design.md` and `docs/superpowers/specs/2026-12-02-kiosk-login-logout-design.md`:

- A forgotten checkout does not receive an invented checkout time. The visit stays open.
- The station clock is formatted `HH:MM:SS`.
- The scan body is `{ "result": "checked_in" | "checked_out" | "unable" }`, with optional `patron_label`. A closed-library scan adds `{ "result": "library_closed" }` and omits `patron_label`.

Every other rule in those specs still applies.

## Decisions

- Automatic logout closes library visits only. The locked kiosk session stays active so the next person can scan.
- Closing time is 5:00:00 PM `Asia/Manila` on every calendar day.
- The default session limit is none. A group with no limit stays until 5:00 PM.
- Students and faculty/staff each have one group limit: none, 4 hours, or 5 hours.
- A visit ends at the earlier of 5:00:00 PM on its check-in day and check-in plus the limit stored on that visit.
- The stored `check_out_at` is that scheduled instant, even if the closer runs later.
- A limit change applies to the next visit. An open visit keeps the group and limit stored at check-in.
- At or after 5:00 PM, a scan does not open a visit.
- The closer runs in the FastAPI process about once a minute, and again at the start of scan and heartbeat. This slice does not add Celery.
- Staff pages keep `Asia/Manila` timestamps. The kiosk clock stays on the device's local time, now in 12-hour form.

## Permissions

The next Alembic revision inserts `attendance.session_limits.manage` in module `attendance`.

| Code | Librarian | Department Head | Library Administrator | Super Administrator | Auditor |
|---|---|---|---|---|---|
| `attendance.session_limits.manage` | no | no | yes | yes | no |

Student receives none of these. FastAPI enforces the permission. Hiding the tab is not the control.

## Data model

The revision creates `attendance_session_limits` in schema `libraryhub`. It inserts two rows, `student` and `faculty_staff`, each with `limit_hours` null. Columns: `group_key` (primary key), `limit_hours` (null, 4, or 5), `updated_by`, `updated_at`. A null `limit_hours` means no group limit.

The revision adds two columns to `attendance_visits`:

- `patron_group`: `student`, `faculty_staff`, or null
- `session_limit_hours`: 4, 5, or null

Existing open and closed visits keep both columns null. A null limit on an old visit means the closer uses 5:00 PM only.

`attendance_events.event_type` stays `check_in` or `check_out`. An automatic close writes a `check_out` event whose `event_at` equals the visit `check_out_at`.

## Group lookup

Check-in already loads the Koha patron. That same read supplies `category_id`. The service loads Koha patron categories and applies the patron-directory rule after `casefold()`: a category name containing `student` is `student`; a name containing `faculty`, `staff`, or `teacher` is `faculty_staff`. Any other category, or a missing category, stores `patron_group` null and `session_limit_hours` null.

If the category list cannot be read, the visit still opens, both columns stay null, and the visit closes at 5:00 PM. A Koha patron lookup failure still refuses the scan, as today.

## Close rule

An open visit is `active` or `needs_review`. Its scheduled end is the earlier of:

- 17:00:00 `Asia/Manila` on the Manila calendar date of `check_in_at`
- `check_in_at` plus `session_limit_hours`, when that value is 4 or 5

The closer uses that check-in day's 5:00 PM even when the visit is still open after midnight. It does not move the end to the next day's 5:00 PM.

When the database clock is at or after that instant, the closer locks the visit row. If the visit is still open, it sets `check_out_at` to the scheduled instant, sets `visit_status` to `completed`, writes the `check_out` event, and writes audit action `attendance.auto_logout`. `details` include `visit_id`, `koha_patron_id`, `department_id`, and `reason` (`closing_time` or `session_limit`). They do not include the card number.

A `needs_review` visit is still open, so the closer completes it the same way. After that write, the visit is no longer on Exceptions. Staff can still find it in History.

If both ends fall on the same instant, the reason is `closing_time`.

A visit that is already `completed` or `corrected` is left alone. Two overlapping closers cannot write two checkouts.

Staff correction stays available for a wrong recorded time. Automatic close is the approved institutional checkout for a forgotten scan-out. Stale highlighting still applies only while a visit remains open.

## When the closer runs

On API startup, a background loop calls the closer about every 60 seconds. Scan and heartbeat call the same closer before their current work. After a process restart, the next scan, heartbeat, or loop pass closes overdue visits and still stores the scheduled checkout time.

A closer failure is logged. The visit stays open until a later successful pass. The visit is not marked completed unless the checkout write commits.

## Scan after closing time

The scan route still accepts `cardnumber` and `idempotency_key`. Before check-in, the server closes due visits.

If the Manila time is at or after 17:00:00 and the patron has no open visit, the result is `library_closed`. The route writes a receipt with that result and does not insert a visit. The receipt check constraint adds `library_closed`. The body is `{ "result": "library_closed" }`. It does not include `patron_label`.

If the patron still has an open visit at or after 17:00:00, the closer completes that visit first. The scan then returns `library_closed` and does not open a new visit.

A scan before 17:00:00 keeps the current check-in and check-out rules, after the closer has already completed any visit whose scheduled end has passed. If a group limit has already closed the visit, the next scan is a new login.

The 3-second debounce and an idempotency replay keep the original result. A repeated `library_closed` scan returns `library_closed` again and does not open a visit.

`ScanOut.result` adds `library_closed`. Business refusals stay HTTP 200.

## Session limit API

`GET /api/v1/attendance/session-limits` requires `attendance.session_limits.manage`. The body is:

```json
{
  "student_limit_hours": 4,
  "faculty_limit_hours": 5,
  "updated_at": "2026-12-12T05:13:00+00:00",
  "updated_by": "3fa0c2d0-0d4a-4d1a-9c2e-1b7a9d4e2f11"
}
```

`student_limit_hours` and `faculty_limit_hours` are `4`, `5`, or `null`. Until the first save, `updated_at` and `updated_by` are `null`.

`PUT /api/v1/attendance/session-limits` requires the same permission and the staff CSRF cookie. The body is `{ "student_limit_hours", "faculty_limit_hours" }`. A value other than `null`, `4`, or `5` is HTTP 422, code `invalid_limit`, message `Choose no limit, 4 hours, or 5 hours.` A missing permission is the existing 403. A database failure is HTTP 503, code `attendance_unavailable`, message `Attendance is unavailable. Try again.`

The write updates both rows, stores the staff user and time, and writes audit action `attendance.session_limits.update` with the new values. The response matches the GET body.

## Screens

The Attendance desk gains a **Session limits** tab when the user has `attendance.session_limits.manage`. The other tabs stay.

The tab shows two cards, Students and Faculty / staff. Each card has a shadcn Select with No limit, 4 hours, and 5 hours. Save sends both values. The page shows the last update time in `Asia/Manila`. Empty, loading, and error states use the existing desk patterns.

The kiosk clock shows the device's local time as `h:MM:SS AM` or `h:MM:SS PM`, with seconds, updated every second. The date line stays. Staff history and exports stay on `Asia/Manila`.

When the scan result is `library_closed`, the station shows:

- “The library is closed.”
- “Students and faculty were logged out automatically. Please see library staff if you need help.”

The message stays 4 seconds, then the ready instruction returns. The ID field clears and refocuses, as with other completed scans. The locked station stays active. Staff unlock is unchanged.

Active and History show the automatic checkout time after the closer runs. The visit status is Completed.

## Tests

API tests use the existing fake Koha client and a frozen Manila clock.

- A visit with no group limit closes at 5:00:00 PM Manila when the closer runs at 5:01 PM.
- A student visit with a 4-hour limit that started at 10:00 AM closes at 2:00:00 PM.
- A student visit with a 4-hour limit that started at 2:00 PM closes at 5:00:00 PM.
- A faculty visit uses the faculty limit, not the student limit.
- Changing a group limit does not change `session_limit_hours` on an already open visit.
- A scan at 5:00 PM returns `library_closed`, writes no visit, and leaves the kiosk session active.
- A scan at 5:00 PM for a patron who still has an open visit closes that visit at 5:00:00 PM and returns `library_closed`.
- A visit still open the next morning closes at 5:00:00 PM on its check-in day.
- A `needs_review` visit that reaches its scheduled end becomes `completed` and leaves Exceptions.
- A debounce copy and an idempotency replay of `library_closed` return `library_closed` and write no visit.
- Librarian and Department Head receive 403 on GET and PUT of session limits.
- PUT with `3` or `6` returns 422.
- Responses, receipts, and audit `details` contain no card number.
- Existing debounce, unlock, correction, and staff-cookie tests still pass.

Browser tests cover:

- The station clock text matches a 12-hour time with seconds and AM or PM, and it changes within about two seconds.
- A `library_closed` scan shows “The library is closed.” and the automatic-logout sentence.
- The Session limits tab is absent without `attendance.session_limits.manage`.
- Save on that tab sends the two selected values.

## Outside this slice

- Per-person session limits.
- Unlocking or expiring the locked station at 5:00 PM.
- A department-specific closing time, holiday calendar, or Saturday exception.
- Celery or another background worker.
- Module 24 analytics screens. Auto-closed visits count as completed visits there, because they have a checkout time.
- NFC hardware and operating-system kiosk lockdown.
