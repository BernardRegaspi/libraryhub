# Central dashboard

Date: 2026-12-06
Status: pending review

## Purpose

Module 3 gives staff an operational overview on `/dashboard`. The page replaces the placeholder in `apps/web/app/(app)/dashboard/page.tsx`. Layout follows the dashboard view in `plan/prototype1.html` for the blocks this system can fill from Koha or Library Hub.

Department scope comes from the staff shell selector. The page adds a date preset that applies to the circulation chart and its total. Snapshot cards stay current Koha counts.

This slice leaves attendance out. It does not read `library_visits`, attendance routes, or NFC data, and it does not add attendance cards. Announcements, open/closed hours, and measured latency stay off the page because those sources do not exist yet. The sections are separate components, so a later attendance module can add its own block without a new shell.

## Page

The existing staff shell, sidebar, and `dashboard.view` gate stay. A denied user still sees `AccessDenied`.

The header keeps the current greeting and Manila date. The description names the active department, or "All departments" when the session department is empty. Header actions, in order:

- Date preset select: Today, Last 7 days, Last 14 days, Last 30 days. Default is Last 14 days.
- Refresh.
- Search catalog, when the user has `catalog.view`.
- Circulation desk, when the user has `circulation.view`.

The body is one client view using TanStack Query. The query key is the preset plus the session department id. Changing either preset or department shows skeletons until the new payload arrives. Refresh keeps the current figures on screen and marks the Refresh button pending.

Blocks render in this order. A null payload field removes that block. The page does not reserve an empty slot for it.

1. Koha alert, when Koha status is `unavailable`.
2. Unmapped-branch notice, when the selected department has `branch_mapped` false.
3. Snapshot cards for each non-null snapshot, in this order: items, active loans, overdue loans, open holds, registered patrons. Two columns on small screens. From the large breakpoint, the grid has one column per visible card, up to five.
4. Source line under the cards when at least one snapshot is present: `Source: Koha · checked {time}`. The time is `generated_at` in Asia/Manila. The line does not say the figures are live.
5. Circulation card, when `circulation` is present. Title, department, preset dates, range total, and a Recharts bar chart. A present series whose total is 0 stays on the page and says "No checkouts in this range."
6. Department comparison, when `comparison` is present. Otherwise a quick-actions card.
7. Recent activity.
8. Koha and PostgreSQL status.

Quick actions link to Circulation, Patrons, Inventory, and Reports. Each link requires that module's view permission. When the user has none of those permissions, the quick-actions card is absent. Catalog stays in the header.

Icons use Hugeicons, the set already installed and configured for shadcn. This slice does not add `lucide-react`.

New shadcn components are `chart`, `badge`, and `alert`, generated with the existing `apps/web/components.json`. Cards, select, button, and skeleton are the components already in `apps/web/components/ui`.

Chart bars expose a tooltip with the Manila date and the checkout count. They do not navigate. A 30-day axis labels every fifth day. Seven-day and fourteen-day axes label every day. Colors come from the theme tokens the shadcn chart component already uses. The chart does not run an extra animation.

Comparison is a horizontal stacked bar for mapped departments. One series is active loans. A second series is overdue loans, drawn only for rows whose overdue count is present. Mapped departments with a null overdue count still show the active-loan bar. Unmapped departments are listed under the chart with no bar and no zero. The legend names only the series that are drawn.

Activity lines show the action label and the staff display name, plus the Manila time. Action labels are Checkout, Check-in, and Renew. Lines do not show a patron id or card number. An empty list says "No circulation activity for this scope."

The Koha status cell shows Connected, Partial, Unavailable, or Not checked. Partial is the badge for `degraded`. Not checked is the label for `not_checked`. The Koha-down alert renders only for `unavailable`. PostgreSQL on a successful response shows Healthy. A Details link to `/integrations` renders only when the user has `integrations.view`.

