import assert from "node:assert/strict";
import test from "node:test";

import {
  hasAcademicInput,
  validateAcademicForSubmit,
  type AcademicFormSlice,
} from "./form-validation.ts";

const EMPTY: AcademicFormSlice = {
  educational_level: "",
  department: "",
  course_code: "",
  year_level: "",
  grade_level: "",
  strand: "",
  academic_year: "",
};

test("empty academic fields require nothing before submit", () => {
  assert.equal(hasAcademicInput(EMPTY), false);
  assert.deepEqual(validateAcademicForSubmit(EMPTY), {});
});

test("college row requires level department program and year", () => {
  const partial: AcademicFormSlice = {
    ...EMPTY,
    educational_level: "COLLEGE",
    department: "COA",
  };
  const errors = validateAcademicForSubmit(partial);
  assert.equal(errors.course_code, "Select a program.");
  assert.equal(errors.year_level, "Select a year level.");
});

test("senior high requires grade and strand", () => {
  const partial: AcademicFormSlice = {
    ...EMPTY,
    educational_level: "SHS",
    department: "SHS",
    grade_level: "G11",
  };
  const errors = validateAcademicForSubmit(partial);
  assert.equal(errors.strand, "Select a strand.");
});

test("grade school requires grade only", () => {
  const ok: AcademicFormSlice = {
    ...EMPTY,
    educational_level: "GRADE",
    department: "GRADE",
    grade_level: "G1",
  };
  assert.deepEqual(validateAcademicForSubmit(ok), {});
});

test("college caregiving save allows an empty department", () => {
  const overlay: AcademicFormSlice = {
    ...EMPTY,
    educational_level: "COLLEGE",
    department: "",
    course_code: "CAREGIVING-II",
    year_level: "1",
  };
  assert.deepEqual(validateAcademicForSubmit(overlay), {});
});

test("college caregiving save still allows a selected department", () => {
  const overlay: AcademicFormSlice = {
    ...EMPTY,
    educational_level: "COLLEGE",
    department: "CHE",
    course_code: "CAREGIVING-II",
    year_level: "1",
  };
  assert.deepEqual(validateAcademicForSubmit(overlay), {});
});