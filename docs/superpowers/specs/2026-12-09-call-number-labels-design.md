# Call number labels and sticker printing

Date: 2026-12-09
Status: approved

## Purpose

Librarians search Koha items, queue them, and print call-number stickers. The printed sheet follows `plan/libraryhub-call-number-labels.html`: an A4 portrait page of 20 stickers, five columns by four rows, a Georgia call number on white, and a collection-color strip underneath.

Koha remains the source of bibliographic and item data. Printing does not create, update, or delete Koha records. PostgreSQL stores the shared color legend and one organization layout template. The print queue, copy counts, manual sticker text, unsaved layout edits, zoom, and current page stay in the browser.

The prototype sidebar, role switcher, sample items, and outage checkbox are not part of the product. The page uses the existing staff shell.

## Page

Route: `/labels`.

Navigation: a Library item labeled "Call Number Labels", shown when the session has `labels.view`. Breadcrumb: Catalog / Call Number Labels. The icon is a Hugeicons tag icon. This slice does not add `lucide-react`.

The page is gated like the other staff modules. A session without `labels.view` sees `AccessDenied`.

The screen follows the prototype inside the shell:

- Toolbar, in order: Add Items, Select All, Clear Selection, Reset Layout, Refresh Preview, Print Preview, Print Labels.
- A two-column body. The preview takes the remaining width. The control column is 400 px and contains Print configuration, Label color legend, Selected items, and Print actions.
- Below the `xl` breakpoint the control column stacks under the preview.
- The item table sits under both columns.

Controls use the existing shadcn components. Feedback toasts use Sonner. The sticker sheet itself is black, white, and Georgia, independent of the shell theme.

A session with `labels.view` and without `labels.print` can open the page, search, and read the legend. Select, queue edits, layout edits, test page, and print stay disabled.

## Permissions

The migration seeds these permissions and grants:

| Permission | Roles |
|---|---|
| `labels.view` | Librarian, Department Head, Library Administrator, Super Administrator, Auditor |
| `labels.print` | Librarian, Department Head, Library Administrator, Super Administrator |
| `labels.manage_colors` | Library Administrator, Super Administrator |
| `labels.manage_templates` | Library Administrator, Super Administrator |

Student receives none of these.

Department scope uses the staff shell's active department. The labels API does not accept a department id from the client.

- A selected department limits Koha item queries to that department's `koha_branchcode` as `home_library_id`.
- An empty session department is allowed only when the user can select all departments. The Koha `q` object then uses `-or` across `home_library_id` for the branches that user may access, so paging stays one result set.
- An empty session department for anyone else is HTTP 403, code `department_required`, message "Select a department to print labels."
- A department with no `koha_branchcode` returns no items and the page says that department has no Koha branch mapping.

The labels item payload includes the barcode for any caller with `labels.view`. The catalog barcode rule is unchanged.

## Data

### PostgreSQL

`label_color_groups`

- `id` UUID
- `code` text, unique, one of `general`, `master`, `under`
- `name` text
- `sort_order` integer

`label_color_rules`

- `id` UUID
- `group_id` UUID, foreign key to `label_color_groups`
- `code` text
- `display_name` text
- `color` text, a `#RRGGBB` hex color
- `enabled` boolean
- `sort_order` integer

Enabled codes are unique, case-insensitive, via a partial unique index on `lower(code)` where `enabled` is true.

`label_templates` has one row.

- `paper` one of `A4`, `Letter`, `Legal`, `A5`
- `orientation` `portrait` or `landscape`
- `columns` and `rows` integers
- `sticker_width_mm`, `sticker_height_mm`, `upper_height_mm`
- `horizontal_align` and `vertical_align`, each `center` or `start`
- `margin_left_mm`, `margin_top_mm`
- `offset_x_mm`, `offset_y_mm`
- `font_family` one of the four families below
- `max_font_pt`, `line_height`, `border_mm`
- `show_collection` boolean, `show_year` boolean

There is no `label_print_batches` table. Queue rows are not stored.

The seed template is the prototype default:

