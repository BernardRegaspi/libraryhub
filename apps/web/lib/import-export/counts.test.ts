import assert from "node:assert/strict";
import test from "node:test";

import {
  countExpectedInserts,
  formatExportCountsSummary,
  formatImportCountsSummary,
  historyRowsSummary,
} from "./counts.ts";
import type { ImportExportCounts, PreviewTab } from "./types.ts";

const FULL_IMPORT_COUNTS: ImportExportCounts = {
  processed: 10,
  valid: 4,
  matched: 6,
  to_update: 2,
  unmatched: 1,
  duplicate: 0,
  invalid: 1,
  missing_academic_information: 1,
  conflicts: 0,
  successfully_written_rows: 0,
};

test("formatImportCountsSummary includes all spec fields including zero conflicts", () => {
  const summary = formatImportCountsSummary(FULL_IMPORT_COUNTS);
  assert.match(summary, /10 processed/);
  assert.match(summary, /4 valid/);
  assert.match(summary, /6 matched/);
  assert.match(summary, /2 to update/);
  assert.match(summary, /1 unmatched/);
  assert.match(summary, /0 duplicate/);
  assert.match(summary, /1 invalid/);
  assert.match(summary, /1 missing academic information/);
  assert.match(summary, /0 conflicts/);
  assert.match(summary, /0 successfully written rows/);
});

test("formatExportCountsSummary shows exported rows", () => {
  assert.equal(formatExportCountsSummary({ exported_rows: 42 }), "42 rows exported");
});

test("historyRowsSummary uses import counts or export rows", () => {
  assert.match(historyRowsSummary("import", FULL_IMPORT_COUNTS), /processed/);
  assert.equal(
    historyRowsSummary("export", { exported_rows: 5 } as never),
    "5 rows exported",
  );
});

test("countExpectedInserts counts valid classification only not unchanged", () => {
  const tabs: PreviewTab[] = [
    {
      key: "valid",
      count: 3,
      rows: [
        { row_number: 1, classification: "valid", errors: [] },
        { row_number: 2, classification: "unchanged", errors: [] },
        { row_number: 3, classification: "valid", errors: [] },
      ],
    },
  ];
  assert.equal(countExpectedInserts(tabs), 2);
});

test("countExpectedInserts does not double-count valid rows on all and valid tabs", () => {
  const sharedValidRows = [
    { row_number: 1, classification: "valid", errors: [] },
    { row_number: 2, classification: "valid", errors: [] },
  ];
  const tabs: PreviewTab[] = [
    { key: "all", count: 2, rows: sharedValidRows },
    { key: "valid", count: 2, rows: sharedValidRows },
    { key: "to_update", count: 0, rows: [] },
  ];
  assert.equal(countExpectedInserts(tabs), 2);
});