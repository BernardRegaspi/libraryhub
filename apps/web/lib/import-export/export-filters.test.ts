import assert from "node:assert/strict";
import test from "node:test";

import {
  buildExportRequestFilters,
  EMPTY_STUDENT_EXPORT_FILTERS,
} from "./export-filters.ts";

test("buildExportRequestFilters omits empty values", () => {
  assert.deepEqual(buildExportRequestFilters(EMPTY_STUDENT_EXPORT_FILTERS), {});
});

test("buildExportRequestFilters maps academic and Koha fields", () => {
  const filters = buildExportRequestFilters({
    ...EMPTY_STUDENT_EXPORT_FILTERS,
    academicLevel: "COLLEGE",
    academicDepartment: "CAS",
    programCode: "BSIT",
    yearOrGrade: "3",
    categoryId: "cat-1",
    libraryId: "lib-2",
    status: "active",
  });
  assert.equal(filters.academic_level, "COLLEGE");
  assert.equal(filters.academic_department, "CAS");
  assert.equal(filters.program_code, "BSIT");
  assert.equal(filters.year_or_grade, "3");
  assert.equal(filters.category_id, "cat-1");
  assert.equal(filters.library_id, "lib-2");
  assert.equal(filters.status, "active");
  assert.equal(filters.strand, undefined);
});

test("buildExportRequestFilters includes strand only for SHS", () => {
  const nonShs = buildExportRequestFilters({
    ...EMPTY_STUDENT_EXPORT_FILTERS,
    academicLevel: "JHS",
    strand: "STEM",
  });
  assert.equal(nonShs.strand, undefined);

  const shs = buildExportRequestFilters({
    ...EMPTY_STUDENT_EXPORT_FILTERS,
    academicLevel: "SHS",
    strand: "STEM",
  });
  assert.equal(shs.strand, "STEM");
});