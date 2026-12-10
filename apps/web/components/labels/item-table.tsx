"use client";

import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { useQuery } from "@tanstack/react-query";

import { CatalogPagination } from "@/components/catalog/catalog-pagination";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ApiError } from "@/lib/api";
import {
  fetchLabelConfig,
  fetchLabelItems,
  type LabelItemsQueryParams,
} from "@/lib/labels/api";
import { collectionCodeForLabel } from "@/lib/labels/format";
import type { LabelItem, LabelRule } from "@/lib/labels/types";

const SEARCH_FIELD_LABELS: Record<string, string> = {
  barcode: "Barcode",
  call_number: "Call number",
  item_id: "Item number",
  title: "Title",
  author: "Author",
};

const FILTER_LABELS: Record<string, string> = {
  collection: "Collection",
  item_type: "Item type",
  location: "Location",
  material: "Material",
  publication_year: "Publication year",
};

const DEFAULT_SEARCH_FIELD = "title";

const SORT_COLUMN_FIELDS: Record<string, string> = {
  callNumber: "call_number",
  barcode: "barcode",
  title: "title",
  collectionCode: "collection_code",
  departmentName: "department_name",
  publicationYear: "publication_year",
};

const SKELETON_ROWS = 6;

export type LabelQueueEntry = {
  item: LabelItem;
  quantity: number;
  override: string | null;
};

export type ItemTableProps = {
  departmentId: string | null;
  selected: Map<number, LabelQueueEntry>;
  selectionDisabled?: boolean;
  onQueryParamsChange?: (params: LabelItemsQueryParams) => void;
  onToggle: (item: LabelItem, checked: boolean) => void;
  onSelectPage: (items: LabelItem[], checked: boolean) => void;
};

function searchFieldLabel(field: string): string {
  return SEARCH_FIELD_LABELS[field] ?? field.replace(/_/g, " ");
}

function filterLabel(key: string): string {
  return FILTER_LABELS[key] ?? key.replace(/_/g, " ");
}

function matchColorRule(
  legend: LabelRule[],
  collectionCode: string | null,
): LabelRule | null {
  if (!collectionCode) {
    return null;
  }
  const target = collectionCode.toLowerCase();
  return (
    legend.find(
      (rule) => rule.enabled && rule.code.toLowerCase() === target,
    ) ?? null
  );
}

function sortValue(item: LabelItem, sort: string): string | number | null {
  switch (sort) {
    case "call_number":
      return item.callNumber;
    case "barcode":
      return item.barcode;
    case "title":
      return item.title;
    case "collection_code":
      return item.collectionCode;
    case "department_name":
      return item.departmentName;
    case "publication_year":
      return item.publicationYear;
    default:
      return null;
  }
}

function sortItemsOnPage(
  items: LabelItem[],
  sort: string,
  direction: "asc" | "desc",
): LabelItem[] {
  const reverse = direction === "desc";
  return [...items].sort((left, right) => {
    const a = sortValue(left, sort);
    const b = sortValue(right, sort);
    const aMissing = a === null || a === "";
    const bMissing = b === null || b === "";
    if (aMissing !== bMissing) {
      return aMissing ? 1 : -1;
    }
    if (a === b) {
      return 0;
    }
    if (typeof a === "number" && typeof b === "number") {
      return reverse ? b - a : a - b;
    }
    const leftText = String(a ?? "");
    const rightText = String(b ?? "");
    const cmp = leftText.localeCompare(rightText, undefined, {
      numeric: true,
      sensitivity: "base",
    });
    return reverse ? -cmp : cmp;
  });
}

function ItemTableSkeleton() {
  return (
    <>
      {Array.from({ length: SKELETON_ROWS }, (_, index) => (
        <TableRow key={`skeleton-${index}`}>
          <TableCell>
            <Skeleton className="h-4 w-4" />
          </TableCell>
          {Array.from({ length: 7 }, (__, cell) => (
            <TableCell key={cell}>
              <Skeleton className="h-4 w-full max-w-[8rem]" />
            </TableCell>
          ))}
        </TableRow>
      ))}
    </>
  );
}

