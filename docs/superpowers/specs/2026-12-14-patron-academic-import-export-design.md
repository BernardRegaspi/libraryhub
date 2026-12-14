# Patron academic information and data import/export

Date: 2026-12-14
Status: pending review

## Purpose

Staff can record and filter student academic information on existing Koha patrons, and Library Administrators and Super Administrators can import and export ULMS-owned academic datasets through Module 21.

Koha remains the patron authority. ULMS stores academic catalog rows, one academic overlay per matched patron, import and export jobs, and audit rows. It does not store a second patron master, and it does not copy the Koha catalog, loans, fines, or reservations into PostgreSQL.

The Import/Export page follows the layout in `plan/usant-import-export.html` and the staff shell’s existing components. The HTML file is a visual reference only. The page is rebuilt in the app and talks to FastAPI.

## Decisions

- Academic information is a ULMS overlay keyed by Koha `patron_id`. Names, card numbers, library, category, contacts, and status stay in Koha.
- Import matches `Student No.` or `Student Number` to Koha `cardnumber` through the existing Koha client. One exact match may write the overlay. Zero matches are unmatched. More than one match is a conflict. Import never creates a Koha patron and never writes CSV names over Koha names.
- Academic departments are a separate catalog from `library_departments`. Library branch and academic department stay independent.
- The live catalog comes from the 2026–2027 CSV files in `plan/students data/`. The brief’s eight colleges group college programs. Caregiving NC II stays unmapped until an administrator assigns a department.
- Year levels are stored per college or graduate program. Seed the years present in the files, then extend to the usual program length in this spec. Administrators can correct a duration later.
- Senior High stores strand, shows it on the patron record, and adds a dependent Strand filter.
- Anyone with `patrons.view` can see academic fields and use academic filters. `patrons.update` may edit academic fields. Import and export execution belong to Library Administrator and Super Administrator.
- The first load of the enrollment files uses the same Module 21 wizard as later imports. Deploy and migration seed the catalog only. They do not write patron overlays.
- This slice of Module 21 handles student academic information and academic catalog datasets. Staff mappings, Koha catalog export, loans, fines, and a full JSON backup stay out.

## Source files

Inspected on 2026-12-14. Student numbers are unique within each file and across the six files. Matching those numbers to `cardnumber` in `plan/books data/patrons-final.csv` found 10,858 of 10,898 students. Live import always matches against current Koha, not against that export.

| File | Header row | Identifier | Academic columns | Rows |
|---|---|---|---|---|
| `College  2026-2027 Semester 1st.csv` | row 1 | `Student No.` | `Year Level`, `Program Code`, `Program Name` | 4,801 |
| `Graduate Scgool  2026-2027 Semester 1st.csv` | row 1 | `Student No.` | `Year Level`, `Program Code`, `Program Name` | 1,710 |
| `Grade School 2026-2027.csv` | row 2, after `ENROLLED STUDENTS` | `Student Number` | `Grade Level` | 911 |
| `JHS 2026-2027.csv` | row 2, after `ENROLLED STUDENTS` | `Student Number` | `Grade Level` | 2,223 |
| `SHS 2026-2027.csv` | row 2, after `ENROLLED STUDENTS` | `Student Number` | `Grade Level`, `Strand` | 1,008 |
| `Pre-School 2026-2027.csv` | row 2, after `ENROLLED STUDENTS` | `Student Number` | `Grade Level` | 245 |

College and graduate files also contain `Surname`, `First Name`, `Middle Name`, and `Sex`. Basic-education files contain `Name of Student`, `Sex`, and `Date Enlisted`. Those name and sex values help a reviewer recognize a row. They are not written to Koha or to the overlay.

The patrons-final snapshot left 37 Junior High and 3 Senior High student numbers unmatched. Those rows stay unmatched unless live Koha has the card number.

## Architecture

```text
Browser (staff shell, session cookie)
  -> Next.js /api/v1 rewrite
    -> FastAPI /api/v1
      -> Koha REST for patron identity, search, create, and update
      -> PostgreSQL for academic catalog, patron overlays, import jobs, export jobs, and audit rows
```

| Piece | Owns |
|---|---|
| Koha client | Existing patron list, one patron, exact `cardnumber` lookup. No academic rules. |
| Academic catalog service | Levels, departments, programs, years, grades, strands, dependent option lists. |
| Patron academic service | Overlay read and write, dependent validation, academic filter id sets. |
| Patron service | Existing Koha search, plus academic filter intersection and overlay fields on list and detail. |
| Import/export service | Upload, mapping, validation, preview, confirm, export, templates, history, error reports. |
| `/patrons` and `/patrons/[patronId]` | Directory filters, academic columns, detail section, admin academic fields. |
| `/import-export` | Module 21 page. |

