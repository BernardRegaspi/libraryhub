"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { HugeiconsIcon } from "@hugeicons/react";
import { MoreVerticalIcon, SearchIcon } from "@hugeicons/core-free-icons";

import { CatalogPagination } from "@/components/catalog/catalog-pagination";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchApi } from "@/lib/api";
import { reconcileDependentAcademicFilters } from "@/lib/academic/dependent-filters";
import type { AcademicOptionsResponse, PatronAcademicOverlay } from "@/lib/academic/types";
import { displayName, initials, statusBadges } from "@/lib/patrons/display";
import {
  applyPatronDirectoryFilters,
  buildPatronDirectoryApiQuery,
  clipPatronQuery,
  filterPatronDirectoryItems,
  loadPatronDirectoryCorpus,
  paginatePatronDirectoryItems,
  PATRON_DIRECTORY_PAGE_SIZE,
  patronDirectoryCommitNeeded,
  patronDirectoryFilterState,
} from "@/lib/patrons/directory-search";
import {
  parsePatronSearch,
  serializePatronSearch,
  type PatronSearchState,
} from "@/lib/patrons/search-params";
import { PatronFormDialog } from "@/components/patrons/patron-form-dialog";
import { PATRON_CLEAR_ALL_FILTERS_LABEL } from "@/lib/patrons/directory-ui";
import { PatronKpis } from "@/components/patrons/patron-kpis";
import type {
  PatronDetail,
  PatronDirectoryItem,
  PatronOptionsResponse,
  PatronSearchResponse,
  PatronSummary,
} from "@/lib/patrons/types";

const PATRON_DESCRIPTION =
  "Search Koha patron records by name, card number, or userid. People who share a name stay separate records. Records are never merged.";

function buildPatronApiQuery(state: PatronSearchState): string {
  return buildPatronDirectoryApiQuery(
    { ...state, q: "" },
    state.page,
    PATRON_DIRECTORY_PAGE_SIZE,
  );
}