| Setting | Value |
|---|---|
| Paper | A4 (210 mm by 297 mm) |
| Orientation | Portrait |
| Columns, rows | 5, 4 |
| Sticker | 38 mm by 60 mm |
| Upper section | 39 mm |
| Alignment | Center, center |
| Margins | Left 10 mm, top 20 mm |
| Offsets | 0, 0 |
| Font | Georgia, Times New Roman, serif |
| Max font size | 15 pt |
| Line height | 1.15 |
| Border | 0.3 mm |
| Show collection, show year | true, true |

Other paper sizes: Letter 215.9 by 279.4 mm, Legal 215.9 by 355.6 mm, A5 148 by 210 mm. Landscape swaps width and height.

Font choices:

- `Georgia, "Times New Roman", serif`
- `"Times New Roman", Times, serif`
- `"Playfair Display", Georgia, serif` — Playfair is a local font asset. The page does not load it from a CDN.
- `Arial, Helvetica, sans-serif`

The seed legend matches the prototype. Display name equals the code. Every seed rule is enabled.

General Library Collections: FIL `#FFFF00`, CIR `#FFFFFF`, GNR `#00B0F0`, RES `#ED7D31`, BKL `#7030A0`, FIC `#C00000`, NON FIC `#70AD47`.

Masteral Thesis: PHD `#806000`, MED `#FF4DB8`, MBA `#FFFF00`, MSC `#C00000`, MAN `#70AD47`.

Undergrad Thesis: CEA `#FFFF00`, CLA `#FFFFFF`, CTE `#00B0F0`, CME `#4472C4`, COA `#7030A0`, CCJE `#C00000`, CHCE `#70AD47`, CIBM `#ED7D31`.

Amber `#FFC000` is available in the color picker for a new rule. It is not a seed rule.

### Audit

Writes use `audit_logs` with `module` `labels`.

- `labels.colors.update` when the legend is saved. `details` lists the enabled codes. It does not include item data.
- `labels.template.update` when the organization template is saved. `details` is the saved template.
- `labels.print` when the browser reports a print. `details` is sticker count, page count, paper, orientation, and department id. It does not include titles, barcodes, call numbers, or Koha item ids.

## Koha items

The API calls the existing Koha client: `GET /items` with `x-koha-embed: biblio`. The department branch is `q.home_library_id`. For all departments, the query uses the branches the session may access.

Paging uses Koha `_page`, `_per_page`, and `X-Total-Count`. The table page size is 20.

Normalization reuses `normalize_koha_item`.

| Label field | Koha source |
|---|---|
| Item id | `item_id` |
| Barcode | `barcode`, then `external_id` |
| Call number | first present of `call_number`, `callnumber`, `itemcallnumber` |
| Collection code | `ccode` |
| Title, author, ISBN | embedded biblio |
| Publication year | biblio `copyright_date`, then `publication_year` |
| Item type | `item_type_id` and the embedded type description when present |
| Location | first present of `location`, `permanent_location` |
| Home library | `home_library_id` |

During implementation, a key-only check of this host's `GET /items` response is recorded in `docs/koha-integration.md` and in a labels allowlist, the same way catalog search fields are recorded. A candidate that is absent from that record is omitted from the UI and rejected by the API. Candidates are:

- Search: call number, barcode, title, author, ISBN, item number (`item_id`)
- Filter: collection code, item type, material type, location, publication year

Material type is offered only when the recorded item payload has a field that is not the item type. Title, author, ISBN, and year are searchable only when the recorded `GET /items` query accepts them. The API does not scan later Koha pages to imitate a missing query field.

Sort is sent as Koha `_order_by` only for a recorded sortable field. Any other column sort reorders the current page, and the table says "Sorted on this page."

Each queue entry is keyed by Koha item id and holds quantity, optional manual text, and a display snapshot. Refresh calls the resolve endpoint for those ids. An id Koha no longer returns keeps its snapshot and shows "This item is no longer in Koha." Removing the row drops it from the queue. Snapshots are not written to PostgreSQL.