Loading uses skeleton blocks for the card grid, the chart, and the two lower sections. A failed request shows an alert with the API `message` and a Retry button. The Koha alert reads: "Koha is not responding. Library Hub activity is still shown. Koha metrics are hidden until the next successful check." The unmapped notice reads: "This department has no Koha branch mapping. Koha metrics stay hidden until a branch code is set."

The responsive layout stacks the lower sections into one column below the large breakpoint.

## API

`GET /api/v1/dashboard`

Query parameters:

- `range`: `today`, `7d`, `14d`, or `30d`. Omitted means `14d`. Any other value is HTTP 422, code `invalid_range`, message "Choose today, 7 days, 14 days, or 30 days."
- `refresh`: optional boolean, default false. `true` skips the cache read and stores the new payload.

The route requires `dashboard.view`. Department scope is the session `active_department_id`. Callers cannot pass a department id.

- An empty session department is system-wide only when the user can select all departments.
- An empty session department for anyone else is HTTP 403, code `department_required`, message "Select a department to view this dashboard."
- A user without `dashboard.view` receives the existing permission denial.

A database failure is HTTP 503, code `dashboard_unavailable`, message "The dashboard is unavailable. Try again." Error bodies use the same `detail` object as circulation: `code` and `message`.

A Koha outage is HTTP 200. Snapshot, circulation, and comparison fields that depend on Koha are null. Activity is still returned. Koha status is `unavailable`.

### Response

`generated_at` is timezone-aware. `timezone` is `Asia/Manila`. `range_start` and `range_end` are Manila dates, inclusive.

`department` is `{ id, name, branch_mapped }`. For all departments, `id` is null, `name` is "All departments", and `branch_mapped` is true.

`koha.status` is `connected`, `degraded`, `unavailable`, or `not_checked`. `postgres.status` on HTTP 200 is `healthy`. Both objects include `checked_at`. After a Koha call, `checked_at` is `generated_at`. For `not_checked`, `checked_at` is null.

`snapshots` always has these keys. Each value is an integer or null:

- `items`
- `active_loans`
- `overdue_loans`
- `open_holds`
- `patrons`

`circulation` is null, or `{ total, days }`. `days` lists every Manila date in the window, oldest first, each as `{ date, checkouts }`. `total` is the sum of `checkouts`.

`comparison` is null, or a list ordered by department name. Each row is `{ department_id, name, code, branch_mapped, active_loans, overdue_loans }`. Counts are integers or null. Inactive departments are excluded.

`activity` is a list of at most six objects: `{ id, action, occurred_at, actor_name }`. `action` is `checkout`, `checkin`, or `renew`.

The schema has no attendance, visit, announcement, hours, or latency fields.

### Koha counts

Every count is one Koha request with `_per_page` of 1. The count is `X-Total-Count`. The service does not follow pages to total a collection.

Item counts use the inventory query: `GET /items` with `q` of `{ "home_library_id": "<branch>" }` for a department, and with no library clause for all departments.

Patron counts use `GET /patrons` and `build_patron_query` with `library_id` set to the branch for a department, and with no library clause for all departments.

Active loans use the existing open-checkout request: `GET /checkouts` with `_per_page` of 1 and no `checked_in` parameter. A department adds `q` of `{ "library_id": "<branch>" }`. All departments omit that clause.

Overdue loans use that same request with `q` of `{ "due_date": { "<": "<Manila date>" } }`. A department puts `library_id` and `due_date` under one `-and` clause. Open holds use one `GET /holds` with `_per_page` of 1 and `q` of `{ "status": { "-not_in": ["filled", "cancelled"] } }`. The service does not walk patrons to sum their holds, and it does not send a second holds request without that status filter.

The daily series sends one checkout count per Manila day. The bounds are that Manila midnight and the next Manila midnight, sent as `checkout_date` with `-between`. A department includes `library_id` in that same query. Today is included. `today` is one day, `7d` is seven days, `14d` is fourteen, and `30d` is thirty.

Checkout probes run in this order: active loans, overdue, then the first series day. A `library_id` rejection on active loans skips the overdue checkout probe and the series.

Probes stop early:

