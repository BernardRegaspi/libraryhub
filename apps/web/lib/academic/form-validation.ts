import { PROGRAM_LEVEL_CODES } from "@/lib/academic/types";

export type AcademicFormSlice = {
  educational_level: string;
  department: string;
  course_code: string;
  year_level: string;
  grade_level: string;
  strand: string;
  academic_year: string;
};

export const SCHOOL_LEVEL_CODES = new Set([
  "PRESCHOOL",
  "GRADE",
  "JHS",
  "SHS",
]);

export function hasAcademicInput(academic: AcademicFormSlice): boolean {
  return (
    academic.educational_level !== "" ||
    academic.department !== "" ||
    academic.course_code !== "" ||
    academic.year_level !== "" ||
    academic.grade_level !== "" ||
    academic.strand !== "" ||
    academic.academic_year !== ""
  );
}

function requireField(
  errors: Record<string, string>,
  field: string,
  message: string,
  value: string,
): void {
  if (value === "") {
    errors[field] = message;
  }
}

export function validateAcademicForSubmit(
  academic: AcademicFormSlice,
): Record<string, string> {
  if (!hasAcademicInput(academic)) {
    return {};
  }

  const errors: Record<string, string> = {};
  requireField(
    errors,
    "educational_level",
    "Select an educational level.",
    academic.educational_level,
  );

  if (academic.educational_level === "") {
    return errors;
  }

  const caregivingWithoutDepartment =
    academic.educational_level === "COLLEGE" &&
    academic.course_code === "CAREGIVING-II";

  if (!caregivingWithoutDepartment) {
    requireField(
      errors,
      "department",
      "Select a department.",
      academic.department,
    );
  }

  if (PROGRAM_LEVEL_CODES.has(academic.educational_level)) {
    requireField(errors, "course_code", "Select a program.", academic.course_code);
    requireField(
      errors,
      "year_level",
      "Select a year level.",
      academic.year_level,
    );
    return errors;
  }

  if (SCHOOL_LEVEL_CODES.has(academic.educational_level)) {
    requireField(
      errors,
      "grade_level",
      "Select a grade level.",
      academic.grade_level,
    );
    if (academic.educational_level === "SHS") {
      requireField(errors, "strand", "Select a strand.", academic.strand);
    }
    return errors;
  }

  errors.educational_level = "Select an educational level.";
  return errors;
}