function buildAcademicOptionsQuery(state: PatronSearchState): string {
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

function academicSlice(state: PatronSearchState) {
  return {
    academicLevel: state.academicLevel,
    academicDepartment: state.academicDepartment,
    programCode: state.programCode,
    yearOrGrade: state.yearOrGrade,
    strand: state.strand,
  };
}

function overlayCell(value: string): string {
  return value;
}

function academicLevelCell(overlay: PatronAcademicOverlay | null | undefined): string {
  if (!overlay) {
    return "";
  }
  return overlay.educational_level_name ?? overlay.educational_level ?? "";
}

function academicDepartmentCell(
  overlay: PatronAcademicOverlay | null | undefined,
): string {
  if (!overlay) {
    return "";
  }
  return overlay.department_name ?? overlay.department ?? "";
}

function academicProgramOrStrandCell(
  overlay: PatronAcademicOverlay | null | undefined,
): string {
  if (!overlay) {
    return "";
  }
  if (overlay.educational_level === "SHS" && overlay.strand) {
    return overlay.strand;
  }
  return overlay.course_name ?? overlay.course_code ?? "";
}

function academicYearOrGradeCell(
  overlay: PatronAcademicOverlay | null | undefined,
): string {
  if (!overlay) {
    return "";
  }
  if (overlay.year_level != null) {
    return String(overlay.year_level);
  }
  return overlay.grade_level ?? "";
}

function buildSummaryQuery(state: PatronSearchState): string {
  const params = new URLSearchParams(
    buildPatronDirectoryApiQuery(
      patronDirectoryFilterState(state),
      1,
      PATRON_DIRECTORY_PAGE_SIZE,
    ),
  );
  params.delete("page");
  params.delete("per_page");
  params.delete("sort");
  params.delete("direction");
  return params.toString();
}

function statusLabel(value: PatronSearchState["status"]): string {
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

function countCell(value: number | null): string {
  if (value === null) {
    return "Unavailable";
  }
  return String(value);
}

function FilterBadge({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center rounded-full border border-border bg-muted/60 px-2 py-0.5 text-xs font-medium text-foreground">
      {children}
    </span>
  );
}

function PatronTableSkeleton() {
  return (
    <>
      {Array.from({ length: 3 }, (_, index) => (
        <tr key={index} className="border-b border-border">
          <td className="px-3 py-3" colSpan={11}>
            <Skeleton className="h-10 w-full" />
          </td>
        </tr>
      ))}
    </>
  );
}

function PatronRow({
  patron,
  canUpdate,
  onEdit,
}: {
  patron: PatronDirectoryItem;
  canUpdate: boolean;
  onEdit: (patronId: number) => void;
}) {
  const name = displayName(patron);
  const badgeList = statusBadges(patron);

  return (
    <tr className="border-b border-border hover:bg-muted/30">
      <td className="px-3 py-3">
        <div className="flex items-center gap-3">
          <div
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold text-foreground"
            aria-hidden
          >
            {initials(name)}
          </div>
          <div className="min-w-0">
            <Link
              href={`/patrons/${patron.patron_id}`}
              className="font-medium text-primary hover:underline"
            >
              {name}
            </Link>
            {patron.cardnumber ? (
              <p className="text-xs text-muted-foreground">{patron.cardnumber}</p>
            ) : null}
          </div>
        </div>
      </td>
      <td className="px-3 py-3">
        {patron.category_name ? (
          <FilterBadge>{patron.category_name}</FilterBadge>
        ) : (
          <span className="text-sm text-muted-foreground">—</span>
        )}
      </td>
      <td className="hidden px-3 py-3 md:table-cell">
        {patron.library_name ?? (
          <span className="text-sm text-muted-foreground">—</span>
        )}
      </td>
      <td className="hidden px-3 py-3 text-sm text-foreground lg:table-cell">
        {overlayCell(academicLevelCell(patron.academic))}
      </td>
      <td className="hidden px-3 py-3 text-sm text-foreground xl:table-cell">
        {overlayCell(academicDepartmentCell(patron.academic))}
      </td>
      <td className="hidden px-3 py-3 text-sm text-foreground xl:table-cell">
        {overlayCell(academicProgramOrStrandCell(patron.academic))}
      </td>
      <td className="hidden px-3 py-3 text-sm text-foreground lg:table-cell">
        {overlayCell(academicYearOrGradeCell(patron.academic))}
      </td>
      <td className="px-3 py-3 text-sm text-foreground">
        {countCell(patron.checkouts_count)}
      </td>
      <td className="px-3 py-3 text-sm text-foreground">
        {countCell(patron.overdues_count)}
      </td>
      <td className="px-3 py-3 text-sm text-foreground">
        {patron.expiry_date ?? "—"}
      </td>
      <td className="px-3 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1">
            {badgeList.map((badge) => (
              <FilterBadge key={badge}>{badge}</FilterBadge>
            ))}
          </div>
          <DropdownMenu>
            <DropdownMenuTrigger
              render={
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label="Patron actions"
                />
              }
            >
              <HugeiconsIcon icon={MoreVerticalIcon} strokeWidth={2} />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                render={<Link href={`/patrons/${patron.patron_id}`} />}
              >
                View
              </DropdownMenuItem>
              {canUpdate ? (
                <DropdownMenuItem
                  onClick={() => {
                    onEdit(patron.patron_id);
                  }}
                >
                  Edit
                </DropdownMenuItem>
              ) : null}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </td>
    </tr>
  );
}

export type PatronDirectoryProps = {
  canCreate: boolean;
  canUpdate: boolean;
  canSensitive: boolean;
};

function PatronSearchQueryInput({
  draftQ,
  onDraftChange,
}: {
  draftQ: string;
  onDraftChange: (value: string) => void;
}) {
  return (
    <div className="relative min-w-0 flex-1">
      <HugeiconsIcon
        icon={SearchIcon}
        strokeWidth={2}
        className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground opacity-50 select-none"
      />
      <Input
        value={draftQ}
        onChange={(event) => onDraftChange(event.target.value)}
        placeholder="Name, card number, or userid"
        className="h-9 pl-9 text-sm"
      />
    </div>
  );
}

export function PatronDirectory({
  canCreate,
  canUpdate,
  canSensitive,
}: PatronDirectoryProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const urlParams = useSearchParams();
  const state = parsePatronSearch(urlParams);
  const [draft, setDraft] = useState({ committedQ: state.q, q: state.q });
  if (draft.committedQ !== state.q) {
    setDraft({ committedQ: state.q, q: state.q });
  }
  const draftQ = draft.committedQ !== state.q ? state.q : draft.q;
  const searching = clipPatronQuery(draftQ).trim() !== "";
  const [searchPage, setSearchPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [editPatronId, setEditPatronId] = useState<number | null>(null);
  const [editInitial, setEditInitial] = useState<PatronDetail | null>(null);

  const replaceState = useCallback(
    (next: PatronSearchState) => {
      const query = serializePatronSearch(next);
      router.replace(query ? `/patrons?${query}` : "/patrons");
    },
    [router],
  );

  const commitDirectory = useCallback(
    (patch: Partial<PatronSearchState> = {}) => {
      const next = applyPatronDirectoryFilters(state, draftQ, patch);
      if (!patronDirectoryCommitNeeded(state, next)) {
        return;
      }
      setSearchPage(1);
      replaceState(next);
    },
    [draftQ, replaceState, state],
  );

  const listState = { ...state, q: "" };
  const searchKey = serializePatronSearch(listState);
  const corpusKey = serializePatronSearch(patronDirectoryFilterState(state));

  const optionsQuery = useQuery({
    queryKey: ["patrons", "options"],
    queryFn: () => fetchApi<PatronOptionsResponse>("/patrons/options"),
  });

  const academicOptionsQueryString = buildAcademicOptionsQuery(state);
  const academicOptionsQuery = useQuery({
    queryKey: ["academic", "options", academicOptionsQueryString],
    queryFn: () =>
      fetchApi<AcademicOptionsResponse>(
        academicOptionsQueryString
          ? `/academic/options?${academicOptionsQueryString}`
          : "/academic/options",
      ),
    placeholderData: (previous) => previous,
  });
  const academicOptionsReady =
    academicOptionsQuery.isSuccess && !academicOptionsQuery.isPlaceholderData;
  const reconciledAcademic = reconcileDependentAcademicFilters(
    academicSlice(state),
    {
      departments: (academicOptionsQuery.data?.departments ?? []).map(
        (dept) => dept.code,
      ),
      programs: (academicOptionsQuery.data?.programs ?? []).map(
        (program) => program.code,
      ),
      years: (academicOptionsQuery.data?.years ?? []).map((year) => String(year)),
      grades: (academicOptionsQuery.data?.grades ?? []).map((grade) => grade.code),
      strands: (academicOptionsQuery.data?.strands ?? []).map(
        (strand) => strand.code,
      ),
    },
    academicOptionsReady,
  );
  const needsAcademicReconcile =
    state.academicDepartment !== "" ||
    state.programCode !== "" ||
    state.yearOrGrade !== "" ||
    state.strand !== "";
  const academicFiltersSettled =
    !needsAcademicReconcile ||
    academicOptionsQuery.isError ||
    (academicOptionsReady &&
      reconciledAcademic.academicDepartment === state.academicDepartment &&
      reconciledAcademic.programCode === state.programCode &&
      reconciledAcademic.yearOrGrade === state.yearOrGrade &&
      reconciledAcademic.strand === state.strand);

  useEffect(() => {
    if (!academicOptionsReady) {
      return;
    }
    if (
      reconciledAcademic.academicDepartment === state.academicDepartment &&
      reconciledAcademic.programCode === state.programCode &&
      reconciledAcademic.yearOrGrade === state.yearOrGrade &&
      reconciledAcademic.strand === state.strand
    ) {
      return;
    }
    replaceState({
      ...state,
      ...reconciledAcademic,
      page: 1,
    });
  }, [
    academicOptionsReady,
    reconciledAcademic,
    replaceState,
    state,
  ]);

  const patronsQuery = useQuery({
    queryKey: ["patrons", "search", searchKey],
    queryFn: () =>
      fetchApi<PatronSearchResponse>(
        `/patrons?${buildPatronApiQuery(listState)}`,
      ),
    enabled: academicFiltersSettled && !searching,
    placeholderData: (previous) => previous,
  });

  const corpusQuery = useQuery({
    queryKey: ["patrons", "search-corpus", corpusKey],
    queryFn: ({ signal }) =>
      loadPatronDirectoryCorpus(
        state,
        (query) =>
          fetchApi<PatronSearchResponse>(`/patrons?${query}`, { signal }),
        (loaded) => {
          queryClient.setQueryData(
            ["patrons", "search-corpus", corpusKey],
            loaded,
          );
        },
        signal,
      ),
    enabled: academicFiltersSettled && searching,
  });

  const summaryParams = buildSummaryQuery(state);
  const summaryQuery = useQuery({
    queryKey: ["patrons", "summary", summaryParams],
    queryFn: () =>
      fetchApi<PatronSummary>(
        summaryParams ? `/patrons/summary?${summaryParams}` : "/patrons/summary",
      ),
    enabled: academicFiltersSettled,
  });

  const categories = optionsQuery.data?.categories ?? null;
  const libraries = optionsQuery.data?.libraries ?? null;
  const selectedLibrary = state.libraryId
    ? libraries?.find((library) => library.id === state.libraryId)?.name
    : null;
  const scopeHint = selectedLibrary ? `at ${selectedLibrary}` : "all libraries";
  const categoriesUnavailable = optionsQuery.isError;
  const librariesUnavailable = optionsQuery.isError;
  const academicLabels = useRef<Record<string, string>>({});
  const academicLevels = academicOptionsQuery.data?.levels ?? [];
  const academicDepartments = academicOptionsQuery.data?.departments ?? [];
  const academicPrograms = academicOptionsQuery.data?.programs ?? [];
  const academicYears = academicOptionsQuery.data?.years ?? [];
  const academicGrades = academicOptionsQuery.data?.grades ?? [];
  const academicStrands = academicOptionsQuery.data?.strands ?? [];
  const academicOptionsUnavailable = academicOptionsQuery.isError;
  const showAcademicDepartment =
    state.academicLevel !== "" || state.academicDepartment !== "";
  const showAcademicProgram =
    academicPrograms.length > 0 || state.programCode !== "";
  const showAcademicYearOrGrade =
    academicYears.length > 0 ||
    academicGrades.length > 0 ||
    state.yearOrGrade !== "";
  const showAcademicStrand =
    state.academicLevel === "SHS" || state.strand !== "";

  useEffect(() => {
    const options = academicOptionsQuery.data;
    if (!options) {
      return;
    }
    for (const level of options.levels ?? []) {
      academicLabels.current[`level:${level.code}`] = level.name;
    }
    for (const dept of options.departments ?? []) {
      academicLabels.current[`department:${dept.code}`] = dept.name;
    }
    for (const program of options.programs ?? []) {
      academicLabels.current[`program:${program.code}`] = program.name;
    }
    for (const grade of options.grades ?? []) {
      academicLabels.current[`year:${grade.code}`] = grade.name;
    }
    for (const strand of options.strands ?? []) {
      academicLabels.current[`strand:${strand.code}`] = strand.name;
    }
  }, [academicOptionsQuery.data]);

  const results = patronsQuery.data;
  const filteredSearchItems = searching
    ? filterPatronDirectoryItems(corpusQuery.data ?? [], draftQ)
    : [];
  const localSearchPage = paginatePatronDirectoryItems(
    filteredSearchItems,
    searchPage,
    PATRON_DIRECTORY_PAGE_SIZE,
  );
  const page = searching ? localSearchPage.page : (results?.page ?? state.page);
  const total = searching
    ? corpusQuery.data &&
      (localSearchPage.total > 0 || !corpusQuery.isFetching)
      ? localSearchPage.total
      : null
    : (results?.total ?? null);
  const hasNext = searching ? localSearchPage.hasNext : (results?.has_next ?? false);
  const items = searching ? localSearchPage.items : (results?.items ?? []);
  const listQuery = searching ? corpusQuery : patronsQuery;

  const pending = searching
    ? !corpusQuery.isError &&
      corpusQuery.isFetching &&
      items.length === 0
    : patronsQuery.isPending || patronsQuery.isPlaceholderData;

  function resetFilters() {
    setDraft({ committedQ: state.q, q: "" });
    setSearchPage(1);
    replaceState({
      ...state,
      q: "",
      categoryId: "",
      libraryId: "",
      status: "",
      academicLevel: "",
      academicDepartment: "",
      programCode: "",
      yearOrGrade: "",
      strand: "",
      page: 1,
    });
  }

  async function openPatronEdit(patronId: number) {
    try {
      const detail = await fetchApi<PatronDetail>(`/patrons/${patronId}`);
      setEditPatronId(patronId);
      setEditInitial(detail);
      setEditOpen(true);
    } catch {
      // Leave the dialog closed when the patron record cannot be loaded.
    }
  }

  function closePatronEdit(open: boolean) {
    setEditOpen(open);
    if (!open) {
      setEditPatronId(null);
      setEditInitial(null);
    }
  }

  return (
    <>
      <ModuleFrame
        eyebrow="Library"
        title="Patron Management"
        description={PATRON_DESCRIPTION}
        hideModuleSentence
        actions={
          canCreate ? (
            <Button type="button" onClick={() => setCreateOpen(true)}>
              Add patron
            </Button>
          ) : undefined
        }
      />

      <div className="flex w-full min-w-0 flex-col gap-6 px-4 pb-8 sm:px-6 lg:px-8">
        <PatronKpis
          summary={summaryQuery.data}
          loading={summaryQuery.isPending}
          scopeHint={scopeHint}
        />
        <div className="min-w-0 rounded-lg border border-border bg-card p-4">
          <div className="flex min-w-0 flex-col gap-3 md:flex-row md:items-center">
            <PatronSearchQueryInput
              draftQ={draftQ}
              onDraftChange={(q) => {
                setDraft({ committedQ: state.q, q: clipPatronQuery(q) });
                setSearchPage(1);
              }}
            />
            <div className="flex min-w-0 flex-col gap-2 md:flex-row md:flex-wrap">
              <Select
                value={state.categoryId}
                disabled={categoriesUnavailable}
                onValueChange={(categoryId) => {
                  if (categoryId == null) {
                    return;
                  }
                  commitDirectory({ categoryId });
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
                    <SelectItem
                      key={cat.patron_category_id}
                      value={cat.patron_category_id}
                    >
                      {cat.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>

              <Select
                value={state.libraryId}
                disabled={librariesUnavailable}
                onValueChange={(libraryId) => {
                  if (libraryId == null) {
                    return;
                  }
                  commitDirectory({ libraryId });
                }}
              >
                <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
                  <SelectValue placeholder="Unavailable">
                    {(value: string | null) =>
                      librariesUnavailable
                        ? "Unavailable"
                        : value
                          ? (libraries?.find((lib) => lib.id === value)?.name ??
                            value)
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
                onValueChange={(status) => {
                  if (status == null) {
                    return;
                  }
                  commitDirectory({
                    status: status as PatronSearchState["status"],
                  });
                }}
              >
                <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-36">
                  <SelectValue>
                    {(value: string | null) =>
                      statusLabel((value ?? "") as PatronSearchState["status"])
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

              <Button
                type="button"
                variant="outline"
                className="h-9"
                onClick={resetFilters}
              >
                {PATRON_CLEAR_ALL_FILTERS_LABEL}
              </Button>
            </div>
          </div>
          <div className="mt-3 flex min-w-0 flex-col gap-2 border-t border-border pt-3 md:flex-row md:flex-wrap">
            <Select
              value={state.academicLevel}
              disabled={academicOptionsUnavailable}
              onValueChange={(academicLevel) => {
                if (academicLevel == null) {
                  return;
                }
                commitDirectory({ academicLevel });
              }}
            >
              <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
                <SelectValue placeholder="Unavailable">
                  {(value: string | null) =>
                    academicOptionsUnavailable
                      ? "Unavailable"
                        : value
                          ? (academicLevels.find((level) => level.code === value)
                              ?.name ??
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
                disabled={academicOptionsUnavailable}
                onValueChange={(academicDepartment) => {
                  if (academicDepartment == null) {
                    return;
                  }
                  commitDirectory({ academicDepartment });
                }}
              >
                <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
                  <SelectValue>
                    {(value: string | null) =>
                      value
                        ? (academicDepartments.find(
                            (dept) => dept.code === value,
                          )?.name ??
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
                disabled={academicOptionsUnavailable}
                onValueChange={(programCode) => {
                  if (programCode == null) {
                    return;
                  }
                  commitDirectory({ programCode });
                }}
              >
                <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-40">
                  <SelectValue>
                    {(value: string | null) =>
                      value
                        ? (academicPrograms.find(
                            (program) => program.code === value,
                          )?.name ??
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
                disabled={academicOptionsUnavailable}
                onValueChange={(yearOrGrade) => {
                  if (yearOrGrade == null) {
                    return;
                  }
                  commitDirectory({ yearOrGrade });
                }}
              >
                <SelectTrigger className="h-9 w-full min-w-0 text-sm md:w-auto md:min-w-36">
                  <SelectValue>
                    {(value: string | null) => {
                      if (!value) {
                        return "Any year or grade";
                      }
                      const grade = academicGrades.find(
                        (g) => g.code === value,
                      );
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
                disabled={academicOptionsUnavailable}
                onValueChange={(strand) => {
                  if (strand == null) {
                    return;
                  }
                  commitDirectory({ strand });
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
          </div>
        </div>

        <div className="flex flex-wrap items-baseline gap-2">
          <h2 className="text-lg font-medium text-foreground">Patrons</h2>
          {typeof total === "number" ? (
            <p className="text-sm text-muted-foreground">{total} patrons</p>
          ) : null}
        </div>

        {listQuery.isError ? (
          <div className="flex flex-col gap-3 rounded-lg border border-border bg-card px-4 py-4">
            <p className="text-sm text-foreground">
              {listQuery.error instanceof Error
                ? listQuery.error.message
                : "Patron records are unavailable. Try again."}
            </p>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                void listQuery.refetch();
              }}
            >
              Retry
            </Button>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full min-w-[960px] text-left text-sm">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  <th className="px-3 py-2 font-semibold">Patron</th>
                  <th className="px-3 py-2 font-semibold">Category</th>
                  <th className="hidden px-3 py-2 font-semibold md:table-cell">
                    Library
                  </th>
                  <th className="hidden px-3 py-2 font-semibold lg:table-cell">
                    Level
                  </th>
                  <th className="hidden px-3 py-2 font-semibold xl:table-cell">
                    Department
                  </th>
                  <th className="hidden px-3 py-2 font-semibold xl:table-cell">
                    Program or strand
                  </th>
                  <th className="hidden px-3 py-2 font-semibold lg:table-cell">
                    Year or grade
                  </th>
                  <th className="px-3 py-2 font-semibold">On loan</th>
                  <th className="px-3 py-2 font-semibold">Overdue</th>
                  <th className="px-3 py-2 font-semibold">Expiry</th>
                  <th className="px-3 py-2 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody>
                {pending ? (
                  <PatronTableSkeleton />
                ) : items.length === 0 &&
                  (!searching || !corpusQuery.isFetching) ? (
                  <tr>
                    <td
                      className="px-3 py-8 text-center text-sm text-muted-foreground"
                      colSpan={11}
                    >
                      No patrons matched.
                    </td>
                  </tr>
                ) : (
                  items.map((patron) => (
                    <PatronRow
                      key={patron.patron_id}
                      patron={patron}
                      canUpdate={canUpdate}
                      onEdit={openPatronEdit}
                    />
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {!listQuery.isError ? (
          <CatalogPagination
            page={page}
            total={total}
            perPage={PATRON_DIRECTORY_PAGE_SIZE}
            hasNext={hasNext}
            onPage={(nextPage) => {
              if (searching) {
                setSearchPage(nextPage);
                return;
              }
              replaceState({ ...state, page: nextPage });
            }}
          />
        ) : null}
      </div>

      {canCreate ? (
        <PatronFormDialog
          mode="create"
          canUpdate={canUpdate}
          canSensitive={canSensitive}
          open={createOpen}
          onOpenChange={setCreateOpen}
        />
      ) : null}
      {canUpdate && editPatronId !== null && editInitial ? (
        <PatronFormDialog
          mode="edit"
          patronId={editPatronId}
          initial={editInitial}
          canUpdate={canUpdate}
          canSensitive={canSensitive}
          open={editOpen}
          onOpenChange={closePatronEdit}
        />
      ) : null}
    </>
  );
}