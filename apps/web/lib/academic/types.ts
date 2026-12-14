export type AcademicCatalogOption = {
  code: string;
  name: string;
};

export type AcademicOptionsResponse = {
  levels: AcademicCatalogOption[];
  departments?: AcademicCatalogOption[];
  programs?: AcademicCatalogOption[];
  years?: number[];
  grades?: AcademicCatalogOption[];
  strands?: AcademicCatalogOption[];
};

export type PatronAcademicOverlay = {
  student_number: string | null;
  educational_level: string | null;
  educational_level_name: string | null;
  department: string | null;
  department_name: string | null;
  course_code: string | null;
  course_name: string | null;
  year_level: number | null;
  grade_level: string | null;
  strand: string | null;
  academic_year: string | null;
  needs_department_review?: boolean;
};

export const PROGRAM_LEVEL_CODES = new Set(["COLLEGE", "GRADUATE"]);