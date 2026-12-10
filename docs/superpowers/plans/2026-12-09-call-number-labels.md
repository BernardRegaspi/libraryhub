# Call Number Labels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let authorized staff search Koha items and print call-number stickers that match the approved sheet in `docs/superpowers/specs/2026-12-09-call-number-labels-design.md`.

**Architecture:** Browser-only formatting and millimetre sheet math render the preview and the print tree. FastAPI reads items through the existing Koha HTTP client and stores the shared legend and one organization template in PostgreSQL. The queue never leaves the browser, and no route writes to Koha.

**Tech Stack:** Next.js 16 App Router, React 19, TypeScript, Tailwind, shadcn, TanStack Query, Sonner, Hugeicons, Playwright, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, HTTPX, node:test.

## Global Constraints

- Koha is read-only. No route creates, updates, or deletes a Koha record.
- Do not copy bibliographic or item rows into PostgreSQL.
- The browser calls FastAPI only. Koha tokens stay on the API server.
- Department scope comes from the session. Routes reject a client-supplied department id.
- Page route is `/labels`. API prefix is `/api/v1/labels`.
- Permissions are `labels.view`, `labels.print`, `labels.manage_colors`, and `labels.manage_templates`.
- Seed sheet: A4 portrait, 5 by 4, sticker 38 mm by 60 mm, upper section 39 mm, border 0.3 mm, Georgia, 15 pt, line height 1.15, centered.
- Paper sizes: A4 210 by 297, Letter 215.9 by 279.4, Legal 215.9 by 355.6, A5 148 by 210. Landscape swaps the sides.
- Enabled legend codes are unique case-insensitively. Unmapped stickers are hatched. There is no fallback color.
- A missing call number prints `NO CALL` and `NUMBER`.
- Select All stops at 200 items. More than 40 stickers requires confirmation.
- Print audit is written when the dialog opens and stores counts, paper, orientation, and department id only.
- Icons are Hugeicons. Toasts use the Sonner toaster already mounted in `apps/web/app/(app)/layout.tsx`.
- Playfair Display is installed as `@fontsource/playfair-display`. Do not load it from a CDN.
- On Windows, commit with `git commit -F` and a message file. Do not add a Cursor co-author trailer.

---

## File map

| File | Responsibility |
|---|---|
| `apps/web/lib/labels/format.ts` | Call-number lines and font fitting |
| `apps/web/lib/labels/layout.ts` | Paper, grid, origin, pages, slots |
| `apps/web/lib/labels/types.ts` | Shared template, rule, and item types |
| `apps/api/alembic/versions/20261209_0010_call_number_labels.py` | Tables, seed, permissions |
| `apps/api/app/models/labels.py` | SQLAlchemy models |
| `apps/api/app/services/label_config.py` | Legend and template reads and writes |
| `apps/api/app/services/label_items.py` | Branch scope, Koha query, normalization |
| `apps/api/app/integrations/koha/labels.py` | Recorded search, filter, and sort allowlist |
| `apps/api/app/api/routes/labels.py` | HTTP routes |
| `apps/api/app/schemas/labels.py` | Pydantic bodies |
| `apps/web/app/(app)/labels/page.tsx` | Permission gate |
| `apps/web/components/labels/*` | Desk, table, queue, sheet, print |
| `apps/web/tests/labels.spec.ts` | Playwright sheet and print CSS |

---

### Task 1: Call-number formatting

**Files:**
- Create: `apps/web/lib/labels/format.ts`
- Test: `apps/web/lib/labels/format.test.ts`
- Modify: `apps/web/package.json`

**Interfaces:**
- Consumes: nothing
- Produces:
  - `formatCallNumber(input: FormatInput): FormattedCallNumber`
  - `fitFontSize(lines: string[], options: FitOptions): number`
  - `FormatState` is `"manual" | "missing" | "split" | "preserved"`

- [ ] **Step 1: Write the failing test**

Create `apps/web/lib/labels/format.test.ts`:

```ts
import assert from "node:assert/strict";
import test from "node:test";

import { fitFontSize, formatCallNumber } from "./format.ts";

const base = {
  showCollection: true,
  showYear: true,
};

test("splits a code plus three tokens", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "CIR",
    override: null,
  });
  assert.deepEqual(result, {
    state: "split",
    lines: ["CIR", "570.72", "R165", "2025"],
  });
});

test("hides the collection and year lines when asked", () => {
  const result = formatCallNumber({
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "cir",
    override: null,
    showCollection: false,
    showYear: false,
  });
  assert.deepEqual(result.lines, ["570.72", "R165"]);
});

test("keeps an unsplittable call number on one line", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 c.2 v.3 2025 Reprint Ed.",
    collectionCode: "CIR",
    override: null,
  });
  assert.equal(result.state, "preserved");
  assert.deepEqual(result.lines, ["CIR 570.72 R165 c.2 v.3 2025 Reprint Ed."]);
});

test("missing call number uses the two warning lines", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "  ",
    collectionCode: "CIR",
    override: null,
  });
  assert.deepEqual(result, { state: "missing", lines: ["NO CALL", "NUMBER"] });
});

test("a non-empty override wins and drops blank lines", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "CIR",
    override: "FIL\n\n959.9\n",
  });
  assert.deepEqual(result, { state: "manual", lines: ["FIL", "959.9"] });
});

test("a blank override falls through to the Koha call number", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "CIR",
    override: "   ",
  });
  assert.equal(result.state, "split");
});

test("font size steps down until the lines fit", () => {
  const fitted = fitFontSize(["CIR 570.72 R165 c.2 v.3 2025 Reprint Ed."], {
    stickerWidthMm: 38,
    upperHeightMm: 39,
    maxFontPt: 15,
    lineHeight: 1.15,
  });
  assert.ok(fitted < 15);
  assert.ok(fitted >= 5);
});
```

Add `lib/labels/*.test.ts` to the `test` script in `apps/web/package.json` before running the test.

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/web`:

```powershell
node --import ./register-test-alias.mjs --test lib/labels/format.test.ts
```

Expected: FAIL because `./format.ts` does not exist.

- [ ] **Step 3: Write the implementation**

Create `apps/web/lib/labels/format.ts`:

```ts
export type FormatState = "manual" | "missing" | "split" | "preserved";

export type FormattedCallNumber = {
  lines: string[];
  state: FormatState;
};

export type FormatInput = {
  callNumber: string | null;
  collectionCode: string | null;
  override: string | null;
  showCollection: boolean;
  showYear: boolean;
};

export type FitOptions = {
  stickerWidthMm: number;
  upperHeightMm: number;
  maxFontPt: number;
  lineHeight: number;
};

