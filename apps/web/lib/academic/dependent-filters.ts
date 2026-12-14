export type AcademicFilterSlice = {
  academicLevel: string;
  academicDepartment: string;
  programCode: string;
  yearOrGrade: string;
  strand: string;
};

export type AcademicFilterKey = keyof AcademicFilterSlice;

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