# Visitor statistics

Date: 2026-12-12
Status: pending review

## Purpose

Give Department Head, Library Administrator, Super Administrator, and Auditor a visitor statistics page built from the attendance visits the kiosk already stores. The page shows current open visits, visit totals, unique visitors, completed hours, arrival charts, and the most active students and faculty. Staff who may see identifiable records can also open a visit list, a student detail sheet, and named reports.

The page is read-only. It does not close, correct, or invent a checkout. The Attendance desk at `/attendance` stays the place for live visits, devices, the kiosk, session limits, and corrections.

## Decisions

- The page lives at `/analytics`, in the Insights group of the staff sidebar, labeled Visitor statistics. `/reports` stays the existing reports page. `/attendance` stays the operations desk.
- Access uses a new permission, `attendance.analytics.view`, granted to Department Head, Library Administrator, Super Administrator, and Auditor. Librarian does not receive it. Student receives none of these permissions.
- Identifiable records, student details, and the most-active tables also require `attendance.records.view`. CSV and Excel also require `attendance.records.export`.
- Department scope comes from the staff shell. The browser does not send a department id. A department id in the query string is ignored. When the shell is All departments, breakdowns compare the viewer's authorized departments. A location Select can narrow the current scope.
- Records is one row per visit, with a student detail sheet. The desk History tab stays the operational list.
- Identifiers match the desk: full `koha_patron_id` and `patron_label`. Card numbers stay out of responses, exports, and audit details. Masking waits for a university disclosure rule.
- A visit belongs to the Manila calendar date of `check_in_at`. An overnight stay is one visit on the check-in day. Completed duration still uses both timestamps, including time after midnight.
- Stale and unclosed visits are counted and listed. A review link opens the Exceptions tab on `/attendance`. Analytics does not correct visits.
- Numbers come from live PostgreSQL queries on `attendance_visits` and `attendance_events`. There is no new attendance table, no Redis cache, and no scheduled rollup.
- Most-active grouping uses `patron_group` stored at check-in. Visits with a null group are classified from Koha with the existing category-name rule. If Koha cannot answer, stored groups still appear and the page says the older visits were left out.

## Permissions

The next Alembic revision inserts `attendance.analytics.view` in module `attendance`.

| Code | Librarian | Department Head | Library Administrator | Super Administrator | Auditor |
|---|---|---|---|---|---|
| `attendance.analytics.view` | no | yes | yes | yes | yes |

FastAPI enforces the permission on every analytics endpoint. Hiding the sidebar item is not the control. A caller without the permission receives 403. A caller without `attendance.records.view` can load aggregate cards and charts, and cannot load Records, student detail, most-active rows, or exports. A caller without `attendance.records.export` cannot download CSV or Excel.

Auditor already has `attendance.records.view` and does not have `attendance.records.export`, so Auditor sees named rankings and cannot export. Department Head, Library Administrator, and Super Administrator already have both record permissions.

## Navigation and page

The sidebar item is group Insights, label Visitor statistics, href `/analytics`, permission `attendance.analytics.view`.

The page has three areas, sharing one date-range Select and one location Select. Both controls are shadcn Select components.

**Analytics.** Always visible to someone who can open the page.

**Records.** Visible only with `attendance.records.view`.

**Reports.** Visible to someone who can open the page. The download actions stay hidden without `attendance.records.export`.

Date presets are Manila calendar ranges: Today, Yesterday, This Week, This Month, and Custom. This Week starts Monday and runs through today. This Month runs from the first of the month through today. Custom is an inclusive start and end date, at most 366 days. The location Select lists All locations plus each distinct `location` on visits inside the shell scope. Current Term, academic year, semester, and academic classification stay hidden until the university supplies an approved calendar and identity source.

## Metric rules

All calendar grouping uses `Asia/Manila`. The `as of` time is PostgreSQL `clock_timestamp()`. Scan receipts are not visits and are not counted. A visit the kiosk already closed at 5:00 PM, or at a stored group limit, has `check_out_at` set, so it counts as a completed visit. Analytics does not write that checkout.