function SortableHeader({
  label,
  columnKey,
  activeSort,
  direction,
  onSort,
}: {
  label: string;
  columnKey: string;
  activeSort: string;
  direction: "asc" | "desc";
  onSort: (sort: string) => void;
}) {
  const apiField = SORT_COLUMN_FIELDS[columnKey];
  if (!apiField) {
    return <TableHead>{label}</TableHead>;
  }
  const active = activeSort === apiField;
  const indicator = active ? (direction === "asc" ? " ▲" : " ▼") : "";
  return (
    <TableHead>
      <button
        type="button"
        className="text-left uppercase tracking-wide hover:text-foreground"
        onClick={() => {
          onSort(apiField);
        }}
      >
        {label}
        {indicator}
      </button>
    </TableHead>
  );
}

export function ItemTable({
  departmentId,
  selected,
  selectionDisabled = false,
  onQueryParamsChange,
  onToggle,
  onSelectPage,
}: ItemTableProps) {
  const [page, setPage] = useState(1);
  const [field, setField] = useState(DEFAULT_SEARCH_FIELD);
  const [q, setQ] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [sort, setSort] = useState("");
  const [direction, setDirection] = useState<"asc" | "desc">("asc");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const headerCheckRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQ(q);
      setPage(1);
    }, 350);
    return () => {
      window.clearTimeout(timer);
    };
  }, [q]);

  const configQuery = useQuery({
    queryKey: ["labels", "config"],
    queryFn: fetchLabelConfig,
  });

  const searchFields = useMemo(
    () => configQuery.data?.fields.search ?? [],
    [configQuery.data?.fields.search],
  );
  const filterFields = useMemo(
    () => configQuery.data?.fields.filters ?? [],
    [configQuery.data?.fields.filters],
  );

  const queryField = useMemo(() => {
    if (searchFields.length === 0) {
      return field;
    }
    if (searchFields.includes(field)) {
      return field;
    }
    return searchFields.includes(DEFAULT_SEARCH_FIELD)
      ? DEFAULT_SEARCH_FIELD
      : (searchFields[0] ?? DEFAULT_SEARCH_FIELD);
  }, [searchFields, field]);

  const queryParams: LabelItemsQueryParams = useMemo(
    () => ({
      page,
      field: queryField,
      q: debouncedQ,
      sort,
      direction,
      filters,
      allowedFilters: filterFields,
    }),
    [page, queryField, debouncedQ, sort, direction, filters, filterFields],
  );

  const itemsQuery = useQuery({
    queryKey: ["labels", "items", queryParams, departmentId],
    queryFn: () => fetchLabelItems(queryParams),
    enabled: configQuery.isSuccess,
    placeholderData: (previous) => previous,
  });

  useEffect(() => {
    if (configQuery.isSuccess) {
      onQueryParamsChange?.(queryParams);
    }
  }, [configQuery.isSuccess, onQueryParamsChange, queryParams]);

  const legend = configQuery.data?.legend ?? [];
  const pending =
    configQuery.isPending ||
    (configQuery.isSuccess &&
      (itemsQuery.isPending || itemsQuery.isPlaceholderData));

  const configError = configQuery.isError;
  const configErrorMessage =
    configQuery.error instanceof Error
      ? configQuery.error.message
      : "Label settings could not be loaded.";

  const pageItems = useMemo(() => {
    const raw = itemsQuery.data?.items ?? [];
    if (itemsQuery.data?.sortedOnPage && sort) {
      return sortItemsOnPage(raw, sort, direction);
    }
    return raw;
  }, [itemsQuery.data, sort, direction]);

  const pageSelectedCount = pageItems.filter((item) =>
    selected.has(item.itemId),
  ).length;
  const allPageSelected =
    pageItems.length > 0 && pageSelectedCount === pageItems.length;
  const somePageSelected =
    pageSelectedCount > 0 && pageSelectedCount < pageItems.length;

  useEffect(() => {
    const input = headerCheckRef.current;
    if (input) {
      input.indeterminate = somePageSelected;
    }
  }, [somePageSelected, pageItems]);

  function handleSort(nextSort: string) {
    if (sort === nextSort) {
      setDirection((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSort(nextSort);
      setDirection("asc");
    }
    setPage(1);
  }

  function clearSearchAndFilters() {
    setQ("");
    setDebouncedQ("");
    setFilters({});
    setPage(1);
  }

  function handleFilterChange(key: string, value: string) {
    setFilters((current) => {
      const next = { ...current };
      if (value.trim() === "") {
        delete next[key];
      } else {
        next[key] = value;
      }
      return next;
    });
    setPage(1);
  }

  function handleHeaderCheck(event: ChangeEvent<HTMLInputElement>) {
    onSelectPage(pageItems, event.target.checked);
  }

  const itemsLoadError =
    itemsQuery.isError && itemsQuery.error instanceof ApiError
      ? itemsQuery.error
      : null;
  const connectionError =
    itemsLoadError !== null &&
    (itemsLoadError.status === 503 || itemsLoadError.status === 504);
  const itemsErrorMessage =
    itemsLoadError?.message ?? "Could not load items.";

  const perPage = itemsQuery.data?.perPage ?? 20;
  const total = itemsQuery.data?.total ?? null;
  const currentPage = itemsQuery.data?.page ?? page;
  const hasNext =
    total !== null && total > 0
      ? currentPage * perPage < total
      : false;

  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 md:flex-row md:items-end">
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <Label htmlFor="label-item-search">Search</Label>
            <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
              <Select
                value={queryField}
                onValueChange={(value) => {
                  if (value == null) {
                    return;
                  }
                  setField(value);
                  setPage(1);
                }}
                disabled={searchFields.length === 0}
              >
                <SelectTrigger className="h-9 w-full sm:w-40">
                  <SelectValue>
                    {(value: string | null) =>
                      searchFieldLabel(value ?? field)
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent alignItemWithTrigger={false}>
                  {searchFields.map((option) => (
                    <SelectItem key={option} value={option}>
                      {searchFieldLabel(option)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input
                id="label-item-search"
                className="h-9 min-w-0 flex-1"
                value={q}
                onChange={(event) => {
                  setQ(event.target.value);
                }}
                placeholder="Search Koha items"
                autoComplete="off"
              />
            </div>
          </div>
        </div>

        {filterFields.length > 0 ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {filterFields.map((key) => (
              <div key={key} className="flex flex-col gap-1.5">
                <Label htmlFor={`label-filter-${key}`}>
                  {filterLabel(key)}
                </Label>
                {key === "collection" ? (
                  <Select
                    value={filters[key] ?? "all"}
                    onValueChange={(value) => {
                      handleFilterChange(
                        key,
                        value == null || value === "all" ? "" : value,
                      );
                    }}
                  >
                    <SelectTrigger
                      id={`label-filter-${key}`}
                      className="h-9 w-full"
                    >
                      <SelectValue>
                        {(value: string | null) =>
                          !value || value === "all" ? "All collections" : value
                        }
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent alignItemWithTrigger={false}>
                      <SelectItem value="all">All collections</SelectItem>
                      {legend
                        .filter((rule) => rule.enabled)
                        .map((rule) => (
                          <SelectItem key={rule.id} value={rule.code}>
                            {rule.code}
                          </SelectItem>
                        ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <Input
                    id={`label-filter-${key}`}
                    className="h-9"
                    value={filters[key] ?? ""}
                    onChange={(event) => {
                      handleFilterChange(key, event.target.value);
                    }}
                  />
                )}
              </div>
            ))}
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-baseline gap-2">
        {typeof total === "number" ? (
          <p className="text-sm text-muted-foreground">{total} items</p>
        ) : null}
        {itemsQuery.data?.sortedOnPage ? (
          <p className="text-sm text-muted-foreground">Sorted on this page.</p>
        ) : null}
      </div>

      {configError ? (
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-card px-4 py-4">
          <p className="text-sm text-foreground">{configErrorMessage}</p>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void configQuery.refetch();
            }}
          >
            Retry
          </Button>
        </div>
      ) : itemsLoadError ? (
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-card px-4 py-4">
          <p className="text-sm text-foreground">{itemsErrorMessage}</p>
          {connectionError ? (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                void itemsQuery.refetch();
              }}
            >
              Retry
            </Button>
          ) : null}
        </div>
      ) : (
        <div className="rounded-lg border border-border">
          <Table className="min-w-[720px]">
            <TableHeader>
              <TableRow className="bg-muted/40 hover:bg-muted/40">
                <TableHead className="w-10">
                  <input
                    ref={headerCheckRef}
                    type="checkbox"
                    className="size-4 rounded border-border"
                    checked={allPageSelected}
                    disabled={
                      selectionDisabled || pending || pageItems.length === 0
                    }
                    onChange={handleHeaderCheck}
                    aria-label="Select all items on this page"
                  />
                </TableHead>
                <SortableHeader
                  label="Call number"
                  columnKey="callNumber"
                  activeSort={sort}
                  direction={direction}
                  onSort={handleSort}
                />
                <SortableHeader
                  label="Barcode"
                  columnKey="barcode"
                  activeSort={sort}
                  direction={direction}
                  onSort={handleSort}
                />
                <SortableHeader
                  label="Title / author"
                  columnKey="title"
                  activeSort={sort}
                  direction={direction}
                  onSort={handleSort}
                />
                <SortableHeader
                  label="Collection"
                  columnKey="collectionCode"
                  activeSort={sort}
                  direction={direction}
                  onSort={handleSort}
                />
                <SortableHeader
                  label="Department"
                  columnKey="departmentName"
                  activeSort={sort}
                  direction={direction}
                  onSort={handleSort}
                />
                <SortableHeader
                  label="Year"
                  columnKey="publicationYear"
                  activeSort={sort}
                  direction={direction}
                  onSort={handleSort}
                />
                <TableHead>Color</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {pending ? (
                <ItemTableSkeleton />
              ) : configQuery.isSuccess &&
                !itemsQuery.isError &&
                pageItems.length === 0 ? (
                <TableRow>
                  <TableCell className="py-8 whitespace-normal" colSpan={8}>
                    <div className="flex flex-col items-center gap-3 text-center">
                      <p className="text-sm text-muted-foreground">
                        No items match
                      </p>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={clearSearchAndFilters}
                      >
                        Clear search and filters
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ) : (
                pageItems.map((item) => {
                  const collectionCode = collectionCodeForLabel(
                    item.callNumber,
                    item.collectionCode,
                    legend,
                  );
                  const colorRule = matchColorRule(legend, collectionCode);
                  const isChecked = selected.has(item.itemId);
                  return (
                    <TableRow
                      key={item.itemId}
                      data-state={isChecked ? "selected" : undefined}
                    >
                      <TableCell>
                        <input
                          type="checkbox"
                          className="size-4 rounded border-border"
                          checked={isChecked}
                          disabled={selectionDisabled}
                          onChange={(event) => {
                            onToggle(item, event.target.checked);
                          }}
                          aria-label={`Select item ${item.barcode ?? item.itemId}`}
                        />
                      </TableCell>
                      <TableCell className="max-w-[14rem] font-mono">
                        {item.callNumber ?? "—"}
                      </TableCell>
                      <TableCell>{item.barcode ?? "—"}</TableCell>
                      <TableCell className="max-w-[22rem] whitespace-normal">
                        <div className="flex min-w-0 flex-col">
                          <span className="truncate">{item.title ?? "—"}</span>
                          {item.author ? (
                            <span className="truncate text-muted-foreground">
                              {item.author}
                            </span>
                          ) : null}
                        </div>
                      </TableCell>
                      <TableCell>{collectionCode ?? "—"}</TableCell>
                      <TableCell>{item.departmentName ?? "—"}</TableCell>
                      <TableCell>{item.publicationYear ?? "—"}</TableCell>
                      <TableCell>
                        {colorRule ? (
                          <div className="flex items-center gap-2">
                            <span
                              className="inline-block size-3.5 shrink-0 border border-border"
                              style={{ backgroundColor: colorRule.color }}
                              aria-hidden
                            />
                            <span>{colorRule.code}</span>
                          </div>
                        ) : (
                          <span className="text-muted-foreground">
                            Unmapped
                          </span>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </div>
      )}

      {!configError && !connectionError && !pending && total !== 0 ? (
        <CatalogPagination
          page={currentPage}
          total={total}
          perPage={perPage}
          hasNext={hasNext}
          onPage={(nextPage) => {
            setPage(nextPage);
          }}
        />
      ) : null}
    </div>
  );
}