export function formatCallNumber(input: FormatInput): FormattedCallNumber {
  const override = (input.override ?? "").trim();
  if (override !== "") {
    return {
      state: "manual",
      lines: override.split("\n").map((line) => line.trim()).filter(Boolean),
    };
  }

  const call = (input.callNumber ?? "").trim();
  if (call === "") {
    return { state: "missing", lines: ["NO CALL", "NUMBER"] };
  }

  const code = (input.collectionCode ?? "").trim();
  if (code !== "" && call.toUpperCase().startsWith(`${code.toUpperCase()} `)) {
    const rest = call.slice(code.length).trim().split(/\s+/);
    if (rest.length === 3) {
      const lines: string[] = [];
      if (input.showCollection) {
        lines.push(code);
      }
      lines.push(rest[0], rest[1]);
      if (input.showYear) {
        lines.push(rest[2]);
      }
      return { state: "split", lines };
    }
  }

  return { state: "preserved", lines: [call] };
}

function wrapCount(text: string, charactersPerLine: number): number {
  const words = text.split(" ");
  let rows = 1;
  let length = 0;
  for (const word of words) {
    const extra = (length === 0 ? 0 : 1) + word.length;
    if (length + extra > charactersPerLine && length > 0) {
      rows += 1;
      length = word.length;
    } else {
      length += extra;
    }
    if (word.length > charactersPerLine) {
      rows += Math.floor(word.length / charactersPerLine);
    }
  }
  return rows;
}

export function fitFontSize(lines: string[], options: FitOptions): number {
  const widthPt = (options.stickerWidthMm - 3) * 2.835;
  const heightPt = (options.upperHeightMm - 3) * 2.835;
  for (let size = options.maxFontPt; size >= 5; size -= 0.5) {
    const charactersPerLine = Math.max(1, Math.floor(widthPt / (size * 0.62)));
    const rows = lines.reduce(
      (total, line) => total + wrapCount(line, charactersPerLine),
      0,
    );
    if (rows * size * options.lineHeight <= heightPt) {
      return size;
    }
  }
  return 5;
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/web`:

```powershell
node --import ./register-test-alias.mjs --test lib/labels/format.test.ts
```

Expected: PASS, 7 tests.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/web/lib/labels/format.ts apps/web/lib/labels/format.test.ts apps/web/package.json
$msg = @"
Add call-number sticker line formatting.

Split only a collection code plus three tokens, and keep every other call number unchanged.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 2: Sheet geometry

**Files:**
- Create: `apps/web/lib/labels/types.ts`
- Create: `apps/web/lib/labels/layout.ts`
- Test: `apps/web/lib/labels/layout.test.ts`

**Interfaces:**
- Consumes: nothing from Task 1
- Produces:
  - `LabelTemplate` in `types.ts`
  - `paperSize(template: LabelTemplate): { widthMm: number; heightMm: number }`
  - `gridSize(template: LabelTemplate): { widthMm: number; heightMm: number }`
  - `sheetOrigin(template: LabelTemplate): { leftMm: number; topMm: number; fits: boolean }`
  - `pageCount(stickerCount: number, template: LabelTemplate): number`
  - `pageSlots<T>(stickers: T[], pageIndex: number, template: LabelTemplate): (T | null)[]`
  - `DEFAULT_TEMPLATE`

- [ ] **Step 1: Write the failing test**

Create `apps/web/lib/labels/layout.test.ts`:

```ts
import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_TEMPLATE,
  gridSize,
  pageCount,
  pageSlots,
  paperSize,
  sheetOrigin,
} from "./layout.ts";
import type { LabelTemplate } from "./types.ts";

test("default A4 portrait is 210 by 297", () => {
  assert.deepEqual(paperSize(DEFAULT_TEMPLATE), { widthMm: 210, heightMm: 297 });
});

test("landscape swaps the paper sides", () => {
  const landscape: LabelTemplate = { ...DEFAULT_TEMPLATE, orientation: "landscape" };
  assert.deepEqual(paperSize(landscape), { widthMm: 297, heightMm: 210 });
});

test("five by four stickers share the border", () => {
  const grid = gridSize(DEFAULT_TEMPLATE);
  assert.equal(grid.widthMm, 5 * (38 - 0.3) + 0.3);
  assert.equal(grid.heightMm, 4 * (60 - 0.3) + 0.3);
});

test("centered origin keeps the grid on the page", () => {
  const origin = sheetOrigin(DEFAULT_TEMPLATE);
  const grid = gridSize(DEFAULT_TEMPLATE);
  const paper = paperSize(DEFAULT_TEMPLATE);
  assert.ok(origin.fits);
  assert.ok(Math.abs(origin.leftMm - (paper.widthMm - grid.widthMm) / 2) < 0.001);
});

test("start alignment uses margins and offsets", () => {
  const shifted: LabelTemplate = {
    ...DEFAULT_TEMPLATE,
    horizontalAlign: "start",
    verticalAlign: "start",
    marginLeftMm: 10,
    marginTopMm: 20,
    offsetXMm: 1,
    offsetYMm: -1,
  };
  assert.deepEqual(sheetOrigin(shifted), { leftMm: 11, topMm: 19, fits: true });
});

test("starting slot consumes pages before the stickers", () => {
  const template: LabelTemplate = { ...DEFAULT_TEMPLATE, startPosition: 21 };
  assert.equal(pageCount(1, template), 2);
  assert.equal(pageSlots(["only"], 0, template).filter(Boolean).length, 0);
  assert.equal(pageSlots(["only"], 1, template)[0], "only");
});