**Total visits.** Visit rows whose check-in falls in the selected Manila days, including `completed`, `active`, `needs_review`, and `corrected`.

**Unique visitors.** Distinct `koha_patron_id` among those visits.

**Active students.** Visits in the current department and location scope whose status is `active` or `needs_review`. This count ignores the selected date range and shows the `as of` time. The card label says these are visits open now.

**Completed duration.** A visit contributes duration only when `check_out_at` is present. That includes `completed` visits and `corrected` visits that have a checkout time. A `corrected` visit with no checkout time stays in visit counts and stays out of duration totals. `active` and `needs_review` visits stay out of duration totals.

**Completed library hours.** Sum of `check_out_at - check_in_at` for completed-duration visits whose check-in is in range.

**Average and median duration.** Mean, and PostgreSQL `percentile_cont(0.5)`, of those same completed durations. Empty when the range has no completed-duration visits. These numbers appear in Reports, not as Analytics cards.

**Peak visiting hour.** The Manila hour, 0 through 23, with the most check-ins in range. A tie uses the earlier hour. This number appears in the peak-hours report and in the hourly chart, not as an Analytics card.

**Peak visiting day.** The Manila date in range with the most check-ins, and the weekday from Monday through Sunday with the most check-ins. A tie uses the earlier date or weekday. These numbers appear in Reports, not as Analytics cards.

**Open and stale.** Open count is the same set as Active students. Stale count is the subset whose check-in is at least `ATTENDANCE_STALE_AFTER_HOURS` before the `as of` time. The threshold stays the existing setting, default 12 hours. Stale is a badge, not a stored status. These counts appear on Records and in the stale report, not as Analytics cards.

**Active elapsed time.** For an open visit, `as of - check_in_at`. It is labeled as open elapsed time and is not added to completed hours.

**Duration bands.** Completed-duration visits only: under 30 minutes, 30 to 60 minutes, 1 to 2 hours, 2 to 4 hours, and over 4 hours. A duration of exactly 30 minutes falls in 30 to 60. The same boundary rule applies at 60 minutes, 2 hours, and 4 hours.

**Department and location breakdown.** When the shell is All departments, group active open visits and in-range visit counts by department. Otherwise group them by location.

**Empty ranges.** Counts are zero. Averages and medians are empty. Charts show an empty state and do not draw a series.

## Analytics area

Four cards, in this order: Active students, Total visits, Unique visitors, Completed hours.

Charts under the cards:

- Check-ins by Manila hour, as a bar chart.
- Visits by weekday, Monday through Sunday, as a bar chart.
- Duration bands, as a bar chart.
- Department or location breakdown, as a bar chart. The title says which grouping is in use.

Each chart has a title, axis labels, the selected date range, and an empty, loading, and error state. A table equivalent lists the same buckets for people who do not use the chart.

Peak hour, peak day, Open / stale, and Average duration are not cards on this area.

## Most active students and faculty

This block sits under the Analytics charts. It is rendered only when the viewer has `attendance.records.view`.

A Students / Faculty-staff switch selects the group. A visit with `patron_group` of `student` or `faculty_staff` uses that stored value. A visit with a null `patron_group` is classified from Koha: after `casefold()`, a category name containing `student` is a student, and a name containing `faculty`, `staff`, or `teacher` is faculty/staff. Any other category stays out of both tables. If Koha cannot classify the older visits, the tables still show people with a stored group, and the page says the older visits were left out. People who remain unclassified stay out of both tables.

Each group has two tables, each showing the top 10 for the current date range, department scope, and location filter:

- Most visits: rank, name, patron id, visit count, completed hours. Rank is visit count, then completed hours, then patron id.
- Most completed hours: rank, name, patron id, completed hours, visit count. Rank is completed hours, then visit count, then patron id.

Visit count uses the same check-in-date rule as Total visits. Hours use completed-duration visits only. Selecting a row opens the same student detail sheet as Records.

## Records

Visible with `attendance.records.view`. The toolbar adds a Status Select and a student search. Search matches `patron_label` or `koha_patron_id`. The table is server-paginated at 20 rows per page.

