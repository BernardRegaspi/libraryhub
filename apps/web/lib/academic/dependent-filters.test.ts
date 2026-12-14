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