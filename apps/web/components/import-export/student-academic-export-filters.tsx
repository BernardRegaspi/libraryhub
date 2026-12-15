"use client";

import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { StudentExportFilterState } from "@/lib/import-export/export-filters";
import type { AcademicOptionsResponse } from "@/lib/academic/types";
import { PATRON_CLEAR_ALL_FILTERS_LABEL } from "@/lib/patrons/directory-ui";
import type { PatronOptionsResponse } from "@/lib/patrons/types";

type StudentAcademicExportFiltersProps = {
  state: StudentExportFilterState;
  onChange: (next: StudentExportFilterState) => void;
  disabled: boolean;
  patronOptions: PatronOptionsResponse | undefined;
  patronOptionsError: boolean;
  academicOptions: AcademicOptionsResponse | undefined;
  academicOptionsError: boolean;
};

function exportStatusLabel(value: StudentExportFilterState["status"]): string {
  if (value === "active") {
    return "Active";
  }
  if (value === "expired") {
    return "Expired";
  }
  if (value === "restricted") {
    return "Restricted";
  }
  return "Any status";
}

export function StudentAcademicExportFilters({
  state,
  onChange,
  disabled,
  patronOptions,
  patronOptionsError,
  academicOptions,
  academicOptionsError,
}: StudentAcademicExportFiltersProps) {
  const categories = patronOptions?.categories ?? null;
  const libraries = patronOptions?.libraries ?? null;
  const categoriesUnavailable = patronOptionsError;
  const librariesUnavailable = patronOptionsError;
  const academicLabels = useRef<Record<string, string>>({});

  const academicLevels = academicOptions?.levels ?? [];
  const academicDepartments = academicOptions?.departments ?? [];
  const academicPrograms = academicOptions?.programs ?? [];
  const academicYears = academicOptions?.years ?? [];
  const academicGrades = academicOptions?.grades ?? [];
  const academicStrands = academicOptions?.strands ?? [];
  const academicOptionsUnavailable = academicOptionsError;

  const showAcademicDepartment =
    state.academicLevel !== "" || state.academicDepartment !== "";
  const showAcademicProgram =
    academicPrograms.length > 0 || state.programCode !== "";
  const showAcademicYearOrGrade =
    academicYears.length > 0 ||
    academicGrades.length > 0 ||
    state.yearOrGrade !== "";
  const showAcademicStrand = state.academicLevel === "SHS" || state.strand !== "";

  useEffect(() => {
    if (!academicOptions) {
      return;
    }
    for (const level of academicOptions.levels ?? []) {
      academicLabels.current[`level:${level.code}`] = level.name;
    }
    for (const dept of academicOptions.departments ?? []) {
      academicLabels.current[`department:${dept.code}`] = dept.name;
    }
    for (const program of academicOptions.programs ?? []) {
      academicLabels.current[`program:${program.code}`] = program.name;
    }
    for (const grade of academicOptions.grades ?? []) {
      academicLabels.current[`year:${grade.code}`] = grade.name;
    }
    for (const strand of academicOptions.strands ?? []) {
      academicLabels.current[`strand:${strand.code}`] = strand.name;
    }
  }, [academicOptions]);

  const controlsDisabled = disabled || academicOptionsUnavailable;

  function resetFilters() {
    onChange({
      academicLevel: "",
      academicDepartment: "",
      programCode: "",
      yearOrGrade: "",
      strand: "",
      categoryId: "",
      libraryId: "",
      status: "",
    });
  }

  return (
    <div className="mt-4 rounded-lg border bg-muted/20 p-4">
      <p className="text-sm font-semibold">Student academic filters</p>
      <p className="mt-1 text-xs text-muted-foreground">
        Optional filters match the patron directory. Leave them empty to export
        all overlay patrons.
      </p>
      <div className="mt-3 flex min-w-0 flex-col gap-2 md:flex-row md:flex-wrap">
        <Select
          value={state.categoryId}
          disabled={disabled || categoriesUnavailable}
          onValueChange={(categoryId) => {
            if (categoryId == null) {
              return;
            }
            onChange({ ...state, categoryId });
          }}
        >
          <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
            <SelectValue placeholder="Unavailable">
              {(value: string | null) =>
                categoriesUnavailable
                  ? "Unavailable"
                  : value
                    ? (categories?.find(
                        (cat) => cat.patron_category_id === value,
                      )?.name ?? value)
                    : "Any category"
              }
            </SelectValue>
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            <SelectItem value="">Any category</SelectItem>
            {(categories ?? []).map((cat) => (
              <SelectItem key={cat.patron_category_id} value={cat.patron_category_id}>
                {cat.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={state.libraryId}
          disabled={disabled || librariesUnavailable}
          onValueChange={(libraryId) => {
            if (libraryId == null) {
              return;
            }
            onChange({ ...state, libraryId });
          }}
        >
          <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
            <SelectValue placeholder="Unavailable">
              {(value: string | null) =>
                librariesUnavailable
                  ? "Unavailable"
                  : value
                    ? (libraries?.find((lib) => lib.id === value)?.name ?? value)
                    : "Any library"
              }
            </SelectValue>
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            <SelectItem value="">Any library</SelectItem>
            {(libraries ?? []).map((lib) => (
              <SelectItem key={lib.id} value={lib.id}>
                {lib.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={state.status}
          disabled={disabled}
          onValueChange={(status) => {
            if (status == null) {
              return;
            }
            onChange({
              ...state,
              status: status as StudentExportFilterState["status"],
            });
          }}
        >
          <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-36">
            <SelectValue>
              {(value: string | null) =>
                exportStatusLabel((value ?? "") as StudentExportFilterState["status"])
              }
            </SelectValue>
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            <SelectItem value="">Any status</SelectItem>
            <SelectItem value="active">Active</SelectItem>
            <SelectItem value="expired">Expired</SelectItem>
            <SelectItem value="restricted">Restricted</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div className="mt-3 flex min-w-0 flex-col gap-2 border-t border-border pt-3 md:flex-row md:flex-wrap">
        <Select
          value={state.academicLevel}
          disabled={controlsDisabled}
          onValueChange={(academicLevel) => {
            if (academicLevel == null) {
              return;
            }
            onChange({
              ...state,
              academicLevel,
            });
          }}
        >
          <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
            <SelectValue placeholder="Unavailable">
              {(value: string | null) =>
                academicOptionsUnavailable
                  ? "Unavailable"
                  : value
                    ? (academicLevels.find((level) => level.code === value)?.name ??
                      academicLabels.current[`level:${value}`] ??
                      value)
                    : "Any level"
              }
            </SelectValue>
          </SelectTrigger>
          <SelectContent alignItemWithTrigger={false}>
            <SelectItem value="">Any level</SelectItem>
            {academicLevels.map((level) => (
              <SelectItem key={level.code} value={level.code}>
                {level.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {showAcademicDepartment ? (
          <Select
            value={state.academicDepartment}
            disabled={controlsDisabled}
            onValueChange={(academicDepartment) => {
              if (academicDepartment == null) {
                return;
              }
              onChange({
                ...state,
                academicDepartment,
              });
            }}
          >
            <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
              <SelectValue>
                {(value: string | null) =>
                  value
                    ? (academicDepartments.find((dept) => dept.code === value)
                        ?.name ??
                      academicLabels.current[`department:${value}`] ??
                      value)
                    : "Any department"
                }
              </SelectValue>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              <SelectItem value="">Any department</SelectItem>
              {academicDepartments.map((dept) => (
                <SelectItem key={dept.code} value={dept.code}>
                  {dept.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}

        {showAcademicProgram ? (
          <Select
            value={state.programCode}
            disabled={controlsDisabled}
            onValueChange={(programCode) => {
              if (programCode == null) {
                return;
              }
              onChange({
                ...state,
                programCode,
              });
            }}
          >
            <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
              <SelectValue>
                {(value: string | null) =>
                  value
                    ? (academicPrograms.find((program) => program.code === value)
                        ?.name ??
                      academicLabels.current[`program:${value}`] ??
                      value)
                    : "Any program"
                }
              </SelectValue>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              <SelectItem value="">Any program</SelectItem>
              {academicPrograms.map((program) => (
                <SelectItem key={program.code} value={program.code}>
                  {program.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}

        {showAcademicYearOrGrade ? (
          <Select
            value={state.yearOrGrade}
            disabled={controlsDisabled}
            onValueChange={(yearOrGrade) => {
              if (yearOrGrade == null) {
                return;
              }
              onChange({ ...state, yearOrGrade });
            }}
          >
            <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-36">
              <SelectValue>
                {(value: string | null) => {
                  if (!value) {
                    return "Any year or grade";
                  }
                  const grade = academicGrades.find((g) => g.code === value);
                  if (grade?.name) {
                    return grade.name;
                  }
                  if (academicLabels.current[`year:${value}`]) {
                    return academicLabels.current[`year:${value}`];
                  }
                  return /^\d+$/.test(value) ? `Year ${value}` : value;
                }}
              </SelectValue>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              <SelectItem value="">Any year or grade</SelectItem>
              {academicYears.map((year) => (
                <SelectItem key={`y-${year}`} value={String(year)}>
                  Year {year}
                </SelectItem>
              ))}
              {academicGrades.map((grade) => (
                <SelectItem key={`g-${grade.code}`} value={grade.code}>
                  {grade.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}

        {showAcademicStrand ? (
          <Select
            value={state.strand}
            disabled={controlsDisabled}
            onValueChange={(strand) => {
              if (strand == null) {
                return;
              }
              onChange({ ...state, strand });
            }}
          >
            <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-36">
              <SelectValue>
                {(value: string | null) =>
                  value
                    ? (academicStrands.find((s) => s.code === value)?.name ??
                      academicLabels.current[`strand:${value}`] ??
                      value)
                    : "Any strand"
                }
              </SelectValue>
            </SelectTrigger>
            <SelectContent alignItemWithTrigger={false}>
              <SelectItem value="">Any strand</SelectItem>
              {academicStrands.map((strand) => (
                <SelectItem key={strand.code} value={strand.code}>
                  {strand.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}

        <Button
          type="button"
          variant="outline"
          className="h-9"
          disabled={disabled}
          onClick={resetFilters}
        >
          {PATRON_CLEAR_ALL_FILTERS_LABEL}
        </Button>
      </div>
    </div>
  );
}