Columns: student name and patron id, location, check-in, check-out, duration, status, visit count for the selected period, and completed hours for the selected period. An open visit shows elapsed time labeled as open, not as completed duration. A stale visit shows a stale badge.

Selecting a row opens a sheet with that student's period totals and visit history for the same filters. The sheet shows the full patron id. Corrections stay on the Attendance desk. A stale row links to `/attendance?tab=exceptions`.

## Reports

The report picker is a Select. The report ids are `daily`, `monthly`, `peak_hours`, `breakdown`, `active`, `stale`, `student_history`, `library_hours`, and `duration`. Their labels are Daily attendance, Monthly attendance, Peak visiting hours, Department or location attendance, Active visits, Stale and unclosed visits, Student attendance history, Total library hours, and Average and median duration.

Term reports stay hidden. The preview uses the same metric rules as Analytics. The metadata line lists the report title, the source (`attendance_visits`), the generation time, `Asia/Manila`, the applied filters, which visits are included, and that the figures were computed at generation time.

CSV and Excel use the same filters, scope, and counting rules. They require `attendance.records.export`. A successful export writes audit action `attendance.export`, the same action as the desk export, with the filters and row count in `details`. `details` do not include a card number. There is no PDF export in this slice.

## API

The browser calls FastAPI only. The routes, all under `/api/v1/attendance/analytics`, are:

- `GET /summary` for the four cards and the `as of` time
- `GET /charts` for the hourly, weekday, duration-band, and breakdown series
- `GET /rankings` for the two top-10 tables of one group
- `GET /records` for the paginated visit list
- `GET /students/{koha_patron_id}` for the detail sheet
- `GET /reports/{report_id}` for a report preview
- `POST /exports` for CSV or Excel

Every route requires `attendance.analytics.view` and applies the shell department scope. `/rankings`, `/records`, and `/students/{koha_patron_id}` also require `attendance.records.view`. `/exports` also requires `attendance.records.export`. Query parameters carry the date preset or custom dates, the location, and, where relevant, status, student search, group, page, and report id. They do not carry a department id.

Invalid custom dates return 422. A missing permission returns 403. A database error returns 503 with code `attendance_unavailable` and the message `Attendance is unavailable. Try again.` A Koha failure on rankings returns the stored-group rows plus a flag that older visits were omitted. It does not fail the summary or chart routes.

## Errors and empty states

Each card, chart, table, and report has a loading state, an empty state, and an error state with a retry action. A failed summary does not hide a chart that loaded. A failed chart does not clear the cards.

An empty range shows zero counts and the empty chart state. A range longer than 366 days, or an end date before the start date, is rejected before a query runs.

## Testing

Tests use a known fixture of visits and assert:

- A visit counts on the Manila date of check-in, and an overnight stay counts once.
- Active students ignore the selected range and include `active` and `needs_review` only.
- Open visits are excluded from completed hours. A visit closed by the kiosk at the scheduled checkout is included, using that stored `check_out_at`.
- A corrected visit with no checkout time is counted as a visit and excluded from hours.
- Duration-band boundaries place an exact boundary in the higher band.
- A stored `student` or `faculty_staff` group is used without calling Koha. A null group is classified from Koha. An unclassified category appears in neither ranking.
- When Koha fails, stored-group rankings still return and the omitted-older-visits flag is set.
- Ties break by the other metric, then patron id, and each table returns at most 10 rows.
- A department head cannot read another department by adding a department id.
- Librarian receives 403. Auditor can read rankings and cannot export. A caller without `attendance.records.view` can read summary and charts and cannot read records or rankings.
- CSV and Excel row counts match the same filters, and the export audit row has action `attendance.export` and no card number.
- The sidebar shows Visitor statistics only when `attendance.analytics.view` is present, and the page states render for loading, empty, and error.

## Out of scope

- Academic term, semester, and classification filters.
- PDF export.
- Masked patron ids.
- Correction, close, or checkout writes from this page.
- A new summary table or a background rollup job.
- Changes to the kiosk, session limits, or the Attendance desk tabs.
