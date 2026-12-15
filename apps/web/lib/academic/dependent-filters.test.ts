import assert from "node:assert/strict";
import test from "node:test";
import {
  clearDependentAcademicFilters,
  reconcileDependentAcademicFilters,
} from "./dependent-filters.ts";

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

test("reconcile keeps a year that the new program still offers", () => {
  const next = reconcileDependentAcademicFilters(
    {
      academicLevel: "COLLEGE",
      academicDepartment: "CLA",
      programCode: "ABCOM",
      yearOrGrade: "1",
      strand: "",
    },
    {
      departments: ["CLA", "CHE"],
      programs: ["ABCOM", "ABELS"],
      years: ["1", "2", "3", "4"],
      grades: [],
      strands: [],
    },
    true,
  );
  assert.equal(next.programCode, "ABCOM");
  assert.equal(next.yearOrGrade, "1");
});

test("reconcile clears a program that the new department does not offer", () => {
  const next = reconcileDependentAcademicFilters(
    {
      academicLevel: "COLLEGE",
      academicDepartment: "CHE",
      programCode: "ABCOM",
      yearOrGrade: "1",
      strand: "",
    },
    {
      departments: ["CLA", "CHE"],
      programs: ["BSN"],
      years: [],
      grades: [],
      strands: [],
    },
    true,
  );
  assert.equal(next.academicDepartment, "CHE");
  assert.equal(next.programCode, "");
  assert.equal(next.yearOrGrade, "");
});

test("reconcile leaves selections alone until options are ready", () => {
  const state = {
    academicLevel: "COLLEGE",
    academicDepartment: "CHE",
    programCode: "ABCOM",
    yearOrGrade: "1",
    strand: "",
  };
  const next = reconcileDependentAcademicFilters(
    state,
    {
      departments: [],
      programs: [],
      years: [],
      grades: [],
      strands: [],
    },
    false,
  );
  assert.deepEqual(next, state);
});