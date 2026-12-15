# Patron academic information and import/export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store student academic information as a ULMS overlay on existing Koha patrons, add dependent academic filters, and ship Module 21 import/export for ULMS-owned academic datasets.

**Architecture:** Koha remains the patron master. PostgreSQL stores the academic catalog, one overlay per matched Koha `patron_id`, and import/export jobs. Import matches student number to Koha `cardnumber` and never creates a Koha patron. The directory keeps Koha paging until an academic filter is set; then ULMS selects overlay ids, hydrates those patrons from Koha, applies the remaining Koha filters, and pages the result.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL schema `libraryhub`, HTTPX, openpyxl, pytest, Next.js 16, TanStack Query, shadcn Select/Dialog/Table, Hugeicons, node:test.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-14-patron-academic-import-export-design.md`. The user approved that spec on 2026-12-14.
- Koha remains the patron authority. Do not create a patron master table. Do not write academic fields into Koha. Do not copy catalog, loans, fines, or reservations into PostgreSQL.
- Match `Student No.` or `Student Number` to Koha `cardnumber` with the same exact query used by `resolve_cardnumber`: `{"q": json.dumps({"cardnumber": trimmed}), "_per_page": 5}`. Zero matches are unmatched. More than one match is a conflict. Import never creates a Koha patron and never writes CSV names over Koha names.
- Academic departments are separate from `library_departments`. Library branch and academic department stay independent.
- Catalog seed comes from the spec tables. Caregiving NC II is seeded with no department and allowed year `1`. Architecture and Civil Engineering allow years 1–5. Other bachelor’s programs allow 1–4. Master’s programs allow 1–2. Doctoral programs allow 1–3.
- Anyone with `patrons.view` can see academic fields and academic filters. `patrons.update` may edit overlays, assign Caregiving NC II, and change allowed years. `imports.view` is granted to Library Administrator, Super Administrator, and Auditor. `imports.execute` and `exports.execute` are granted only to Library Administrator and Super Administrator.
- Upload, mapping, validation, and preview do not write overlays. Confirm writes approved rows in one transaction. Maximum upload size is 5 MB. Preview rows expire after 24 hours.
- Student academic jobs select one educational level. Enrollment files may omit `educational_level`. Academic year is stored only when mapped or entered. Do not infer it from the filename.
- CSV uses UTF-8 with BOM. XLSX uses `openpyxl`. Spreadsheet formula prefixes `=`, `+`, `@`, and a leading `-` that is not a number are escaped.
- Error sentences: “That search is not valid.” “Patron records are unavailable. Try again.” “That import file is not valid.” “That column mapping is not valid.” “That import is not ready to confirm.” “That import preview has expired.” “You do not have access to import and export.”
- Pytest uses `httpx.MockTransport` and does not open a socket to Koha. On Windows, commit with `git commit -F <msgfile>`. Do not add a `Co-authored-by: Cursor` trailer. After `git commit`, if `git log -1 --format=%B` contains that trailer, replace the commit with `git commit-tree` as required by `.cursor/rules/strip-cursor-coauthor.mdc`. Do not use `git commit --amend`.
- Do not commit `plan/students data/` or `plan/usant-import-export.html` unless the user asks.

---

## File map

| File | Responsibility |
|---|---|
| `apps/api/alembic/versions/20261214_0014_academic_import_export.py` | Catalog tables, overlay, jobs, permissions, seed |
| `apps/api/app/models/academic.py` | SQLAlchemy models |
| `apps/api/alembic/env.py` | Import academic models |
| `apps/api/app/services/academic_catalog.py` | Options, dependent validation, program update |
| `apps/api/app/services/patron_academics.py` | Overlay read/write and academic id sets |
| `apps/api/app/services/import_export.py` | Parse, map, validate, preview, confirm, export, templates |
| `apps/api/app/schemas/academic.py` | Options and program update models |
| `apps/api/app/schemas/import_export.py` | Job, mapping, export models |
| `apps/api/app/schemas/patrons.py` | Academic search and write fields |
| `apps/api/app/api/routes/academic.py` | `/academic/options` and program update |
| `apps/api/app/api/routes/import_export.py` | Module 21 routes |
| `apps/api/app/api/routes/patrons.py` | Pass db into search/detail/write |
| `apps/api/app/services/patrons.py` | Overlay fields and academic-filter paging |
| `apps/web/lib/academic/types.ts` | Catalog and overlay types |
| `apps/web/lib/patrons/search-params.ts` | Academic URL filters |
| `apps/web/components/patrons/*` | Filters, columns, detail, form fields |
| `apps/web/app/(app)/import-export/page.tsx` | Module 21 gate |
| `apps/web/components/import-export/import-export-desk.tsx` | Import/export UI |
| `apps/web/lib/auth/nav.ts` | Sidebar item |
| `apps/web/middleware.ts` | Staff path and matcher |
| `docs/koha-integration.md` | Overlay ownership note |
| `docs/data-ownership.md` | Academic overlay ownership |

---

### Task 1: Schema, permissions, and catalog seed

**Files:**
- Create: `apps/api/app/models/academic.py`
- Create: `apps/api/alembic/versions/20261214_0014_academic_import_export.py`
- Modify: `apps/api/alembic/env.py`
- Test: `apps/api/tests/api/test_academic_schema.py`

**Interfaces:**
- Consumes: revision `20261214_0013`, schema `libraryhub`
- Produces: tables listed in the spec; permission codes `imports.view`, `imports.execute`, `exports.execute`

- [ ] **Step 1: Write the failing schema test**

Create `apps/api/tests/api/test_academic_schema.py`:

```python
from sqlalchemy import text

from app.models.identity import Permission

CODES = ("imports.view", "imports.execute", "exports.execute")


def test_academic_tables_and_permissions_exist(db):
    tables = {
        row[0]
        for row in db.execute(
            text(
                """
                SELECT tablename FROM pg_tables
                WHERE schemaname = 'libraryhub'
                """
            )
        )
    }
    for name in (
        "academic_levels",
        "academic_departments",
        "academic_programs",
        "academic_program_years",
        "academic_grade_levels",
        "academic_strands",
        "patron_academic_records",
        "data_transfer_jobs",
        "data_transfer_job_rows",
    ):
        assert name in tables
    rows = db.query(Permission).filter(Permission.code.in_(CODES)).all()
    assert {row.code for row in rows} == set(CODES)
    grants = db.execute(
        text(
            """
            SELECT r.name, p.code
            FROM libraryhub.roles r
            JOIN libraryhub.role_permissions rp ON rp.role_id = r.id
            JOIN libraryhub.permissions p ON p.id = rp.permission_id
            WHERE p.code IN ('imports.view', 'imports.execute', 'exports.execute')
            """
        )
    ).all()
    by_role: dict[str, set[str]] = {}
    for name, code in grants:
        by_role.setdefault(name, set()).add(code)
    assert by_role["Library Administrator"] == set(CODES)
    assert by_role["Super Administrator"] == set(CODES)
    assert by_role["Auditor"] == {"imports.view"}
    assert "Librarian" not in by_role
    caregiving = db.execute(
        text(
            """
            SELECT d.code
            FROM libraryhub.academic_programs p
            LEFT JOIN libraryhub.academic_departments d ON d.id = p.department_id
            WHERE p.code = 'CAREGIVING-II'
            """
        )
    ).one()
    assert caregiving[0] is None
    years = {
        row[0]
        for row in db.execute(
            text(
                """
                SELECT y.year_level
                FROM libraryhub.academic_program_years y
                JOIN libraryhub.academic_programs p ON p.id = y.program_id
                WHERE p.code = 'BSARCH'
                """
            )
        )
    }
    assert years == {1, 2, 3, 4, 5}
```

- [ ] **Step 2: Run the test and confirm it fails**

Run: `cd apps/api && python -m pytest tests/api/test_academic_schema.py -v`

Expected: FAIL because the tables or permissions are missing.

- [ ] **Step 3: Add models, migration, seed, and env import**

Create `apps/api/app/models/academic.py` with schema `libraryhub` models:

- `AcademicLevel(code, name, sort_order)`
- `AcademicDepartment(code, name, level_id)`
- `AcademicProgram(code, name, level_id, department_id nullable)`
- `AcademicProgramYear(program_id, year_level)`
- `AcademicGradeLevel(level_id, code, name, sort_order)`
- `AcademicStrand(code, name)`
- `PatronAcademicRecord(koha_patron_id unique, student_number unique, level_id, department_id nullable, program_id nullable, year_level nullable, grade_level_id nullable, strand_id nullable, academic_year nullable, updated_by_user_id, updated_by_job_id, updated_at)`
- `DataTransferJob(...)` with status in `preview`, `completed`, `failed`, `expired`
- `DataTransferJobRow(...)` with classification in `valid`, `update`, `unchanged`, `duplicate`, `invalid`, `unmatched`, `conflict`

Use UUID primary keys, foreign keys, and indexes on `student_number`, `level_id`, `department_id`, `program_id`, `year_level`, `grade_level_id`, and `strand_id`.

Create revision `20261214_0014` with `down_revision = "20261214_0013"`. Create the tables, insert the spec catalog, insert the three permissions in module `imports`, grant all three to Library Administrator and Super Administrator, and grant `imports.view` to Auditor. Downgrade deletes those grants, permissions, and tables.

In `apps/api/alembic/env.py` add:

```python
import app.models.academic  # noqa: F401
```

Apply the migration in the test database the same way existing schema tests do.

- [ ] **Step 4: Run the test and confirm it passes**

Run: `cd apps/api && python -m pytest tests/api/test_academic_schema.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```powershell
git add apps/api/app/models/academic.py apps/api/alembic/versions/20261214_0014_academic_import_export.py apps/api/alembic/env.py apps/api/tests/api/test_academic_schema.py
git commit -F <msgfile>
```

Message: `Add academic catalog tables and import permissions.`

---

### Task 2: Academic catalog service and options API

**Files:**
- Create: `apps/api/app/services/academic_catalog.py`
- Create: `apps/api/app/schemas/academic.py`
- Create: `apps/api/app/api/routes/academic.py`
- Modify: `apps/api/app/api/routes/__init__.py`
- Modify: `apps/api/app/main.py`
- Test: `apps/api/tests/unit/test_academic_catalog.py`
- Test: `apps/api/tests/api/test_academic_http.py`

**Interfaces:**
- Consumes: catalog tables from Task 1
- Produces:
  - `catalog_options(db, *, level_code=None, department_code=None, program_code=None) -> dict`
  - `validate_academic_selection(db, payload: AcademicWrite) -> AcademicSelection`
  - `update_program(db, program_code: str, department_code: str | None, years: list[int], user_id) -> dict`
  - `GET /api/v1/academic/options`
  - `PUT /api/v1/academic/programs/{program_code}`

- [ ] **Step 1: Write the failing unit tests**

Create `apps/api/tests/unit/test_academic_catalog.py`:

```python
import pytest

from app.services.academic_catalog import AcademicError, catalog_options, validate_academic_selection
from app.schemas.academic import AcademicWrite


def test_college_accountancy_lists_only_its_programs(db):
    options = catalog_options(db, level_code="COLLEGE", department_code="COA")
    codes = {row["code"] for row in options["programs"]}
    assert codes == {"BSA", "BSAIS", "BSMA"}


def test_architecture_years_include_five(db):
    options = catalog_options(db, level_code="COLLEGE", department_code="CEA", program_code="BSARCH")
    assert options["years"] == [1, 2, 3, 4, 5]


def test_nursing_rejects_year_five(db):
    with pytest.raises(AcademicError) as exc:
        validate_academic_selection(
            db,
            AcademicWrite(
                educational_level="COLLEGE",
                department="CHE",
                course_code="BSN",
                year_level=5,
            ),
        )
    assert exc.value.code == "invalid_academic"


def test_senior_high_requires_strand(db):
    with pytest.raises(AcademicError):
        validate_academic_selection(
            db,
            AcademicWrite(
                educational_level="SHS",
                department="SHS",
                grade_level="Grade 11",
            ),
        )
```

- [ ] **Step 2: Run the unit tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_academic_catalog.py -v`

Expected: FAIL with import error for `academic_catalog`.

- [ ] **Step 3: Implement catalog service, schemas, and routes**

`AcademicWrite` fields: `educational_level`, `department`, `course_code`, `year_level`, `grade_level`, `strand`, `academic_year`. All optional except when a caller sends any academic key.

`validate_academic_selection` enforces the spec dependent rules. School levels reject `course_code`. College and graduate reject `grade_level` and `strand`. Senior High requires a known strand. Caregiving NC II may have a null department.

`catalog_options` returns levels always, then departments for the selected level, programs for the selected department, years for the selected program, grades for school levels, and strands only for Senior High.

`GET /academic/options` requires `patrons.view`. `PUT /academic/programs/{program_code}` requires `patrons.update` and CSRF. Unknown program is `404` `not_found`. Invalid years or department is `422` `invalid_academic`.

Register the router in `__init__.py` and `main.py` under `settings.api_v1_prefix`.

Add HTTP tests that a Librarian can read options and cannot update a program, and a Library Administrator can assign Caregiving NC II to `CHE`.

- [ ] **Step 4: Run catalog tests**

Run: `cd apps/api && python -m pytest tests/unit/test_academic_catalog.py tests/api/test_academic_http.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Add academic catalog options and program updates.`

---

### Task 3: Patron overlay read and write

**Files:**
- Create: `apps/api/app/services/patron_academics.py`
- Test: `apps/api/tests/unit/test_patron_academics.py`

**Interfaces:**
- Consumes: `validate_academic_selection`
- Produces:
  - `overlay_for_patron(db, patron_id: int) -> dict | None`
  - `overlays_for_patrons(db, patron_ids: list[int]) -> dict[int, dict]`
  - `matching_patron_ids(db, *, academic_level, academic_department, program_code, year_or_grade, strand) -> list[int]`
  - `save_overlay(db, *, patron_id: int, student_number: str, payload: AcademicWrite, user_id, job_id=None) -> dict`

- [ ] **Step 1: Write the failing overlay tests**

```python
from app.schemas.academic import AcademicWrite
from app.services.patron_academics import overlay_for_patron, save_overlay


def test_save_overlay_round_trip(db):
    saved = save_overlay(
        db,
        patron_id=17333,
        student_number="202621671",
        payload=AcademicWrite(
            educational_level="COLLEGE",
            department="CLA",
            course_code="ABCOM",
            year_level=1,
        ),
        user_id=None,
    )
    db.commit()
    loaded = overlay_for_patron(db, 17333)
    assert loaded["student_number"] == "202621671"
    assert loaded["course_code"] == "ABCOM"
    assert loaded["course_name"] == "Bachelor of Arts in Communication"
    assert saved["year_level"] == 1


def test_missing_overlay_is_none(db):
    assert overlay_for_patron(db, 1) is None
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_patron_academics.py -v`

Expected: FAIL with import error.

- [ ] **Step 3: Implement overlay service**

`save_overlay` validates the selection, upserts by `koha_patron_id`, and rejects a student number already attached to a different patron with `AcademicError(409, "academic_conflict", "That student number is already linked to another patron.")`. Returned dict keys: `student_number`, `educational_level`, `educational_level_name`, `department`, `department_name`, `course_code`, `course_name`, `year_level`, `grade_level`, `strand`, `academic_year`, `needs_department_review`.

`needs_department_review` is true when the program is Caregiving NC II and `department_id` is null.

`matching_patron_ids` applies only the supplied academic filters and returns ids ordered by `koha_patron_id`.

- [ ] **Step 4: Run the tests and confirm they pass**

Run: `cd apps/api && python -m pytest tests/unit/test_patron_academics.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Add patron academic overlay storage.`

---

### Task 4: Patron API overlay fields and academic filters

**Files:**
- Modify: `apps/api/app/schemas/patrons.py`
- Modify: `apps/api/app/services/patrons.py`
- Modify: `apps/api/app/api/routes/patrons.py`
- Test: `apps/api/tests/api/test_patrons_academic_http.py`
- Test: `apps/api/tests/unit/test_patron_academic_search.py`

**Interfaces:**
- Consumes: overlay helpers from Task 3
- Produces: academic query params on `GET /patrons` and `GET /patrons/summary`; overlay object on list and detail; academic write keys accepted on create/update without sending them to Koha

- [ ] **Step 1: Write the failing HTTP and unit tests**

Add academic fields to `PatronSearchParams`: `academic_level`, `academic_department`, `program_code`, `year_or_grade`, `strand`.

Unit test `search_patrons` with a fake client:

```python
def test_academic_filter_pages_hydrated_matches(db):
    # seed two overlays, fake Koha get_patron for those ids
    result = search_patrons(client, params, db=db)
    assert result["total"] == 1
    assert result["items"][0]["academic"]["course_code"] == "BSN"
```

HTTP tests:

- Librarian search with `program_code=BSN` returns overlay fields and no email.
- Unknown `program_code` returns `422` `invalid_search`.
- Library Administrator `PUT /patrons/4` with academic fields updates the overlay and the Koha mock receives only the existing allowlisted keys.
- If overlay save fails after Koha update, response is `422` or `409` with the academic error and the Koha mock still recorded the update.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_patron_academic_search.py tests/api/test_patrons_academic_http.py -v`

Expected: FAIL because academic params and overlay fields are absent.

- [ ] **Step 3: Implement search, detail, and write integration**

Change `search_patrons(client, params, db)` and `patron_summary(client, params, db)`.

When no academic filter is set, keep the current Koha page and attach overlays for the returned `patron_id`s. Missing overlay is `academic: null`.

When any academic filter is set:

1. Validate catalog values or raise `_INVALID`.
2. Load `matching_patron_ids`.
3. Hydrate each id with `client.get_patron`. Skip `KohaNotFound`. If Koha is unavailable, raise `_UNAVAILABLE`.
4. Apply `q`, category, library, and status in process with the same meaning as the current Koha query.
5. Sort with the current sort keys.
6. Slice `page` and `per_page`.
7. `total` is the filtered hydrated count.

Keep `PatronWrite` Koha-only with `extra="forbid"`. In create and update routes, pop academic keys from the raw body before `PatronWrite.model_validate`. After Koha succeeds, call `save_overlay` when any academic key was present. Use the Koha `cardnumber` as `student_number`. If overlay save fails, return the academic error and leave the Koha write committed.

Pass `db` into search, summary, create, and update routes.

- [ ] **Step 4: Run patron academic tests and the existing patron tests**

Run: `cd apps/api && python -m pytest tests/unit/test_patron_academic_search.py tests/api/test_patrons_academic_http.py tests/api/test_patrons_http.py tests/unit/test_patron_service.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Attach academic overlays to patron search and writes.`

---

### Task 5: Patrons UI filters, columns, detail, and forms

**Files:**
- Modify: `apps/web/lib/patrons/search-params.ts`
- Modify: `apps/web/lib/patrons/search-params.test.ts`
- Modify: `apps/web/lib/patrons/types.ts`
- Modify: `apps/web/components/patrons/patron-directory.tsx`
- Modify: `apps/web/components/patrons/patron-detail.tsx`
- Modify: `apps/web/components/patrons/patron-form-dialog.tsx`
- Create: `apps/web/lib/academic/types.ts`
- Create: `apps/web/lib/academic/dependent-filters.ts`
- Create: `apps/web/lib/academic/dependent-filters.test.ts`
- Modify: `apps/web/package.json` test script to include `lib/academic/*.test.ts`

**Interfaces:**
- Consumes: `GET /academic/options`, academic patron fields
- Produces: URL-backed academic filters and dependent clearing

- [ ] **Step 1: Write the failing frontend tests**

Extend `search-params.test.ts` so academic params round-trip and page changes keep them.

Create `dependent-filters.test.ts`:

```typescript
import assert from "node:assert/strict";
import test from "node:test";
import { clearDependentAcademicFilters } from "./dependent-filters.ts";

test("changing department clears program year and strand", () => {
  const next = clearDependentAcademicFilters(
    {
      academicLevel: "COLLEGE",
      academicDepartment: "COA",
      programCode: "BSA",
      yearOrGrade: "1",
      strand: "",
    },
    "academicDepartment",
  );
  assert.equal(next.programCode, "");
  assert.equal(next.yearOrGrade, "");
  assert.equal(next.strand, "");
});
```

- [ ] **Step 2: Run the frontend tests and confirm they fail**

Run: `cd apps/web && npm test`

Expected: FAIL on the new academic assertions.

- [ ] **Step 3: Implement URL state, filters, columns, detail, and form fields**

Add to `PatronSearchState`: `academicLevel`, `academicDepartment`, `programCode`, `yearOrGrade`, `strand`. Serialize them as `academic_level`, `academic_department`, `program_code`, `year_or_grade`, `strand`.

Directory loads `/academic/options` with the current parent filters. Strand select renders only when `academicLevel === "SHS"`. Reset clears academic filters. Result count uses the API `total`.

Add directory columns for level, department, program or strand, and year or grade. Empty overlay stays blank.

Detail shows an Academic information section or “No academic information on file.”

Create/update dialogs, when `canUpdate` is true, include dependent academic selects and send academic keys with the existing patron payload.

- [ ] **Step 4: Run frontend tests and typecheck**

Run: `cd apps/web && npm test && npm run typecheck`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Add academic filters and fields to the patrons screens.`

---

### Task 6: Spreadsheet parsing, mapping, and normalization

**Files:**
- Create: `apps/api/app/services/import_export.py`
- Test: `apps/api/tests/unit/test_import_parse.py`

**Interfaces:**
- Produces:
  - `parse_tabular_file(filename: str, content: bytes) -> ParsedTable`
  - `suggest_mapping(headers: list[str], dataset: str) -> dict[str, str]`
  - `normalize_academic_row(row: dict[str, str], *, level_code: str) -> dict[str, str]`

- [ ] **Step 1: Write the failing parse tests**

```python
from app.services.import_export import parse_tabular_file, suggest_mapping


def test_college_csv_maps_student_number():
    content = (
        "Student No.,Surname,First Name,Middle Name,Sex,Year Level,Program Code,Program Name\n"
        "202621671,Añes,Francis Jeff,Selga,Male,1,ABCOM,Bachelor of Arts in Communication\n"
    ).encode("utf-8")
    table = parse_tabular_file("college.csv", content)
    mapping = suggest_mapping(table.headers, "student_academic")
    assert mapping["Student No."] == "student_id"
    assert mapping["Program Code"] == "course_code"
    assert table.rows[0]["Student No."] == "202621671"


def test_basic_education_skips_title_row():
    content = (
        "ENROLLED STUDENTS,,,,,\n"
        "Student Number,Name of Student,Sex,Grade Level,Strand,Date Enlisted\n"
        "227151443,\"Ababa, Marjho\",F,Grade 11,NMRC,2026-05-21\n"
    ).encode("utf-8")
    table = parse_tabular_file("shs.csv", content)
    mapping = suggest_mapping(table.headers, "student_academic")
    assert mapping["Student Number"] == "student_id"
    assert mapping["Grade Level"] == "grade_level"
    assert mapping["Strand"] == "strand"
    assert table.rows[0]["Student Number"] == "227151443"
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_import_parse.py -v`

Expected: FAIL with import error.

- [ ] **Step 3: Implement parsing and mapping**

Accept `.csv` and `.xlsx` only. Reject files larger than 5 MB with `ImportError(422, "invalid_import_file", "That import file is not valid.")`. Decode CSV as UTF-8 with optional BOM. If the first non-empty row is `ENROLLED STUDENTS`, use the next row as headers. XLSX reads the first sheet with `openpyxl`.

`suggest_mapping` lowercases, strips, and replaces spaces with underscores, then maps known aliases:

- `student_no`, `student_number`, `student_id` -> `student_id`
- `program_code`, `course_code` -> `course_code`
- `program_name`, `course_name` -> `course_name`
- `year_level` -> `year_level`
- `grade_level` -> `grade_level`
- `strand` -> `strand`

`normalize_academic_row` trims values, maps `1` and `Year 1` to year `1`, and maps grade labels to the official `Grade N` or preschool names. Unknown values stay unchanged so validation can reject them.

- [ ] **Step 4: Run the parse tests**

Run: `cd apps/api && python -m pytest tests/unit/test_import_parse.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Parse and map academic import files.`

---

### Task 7: Import preview jobs

**Files:**
- Modify: `apps/api/app/services/import_export.py`
- Create: `apps/api/app/schemas/import_export.py`
- Create: `apps/api/app/api/routes/import_export.py`
- Modify: `apps/api/app/api/routes/__init__.py`
- Modify: `apps/api/app/main.py`
- Modify: `apps/api/app/api/dependencies/session.py`
- Test: `apps/api/tests/unit/test_import_preview.py`
- Test: `apps/api/tests/api/test_import_export_http.py`

**Interfaces:**
- Consumes: parse/mapping helpers, overlay lookup, Koha cardnumber search
- Produces:
  - `create_preview_job(...) -> dict`
  - `apply_mapping(db, job_id, mapping) -> dict`
  - `POST /api/v1/import-export/jobs`
  - `PUT /api/v1/import-export/jobs/{job_id}/mapping`
  - `GET /api/v1/import-export/jobs/{job_id}`

- [ ] **Step 1: Write the failing preview tests**

```python
def test_preview_does_not_write_overlay(db):
    job = create_preview_job(
        db,
        client=fake_koha_with_card("202621671", patron_id=17333),
        dataset="student_academic",
        educational_level="COLLEGE",
        filename="college.csv",
        content=COLLEGE_CSV,
        user_id=admin_id,
    )
    db.commit()
    assert job["counts"]["matched"] == 1
    assert overlay_for_patron(db, 17333) is None


def test_unknown_program_is_invalid(db):
    job = create_preview_job(..., content=UNKNOWN_PROGRAM_CSV, ...)
    assert job["counts"]["invalid"] == 1
```

HTTP tests: Librarian `POST /import-export/jobs` is 403. Library Administrator upload returns preview counts. Confirm is not called.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_import_preview.py tests/api/test_import_export_http.py -v`

Expected: FAIL because preview routes do not exist.

- [ ] **Step 3: Implement preview, validation, and read routes**

Add `require_import_permission(code)` with message “You do not have access to import and export.”

`create_preview_job` stores the job as `preview`, parses the file, suggests mapping, validates rows, and writes `data_transfer_job_rows`. It does not write `patron_academic_records`.

A student academic job requires `educational_level`. Enrollment files may omit that column because the job supplies the level. If a mapped `educational_level` is present, it must match the job level. Academic year is stored only when mapped. Do not infer it from the filename. Student academic validation follows the spec list. Match with exact Koha `cardnumber`. Classify matched differing overlays as `update`, identical overlays as `unchanged`, missing overlays as `valid`. Duplicate student numbers in the job are `duplicate`. Conflicting academic values for one student number are `conflict`. Caregiving NC II may preview with a null department and `needs_department_review`.

`GET /import-export/summary` and `GET /import-export/jobs` require `imports.view`. Preview detail includes tabs and counts. CSRF is required on upload and mapping.

- [ ] **Step 4: Run preview tests**

Run: `cd apps/api && python -m pytest tests/unit/test_import_preview.py tests/api/test_import_export_http.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Add academic import preview jobs.`

---

### Task 8: Confirm import in one transaction

**Files:**
- Modify: `apps/api/app/services/import_export.py`
- Modify: `apps/api/app/api/routes/import_export.py`
- Test: `apps/api/tests/unit/test_import_confirm.py`

**Interfaces:**
- Produces: `confirm_job(db, job_id, user_id) -> dict` and `POST /import-export/jobs/{job_id}/confirm`

- [ ] **Step 1: Write the failing confirm tests**

```python
def test_confirm_writes_only_insert_and_update_rows(db):
    job = preview_college_job(db)
    confirm_job(db, job["id"], user_id=admin_id)
    db.commit()
    overlay = overlay_for_patron(db, 17333)
    assert overlay["course_code"] == "ABCOM"


def test_failed_confirm_rolls_back(db, monkeypatch):
    job = preview_college_job(db)
    monkeypatch.setattr(
        "app.services.import_export.save_overlay",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    try:
        confirm_job(db, job["id"], user_id=admin_id)
    except RuntimeError:
        db.rollback()
    assert overlay_for_patron(db, 17333) is None
```

Also test confirm of a non-preview job returns `409` `import_not_ready`, and confirm after 24 hours returns `409` `import_expired`.

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_import_confirm.py -v`

Expected: FAIL because `confirm_job` is missing.

- [ ] **Step 3: Implement confirm**

Confirm requires `imports.execute` and CSRF. Write only `valid` and `update` rows. Use one transaction. On failure, roll back overlays and set job status `failed`. On success, set status `completed` and store written counts. Audit `imports.confirm` with job id, dataset, and counts only.

- [ ] **Step 4: Run confirm tests**

Run: `cd apps/api && python -m pytest tests/unit/test_import_confirm.py tests/api/test_import_export_http.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Confirm academic imports in one transaction.`

---

### Task 9: Export, templates, history, and error reports

**Files:**
- Modify: `apps/api/app/services/import_export.py`
- Modify: `apps/api/app/api/routes/import_export.py`
- Test: `apps/api/tests/unit/test_import_export_files.py`

**Interfaces:**
- Produces:
  - `build_template(dataset: str, format: str) -> tuple[bytes, str, str]`
  - `export_dataset(db, client, *, dataset, format, filters) -> tuple[bytes, str, str, int]`
  - `error_report(db, job_id) -> tuple[bytes, str, str]`
  - routes from the spec for templates, exports, errors, summary, and history

- [ ] **Step 1: Write the failing file tests**

```python
def test_student_template_headers():
    content, media, filename = build_template("student_academic", "csv")
    text = content.decode("utf-8-sig")
    assert text.splitlines()[0] == (
        "student_id,firstname,middlename,lastname,educational_level,department,"
        "course_code,course_name,year_level,grade_level,strand,academic_year"
    )
    assert filename.endswith(".csv")


def test_export_omits_sensitive_fields(db):
    content, _media, _filename, count = export_dataset(
        db, fake_koha, dataset="student_academic", format="csv", filters={}
    )
    header = content.decode("utf-8-sig").splitlines()[0]
    assert "date_of_birth" not in header
    assert "address" not in header
    assert count >= 0
```

- [ ] **Step 2: Run the tests and confirm they fail**

Run: `cd apps/api && python -m pytest tests/unit/test_import_export_files.py -v`

Expected: FAIL because template and export helpers are missing.

- [ ] **Step 3: Implement templates, export, history, and error reports**

Student template headers are the spec list. XLSX templates add an instructions sheet with required fields, sample rows, and official catalog values.

Student academic export columns: `student_number`, `patron_id`, `surname`, `firstname`, `educational_level`, `department`, `course_code`, `course_name`, `year_or_grade`, `strand`, `academic_year`. Apply academic filters and, when present, Koha category, library, and status by hydrating overlay patrons. Escape formula cells. Return row count in `X-Export-Count` and the filename in `Content-Disposition`.

Error report CSV columns: `source_file`, `row_number`, `student_id`, `field`, `reason`. History responses omit full student rows.

- [ ] **Step 4: Run file tests and HTTP permission tests**

Run: `cd apps/api && python -m pytest tests/unit/test_import_export_files.py tests/api/test_import_export_http.py -v`

Expected: PASS. Auditor can read history and error reports and cannot export.

- [ ] **Step 5: Commit**

Message: `Add academic templates, exports, and import history.`

---

### Task 10: Import/Export page

**Files:**
- Create: `apps/web/app/(app)/import-export/page.tsx`
- Create: `apps/web/components/import-export/import-export-desk.tsx`
- Create: `apps/web/lib/import-export/types.ts`
- Create: `apps/web/lib/import-export/stepper.ts`
- Create: `apps/web/lib/import-export/stepper.test.ts`
- Modify: `apps/web/lib/auth/nav.ts`
- Modify: `apps/web/middleware.ts`
- Modify: `apps/web/package.json` test script to include `lib/import-export/*.test.ts`

**Interfaces:**
- Consumes: Module 21 APIs
- Produces: `/import-export` page gated by `imports.view`

- [ ] **Step 1: Write the failing stepper test**

```typescript
import assert from "node:assert/strict";
import test from "node:test";
import { nextImportStep } from "./stepper.ts";

test("preview cannot jump to completed without confirm", () => {
  assert.equal(nextImportStep("preview", "confirm"), "confirm");
  assert.equal(nextImportStep("upload", "completed"), "upload");
});
```

- [ ] **Step 2: Run the test and confirm it fails**

Run: `cd apps/web && npm test`

Expected: FAIL because `stepper.ts` is missing.

- [ ] **Step 3: Build the page from the prototype layout and live APIs**

Add nav item: group Administration, label `Import / Export`, href `/import-export`, permission `imports.view`. Add `/import-export` to middleware matcher. `STAFF_PATHS` already comes from `STAFF_NAV`.

Page gate uses `gatePage("imports.view")`. The desk shows overview counts, import stepper, export card, template downloads, and history. Import steps follow the spec. Confirm opens a dialog. Execute stays disabled until confirm. Auditor sees history and cannot upload or export. Use existing shadcn components and Hugeicons. Do not embed `plan/usant-import-export.html`.

- [ ] **Step 4: Run frontend tests and typecheck**

Run: `cd apps/web && npm test && npm run typecheck`

Expected: PASS

- [ ] **Step 5: Commit**

Message: `Add the Import and Export staff page.`

---

### Task 11: Docs and full verification

**Files:**
- Modify: `docs/koha-integration.md`
- Modify: `docs/data-ownership.md`
- Modify: `apps/web/package.json` if any test glob is still missing

**Interfaces:**
- Consumes: completed Tasks 1–10
- Produces: ownership docs and a verified test run

- [ ] **Step 1: Update ownership docs**

In `docs/koha-integration.md` Patrons section, add: ULMS stores academic overlays keyed by Koha `patron_id`. Import matches student number to `cardnumber`. Koha remains the patron authority.

In `docs/data-ownership.md`, add academic catalog, overlays, and import/export jobs as ULMS-owned PostgreSQL data.

- [ ] **Step 2: Run API tests**

Run: `cd apps/api && python -m pytest tests/api/test_academic_schema.py tests/api/test_academic_http.py tests/api/test_patrons_academic_http.py tests/api/test_import_export_http.py tests/unit/test_academic_catalog.py tests/unit/test_patron_academics.py tests/unit/test_patron_academic_search.py tests/unit/test_import_parse.py tests/unit/test_import_preview.py tests/unit/test_import_confirm.py tests/unit/test_import_export_files.py tests/api/test_patrons_http.py -v`

Expected: PASS

- [ ] **Step 3: Run frontend tests, lint, and typecheck**

Run: `cd apps/web && npm test && npm run lint && npm run typecheck`

Expected: PASS

- [ ] **Step 4: Verify migration upgrade and downgrade on a disposable database**

Run: `cd apps/api && python -m alembic upgrade head && python -m alembic downgrade 20261214_0013 && python -m alembic upgrade head`

Expected: commands succeed. After upgrade, `academic_programs` contains `CAREGIVING-II` with a null department.

- [ ] **Step 5: Browser check**

Start the API and web app if they are not already running. Sign in as a Library Administrator. Open `/patrons`, apply College → College of Healthcare Education → BSN, and confirm the count and page change. Open `/import-export`, download the student template, upload a small CSV, confirm preview does not change a patron, then confirm the import and see the overlay on the patron detail page. Sign in as Auditor and confirm history is visible and upload is refused.

- [ ] **Step 6: Commit**

Message: `Document academic overlay ownership and verify import/export.`

---

## Spec coverage

| Spec section | Task |
|---|---|
| Catalog, years, strands, Caregiving unmapped | 1, 2 |
| Overlay storage and indexes | 1, 3 |
| Permissions | 1, 2, 7, 9 |
| Patron filters, detail, forms | 4, 5 |
| Import preview and confirm | 6, 7, 8 |
| Export, templates, history, errors | 9, 10 |
| Docs and verification | 11 |

## Execution notes

Work on the current branch unless the user names another. Prefer Composer 2.5 for implementation. Use Grok 4.7 only if academic-filter hydration or import transaction logic needs deeper reasoning.