- The first day of the series is requested before the other days. A rejected date filter, or a rejected department `library_id` on that probe, sets `circulation` to null and does not request the remaining days.
- A rejected holds query sets `open_holds` to null.
- A rejected overdue filter sets `overdue_loans` to null. On an all-departments comparison, overdue values are null and the active-loan bars remain.
- A rejected department `library_id` filter on active loans sets `active_loans` to null for a single department, and sets `circulation` to null. For all departments, `comparison` is null and no further department checkout probes run.

A selected department with a blank `koha_branchcode` does not call Koha. Branch-scoped snapshot and circulation fields are null, and `branch_mapped` is false. Koha status is `not_checked`.

Koha status after calls that were attempted:

- `unavailable` when every Koha call failed to connect, timed out, or returned a server error.
- `degraded` when Koha answered and at least one attempted metric is null because the filter was rejected.
- `connected` when every attempted metric returned a count.

HTTP 200 from Koha with a missing or non-numeric `X-Total-Count` makes that metric null and the status `degraded`.

### Activity

Activity reads `circulation_requests` with status `completed`, newest `updated_at` first. `occurred_at` is `updated_at`. `actor_name` is the acting user's `display_name`. A missing user uses "Staff".

A department view includes a request when the acting user has a role assignment for that department. A request can appear on more than one department dashboard when that user is assigned to more than one department, because `circulation_requests` does not store a department. All departments includes every completed request. The payload does not include `patron_id` or the result JSON.

### Cache

The cache is process-local, keyed by scope (`all` or the department id), `range`, and the Manila date. Time to live is 60 seconds. It stores an HTTP 200 payload whose Koha status is `connected`, `degraded`, or `not_checked`. It does not store `unavailable`, HTTP 403, HTTP 422, or HTTP 503. `refresh=true` bypasses the read and replaces the entry. Workers do not share the cache.

## Testing

API tests use the existing HTTPX mock transport. They cover:

- The range allowlist, Manila windows, and the thirty-day cap.
- Session department scope, including HTTP 403 when no department is selected and the user cannot view all departments.
- Item and patron counts using the existing query shapes and `X-Total-Count`.
- A rejected loan, hold, or checkout-date probe nulls that metric, stops later day probes, and marks Koha `degraded`.
- An unreachable Koha returns HTTP 200 with Koha `unavailable`, null Koha blocks, and activity intact.
- A blank branch code skips Koha, returns null branch-scoped metrics, and sets Koha status to `not_checked`.
- Comparison is present only for an all-departments session. Unmapped departments are flagged. Null overdue is not stored as zero.
- Activity returns at most six completed requests, scoped by staff assignment, with no patron card number.
- A second call within 60 seconds does not call Koha. `refresh=true` does.
- `dashboard.view` is required.
- The response schema has no attendance fields.

The web test is a `node:test` module at `apps/web/lib/dashboard/` and is added to the web `test` script. It decides which blocks render from a payload, including an all-null Koha payload and a zero-checkout series, and it asserts that attendance is not a block.

Implementation verification also runs the API tests, the web typecheck, lint, and test script, the web production build, and a browser pass of the dashboard at desktop, tablet, and mobile widths. The browser pass covers loading, the Koha alert, the zero-checkout chart, an unmapped department, and a populated payload.

## Files

- `apps/api/app/api/routes/dashboard.py`
- `apps/api/app/schemas/dashboard.py`
- `apps/api/app/services/dashboard.py`
- Koha count helpers on the existing client
- Router export in `apps/api/app/api/routes/__init__.py` and `include_router` in `apps/api/app/main.py`
- `apps/web/app/(app)/dashboard/page.tsx`
- `apps/web/components/dashboard/`
- `apps/web/lib/dashboard/`
- `apps/web/components/ui/chart.tsx`, `badge.tsx`, and `alert.tsx`
- API tests and the web view-model test

## Out of scope

Attendance, NFC, and visit statistics. Announcements. Operating hours and open/closed status. Latency. New PostgreSQL tables. Changes to `circulation_requests`. Koha writes. WebSockets. A second department control on the dashboard.