The browser never calls Koha. Catalog option lists may be cached in the API process for 10 minutes. Patron pages and import previews are not cached.

## Catalog

Educational levels, in filter order:

1. Pre-School
2. Grade School
3. Junior High School
4. Senior High School
5. College
6. Graduate School

Academic units:

| Code | Name | Level |
|---|---|---|
| PRESCHOOL | Pre-School | Pre-School |
| GRADE | Grade School | Grade School |
| JHS | Junior High School | Junior High School |
| SHS | Senior High School | Senior High School |
| COA | College of Accountancy | College |
| CCJE | College of Criminal Justice Education | College |
| CEA | College of Engineering and Architecture | College |
| CHE | College of Healthcare Education | College |
| CIBM | College of Information and Business Management | College |
| CLA | College of Liberal Arts | College |
| CME | College of Maritime Education | College |
| CTE | College of Teacher Education | College |
| GRAD | Graduate School | Graduate School |

College programs use the CSV code and CSV display name:

| Department | Code | Display name | Allowed years |
|---|---|---|---|
| COA | BSA | Bachelor of Science in Accountancy | 1–4 |
| COA | BSAIS | Bachelor of Science in Accounting Information System | 1–4 |
| COA | BSMA | Bachelor of Science in Management Accounting | 1–4 |
| CCJE | BSCR | Bachelor of Science in Criminology | 1–4 |
| CCJE | BSCR-ETEEAP | Bachelor of Science in Criminology (ETEEAP) | 1–4 |
| CEA | BSARCH | Bachelor of Science in Architecture | 1–5 |
| CEA | BSCE | Bachelor of Science in Civil Engineering | 1–5 |
| CHE | BSN | Bachelor of Science in Nursing | 1–4 |
| CIBM | BSBA-BE | Bachelor of Science in Business Administration Major in Business Economics | 1–4 |
| CIBM | BSBA-FM | Bachelor of Science in Business Administration Major in Financial Management | 1–4 |
| CIBM | BSBA-HRM | Bachelor of Science in Business Administration Major in Human Resource Management | 1–4 |
| CIBM | BSBA-MM | Bachelor of Science in Business Administration Major in Marketing Management | 1–4 |
| CIBM | BSCS | Bachelor of Science in Computer Science | 1–4 |
| CIBM | BSHM | Bachelor of Science in Hospitality Management | 1–4 |
| CIBM | BSOA | Bachelor of Science in Office Administration | 1–4 |
| CIBM | BSTM | Bachelor of Science in Tourism Management | 1–4 |
| CLA | ABCOM | Bachelor of Arts in Communication | 1–4 |
| CLA | ABEL | Bachelor of Arts in English Language | 1–4 |
| CLA | ABPS | Bachelor of Arts in Political Science | 1–4 |
| CLA | ABPSY | Bachelor of Arts in Psychology | 1–4 |
| CME | BSMARE | Bachelor of Science in Marine Engineering | 1–4 |
| CME | BSMT | Bachelor of Science in Marine Transportation | 1–4 |
| CTE | BECED | Bachelor of Early Childhood Education | 1–4 |
| CTE | BEED | Bachelor of Elementary Education (Generalist) | 1–4 |
| CTE | BLIS | Bachelor of Library and Information Science | 1–4 |
| CTE | BPED | Bachelor of Physical Education | 1–4 |
| CTE | BSED | Bachelor of Secondary Education | 1–4 |
| CTE | BSED-MT | Bachelor of Secondary Education (Methods of Teaching) | 1–4 |
| CTE | BSED-ENG | Bachelor of Secondary Education Major in English | 1–4 |
| CTE | BSED-FIL | Bachelor of Secondary Education Major in Filipino | 1–4 |
| CTE | BSED-MATH | Bachelor of Secondary Education Major in Mathematics | 1–4 |
| CTE | BSED-SCI | Bachelor of Secondary Education Major in Science | 1–4 |
| CTE | BSED-SS | Bachelor of Secondary Education Major in Social Studies | 1–4 |
| CTE | BSED-VE | Bachelor of Secondary Education Major in Values Education | 1–4 |
| CTE | BSNED | Bachelor of Special Needs Education | 1–4 |
| CTE | BTLED | Bachelor of Technology and Livelihood Education (Home Economics) | 1–4 |
| unmapped | CAREGIVING-II | Caregiving NC II | 1 |

Graduate programs belong to GRAD. Master’s programs allow years 1–2. Doctoral programs allow years 1–3.

