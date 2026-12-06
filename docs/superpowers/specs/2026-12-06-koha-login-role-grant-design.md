# Koha login role grant

Date: 2026-12-06
Status: approved

## Purpose

A person who signs in with Koha and has no Library Hub role yet receives one role during that login. They land in the app. They do not see “You are signed in. A librarian still needs to assign your access.”

This replaces two rules in `docs/superpowers/specs/2026-12-06-koha-patron-auth-design.md`:

- A Koha login does not grant librarian or administrator access.
- When the user has no role assignment, only a category listed in `KOHA_STUDENT_CATEGORIES` becomes Student. Any other category leaves the new user with no permissions.

Password checks, patron status checks, session cookies, CSRF, and route permission checks stay as they are. A saved role assignment is not replaced.

## Grant

The grant runs inside login, after the Library Hub user exists and before the session row is inserted. It runs for a newly created user and for a user who already exists. It runs only when that user has zero rows in `user_role_assignments`.

`KOHA_STUDENT_CATEGORIES` stays a comma-separated list of Koha `category_id` values, trimmed, case-sensitive, and empty by default.

- If `category_id` is in that list, the login assigns Student with a null department.
- Every other `category_id`, including `ADMIN` and a missing or blank `category_id`, assigns Library Administrator with a null department.

One assignment row is inserted. `assigned_by` stays null. No department row is created. No second role is added on a later login.

An account that already has any role assignment is unchanged, including a Librarian, a Student, or a Super Administrator whose Koha category would map the other way.

## Landing

Library Administrator includes `dashboard.view`, so the first permitted staff destination is `/dashboard`. Student includes only `student.view`, so the destination is `/student`.

`/welcome` and its sentence stay in the app for a signed-in account that still has no permitted navigation item. A normal Koha login no longer produces that account. Opening a module the role cannot use still shows Access denied.

Library Administrator can open Staff & Roles because that role includes `staff.view`. Changing another person’s role still requires Super Administrator. This slice does not grant Super Administrator.

## Tests

- A new patron whose `category_id` is `ADMIN` receives Library Administrator and a login payload that includes `dashboard.view`.
- A new patron whose `category_id` is listed in `KOHA_STUDENT_CATEGORIES` receives Student and `student.view` only.
- A patron with a blank `category_id` receives Library Administrator.
- An existing user with zero role assignments and `category_id` `ADMIN` receives Library Administrator on the next login.
- An existing Librarian assignment stays Librarian when that patron’s category is `ADMIN`.
- With `KOHA_STUDENT_CATEGORIES` empty, `ADMIN` receives Library Administrator.
- The web landing helper sends a Library Administrator permission list to `/dashboard` and does not send it to `/welcome`.
