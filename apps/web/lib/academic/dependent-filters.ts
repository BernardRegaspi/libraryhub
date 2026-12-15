export type AcademicFilterSlice = {
  academicLevel: string;
  academicDepartment: string;
  programCode: string;
  yearOrGrade: string;
  strand: string;
};

export type AcademicFilterKey = keyof AcademicFilterSlice;

export type AcademicFilterOptions = {
  departments: string[];
  programs: string[];
  years: string[];
  grades: string[];
  strands: string[];
};

export function reconcileDependentAcademicFilters(
  state: AcademicFilterSlice,
  options: AcademicFilterOptions,
  optionsReady: boolean,
): AcademicFilterSlice {
  if (!optionsReady) {
    return { ...state };
  }
  const next = { ...state };
  if (next.academicDepartment && !options.departments.includes(next.academicDepartment)) {
    next.academicDepartment = "";
    next.programCode = "";
    next.yearOrGrade = "";
    next.strand = "";
    return next;
  }
  if (next.programCode && !options.programs.includes(next.programCode)) {
    next.programCode = "";
    next.yearOrGrade = "";
  }
  if (
    next.yearOrGrade &&
    !options.years.includes(next.yearOrGrade) &&
    !options.grades.includes(next.yearOrGrade)
  ) {
    next.yearOrGrade = "";
  }
  if (next.strand && !options.strands.includes(next.strand)) {
    next.strand = "";
  }
  return next;
}

export function clearDependentAcademicFilters(
  state: AcademicFilterSlice,
  changed: AcademicFilterKey,
): AcademicFilterSlice {
  const next = { ...state };
  switch (changed) {
    case "academicLevel":
      next.academicDepartment = "";
      next.programCode = "";
      next.yearOrGrade = "";
      next.strand = "";
      break;
    case "academicDepartment":
      next.programCode = "";
      next.yearOrGrade = "";
      next.strand = "";
      break;
    case "programCode":
      next.yearOrGrade = "";
      break;
    default:
      break;
  }
  return next;
}