| Code | Display name |
|---|---|
| MAED-TLE | Master of Arts in Education Major in TLE |
| MAED-ENG | Master of Arts in Education Major in English |
| PHD-EDMGT | Doctor of Philosophy in Education Major in Educational Management |
| MAED-HIST | Master of Arts in Education Major in History |
| MAED-ADMIN | Master of Arts in Education Major in Administration & Supervision |
| MAED-SCI | Master of Arts in Education Major in Science |
| MAED-MAPEH | Master of Arts in Education Major in MAPEH |
| MAED-MATH | Master of Arts in Education Major in Mathematics |
| MAED-FIL | Master of Arts in Education Major in Filipino |
| MBA | Master in Business Administration |
| MAED-GC | Master of Arts in Education Major in Guidance & Counseling |
| MAED-SNED | Master of Arts in Education Major in SNED |
| MSCR | Master of Science in Criminology |
| MAN | Master of Arts in Nursing |
| PHD-FIL | Doctor of Philosophy in Education Major in Filipino |
| MAED-SPED | Master of Arts in Education Major in SPED |
| MAED-ALS | Master of Arts in Education Major in ALS |
| MAED-PS | Master of Arts in Education Major in Preschool |

Grade and preschool levels:

| Level | Allowed values |
|---|---|
| Pre-School | Toddler, Nursery 1, Nursery 2, Kindergarten |
| Grade School | Grade 1, Grade 2, Grade 3, Grade 4, Grade 5, Grade 6 |
| Junior High School | Grade 7, Grade 8, Grade 9, Grade 10 |
| Senior High School | Grade 11, Grade 12 |

Senior High strands: STEM, NMRC, EA, HUMSS, GE, ABM, MAR, HE, CAH, BA, ICTSPT, GAS, SHW.

School levels have no degree program. Course/Program is hidden and stored as not applicable. Strand is required for Senior High and unused for every other level.

Dependent rules:

- Educational level determines academic department choices.
- College department determines college programs. Graduate School determines graduate programs.
- Program determines allowed year levels.
- School division determines grade levels.
- Senior High grade may then narrow by strand. Strand does not change the allowed grades.
- Changing a parent clears incompatible child values.

An administrator with `patrons.update` may assign Caregiving NC II to a department and may change a program’s allowed years. Those catalog edits are audited.

## Database

Alembic remains the only schema authority. Schema `libraryhub`.

New tables:

- `academic_levels`
- `academic_departments`
- `academic_programs`
- `academic_program_years`
- `academic_grade_levels`
- `academic_strands`
- `patron_academic_records`
- `data_transfer_jobs`
- `data_transfer_job_rows`

`patron_academic_records` has a unique Koha `patron_id`, a unique student number, foreign keys to the catalog, optional academic year, and the job or user that last wrote it. Indexes cover student number, level, department, program, year or grade, and strand.

`data_transfer_jobs` stores dataset type, direction, filename, actor, timestamps, counts, status, and error-report path or payload reference. `data_transfer_job_rows` stores preview classification and row errors for that job. Preview rows expire after 24 hours if the job is not confirmed. Expired preview rows are deleted. The job header remains in history.

The catalog seed is part of the migration. Overlay rows are not seeded. Downgrade drops the new tables and permissions. A completed import is not auto-reversed by downgrade after the revision has been applied and used. Recovery is a correcting import or an administrator edit.

Existing patron records with no overlay remain valid.

## Permissions

| Code | Librarian | Department Head | Library Administrator | Super Administrator | Auditor |
|---|---|---|---|---|---|
| `patrons.view` | yes, unchanged | yes, unchanged | yes, unchanged | yes, unchanged | no |
| `patrons.update` | no | no | yes, unchanged | yes, unchanged | no |
| `imports.view` | no | no | yes | yes | yes |
| `imports.execute` | no | no | yes | yes | no |
| `exports.execute` | no | no | yes | yes | no |

`patrons.view` may read academic fields and academic filters. `patrons.update` may edit academic fields on create and update, assign Caregiving NC II to a department, and change a program’s allowed years. `imports.view` opens Import/Export history, job detail, and error reports. `imports.execute` uploads, maps, validates, confirms, and downloads templates. `exports.execute` downloads academic exports. Auditor can inspect history and error reports and cannot upload, confirm, or export.

A missing permission is `403` `permission_denied`. Hiding a button is not the authorization check. Writes require the existing CSRF check.

## HTTP API

Academic and import routes sit under `/api/v1`. Error bodies use `detail.code` and `detail.message`. Validation may include `detail.fields`.