## Call number formatting

Formatting runs in the browser. The server does not build sticker lines.

1. A manual override whose trimmed text is non-empty is split on newlines. Blank lines are dropped. That list is the sticker. State: `manual`.
2. A missing call number prints `NO CALL` and `NUMBER`. State: `missing`.
3. When the collection code is non-empty, the call number begins with that code plus one space, and the remainder is exactly three tokens, the lines are collection, classification, cutter, and year. `show_collection` false drops the first line. `show_year` false drops the year line. State: `split`.
4. Every other call number is one unchanged line. State: `preserved`. The table shows "Original kept."

A blank override is treated as no override. Revert clears the override. Applying text does not write to Koha.

The fitting rule is the prototype's. Usable width and height are the upper section minus 3 mm, converted to points at 2.835 pt per mm. The size starts at `max_font_pt` and steps down by 0.5 pt until the wrapped line count times size times line height fits, or until 5 pt. Wrapping assumes 0.62 em average character width and wraps on spaces. A token longer than the line adds extra wrapped rows.

## Color

An enabled rule matches when `lower(rule.code)` equals `lower(collection code)`. The lower strip uses that color. A white strip still has the black border.

No match, a disabled rule, or a missing collection code draws a hatched strip: 45-degree white and `#b8b8b8` bands, 1.2 mm each. The sticker shows an unmapped warning. The screen does not substitute another color.

A missing call number is a separate warning. If that item has a matching collection code, the strip still uses the matched color.

The three groups are fixed. The manage dialog cannot add or remove a group. It edits code, display name, group, color, and enabled, and can add or remove a rule. Save requires `labels.manage_colors`. Enabled codes must be unique after trim, compared case-insensitively. An empty code is rejected. Save replaces the rule set in one transaction and writes `labels.colors.update`.

The on-screen legend lists every rule, with disabled rules dimmed. The printed legend page lists enabled rules only, grouped in seed order: General Library Collections, Masteral Thesis, Undergrad Thesis.

## Sheet and print

Sheet geometry is a pure function shared by the preview and the print tree.

Grid width is `columns × (sticker width − border) + border`. Grid height uses the same formula. Centered alignment places the grid in the middle of the page. Start alignment uses the left and top margins. Offsets are added after alignment. Stickers are absolutely positioned in millimetres and share borders, so adjacent stickers have no gap.

A sticker is never split across pages. The starting position is 1-based and counts row by row from the top left. The first `start − 1` slots are blank, including slots on earlier pages. The last page may be short.

Input bounds, matching the prototype:

| Control | Range |
|---|---|
| Columns, rows | 1–12 |
| Sticker width | 10–150 mm |
| Sticker height | 10–200 mm |
| Upper section | 5–190 mm |
| Margins | 0–100 mm |
| Offsets | −10–10 mm |
| Max font size | 5–40 pt |
| Line height | 0.8–2 |
| Border | 0.1–1.5 mm |
| Starting position | 1–200 |

The lower strip height shown in the form is `max(0, sticker height − upper section − border)`.

If the grid, margins, or offsets leave the page, the preview says the layout exceeds the paper and gives the grid size and the page size. If the upper section leaves less than 1 mm plus the border for the strip, the preview says the upper section leaves no room for the color strip. Print confirmation repeats a layout-overflow warning.

Zoom is a CSS transform from 30% to 250%, plus Fit. Fit uses the preview pane width. Zoom does not change millimetre sizes.

Print uses the same sheet tree as the preview, without the on-screen warning badges. `@page` size is the paper width and height in millimetres and margin is 0. `print-color-adjust: exact` and `-webkit-print-color-adjust: exact` are set. Each sheet breaks after the page except the last. Print CSS hides the staff shell, toolbar, item table, control column, and toasts.

"Include a separate legend page" defaults off. When on, that page follows the sticker pages.

The test page uses the same grid with dashed borders, corner marks, cell numbers, and a caption that includes the column count, row count, sticker size, and measured grid width.