test("a short last page leaves empty slots", () => {
  const slots = pageSlots(["a", "b"], 0, DEFAULT_TEMPLATE);
  assert.equal(slots.length, 20);
  assert.deepEqual(slots.slice(0, 2), ["a", "b"]);
  assert.equal(slots[2], null);
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/web`:

```powershell
node --import ./register-test-alias.mjs --test lib/labels/layout.test.ts
```

Expected: FAIL because `./layout.ts` does not exist.

- [ ] **Step 3: Write the types and layout**

Create `apps/web/lib/labels/types.ts`:

```ts
export type PaperName = "A4" | "Letter" | "Legal" | "A5";
export type Orientation = "portrait" | "landscape";
export type Align = "center" | "start";

export type LabelTemplate = {
  paper: PaperName;
  orientation: Orientation;
  columns: number;
  rows: number;
  stickerWidthMm: number;
  stickerHeightMm: number;
  upperHeightMm: number;
  horizontalAlign: Align;
  verticalAlign: Align;
  marginLeftMm: number;
  marginTopMm: number;
  offsetXMm: number;
  offsetYMm: number;
  fontFamily: string;
  maxFontPt: number;
  lineHeight: number;
  borderMm: number;
  showCollection: boolean;
  showYear: boolean;
  startPosition: number;
};

export type LabelRule = {
  id: string;
  group: "general" | "master" | "under";
  groupName: string;
  code: string;
  displayName: string;
  color: string;
  enabled: boolean;
};

export type LabelItem = {
  itemId: number;
  barcode: string | null;
  callNumber: string | null;
  collectionCode: string | null;
  title: string | null;
  author: string | null;
  isbn: string | null;
  itemTypeId: string | null;
  itemTypeLabel: string | null;
  material: string | null;
  location: string | null;
  publicationYear: number | null;
  homeLibraryId: string | null;
  departmentName: string | null;
};
```

Create `apps/web/lib/labels/layout.ts`:

```ts
import type { LabelTemplate } from "./types.ts";

export const PAPERS = {
  A4: [210, 297],
  Letter: [215.9, 279.4],
  Legal: [215.9, 355.6],
  A5: [148, 210],
} as const;

export const DEFAULT_TEMPLATE: LabelTemplate = {
  paper: "A4",
  orientation: "portrait",
  columns: 5,
  rows: 4,
  stickerWidthMm: 38,
  stickerHeightMm: 60,
  upperHeightMm: 39,
  horizontalAlign: "center",
  verticalAlign: "center",
  marginLeftMm: 10,
  marginTopMm: 20,
  offsetXMm: 0,
  offsetYMm: 0,
  fontFamily: 'Georgia, "Times New Roman", serif',
  maxFontPt: 15,
  lineHeight: 1.15,
  borderMm: 0.3,
  showCollection: true,
  showYear: true,
  startPosition: 1,
};

export function paperSize(template: LabelTemplate): { widthMm: number; heightMm: number } {
  const [shortSide, longSide] = PAPERS[template.paper];
  if (template.orientation === "landscape") {
    return { widthMm: longSide, heightMm: shortSide };
  }
  return { widthMm: shortSide, heightMm: longSide };
}

export function gridSize(template: LabelTemplate): { widthMm: number; heightMm: number } {
  const border = template.borderMm;
  return {
    widthMm: template.columns * (template.stickerWidthMm - border) + border,
    heightMm: template.rows * (template.stickerHeightMm - border) + border,
  };
}

export function sheetOrigin(template: LabelTemplate): {
  leftMm: number;
  topMm: number;
  fits: boolean;
} {
  const paper = paperSize(template);
  const grid = gridSize(template);
  const left =
    (template.horizontalAlign === "center"
      ? (paper.widthMm - grid.widthMm) / 2
      : template.marginLeftMm) + template.offsetXMm;
  const top =
    (template.verticalAlign === "center"
      ? (paper.heightMm - grid.heightMm) / 2
      : template.marginTopMm) + template.offsetYMm;
  const fits =
    grid.widthMm <= paper.widthMm + 0.01 &&
    grid.heightMm <= paper.heightMm + 0.01 &&
    left >= -0.01 &&
    top >= -0.01 &&
    left + grid.widthMm <= paper.widthMm + 0.01 &&
    top + grid.heightMm <= paper.heightMm + 0.01;
  return { leftMm: left, topMm: top, fits };
}

export function perPage(template: LabelTemplate): number {
  return template.columns * template.rows;
}

export function pageCount(stickerCount: number, template: LabelTemplate): number {
  const slots = template.startPosition - 1 + stickerCount;
  return Math.max(1, Math.ceil(slots / perPage(template)));
}

export function pageSlots<T>(
  stickers: T[],
  pageIndex: number,
  template: LabelTemplate,
): (T | null)[] {
  const size = perPage(template);
  const padded: (T | null)[] = [
    ...Array.from({ length: template.startPosition - 1 }, () => null),
    ...stickers,
  ];
  const slice = padded.slice(pageIndex * size, (pageIndex + 1) * size);
  while (slice.length < size) {
    slice.push(null);
  }
  return slice;
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/web`:

```powershell
node --import ./register-test-alias.mjs --test lib/labels/layout.test.ts
```

Expected: PASS, 7 tests.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/web/lib/labels/types.ts apps/web/lib/labels/layout.ts apps/web/lib/labels/layout.test.ts
$msg = @"
Add millimetre sticker sheet geometry.

Share borders, honor the starting slot, and keep zoom out of the physical size.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 3: Legend and template schema

**Files:**
- Create: `apps/api/alembic/versions/20261209_0010_call_number_labels.py`
- Create: `apps/api/app/models/labels.py`
- Test: `apps/api/tests/api/test_labels_schema.py`

**Interfaces:**
- Consumes: Alembic head `20261206_0009`
- Produces: tables `label_color_groups`, `label_color_rules`, `label_templates`; models `LabelColorGroup`, `LabelColorRule`, `LabelTemplate`

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/api/test_labels_schema.py`:

```python
from sqlalchemy import inspect, text

from app.models.identity import Permission
from app.models.labels import LabelColorGroup, LabelColorRule, LabelTemplate

VIEW_ROLES = (
    "Librarian",
    "Department Head",
    "Library Administrator",
    "Super Administrator",
    "Auditor",
)
PRINT_ROLES = (
    "Librarian",
    "Department Head",
    "Library Administrator",
    "Super Administrator",
)
ADMIN_ROLES = ("Library Administrator", "Super Administrator")


def test_label_tables_and_seed(db):
    inspector = inspect(db.get_bind())
    names = set(inspector.get_table_names(schema="libraryhub"))
    assert {"label_color_groups", "label_color_rules", "label_templates"} <= names
    assert db.query(LabelColorGroup).count() == 3
    assert db.query(LabelColorRule).filter_by(code="NON FIC", color="#70AD47").count() == 1
    template = db.query(LabelTemplate).one()
    assert template.paper == "A4"
    assert template.columns == 5
    assert template.rows == 4
    assert template.sticker_width_mm == 38
    assert template.upper_height_mm == 39


def test_label_permissions(db):
    codes = {
        "labels.view",
        "labels.print",
        "labels.manage_colors",
        "labels.manage_templates",
    }
    rows = db.query(Permission).filter(Permission.code.in_(codes)).all()
    assert {row.code for row in rows} == codes
    granted = db.execute(
        text(
            """
            SELECT r.name, p.code
            FROM libraryhub.roles r
            JOIN libraryhub.role_permissions rp ON rp.role_id = r.id
            JOIN libraryhub.permissions p ON p.id = rp.permission_id
            WHERE p.code LIKE 'labels.%'
            """
        )
    ).all()
    by_role: dict[str, set[str]] = {}
    for name, code in granted:
        by_role.setdefault(name, set()).add(code)
    for name in VIEW_ROLES:
        assert "labels.view" in by_role[name]
    for name in PRINT_ROLES:
        assert "labels.print" in by_role[name]
    for name in ADMIN_ROLES:
        assert "labels.manage_colors" in by_role[name]
        assert "labels.manage_templates" in by_role[name]
    assert "labels.print" not in by_role.get("Auditor", set())
    assert "Student" not in by_role
```

- [ ] **Step 2: Run the test to verify it fails**

From the repo root, the migration is not applied yet. Run from `apps/api`:

```powershell
python -m pytest tests/api/test_labels_schema.py -v
```

Expected: FAIL on the missing import `app.models.labels` or a missing table.

- [ ] **Step 3: Add the migration and models**

Create `apps/api/app/models/labels.py` with `LabelColorGroup`, `LabelColorRule`, and `LabelTemplate` mapped to `libraryhub`. Use `UUID` primary keys with `gen_random_uuid()`, `String` columns matching the spec, `Numeric(6, 2)` for millimetre and point values, and `Boolean` for `enabled`, `show_collection`, and `show_year`. `LabelColorRule.group_id` references `label_color_groups.id`. Add a partial unique index:

```python
Index(
    "uq_label_color_rules_enabled_code",
    func.lower(code),
    unique=True,
    postgresql_where=text("enabled"),
)
```

`code` on that index is the mapped column. Import `func` from `sqlalchemy`.

Create `apps/api/alembic/versions/20261209_0010_call_number_labels.py`:

- `revision = "20261209_0010"`
- `down_revision = "20261206_0009"`
- `upgrade` creates the three tables in schema `libraryhub`, then inserts the three groups (`general` / General Library Collections, `master` / Masteral Thesis, `under` / Undergrad Thesis) and the 20 seed rules from the spec. Insert one `label_templates` row with the seed values. `font_family` is `Georgia, "Times New Roman", serif`. `start_position` is not a column. The browser owns the starting slot.
- Insert permissions with `WHERE NOT EXISTS`, module `labels`, using the same SQL shape as `20261123_0006_inventory.py`.
- Grant `labels.view` to the five view roles, `labels.print` to the four print roles, and both manage permissions to Library Administrator and Super Administrator.
- `downgrade` drops `label_color_rules`, `label_templates`, and `label_color_groups`, and deletes the four permission codes.

Apply it from the repo root:

```powershell
npm run db:migrate
```

Expected: `Running upgrade 20261206_0009 -> 20261209_0010`.

- [ ] **Step 4: Run the test to verify it passes**

```powershell
python -m pytest tests/api/test_labels_schema.py -v
```

Run from `apps/api`. Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/api/alembic/versions/20261209_0010_call_number_labels.py apps/api/app/models/labels.py apps/api/tests/api/test_labels_schema.py
$msg = @"
Add the call number label legend and template tables.

Seed the three color groups and grant label permissions by role.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 4: Legend and template service

**Files:**
- Create: `apps/api/app/services/label_config.py`
- Test: `apps/api/tests/unit/test_label_config.py`

**Interfaces:**
- Consumes: `LabelColorGroup`, `LabelColorRule`, `LabelTemplate`
- Produces:
  - `class LabelConfigError(Exception)` with `status_code`, `code`, `message`
  - `legend_payload(db) -> list[dict]` with keys `id`, `group`, `group_name`, `code`, `display_name`, `color`, `enabled`
  - `template_payload(db) -> dict` with keys `paper`, `orientation`, `columns`, `rows`, `sticker_width_mm`, `sticker_height_mm`, `upper_height_mm`, `horizontal_align`, `vertical_align`, `margin_left_mm`, `margin_top_mm`, `offset_x_mm`, `offset_y_mm`, `font_family`, `max_font_pt`, `line_height`, `border_mm`, `show_collection`, `show_year`
  - `replace_rules(db, user_id, rules: list[dict]) -> list[dict]`
  - `replace_template(db, user_id, values: dict) -> dict`

- [ ] **Step 1: Write the failing test**

Create `apps/api/tests/unit/test_label_config.py`. Use the `db` fixture. Cover:

- `replace_rules` rejects a second enabled code `cir` when `CIR` is already enabled, raising `LabelConfigError` with code `duplicate_code`.
- `replace_rules` rejects color `red` with code `invalid_color`.
- `replace_rules` accepts `#ffc000`, stores `#FFC000`, writes an `audit_logs` row with action `labels.colors.update` and module `labels`, and does not include a barcode in `details`.
- `replace_template` rejects `columns=0` with code `invalid_template`.
- `replace_template` with the seed values writes `labels.template.update`.

Build the rule list from `legend_payload(db)` so the test uses the seeded ids. Change one rule's code to `cir` and append another enabled rule with code `CIR`.

- [ ] **Step 2: Run the test to verify it fails**

```powershell
python -m pytest tests/unit/test_label_config.py -v
```

Expected: FAIL because `app.services.label_config` does not exist.

- [ ] **Step 3: Implement the service**

`replace_rules` runs in the caller's transaction. It deletes every `LabelColorRule`, inserts the submitted rows, and flushes. Match each `group` value to `LabelColorGroup.code`. An unknown group raises `invalid_color` with message "Choose a legend group." Validate `color` with `^#[0-9A-Fa-f]{6}$` and store the uppercase form. Trim codes. An empty code raises `duplicate_code` with message "Every mapping needs a code." Enabled duplicate codes, compared with `casefold`, raise `duplicate_code` with message "Each enabled code maps to one color." Audit `details` is `{ "enabled_codes": [...] }`.

`replace_template` checks the spec bounds: columns and rows 1–12, width 10–150, height 10–200, upper 5–190, margins 0–100, offsets −10–10, max font 5–40, line height 0.8–2, border 0.1–1.5, paper and orientation and align and font family in the allowed sets. There is one template row. Update it. Audit `details` is `template_payload`.

Do not commit inside the service. The route commits.

- [ ] **Step 4: Run the test to verify it passes**

```powershell
python -m pytest tests/unit/test_label_config.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/api/app/services/label_config.py apps/api/tests/unit/test_label_config.py
$msg = @"
Validate label colors and the shared print template.

Reject duplicate enabled codes and keep color changes in the audit log.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 5: Koha item query and normalization

**Files:**
- Create: `apps/api/app/integrations/koha/labels.py`
- Create: `apps/api/app/services/label_items.py`
- Modify: `apps/api/app/integrations/koha/client.py`
- Test: `apps/api/tests/unit/test_label_items.py`

**Interfaces:**
- Consumes: `KohaClient.get_json`, `normalize_koha_item`
- Produces:
  - `ITEM_SEARCH_FIELDS`, `ITEM_FILTER_FIELDS`, `ITEM_SORT_FIELDS` in `labels.py`. Initial values, before the live key check: search `barcode`, `call_number`, `item_id`; filter `item_type`; sort `call_number`. `ccode`, title, author, ISBN, material, location, and year stay out until Task 6 records them.
  - `branch_ids(db, user) -> list[str]`
  - `build_item_query(branches, field, text, filters) -> dict`
  - `normalize_label_item(raw, departments_by_branch) -> dict`
  - `KohaClient.search_items_page(params) -> tuple[list[dict], int]`

- [ ] **Step 1: Write the failing test**

`test_branch_query_uses_one_or` builds a query for branches `UCL` and `GL` and asserts:

```python
assert query["-or"] == [
    {"home_library_id": "UCL"},
    {"home_library_id": "GL"},
]
```

`test_single_branch_query_is_not_wrapped` for `["UCL"]` asserts `{"home_library_id": "UCL"}`.

`test_unknown_filter_is_rejected` calls `build_item_query(["UCL"], "title", "Ada", {"ccode": "CIR"})` and expects `LabelConfigError` code `invalid_query`.

`test_normalize_uses_itemcallnumber_and_biblio` passes a raw item:

```python
{
    "item_id": 9,
    "external_id": "COL-1",
    "itemcallnumber": "CIR 570.72 R165 2025",
    "home_library_id": "UCL",
    "item_type_id": "BK",
    "biblio": {"title": "Research Methods", "author": "Ramos", "copyright_date": 2025},
}
```

Assert `call_number`, `barcode` `COL-1`, `title`, `publication_year` 2025, and `collection_code` is `None`.

`test_search_items_page_reads_total` uses a `KohaClient` with `httpx.MockTransport`. The handler returns one item and header `X-Total-Count: 12`. Assert the total is 12.

- [ ] **Step 2: Run the test to verify it fails**

```powershell
python -m pytest tests/unit/test_label_items.py -v
```

Expected: FAIL on the missing modules.

- [ ] **Step 3: Implement the query, normalizer, and paged client**

`search_items_page` calls `get_json("/items", params, extra_headers={"x-koha-embed": "biblio"})` and reads `X-Total-Count`. A missing or non-integer header uses the length of the returned list. Do not change `search_items`.

`build_item_query` adds the branch clause, then an allowlisted search clause using `{"-like": "%value%"}` with the same escaping as `app.integrations.koha.query.escape_like`. Map `barcode` to a Koha `-or` of `barcode` and `external_id`. Map `call_number` to an `-or` of `itemcallnumber`, `callnumber`, and `call_number`. Map `item_id` to an exact integer match. Combine clauses with `-and` when there is more than one. Reject any filter key not in `ITEM_FILTER_FIELDS`.

`branch_ids` loads departments the session may use. A set `active_department_id` returns that department's `koha_branchcode` or raises `LabelConfigError` 403 `department_required` when the user cannot select all departments and the active department is empty. An unmapped selected department returns an empty list. All-departments returns every non-blank branch the user may access.

`normalize_label_item` uses `normalize_koha_item`, then fills the spec fields. `collection_code` is `raw.get("ccode")` only. Do not parse it from the call number.

- [ ] **Step 4: Run the test to verify it passes**

```powershell
python -m pytest tests/unit/test_label_items.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/api/app/integrations/koha/labels.py apps/api/app/integrations/koha/client.py apps/api/app/services/label_items.py apps/api/tests/unit/test_label_items.py
$msg = @"
Query Koha items for call number labels.

Page with the Koha total and leave collection codes unset until the host confirms ccode.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 6: Record the live item fields

**Files:**
- Create: `apps/api/app/scripts/koha_item_fields.py`
- Modify: `apps/api/app/integrations/koha/labels.py`
- Modify: `docs/koha-integration.md`
- Test: `apps/api/tests/unit/test_label_allowlist.py`

**Interfaces:**
- Consumes: `KohaClient.get_json`
- Produces: an allowlist that contains only keys printed by the script. The test asserts the allowlist is a subset of `RECORDED_ITEM_KEYS` in `labels.py`.

- [ ] **Step 1: Write the failing test**

```python
from app.integrations.koha.labels import (
    ITEM_FILTER_FIELDS,
    ITEM_SEARCH_FIELDS,
    ITEM_SORT_FIELDS,
    RECORDED_ITEM_KEYS,
)


def test_allowlist_is_a_subset_of_recorded_keys():
    used = set(ITEM_SEARCH_FIELDS) | set(ITEM_FILTER_FIELDS) | set(ITEM_SORT_FIELDS)
    assert used <= set(RECORDED_ITEM_KEYS)
    assert "ccode" not in ITEM_FILTER_FIELDS or "ccode" in RECORDED_ITEM_KEYS
```

Set `RECORDED_ITEM_KEYS` initially to the keys already used by inventory and circulation: `item_id`, `barcode`, `external_id`, `itemcallnumber`, `callnumber`, `call_number`, `home_library_id`, `item_type_id`. The test passes only when every allowlist name is in that set. Logical names such as `call_number` are recorded names, not raw Koha keys. Keep a second tuple `RECORDED_KOHA_KEYS` for the raw keys. The test above uses the logical names.

- [ ] **Step 2: Run the field script**

From `apps/api`:

```powershell
python -m app.scripts.koha_item_fields
```

The script requests `GET /items?_per_page=1` with `x-koha-embed: biblio`, prints `keys:` as a comma-separated sorted list, and prints `biblio-keys:` from the embedded object. It prints no values. Exit 2 when Koha is not configured or the request fails.

If the script exits 2, stop this task. Leave the conservative allowlist in place and write a `docs/koha-integration.md` subsection "Call number labels" that says the item key check did not run and `ccode` is not a filter. Do not invent keys.

If the script prints keys, add every printed raw key to `RECORDED_KOHA_KEYS` and add the matching logical name to `RECORDED_ITEM_KEYS`. Add a logical field to the search, filter, or sort tuple only when its raw key was printed:

| Logical field | Required raw key |
|---|---|
| `collection_code` filter | `ccode` |
| `location` filter | `location` or `permanent_location` |
| `material` filter | a key other than `item_type_id` whose name contains `material` |
| `publication_year` filter | biblio `copyright_date` or `publication_year` |
| `title`, `author`, `isbn` search | the same biblio key, and only if a follow-up `GET /items` with `q` on that field returns HTTP 200 |

The follow-up uses `q` JSON and `_per_page=1`. A non-200 response leaves that search field out. Document the printed keys and the accepted search fields in `docs/koha-integration.md`.

- [ ] **Step 3: Run the allowlist test**

```powershell
python -m pytest tests/unit/test_label_allowlist.py -v
```

Expected: PASS.

- [ ] **Step 4: Commit**

```powershell
git add -- apps/api/app/scripts/koha_item_fields.py apps/api/app/integrations/koha/labels.py apps/api/tests/unit/test_label_allowlist.py docs/koha-integration.md
$msg = @"
Record the Koha item fields used for label search.

Keep collection and title filters out until this host returns those keys.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 7: Labels HTTP API

**Files:**
- Create: `apps/api/app/schemas/labels.py`
- Create: `apps/api/app/api/routes/labels.py`
- Modify: `apps/api/app/api/routes/__init__.py`
- Modify: `apps/api/app/main.py`
- Modify: `apps/api/app/api/dependencies/session.py`
- Test: `apps/api/tests/api/test_labels_http.py`

**Interfaces:**
- Consumes: `require_labels_permission`, `legend_payload`, `template_payload`, `replace_rules`, `replace_template`, `branch_ids`, `build_item_query`, `normalize_label_item`, `search_items_page`
- Produces:
  - `GET /api/v1/labels/config`
  - `GET /api/v1/labels/items`
  - `POST /api/v1/labels/items/resolve`
  - `PUT /api/v1/labels/colors`
  - `PUT /api/v1/labels/template`
  - `POST /api/v1/labels/prints`

- [ ] **Step 1: Write the failing tests**

Use `auth_client`, `add_user`, `establish_session`, and `csrf_headers` from `tests.api.test_auth`. Mock `KohaClient` on `app.api.routes.labels.KohaClient` the way `test_catalog_http.py` does.

Cover:

- No session on `GET /config` returns 401.
- A Student session returns 403 `permission_denied`.
- A Librarian in `COLLEGE` receives config with `paper` `A4` and a `fields` object whose filters are the allowlist.
- `GET /items?field=ccode&q=CIR` returns 422 `invalid_query` while `ccode` is not allowlisted. If Task 6 added `collection_code`, send `field=not-a-field` instead.
- `GET /items?field=barcode&q=COL` calls Koha `/items` with `x-koha-embed: biblio` and `home_library_id` `UCL`, and returns the normalized item.
- `POST /items/resolve` with an id the mock does not return puts that id in `missing_ids`.
- Librarian `PUT /colors` returns 403.
- Library Administrator `PUT /colors` with two enabled `CIR` rules returns 422 `duplicate_code`.
- Library Administrator `PUT /template` with `columns: 0` returns 422 `invalid_template`.
- Librarian `POST /prints` with `{ "sticker_count": 2, "page_count": 1, "paper": "A4", "orientation": "portrait" }` returns 204 and writes `labels.print` without a barcode or title in `details`.

- [ ] **Step 2: Run the tests to verify they fail**

```powershell
python -m pytest tests/api/test_labels_http.py -v
```

Expected: FAIL with 404 because the routes are not registered.

- [ ] **Step 3: Implement the routes**

Add `require_labels_permission(code: str)` in `session.py`. The 403 message is "You do not have permission for this action."

`labels.py` router prefix is `/labels`. Map `LabelConfigError` to `HTTPException` with `detail.code` and `detail.message`. Map `KohaTimeoutError` to 504 `labels_timeout` and "The catalog took too long to respond. Try again." Map `KohaConnectionError`, `KohaAuthError`, and `KohaResponseError` to 503 `labels_unavailable` and "Koha is not responding. Your print queue is still here."

`GET /items` uses `_per_page=20` and `_page` from the query. `page` defaults to 1. Pass `_order_by` only when `sort` is in `ITEM_SORT_FIELDS`. The response includes `sorted_on_page: true` when a sort was requested and not sent to Koha.

`POST /items/resolve` accepts 1 to 200 integer ids. Query Koha with `item_id` `{"-in": ids}` plus the branch clause. Ids not in the response are `missing_ids`.

`POST /prints` validates positive counts, known paper, and known orientation, writes the audit row, commits, and returns 204. `entity_type` is `label_print`. `entity_id` is null.

Register the router in `__init__.py` and `create_app` after `catalog_router`.

- [ ] **Step 4: Run the tests to verify they pass**

```powershell
python -m pytest tests/api/test_labels_http.py tests/unit/test_label_items.py tests/unit/test_label_config.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/api/app/schemas/labels.py apps/api/app/api/routes/labels.py apps/api/app/api/routes/__init__.py apps/api/app/main.py apps/api/app/api/dependencies/session.py apps/api/tests/api/test_labels_http.py
$msg = @"
Expose call number label search and legend settings.

Scope item reads to the session branch and audit a print without storing the items.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 8: Page shell and navigation

**Files:**
- Create: `apps/web/app/(app)/labels/page.tsx`
- Create: `apps/web/components/labels/labels-desk.tsx`
- Modify: `apps/web/lib/auth/nav.ts`
- Modify: `apps/web/middleware.ts`
- Test: `apps/web/lib/auth/nav.test.ts` only if a nav test already exists. Otherwise the Playwright task covers the route.

**Interfaces:**
- Consumes: `gatePage`, `STAFF_NAV`, `Bookmark01Icon` from `@hugeicons/core-free-icons`
- Produces: `/labels` rendered inside the staff shell for `labels.view`

- [ ] **Step 1: Add the nav item and middleware path**

In `nav.ts`, after the Catalog item, add:

```ts
{
  group: "Library",
  label: "Call Number Labels",
  href: "/labels",
  permission: "labels.view",
  icon: Bookmark01Icon,
}
```

Import `Bookmark01Icon` from the same module as `BookOpen01Icon`.

Add `"/labels"` to the `matcher` array in `apps/web/middleware.ts`. Also add `"/attendance"` if it is missing, because `STAFF_NAV` already contains that href and the cookie redirect uses `STAFF_PATHS`.

- [ ] **Step 2: Add the page**

`apps/web/app/(app)/labels/page.tsx` follows `apps/web/app/(app)/inventory/page.tsx`. Gate on `labels.view`. Render `LabelsDesk` with `permissions`, `departmentId`, and `canSelectAll` from `me.can_select_all_departments`.

`LabelsDesk` is a client component. It shows the eyebrow "Catalog", the heading "Call Number Labels & Sticker Printing", and the sentence "Select Koha items, verify stickers, print. Original Koha records are never modified." The toolbar buttons are present and disabled until later tasks except Add Items, which scrolls to `#label-items`. The preview region says "No stickers yet".

- [ ] **Step 3: Typecheck**

From `apps/web`:

```powershell
npm run typecheck
```

Expected: exit 0.

- [ ] **Step 4: Commit**

```powershell
git add -- apps/web/app/(app)/labels/page.tsx apps/web/components/labels/labels-desk.tsx apps/web/lib/auth/nav.ts apps/web/middleware.ts
$msg = @"
Add the call number labels page to the staff shell.

Gate the route on labels.view and keep the existing department switcher.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 9: Item table

**Files:**
- Create: `apps/web/lib/labels/api.ts`
- Create: `apps/web/components/labels/item-table.tsx`
- Modify: `apps/web/components/labels/labels-desk.tsx`

**Interfaces:**
- Consumes: `fetchApi`, `LabelItem`
- Produces: `fetchLabelConfig()`, `fetchLabelItems(params)`, `resolveLabelItems(ids)`

- [ ] **Step 1: Add the client**

`api.ts` types the config and item-page responses from the API. The API speaks snake_case. Map `template_payload` keys onto `LabelTemplate` and `legend_payload` keys onto `LabelRule` inside `api.ts`. `fetchLabelItems` writes the query string with `page`, `field`, `q`, `sort`, `direction`, and only the filters present in config.

- [ ] **Step 2: Render the table**

`item-table.tsx` uses TanStack Query with key `["labels", "items", params, departmentId]`. Show six skeleton rows while pending. On `ApiError` 503 or 504, show the error message and a Retry button that calls `refetch`. An empty `items` array says "No items match" and clears the filters.

Columns: checkbox, call number, barcode, title plus author, collection, department, year, color. The color cell reads rules from config. A missing rule shows "Unmapped". A preserved call number shows "Original kept". The header checkbox selects the current page only. Row checks call `onToggle(item, checked)` supplied by the desk.

Search fields and filter selects come from `config.fields`. The search input waits 350 ms before changing the query key. Sort toggles the column. When `sorted_on_page` is true, show "Sorted on this page."

The desk holds `selected` as a `Map` keyed by `itemId`. Checking adds `{ item, quantity: 1, override: null }`. Unchecking deletes it.

- [ ] **Step 3: Typecheck**

```powershell
npm run typecheck
```

Expected: exit 0.

- [ ] **Step 4: Commit**

```powershell
git add -- apps/web/lib/labels/api.ts apps/web/components/labels/item-table.tsx apps/web/components/labels/labels-desk.tsx
$msg = @"
Search Koha items for the label queue.

Show connection failures without clearing the items already selected.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 10: Queue and sticker preview

**Files:**
- Create: `apps/web/components/labels/sticker-sheet.tsx`
- Create: `apps/web/components/labels/print-queue.tsx`
- Modify: `apps/web/components/labels/labels-desk.tsx`

**Interfaces:**
- Consumes: `formatCallNumber`, `fitFontSize`, `pageSlots`, `sheetOrigin`, `gridSize`, `paperSize`, `pageCount`
- Produces: a preview whose width and height are the paper size in `mm`

- [ ] **Step 1: Render one sticker**

`sticker-sheet.tsx` exports `StickerSheet`. Props are `template`, `rules`, `entries`, `pageIndex`, and `mode: "preview" | "print"`. Each entry is `{ item: LabelItem, quantity: number, override: string | null }`. Expand quantity into sticker copies before `pageSlots`.

A sticker is `position: absolute` with `width` and `height` in mm, `border: {borderMm}mm solid #000`, and `box-sizing: border-box`. The upper section height is `upperHeightMm`. Text is bold, centered, and uses `template.fontFamily`. The strip is `flex: 1` with a top border. Its background is the matched rule color, or `repeating-linear-gradient(45deg, #fff 0 1.2mm, #b8b8b8 1.2mm 2.4mm)` when no enabled rule matches. Preview mode draws a gold "!" badge when the state is `missing` or the color is unmapped. Print mode does not.

The sheet element has class `label-sheet`, `width` and `height` in mm, and a white background. The grid is offset by `sheetOrigin`.

- [ ] **Step 2: Wire the queue panel**

`print-queue.tsx` lists entries with a color swatch, the formatted lines, the title, a quantity input from 1 to 99, move up, move down, edit, and remove. Edit opens a dialog with a textarea and a sticker preview. Apply stores the textarea value, including whitespace. Revert sets `override` to null. The copy says "This changes the sticker only. The Koha record is not modified."

The desk preview uses the current page. Previous and next clamp to `pageCount`. Zoom state runs from 0.3 to 2.5. Fit sets zoom from the preview pane width divided by the paper width at 3.7795 px per mm. The transform is `scale(zoom)` with origin top left. The host box uses the scaled pixel size so the scroll area matches the visual size.

When `sheetOrigin.fits` is false, show "Layout exceeds the paper." with the grid and page millimetres. When `upperHeightMm >= stickerHeightMm - 1`, show "Upper section leaves no room for the color strip."

Select All calls `fetchLabelItems` with pages 1 upward until 200 items are added or `total` is reached, then toasts the remainder. Clear Selection empties the map. A batch is the expanded sticker count.

Refresh re-calls `resolveLabelItems` for the queued ids and replaces snapshots. Missing ids keep the snapshot and set a `missing` flag rendered as "This item is no longer in Koha."

- [ ] **Step 3: Typecheck and run the node tests**

```powershell
npm run typecheck
node --import ./register-test-alias.mjs --test lib/labels/*.test.ts
```

Expected: typecheck exit 0 and the format and layout tests PASS.

- [ ] **Step 4: Commit**

```powershell
git add -- apps/web/components/labels/sticker-sheet.tsx apps/web/components/labels/print-queue.tsx apps/web/components/labels/labels-desk.tsx
$msg = @"
Preview call number stickers from the print queue.

Use the shared millimetre layout so screen zoom does not change the sheet.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

### Task 11: Configuration, legend, and browser print

**Files:**
- Create: `apps/web/components/labels/print-config.tsx`
- Create: `apps/web/components/labels/legend-panel.tsx`
- Create: `apps/web/components/labels/print-actions.tsx`
- Create: `apps/web/app/(app)/labels/labels.css`
- Modify: `apps/web/components/labels/labels-desk.tsx`
- Modify: `apps/web/package.json`

**Interfaces:**
- Consumes: `DEFAULT_TEMPLATE`, `fetchApi` `PUT /labels/colors`, `PUT /labels/template`, `POST /labels/prints`
- Produces: a print root `#label-print-root` that is the only visible content under `@media print`

- [ ] **Step 1: Install the local font**

From `apps/web`:

```powershell
npm install @fontsource/playfair-display
```

Import `@fontsource/playfair-display/700.css` from `labels-desk.tsx`.

- [ ] **Step 2: Add the controls**

`print-config.tsx` edits a session copy of the organization template plus `startPosition`, which is not saved. Inputs use the bounds in the spec. Users without `labels.print` see the controls disabled. Reset copies the last fetched organization template and keeps `legendPage` as it is. Save default calls `PUT /labels/template` and is visible only with `labels.manage_templates`.

`legend-panel.tsx` renders the three group tables with a code and a color swatch. Disabled rules use opacity 0.4. The note says the legend is not on the sticker sheet unless the legend page is included. Manage is enabled for `labels.manage_colors`. The dialog edits the draft and saves `PUT /labels/colors`. A 422 toast shows `detail.message`.

`print-actions.tsx` has the legend-page checkbox, Print test page, Preview all pages, and Print. The test page uses the same grid with dashed borders, a "+" in the top-left and bottom-right of each cell, the cell number, and the caption `PRINT TEST PAGE — grid {columns}×{rows}, sticker {width}×{height} mm — measure grid width: {grid width to 1 decimal} mm`.

Print confirmation lists sticker count, page count, paper, and orientation. More than 40 stickers adds "Large batch." A layout that does not fit, or any missing or unmapped sticker, is listed before the printer instructions: background graphics, 100% / actual size, margins none, and the configured paper. Confirm writes every sticker page, and the legend page when checked, into `#label-print-root`, then calls `window.print()`, then `POST /labels/prints`.

- [ ] **Step 3: Add the print stylesheet**

`labels.css`:

```css
#label-print-root {
  display: none;
}

@media print {
  @page {
    margin: 0;
  }

  body * {
    visibility: hidden;
  }

  #label-print-root,
  #label-print-root * {
    visibility: visible;
  }

  #label-print-root {
    display: block;
    position: absolute;
    left: 0;
    top: 0;
  }

  .label-sheet {
    break-after: page;
    page-break-after: always;
  }

  .label-sheet:last-child {
    break-after: auto;
    page-break-after: auto;
  }

  * {
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
}
```

The desk sets `document` title unchanged. Before printing, set a style element `#label-page-size` to `@page { size: {widthMm}mm {heightMm}mm; margin: 0; }`.

- [ ] **Step 4: Typecheck**

```powershell
npm run typecheck
```

Expected: exit 0.

- [ ] **Step 5: Commit**

```powershell
git add -- apps/web/components/labels apps/web/app/(app)/labels/labels.css apps/web/package.json package-lock.json
$msg = @"
Print call number stickers from the browser.

Hide the staff shell, keep the color strips, and record the print without the item list.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

The lockfile path is the repo-root `package-lock.json` if the install updates it. Do not commit a second lockfile under `apps/web` if the workspace has only the root lockfile.

---

### Task 12: Playwright sheet check

**Files:**
- Create: `apps/web/tests/labels.spec.ts`
- Modify: `apps/web/playwright.config.ts`

**Interfaces:**
- Consumes: the labels page and the print root
- Produces: a Playwright project `labels` on `http://127.0.0.1:3003` with `API_PROXY_TARGET=http://127.0.0.1:8801`

- [ ] **Step 1: Write the spec**

Follow `apps/web/tests/login.spec.ts`. Start a mock HTTP server on port 8801. Serve:

- `GET /api/v1/auth/me` with `labels.view` and `labels.print`, one College department, and `active_department_id` set.
- `GET /api/v1/labels/config` with `DEFAULT_TEMPLATE` fields in the API's snake_case plus one enabled CIR rule `#FFFFFF` and no rule for `ZZZ`.
- `GET /api/v1/labels/items` with two items: one `ccode` `CIR` and call number `CIR 570.72 R165 2025`, and one `ccode` `ZZZ` and call number `ZZZ 020 L55 2020`.

Set the `libraryhub_session` cookie the same way the login spec does. Open `/labels`. Check both rows. Expect a `.label-sheet` whose style width is `210mm` and height is `297mm`. Expect two stickers. The ZZZ sticker's strip element has a `repeating-linear-gradient` background. The print stylesheet text from `labels.css` contains `#label-print-root` and `print-color-adjust: exact`.

Add a second test that signs in without `labels.print` and expects the Print Labels button to be disabled.

- [ ] **Step 2: Register the project**

In `playwright.config.ts`, add `labels.spec.ts` beside the login and staff-roles ignores, matchers, and server env. Use port 3003 for Next and 8801 for the mock. The default project ignores `labels.spec.ts`.

- [ ] **Step 3: Run Playwright**

From `apps/web`:

```powershell
npx playwright test tests/labels.spec.ts
```

Expected: 2 passed.

- [ ] **Step 4: Commit**

```powershell
git add -- apps/web/tests/labels.spec.ts apps/web/playwright.config.ts
$msg = @"
Check the call number sheet in Playwright.

Assert the A4 millimetre page, the hatched unmapped strip, and a disabled print action.
"@
$path = Join-Path (git rev-parse --git-dir) "COMMIT_MSG.txt"
[System.IO.File]::WriteAllText($path, $msg.TrimEnd() + "`n")
git commit -F $path
Remove-Item -Force $path
```

---

## Spec coverage

| Spec section | Task |
|---|---|
| Page, nav, read-only session | 8, 12 |
| Permissions and department scope | 3, 5, 7 |
| PostgreSQL legend and template | 3, 4 |
| Audit rows | 4, 7, 11 |
| Koha search, filters, resolve | 5, 6, 7, 9 |
| Call-number formatting and font fit | 1, 10 |
| Color match, hatch, manage dialog | 4, 10, 11 |
| Sheet geometry, zoom, test page, print CSS | 2, 10, 11, 12 |
| Queue, copies, manual text, select-all cap | 9, 10 |
| Playwright | 12 |

Print history, a stored queue, barcode stickers, and Koha writes are not tasks.

## Self-review notes

- `startPosition` stays in the browser. It is not a template column.
- `collection_code` stays null until Task 6 records `ccode`. The UI treats null as unmapped.
- `search_items` is unchanged so inventory callers keep their current return type.