| Method | Path | Permission | Behavior |
|---|---|---|---|
| `GET` | `/academic/options` | `patrons.view` | Dependent catalog choices for forms and filters. |
| `PUT` | `/academic/programs/{program_code}` | `patrons.update` | Assign a department and replace allowed years for one program. |
| `GET` | `/patrons` | `patrons.view` | Existing search, plus academic filters and overlay fields. |
| `GET` | `/patrons/{patron_id}` | `patrons.view` | Existing detail, plus overlay. |
| `POST` | `/patrons` | `patrons.create` | Existing Koha create. Academic fields, if present, write the overlay after Koha succeeds. |
| `PUT` | `/patrons/{patron_id}` | `patrons.update` | Existing Koha update. Academic fields write the overlay only. |
| `GET` | `/import-export/summary` | `imports.view` | Overview counts and last transfer. |
| `GET` | `/import-export/jobs` | `imports.view` | History page. |
| `GET` | `/import-export/jobs/{job_id}` | `imports.view` | Job detail and preview tabs. |
| `POST` | `/import-export/jobs` | `imports.execute` | Upload and create a preview job. |
| `PUT` | `/import-export/jobs/{job_id}/mapping` | `imports.execute` | Save column mapping and revalidate. |
| `POST` | `/import-export/jobs/{job_id}/confirm` | `imports.execute` | Commit approved overlay rows. |
| `GET` | `/import-export/jobs/{job_id}/errors` | `imports.view` | Download the error report. |
| `GET` | `/import-export/templates/{dataset}` | `imports.execute` | Download CSV or XLSX template. |
| `POST` | `/import-export/exports` | `exports.execute` | Generate a filtered CSV or XLSX export. |

Patron search keeps the current `q`, `category_id`, `library_id`, `status`, `page`, `per_page`, `sort`, and `direction` rules. New optional filters are `academic_level`, `academic_department`, `program_code`, `year_or_grade`, and `strand`. An unknown catalog value is `422` `invalid_search`.

With no academic filter, paging stays the current Koha page. With an academic filter, the service loads matching overlay `patron_id`s, applies the other Koha filters to that set, then fetches the current page from Koha. `total` is the filtered count. Search and academic filters apply together. Filters stay in the query string across pagination.

If Koha cannot answer a `cardnumber` lookup during import, the job stays in preview and returns `503` `patrons_unavailable`. No overlay is written.

## Patrons UI

The directory keeps Koha identity columns and adds educational level, academic department, program or strand, and year or grade when an overlay exists. Empty overlay cells stay blank. Search still matches surname, first name, preferred name, card number, and userid.

New filters sit with the current category, library, and status filters. Strand appears only when Senior High School is selected. Reset becomes Clear all filters and clears academic filters too.

The detail page adds an Academic information section. No overlay shows “No academic information on file.”

Create and update dialogs, for callers with `patrons.update`, include the dependent academic fields. Saving academic fields writes the overlay only. If Koha succeeds and the overlay write fails, the Koha record stays saved and the form reports the academic error.

## Import workflow

`/import-export` lives in Administration. The page shows overview counts, the import card, the export card, templates, and recent activity.

Import steps:

1. Choose dataset: student academic information, academic departments, programs, or year levels, grade levels, and strands. A student academic job also selects one educational level. Each of the six enrollment files is imported as its own job.
2. Upload one CSV or XLSX file, by drop or browse. Maximum size is 5 MB. The server checks extension, size, required headers, and sheet structure.
3. Map columns. Known headers map automatically, including `Student No.`, `Student Number`, `Program Code`, `Program Name`, `Year Level`, `Grade Level`, and `Strand`.
4. Validate every row.
5. Preview with tabs for all, valid, to update, duplicate, invalid, and unmatched.
6. Confirm. The page shows expected overlay inserts and updates.
7. Execute only after confirmation.

Upload, mapping, validation, and preview do not write overlays. Confirm writes approved rows in one database transaction. If that transaction fails, overlays stay unchanged and the job status is `failed`.

Student academic validation checks:

- Missing student number
- Invalid student number format: trimmed, 1–32 characters, letters and digits only
- Duplicate student number in the job
- Unknown educational level, department, program, year, grade, or strand
- Program that does not belong to the selected department, except Caregiving NC II while it remains unmapped
- Year or grade that is not allowed for the selected program or level
- Strand missing on a Senior High row, or present on a non-Senior High row
- No Koha patron for that card number
- More than one Koha patron for that card number
- Conflicting academic values for the same student number in the job