Print confirmation states the sticker count, page count, paper, and orientation. A batch of more than 40 stickers requires an extra confirmation. The dialog tells the librarian to enable background graphics, set scale to 100% / actual size, set margins to none, and choose the configured paper. Confirming opens the browser print dialog and then `POST /api/v1/labels/prints`. The audit row is written when the dialog opens. The browser does not report whether printing finished.

Reset Layout restores the saved organization template for this session. It keeps the legend-page checkbox as the user left it. Saving the organization template requires `labels.manage_templates` and writes `labels.template.update`. Session edits are not the organization template until that save.

## Queue actions

- Add Items scrolls to the table and focuses the search box.
- The row checkbox adds or removes that item. A new entry has quantity 1 and no override.
- The header checkbox selects or clears the current page only.
- Select All requests successive pages of the current query until 200 items are added or the result total is exhausted, and tells the librarian when more remain.
- Clear Selection empties the queue.
- Quantity is an integer from 1 to 99. Each copy is one sticker.
- Move up and move down reorder the queue. Print order is queue order.
- Edit label text opens the one-component-per-line editor and a sticker preview.
- An empty queue says "No stickers yet" and offers Add items.

## API

Prefix: `/api/v1/labels`. Error bodies use `detail.code` and `detail.message`.

`GET /config` requires `labels.view`. Returns the organization template, the legend, the recorded search and filter fields, and the recorded sortable fields.

`GET /items` requires `labels.view`. Query: `q`, `field`, the allowlisted filters, `page`, `sort`, `direction`. `page` starts at 1. `per_page` is fixed at 20. An unknown field or filter is HTTP 422, code `invalid_query`, message "That search is not available for items." The response is `{ items, page, per_page, total }`.

`POST /items/resolve` requires `labels.view`. Body: `{ item_ids: number[] }` with 1 to 200 ids. Response: `{ items, missing_ids }`. Ids outside the session's branches are treated as missing.

`PUT /colors` requires `labels.manage_colors`. Body replaces the rule set. HTTP 422, code `duplicate_code`, message "Each enabled code maps to one color." HTTP 422, code `invalid_color`, message "Choose a hex color."

`PUT /template` requires `labels.manage_templates`. Body replaces the single template. A value outside the bounds above is HTTP 422, code `invalid_template`, message "That layout value is out of range."

`POST /prints` requires `labels.print`. Body: sticker count, page count, paper, orientation. The server checks the counts are positive integers and the paper and orientation are known, then writes the audit row. It does not render a file.

Koha timeout is HTTP 504, code `labels_timeout`, message "The catalog took too long to respond. Try again." Koha connection, auth, and bad-response failures are HTTP 503, code `labels_unavailable`, message "Koha is not responding. Your print queue is still here."

## Errors and empty states

- Loading the table shows six skeleton rows.
- No matches says "No items match" and offers Clear filters.
- Koha unavailable replaces the table with the 503 message and Retry. The queue and session layout stay.
- Unmapped items are counted on the queue. The strip is hatched.
- Missing call numbers are counted separately.
- A read-only session sees "Your role does not include labels.print."

## Tests

Node tests in `apps/web/lib/labels/` cover split, preserved, and missing call numbers, blank override, collection and year toggles, font fitting, grid size, shared borders, centered and start alignment, the starting slot, and page count. They run from the web `test` script.

Pytest covers permission denials, department branch filtering, rejection of an unrecorded filter, legend uniqueness, template bounds, the print audit row, and item search against a mocked Koha client.

Playwright is `apps/web/tests/labels.spec.ts`. It follows the login spec: its own dev server and a mock API for `/api/v1/auth/me` and the labels routes. `playwright.config.ts` gains a labels server entry the same way login and staff roles do. The spec signs in a user with `labels.view` and `labels.print`, shows a 5 by 4 sheet sized in millimetres, shows a hatched strip for an unmapped collection code, and asserts the print stylesheet hides the shell and keeps the sheet.

## Out of scope

Print history, a stored queue, barcode or QR stickers, writing back to Koha, and a second sidebar are out of this slice.
