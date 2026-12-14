import type { ExportRequestFilters } from "./downloads";

export type StudentExportFilterState = {
  academicLevel: string;
  academicDepartment: string;
  programCode: string;
  yearOrGrade: string;
  strand: string;
  categoryId: string;
  libraryId: string;
  status: "" | "active" | "expired" | "restricted";
};

export const EMPTY_STUDENT_EXPORT_FILTERS: StudentExportFilterState = {
  academicLevel: "",
  academicDepartment: "",
  programCode: "",
  yearOrGrade: "",
  strand: "",
  categoryId: "",
  libraryId: "",
  status: "",
};

export function academicSliceFromExportFilters(
  state: StudentExportFilterState,
): Pick<
  StudentExportFilterState,
  | "academicLevel"
  | "academicDepartment"
  | "programCode"
  | "yearOrGrade"
  | "strand"
> {
  return {
    academicLevel: state.academicLevel,
    academicDepartment: state.academicDepartment,
    programCode: state.programCode,
    yearOrGrade: state.yearOrGrade,
    strand: state.strand,
  };
}

export function buildAcademicOptionsQueryFromExportFilters(
  state: Pick<
    StudentExportFilterState,
    "academicLevel" | "academicDepartment" | "programCode"
  >,
): string {
  const params = new URLSearchParams();
  if (state.academicLevel) {
    params.set("level", state.academicLevel);
  }
  if (state.academicDepartment) {
    params.set("department", state.academicDepartment);
  }
  if (state.programCode) {
    params.set("program", state.programCode);
  }
  return params.toString();
}

export function buildExportRequestFilters(
  state: StudentExportFilterState,
): ExportRequestFilters {
  const filters: ExportRequestFilters = {};
  if (state.academicLevel) {
    filters.academic_level = state.academicLevel;
  }
  if (state.academicDepartment) {
    filters.academic_department = state.academicDepartment;
  }
  if (state.programCode) {
    filters.program_code = state.programCode;
  }
  if (state.yearOrGrade) {
    filters.year_or_grade = state.yearOrGrade;
  }
  if (state.academicLevel === "SHS" && state.strand) {
    filters.strand = state.strand;
  }
  if (state.categoryId) {
    filters.category_id = state.categoryId;
  }
  if (state.libraryId) {
    filters.library_id = state.libraryId;
  }
  if (state.status) {
    filters.status = state.status;
  }
  return filters;
}