Normalization trims spaces, ignores harmless capitalization differences, maps a program code to the official name, and standardizes year and grade labels such as `1` and `Year 1`. Unknown values are invalid. They are never guessed.

A valid matched row with no overlay is an insert. A valid matched row whose overlay differs is an update. A valid matched row whose overlay already matches is valid and unchanged. Confirm writes inserts and updates only.

The selected educational level is required for a student academic job. A row is invalid when its program or grade does not belong to that level. College and graduate files do not need an educational-level column. Basic-education files do not need one either. If a mapped `educational_level` value is present, it must match the selected level. Department for college rows is derived from the program. A mapped department, when present, must match that derived department. Caregiving NC II may import with a null department and is listed as needing department review. That review flag does not block the overlay write. Academic year is stored only when the file maps `academic_year` or the administrator enters it. The importer does not infer academic year from the filename.

The preview and completed job show totals for processed, valid, matched, to update, unmatched, duplicate, invalid, missing academic information, conflicts, and successfully written rows. Each error row includes source file, row number, student identifier, field, and reason.

## Export, templates, and history

Export datasets are the same four ULMS-owned academic datasets. Student academic export accepts the directory’s academic filters and the current Koha category, library, and status filters when those patrons have overlays. Columns are student number, Koha patron id, surname, first name, educational level, department, program code, program name, year or grade, strand, and academic year. Date of birth, address, and staff notes are omitted.

CSV uses UTF-8 with BOM. XLSX uses the existing `openpyxl` dependency. Cells that start with `=`, `+`, `@`, or a leading `-` that is not a number are prefixed to block spreadsheet formulas. The response includes row count and filename.

The student template headers are:

`student_id`, `firstname`, `middlename`, `lastname`, `educational_level`, `department`, `course_code`, `course_name`, `year_level`, `grade_level`, `strand`, `academic_year`

Required template fields are `student_id` and `educational_level`. College and graduate rows also require `course_code` and `year_level`. School rows require `grade_level`. Senior High rows also require `strand`. Name fields are optional review aids. Enrollment files may omit `educational_level` because the job selects the level. The XLSX template includes an instructions sheet, required and optional fields, sample rows, and the official catalog values. Template headers match the importer.

History lists job id, dataset, filename, actor, time, counts, and status. Job detail can download the error report. Audit rows store job id, dataset, counts, and status. They do not store full student rows, addresses, or card-number lists.

## Error handling

- Bad upload: `422` `invalid_import_file`. No job row writes.
- Unknown dataset or mapping: `422` `invalid_import_mapping`.
- Confirm of a job that is not in preview: `409` `import_not_ready`.
- Confirm after preview expiry: `409` `import_expired`.
- Koha unavailable during match or directory hydration: `503` `patrons_unavailable`.
- Unauthorized: `403` `permission_denied`.
- Missing job: `404` `not_found`.

The page shows loading, empty, success, warning, and error states. Confirm uses a confirmation dialog. Toasts report completed export and import results.

## Testing

Automated tests cover:

- Dependent academic validation, including invalid department, program, year, grade, and strand combinations
- Header mapping for college, graduate, and basic-education files, including the title row
- Normalization and rejection of unknown values
- Match, unmatched, duplicate, and conflict detection against a fake Koha client
- Preview does not write overlays
- Confirm writes only approved rows and rolls back on failure
- Academic filters, search, pagination, and result counts together
- Export filters, CSV and XLSX output, and template headers
- Permission checks for view, edit, import, export, and auditor history
- Existing Koha create and update fields remain unchanged by academic import

Frontend tests cover dependent filter clearing, URL persistence across pagination, and the import stepper states.

## Out of scope

- Creating or updating Koha patrons from an import
- Writing academic fields into Koha extended attributes
- Staff mapping import
- Catalog, loan, reservation, fine, or full Koha backup export
- Automatic overlay seed from `plan/students data/`
- Student portal academic self-service
- Assigning Caregiving NC II to a department in the seed

## Verification notes for administrators

These items stay flagged after implementation:

- Caregiving NC II has no department in the seed.
- Architecture and Civil Engineering are seeded with years 1–5. Other bachelor’s programs are seeded with years 1–4. Master’s programs are seeded with years 1–2. Doctoral programs are seeded with years 1–3. Current files do not show every later year.
- Grade School uses Grade 1–6 from the files. The brief’s Grade 7 entry is treated as Junior High only.
- Pre-School is included because the enrollment files contain it.
- College display names follow the CSV Bachelor of Arts titles.
- Live Koha matching may differ from the patrons-final snapshot. Unmatched rows need a card-number check in Koha before any patron is created by the existing create-patron form.
