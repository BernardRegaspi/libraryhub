import type { PatronSearchState } from "./search-params";
import type { PatronDirectoryItem } from "./types";

export const PATRON_DIRECTORY_PAGE_SIZE = 20;
export const PATRON_DIRECTORY_CORPUS_PAGE_SIZE = 50;

export function clipPatronQuery(value: string): string {
  return value.length > 80 ? value.slice(0, 80) : value;
}

export function patronDirectoryFilterState(
  state: PatronSearchState,
): PatronSearchState {
  return {
    ...state,
    q: "",
    page: 1,
  };
}

export function applyPatronDirectoryFilters(
  committed: PatronSearchState,
  draftQ: string,
  patch: Partial<PatronSearchState> = {},
): PatronSearchState {
  return {
    ...committed,
    ...patch,
    q: clipPatronQuery(draftQ),
    page: patch.page ?? 1,
  };
}

export function patronDirectoryCommitNeeded(
  committed: PatronSearchState,
  next: PatronSearchState,
): boolean {
  return (
    committed.q !== next.q ||
    committed.categoryId !== next.categoryId ||
    committed.libraryId !== next.libraryId ||
    committed.status !== next.status ||
    committed.page !== next.page ||
    committed.sort !== next.sort ||
    committed.direction !== next.direction ||
    committed.academicLevel !== next.academicLevel ||
    committed.academicDepartment !== next.academicDepartment ||
    committed.programCode !== next.programCode ||
    committed.yearOrGrade !== next.yearOrGrade ||
    committed.strand !== next.strand
  );
}

export function buildPatronDirectoryApiQuery(
  state: PatronSearchState,
  page: number,
  perPage: number,
): string {
  const params = new URLSearchParams();
  if (state.categoryId) {
    params.set("category_id", state.categoryId);
  }
  if (state.libraryId) {
    params.set("library_id", state.libraryId);
  }
  if (state.status) {
    params.set("status", state.status);
  }
  params.set("page", String(page));
  params.set("per_page", String(perPage));
  params.set("sort", state.sort);
  params.set("direction", state.direction);
  if (state.academicLevel) {
    params.set("academic_level", state.academicLevel);
  }
  if (state.academicDepartment) {
    params.set("academic_department", state.academicDepartment);
  }
  if (state.programCode) {
    params.set("program_code", state.programCode);
  }
  if (state.yearOrGrade) {
    params.set("year_or_grade", state.yearOrGrade);
  }
  if (state.strand) {
    params.set("strand", state.strand);
  }
  return params.toString();
}

function includesQuery(value: string | null | undefined, needle: string): boolean {
  return (value ?? "").toLowerCase().includes(needle);
}

export function patronMatchesDirectoryQuery(
  patron: PatronDirectoryItem,
  query: string,
): boolean {
  const needle = clipPatronQuery(query).trim().toLowerCase();
  if (!needle) {
    return true;
  }
  const fullName = [patron.firstname, patron.surname]
    .filter((part) => (part ?? "").trim() !== "")
    .join(" ");
  return (
    includesQuery(patron.preferred_name, needle) ||
    includesQuery(patron.firstname, needle) ||
    includesQuery(patron.surname, needle) ||
    includesQuery(fullName, needle) ||
    includesQuery(patron.cardnumber, needle) ||
    String(patron.patron_id).includes(needle)
  );
}

export function filterPatronDirectoryItems(
  items: PatronDirectoryItem[],
  query: string,
): PatronDirectoryItem[] {
  return items.filter((item) => patronMatchesDirectoryQuery(item, query));
}

export function paginatePatronDirectoryItems(
  items: PatronDirectoryItem[],
  page: number,
  perPage: number,
): {
  items: PatronDirectoryItem[];
  total: number;
  hasNext: boolean;
  page: number;
} {
  const safePage = page < 1 ? 1 : page;
  const start = (safePage - 1) * perPage;
  return {
    items: items.slice(start, start + perPage),
    total: items.length,
    hasNext: start + perPage < items.length,
    page: safePage,
  };
}

export async function loadPatronDirectoryCorpus(
  state: PatronSearchState,
  loadPage: (query: string) => Promise<{
    items: PatronDirectoryItem[];
    has_next: boolean;
  }>,
  onProgress?: (items: PatronDirectoryItem[]) => void,
  signal?: AbortSignal,
): Promise<PatronDirectoryItem[]> {
  const filters = patronDirectoryFilterState(state);
  const items: PatronDirectoryItem[] = [];
  let page = 1;
  for (;;) {
    if (signal?.aborted) {
      throw signal.reason ?? new DOMException("Aborted", "AbortError");
    }
    const result = await loadPage(
      buildPatronDirectoryApiQuery(
        filters,
        page,
        PATRON_DIRECTORY_CORPUS_PAGE_SIZE,
      ),
    );
    items.push(...result.items);
    onProgress?.(items.slice());
    if (!result.has_next) {
      return items;
    }
    page += 1;
  }
}
