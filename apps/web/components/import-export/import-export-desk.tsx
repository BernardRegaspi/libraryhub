/* eslint-disable react-hooks/set-state-in-effect -- desk loads summary and history on mount */
"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type DragEvent,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { HugeiconsIcon } from "@hugeicons/react";
import {
  ArrowReloadHorizontalIcon,
  Download04Icon,
  Upload04Icon,
} from "@hugeicons/core-free-icons";
import { toast } from "sonner";

import { apiErrorMessage } from "@/components/circulation/api-error";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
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
import { CatalogPagination } from "@/components/catalog/catalog-pagination";
import { ProgramCatalogEditor } from "@/components/import-export/program-catalog-editor";
import { StudentAcademicExportFilters } from "@/components/import-export/student-academic-export-filters";
import { fetchApi, uploadApi } from "@/lib/api";
import { uploadPercent } from "@/lib/api-upload";
import {
  Progress,
  ProgressLabel,
  ProgressValue,
} from "@/components/ui/progress";
import { reconcileDependentAcademicFilters } from "@/lib/academic/dependent-filters";
import type { AcademicOptionsResponse } from "@/lib/academic/types";
import {
  downloadAcademicExport,
  downloadImportErrorReport,
  downloadImportTemplate,
} from "@/lib/import-export/downloads";
import {
  academicSliceFromExportFilters,
  buildAcademicOptionsQueryFromExportFilters,
  buildExportRequestFilters,
  EMPTY_STUDENT_EXPORT_FILTERS,
  type StudentExportFilterState,
} from "@/lib/import-export/export-filters";
import type { PatronOptionsResponse } from "@/lib/patrons/types";
import {
  IMPORT_STEP_LABELS,
  IMPORT_STEP_ORDER,
  nextImportStep,
  type ImportStep,
} from "@/lib/import-export/stepper";
import {
  countExpectedInserts,
  formatCountsForJob,
  formatImportCountsSummary,
} from "@/lib/import-export/counts";
import {
  DATASET_OPTIONS,
  datasetLabel,
  EDUCATIONAL_LEVEL_OPTIONS,
  isImportCounts,
  MAPPING_FIELDS,
  PREVIEW_TAB_LABELS,
  type ExportFormat,
  type ImportDataset,
  type ImportExportHistoryResponse,
  type ImportExportSummary,
  type ImportJobDetail,
  type PreviewRowError,
  type PreviewTab,
  type PreviewTabRow,
} from "@/lib/import-export/types";

const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
const HISTORY_JOBS_PER_PAGE = 25;
const PREVIEW_ROWS_PER_PAGE = 50;

const PREVIEW_ERROR_COLUMN_TABS = new Set([
  "invalid",
  "unmatched",
  "duplicate",
  "conflict",
]);

const PAGE_DESCRIPTION =
  "Import academic catalog data and student overlays from CSV or XLSX files, or export ULMS-owned datasets. Koha stays the patron authority; imports match student numbers to card numbers.";

type ImportExportDeskProps = {
  permissions: string[];
};

function formatWhen(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

function rowSummary(row: PreviewTabRow): string {
  const id = row.student_id ?? (row.patron_id != null ? String(row.patron_id) : "");
  const preview = row.preview;
  if (preview && typeof preview === "object") {
    const program =
      (preview.course_code as string | undefined) ??
      (preview.grade_level as string | undefined) ??
      "";
    return [id, program, row.classification].filter(Boolean).join(" · ");
  }
  if (row.errors.length > 0) {
    return `${id || `Row ${row.row_number}`}: ${row.errors[0]?.reason ?? "Error"}`;
  }
  return id || `Row ${row.row_number}`;
}

export function ImportExportDesk({ permissions }: ImportExportDeskProps) {
  const canImport = permissions.includes("imports.execute");
  const canExport = permissions.includes("exports.execute");
  const canUpdatePrograms = permissions.includes("patrons.update");

  const [summary, setSummary] = useState<ImportExportSummary | null>(null);
  const [history, setHistory] = useState<ImportExportHistoryResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  const [dataset, setDataset] = useState<ImportDataset>("student_academic");
  const [educationalLevel, setEducationalLevel] = useState<string>("COLLEGE");
  const [academicYear, setAcademicYear] = useState("");
  const [uiStep, setUiStep] = useState<ImportStep>("choose");
  const [activeJob, setActiveJob] = useState<ImportJobDetail | null>(null);
  const [draftMapping, setDraftMapping] = useState<Record<string, string>>({});
  const [previewTab, setPreviewTab] = useState("all");
  const [uploading, setUploading] = useState(false);
  const [uploadPhase, setUploadPhase] = useState<
    "idle" | "sending" | "validating"
  >("idle");
  const [uploadPercentValue, setUploadPercentValue] = useState<number | null>(
    null,
  );
  const [mappingBusy, setMappingBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmAcknowledged, setConfirmAcknowledged] = useState(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [uploadDragActive, setUploadDragActive] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [exportBusy, setExportBusy] = useState<string | null>(null);
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null);
  const [historyDetail, setHistoryDetail] = useState<ImportJobDetail | null>(null);
  const [historyDetailLoading, setHistoryDetailLoading] = useState(false);
  const [exportFilters, setExportFilters] =
    useState<StudentExportFilterState>(EMPTY_STUDENT_EXPORT_FILTERS);
  const [historyPage, setHistoryPage] = useState(1);
  const [previewPage, setPreviewPage] = useState(1);

  const patronOptionsQuery = useQuery({
    queryKey: ["patrons", "options"],
    queryFn: () => fetchApi<PatronOptionsResponse>("/patrons/options"),
  });

  const exportAcademicOptionsQueryString = buildAcademicOptionsQueryFromExportFilters(
    exportFilters,
  );
  const exportAcademicOptionsQuery = useQuery({
    queryKey: ["academic", "options", "export", exportAcademicOptionsQueryString],
    queryFn: () =>
      fetchApi<AcademicOptionsResponse>(
        exportAcademicOptionsQueryString
          ? `/academic/options?${exportAcademicOptionsQueryString}`
          : "/academic/options",
      ),
    placeholderData: (previous) => previous,
  });
  const exportAcademicOptionsReady =
    exportAcademicOptionsQuery.isSuccess &&
    !exportAcademicOptionsQuery.isPlaceholderData;

  useEffect(() => {
    if (!exportAcademicOptionsReady || !exportAcademicOptionsQuery.data) {
      return;
    }
    const options = exportAcademicOptionsQuery.data;
    const next = reconcileDependentAcademicFilters(
      academicSliceFromExportFilters(exportFilters),
      {
        departments: (options.departments ?? []).map((dept) => dept.code),
        programs: (options.programs ?? []).map((program) => program.code),
        years: (options.years ?? []).map((year) => String(year)),
        grades: (options.grades ?? []).map((grade) => grade.code),
        strands: (options.strands ?? []).map((strand) => strand.code),
      },
      true,
    );
    if (
      next.academicDepartment === exportFilters.academicDepartment &&
      next.programCode === exportFilters.programCode &&
      next.yearOrGrade === exportFilters.yearOrGrade &&
      next.strand === exportFilters.strand
    ) {
      return;
    }
    setExportFilters({ ...exportFilters, ...next });
  }, [
    exportAcademicOptionsQuery.data,
    exportAcademicOptionsReady,
    exportFilters,
  ]);

  const visibleSteps = useMemo(
    () => IMPORT_STEP_ORDER.filter((step) => step !== "completed"),
    [],
  );

  const refreshOverview = useCallback(async () => {
    setLoadingOverview(true);
    setOverviewError(null);
    try {
      const [summaryData, historyData] = await Promise.all([
        fetchApi<ImportExportSummary>("/import-export/summary"),
        fetchApi<ImportExportHistoryResponse>("/import-export/jobs"),
      ]);
      setSummary(summaryData);
      setHistory(historyData);
    } catch (err) {
      setOverviewError(apiErrorMessage(err));
    } finally {
      setLoadingOverview(false);
    }
  }, []);

  useEffect(() => {
    void refreshOverview();
  }, [refreshOverview]);

  const goToStep = useCallback((target: ImportStep) => {
    setUiStep((current) => nextImportStep(current, target));
  }, []);

  const loadJob = useCallback(async (jobId: string) => {
    const detail = await fetchApi<ImportJobDetail>(`/import-export/jobs/${jobId}`);
    setActiveJob(detail);
    setDraftMapping(detail.mapping ?? {});
    if (detail.tabs?.length) {
      setPreviewTab(detail.tabs[0]?.key ?? "all");
    }
    return detail;
  }, []);

  const resetImport = useCallback(() => {
    setActiveJob(null);
    setDraftMapping({});
    setImportError(null);
    setConfirmAcknowledged(false);
    setConfirmOpen(false);
    setConfirmError(null);
    setUiStep("choose");
  }, []);

  const onUploadFile = useCallback(
    async (file: File) => {
      if (!canImport) {
        return;
      }
      setImportError(null);
      if (file.size > MAX_UPLOAD_BYTES) {
        setImportError("Files must be 5 MB or smaller.");
        return;
      }
      const ext = file.name.split(".").pop()?.toLowerCase();
      if (ext !== "csv" && ext !== "xlsx") {
        setImportError("Choose a CSV or XLSX file.");
        return;
      }
      if (dataset === "student_academic" && !educationalLevel) {
        setImportError("Select an educational level for student academic imports.");
        return;
      }
      setUploading(true);
      setUploadPhase("sending");
      setUploadPercentValue(null);
      try {
        const form = new FormData();
        form.set("dataset", dataset);
        form.set("file", file);
        if (dataset === "student_academic") {
          form.set("educational_level", educationalLevel);
        }
        if (academicYear.trim()) {
          form.set("academic_year", academicYear.trim());
        }
        const created = await uploadApi<ImportJobDetail>(
          "/import-export/jobs",
          form,
          ({ loaded, total, complete }) => {
            const percent = uploadPercent(loaded, total);
            if (complete || percent === 100) {
              setUploadPhase("validating");
              setUploadPercentValue(null);
              return;
            }
            setUploadPhase("sending");
            setUploadPercentValue(percent);
          },
        );
        setActiveJob(created);
        setDraftMapping(created.mapping ?? {});
        setUiStep("map");
        goToStep("map");
        toast.success("File uploaded. Review column mapping before you confirm.");
        void refreshOverview();
      } catch (err) {
        setImportError(apiErrorMessage(err));
      } finally {
        setUploading(false);
        setUploadPhase("idle");
        setUploadPercentValue(null);
      }
    },
    [
      academicYear,
      canImport,
      dataset,
      educationalLevel,
      goToStep,
      refreshOverview,
    ],
  );

  const saveMapping = useCallback(async () => {
    if (!activeJob || !canImport) {
      return;
    }
    setMappingBusy(true);
    setImportError(null);
    setUiStep("validate");
    try {
      const updated = await fetchApi<ImportJobDetail>(
        `/import-export/jobs/${activeJob.id}/mapping`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mapping: draftMapping }),
        },
      );
      setActiveJob(updated);
      setDraftMapping(updated.mapping ?? {});
      const detail = await loadJob(activeJob.id);
      setUiStep("preview");
      goToStep("preview");
      if (detail.tabs?.length) {
        setPreviewTab(detail.tabs[0]?.key ?? "all");
      }
    } catch (err) {
      setImportError(apiErrorMessage(err));
      setUiStep("map");
    } finally {
      setMappingBusy(false);
    }
  }, [activeJob, canImport, draftMapping, goToStep, loadJob]);

  const runConfirm = useCallback(async () => {
    if (!activeJob || !canImport || !confirmAcknowledged) {
      return;
    }
    setExecuting(true);
    setImportError(null);
    setConfirmError(null);
    try {
      const result = await fetchApi<ImportJobDetail>(
        `/import-export/jobs/${activeJob.id}/confirm`,
        { method: "POST" },
      );
      setActiveJob(result);
      setConfirmOpen(false);
      setUiStep("completed");
      goToStep("completed");
      const written = isImportCounts(result.counts)
        ? result.counts.successfully_written_rows
        : 0;
      toast.success(
        `Import finished. ${written} row${written === 1 ? "" : "s"} written.`,
      );
      void refreshOverview();
    } catch (err) {
      setConfirmError(apiErrorMessage(err));
    } finally {
      setExecuting(false);
    }
  }, [
    activeJob,
    canImport,
    confirmAcknowledged,
    goToStep,
    refreshOverview,
  ]);

  const openHistoryJob = useCallback(
    async (jobId: string) => {
      setSelectedHistoryId(jobId);
      setHistoryDetailLoading(true);
      try {
        const detail = await fetchApi<ImportJobDetail>(`/import-export/jobs/${jobId}`);
        setHistoryDetail(detail);
      } catch (err) {
        toast.error(apiErrorMessage(err));
        setHistoryDetail(null);
      } finally {
        setHistoryDetailLoading(false);
      }
    },
    [],
  );

  const activePreviewTabs: PreviewTab[] = useMemo(() => {
    if (uiStep === "preview" || uiStep === "confirm") {
      return activeJob?.tabs ?? [];
    }
    return [];
  }, [activeJob?.tabs, uiStep]);

  const previewRows: PreviewTabRow[] = useMemo(() => {
    const tab = activePreviewTabs.find((row) => row.key === previewTab);
    return tab?.rows ?? [];
  }, [activePreviewTabs, previewTab]);

  const mappingFields = MAPPING_FIELDS[dataset];

  const previewShowsErrorColumns = PREVIEW_ERROR_COLUMN_TABS.has(previewTab);

  useEffect(() => {
    setPreviewPage(1);
  }, [previewTab, activeJob?.id]);

  const historyItems = history?.items ?? [];
  const historyPageCount = Math.max(
    1,
    Math.ceil(historyItems.length / HISTORY_JOBS_PER_PAGE),
  );

  useEffect(() => {
    if (historyPage > historyPageCount) {
      setHistoryPage(historyPageCount);
    }
  }, [historyPage, historyPageCount]);

  const pagedHistoryItems = useMemo(() => {
    const start = (historyPage - 1) * HISTORY_JOBS_PER_PAGE;
    return historyItems.slice(start, start + HISTORY_JOBS_PER_PAGE);
  }, [historyItems, historyPage]);

  const previewTableEntries = useMemo(() => {
    if (previewShowsErrorColumns) {
      return previewRows.flatMap((row) =>
        row.errors.map((error, index) => ({
          kind: "error" as const,
          row,
          error,
          key: `${row.row_number}-${index}`,
        })),
      );
    }
    return previewRows.map((row) => ({
      kind: "summary" as const,
      row,
      key: String(row.row_number),
    }));
  }, [previewRows, previewShowsErrorColumns]);

  const previewPageCount = Math.max(
    1,
    Math.ceil(previewTableEntries.length / PREVIEW_ROWS_PER_PAGE),
  );

  useEffect(() => {
    if (previewPage > previewPageCount) {
      setPreviewPage(previewPageCount);
    }
  }, [previewPage, previewPageCount]);

  const pagedPreviewTableEntries = useMemo(() => {
    const start = (previewPage - 1) * PREVIEW_ROWS_PER_PAGE;
    return previewTableEntries.slice(start, start + PREVIEW_ROWS_PER_PAGE);
  }, [previewTableEntries, previewPage]);

  const preventFileDropNavigation = useCallback((event: DragEvent) => {
    event.preventDefault();
    event.stopPropagation();
  }, []);

  const onUploadDrop = useCallback(
    (event: DragEvent) => {
      preventFileDropNavigation(event);
      setUploadDragActive(false);
      if (!canImport || uploading) {
        return;
      }
      const file = event.dataTransfer.files[0];
      if (file) {
        void onUploadFile(file);
      }
    },
    [canImport, onUploadFile, preventFileDropNavigation, uploading],
  );

  return (
    <ModuleFrame
      eyebrow="Administration"
      title="Import / Export"
      description={PAGE_DESCRIPTION}
      hideModuleSentence
    >
      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {loadingOverview ? (
          <>
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
          </>
        ) : overviewError ? (
          <p className="sm:col-span-3 text-sm text-destructive" role="alert">
            {overviewError}
          </p>
        ) : (
          <>
            <div className="rounded-xl border border-border bg-card p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Preview jobs
              </p>
              <p className="mt-1 font-display text-3xl font-semibold tabular-nums">
                {summary?.preview_jobs ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-border bg-card p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Completed imports
              </p>
              <p className="mt-1 font-display text-3xl font-semibold tabular-nums">
                {summary?.completed_jobs ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-border bg-card p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Last transfer
              </p>
              <p className="mt-1 text-sm font-medium">
                {summary?.last_job
                  ? `${datasetLabel(summary.last_job.dataset)} · ${formatWhen(summary.last_job.created_at)}`
                  : "None yet"}
              </p>
              {summary?.last_job ? (
                <p className="mt-1 text-xs text-muted-foreground capitalize">
                  {summary.last_job.status}
                </p>
              ) : null}
            </div>
          </>
        )}
      </section>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.35fr_1fr]">
        <section className="rounded-xl border border-border bg-card p-6">
          <div className="flex items-center gap-2">
            <HugeiconsIcon icon={Upload04Icon} className="size-5 text-primary" />
            <h2 className="font-display text-xl font-semibold">Import records</h2>
          </div>
          {!canImport ? (
            <p className="mt-3 text-sm text-muted-foreground">
              Your role can review import history and error reports. Upload and confirm
              require Library Administrator access.
            </p>
          ) : null}

          <ol className="mt-4 flex flex-wrap items-center gap-2 text-xs">
            {visibleSteps.map((step, index) => {
              const active = uiStep === step;
              const done =
                IMPORT_STEP_ORDER.indexOf(uiStep) > IMPORT_STEP_ORDER.indexOf(step);
              return (
                <li key={step} className="flex items-center gap-2">
                  {index > 0 ? (
                    <span
                      className={`hidden h-px w-4 sm:inline ${
                        done || active ? "bg-primary" : "bg-border"
                      }`}
                      aria-hidden
                    />
                  ) : null}
                  <span
                    className={`grid size-6 place-items-center rounded-full text-[0.65rem] font-bold ${
                      active
                        ? "bg-primary text-primary-foreground"
                        : done
                          ? "bg-emerald-600 text-white"
                          : "border border-border text-muted-foreground"
                    }`}
                    aria-current={active ? "step" : undefined}
                  >
                    {done ? "✓" : index + 1}
                  </span>
                  <span className={active ? "font-semibold" : "text-muted-foreground"}>
                    {IMPORT_STEP_LABELS[step]}
                  </span>
                </li>
              );
            })}
          </ol>

          {importError ? (
            <p className="mt-4 rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive" role="alert">
              {importError}
            </p>
          ) : null}

          {(uiStep === "choose" || uiStep === "upload") && (
            <div className="mt-6 space-y-4">
              <fieldset disabled={!canImport}>
                <legend className="text-sm font-semibold">Dataset</legend>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {DATASET_OPTIONS.map((option) => (
                    <label
                      key={option.id}
                      className="cursor-pointer rounded-lg border p-3 has-[:checked]:border-primary has-[:checked]:bg-primary/5"
                    >
                      <input
                        type="radio"
                        name="import-dataset"
                        className="sr-only"
                        checked={dataset === option.id}
                        onChange={() => {
                          setDataset(option.id);
                          resetImport();
                        }}
                      />
                      <p className="text-sm font-semibold">{option.label}</p>
                      <p className="text-xs text-muted-foreground">{option.description}</p>
                    </label>
                  ))}
                </div>
              </fieldset>

              {dataset === "student_academic" ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className="text-sm font-medium" htmlFor="import-level">
                      Educational level
                    </label>
                    <Select
                      value={educationalLevel}
                      onValueChange={(value) => {
                        if (value) {
                          setEducationalLevel(value);
                        }
                      }}
                      disabled={!canImport}
                    >
                      <SelectTrigger id="import-level" className="mt-1 w-full">
                        <SelectValue placeholder="Level" />
                      </SelectTrigger>
                      <SelectContent>
                        {EDUCATIONAL_LEVEL_OPTIONS.map((level) => (
                          <SelectItem key={level.code} value={level.code}>
                            {level.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div>
                    <label className="text-sm font-medium" htmlFor="import-year">
                      Academic year (optional)
                    </label>
                    <Input
                      id="import-year"
                      className="mt-1"
                      value={academicYear}
                      onChange={(event) => setAcademicYear(event.target.value)}
                      placeholder="2026-2027"
                      disabled={!canImport}
                    />
                  </div>
                </div>
              ) : null}

              <div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!canImport}
                  onClick={() => goToStep("upload")}
                >
                  Continue to upload
                </Button>
              </div>

              {uiStep === "upload" || canImport ? (
                <div
                  className={`mt-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
                    canImport
                      ? uploadDragActive
                        ? "border-primary bg-primary/5"
                        : "border-primary/30 hover:border-primary"
                      : "opacity-50"
                  }`}
                  onDragEnter={preventFileDropNavigation}
                  onDragOver={(event) => {
                    preventFileDropNavigation(event);
                    if (canImport) {
                      setUploadDragActive(true);
                    }
                  }}
                  onDragLeave={(event) => {
                    preventFileDropNavigation(event);
                    setUploadDragActive(false);
                  }}
                  onDrop={onUploadDrop}
                >
                  <label
                    className={`flex cursor-pointer flex-col items-center gap-2 ${
                      canImport ? "" : "pointer-events-none"
                    }`}
                  >
                    <HugeiconsIcon icon={Upload04Icon} className="size-10 text-primary" />
                    <span className="text-sm font-semibold">
                      Drop a CSV or XLSX file, or browse
                    </span>
                    <span className="text-xs text-muted-foreground">Up to 5 MB</span>
                    <input
                      type="file"
                      className="sr-only"
                      accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                      disabled={!canImport || uploading}
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        if (file) {
                          void onUploadFile(file);
                        }
                        event.target.value = "";
                      }}
                    />
                  </label>
                </div>
              ) : null}
              {uploadPhase === "sending" ? (
                <Progress value={uploadPercentValue} className="mt-3">
                  <div className="flex items-center justify-between gap-2">
                    <ProgressLabel>Upload progress</ProgressLabel>
                    <ProgressValue />
                  </div>
                </Progress>
              ) : null}
              {uploadPhase === "validating" ? (
                <p className="text-sm text-muted-foreground">
                  Uploading and validating…
                </p>
              ) : null}
            </div>
          )}

          {uiStep === "map" && activeJob ? (
            <div className="mt-6 space-y-4">
              <p className="text-sm">
                <span className="font-semibold">{activeJob.filename}</span>
                {isImportCounts(activeJob.counts) ? (
                  <span className="text-muted-foreground">
                    {" "}
                    · {formatImportCountsSummary(activeJob.counts)}
                  </span>
                ) : null}
              </p>
              <div className="overflow-x-auto rounded-lg border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>File column</TableHead>
                      <TableHead>Maps to</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {activeJob.headers.map((header) => (
                      <TableRow key={header}>
                        <TableCell className="font-mono text-xs">{header}</TableCell>
                        <TableCell>
                          <Select
                            value={draftMapping[header] ?? ""}
                            onValueChange={(value) =>
                              setDraftMapping((prev) => {
                                const next = { ...prev };
                                if (!value || value === "__none__") {
                                  delete next[header];
                                } else {
                                  next[header] = value;
                                }
                                return next;
                              })
                            }
                            disabled={!canImport}
                          >
                            <SelectTrigger className="w-full max-w-xs">
                              <SelectValue placeholder="Skip" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="__none__">Skip</SelectItem>
                              {mappingFields.map((field) => (
                                <SelectItem key={field} value={field}>
                                  {field}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" onClick={resetImport}>
                  Start over
                </Button>
                <Button
                  type="button"
                  disabled={!canImport || mappingBusy}
                  onClick={() => void saveMapping()}
                >
                  {mappingBusy ? "Validating…" : "Save mapping and preview"}
                </Button>
              </div>
            </div>
          ) : null}

          {uiStep === "validate" ? (
            <p className="mt-6 text-sm text-muted-foreground">Validating rows…</p>
          ) : null}

          {(uiStep === "preview" || uiStep === "confirm") && activeJob ? (
            <div className="mt-6 space-y-4">
              <p className="text-sm text-muted-foreground">
                {isImportCounts(activeJob.counts)
                  ? formatImportCountsSummary(activeJob.counts)
                  : formatCountsForJob(activeJob.direction, activeJob.counts)}
                {activeJob.preview_expires_at ? (
                  <>
                    {" "}
                    · Preview expires {formatWhen(activeJob.preview_expires_at)}
                  </>
                ) : null}
              </p>
              <div className="flex flex-wrap gap-2">
                {activePreviewTabs.map((tab) => (
                  <Button
                    key={tab.key}
                    type="button"
                    size="sm"
                    variant={previewTab === tab.key ? "default" : "outline"}
                    onClick={() => setPreviewTab(tab.key)}
                  >
                    {PREVIEW_TAB_LABELS[tab.key] ?? tab.key} ({tab.count})
                  </Button>
                ))}
              </div>
              <div className="max-h-80 overflow-auto rounded-lg border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      {previewShowsErrorColumns ? (
                        <>
                          <TableHead>Source file</TableHead>
                          <TableHead>Row</TableHead>
                          <TableHead>Student ID</TableHead>
                          <TableHead>Field</TableHead>
                          <TableHead>Reason</TableHead>
                        </>
                      ) : (
                        <>
                          <TableHead>Row</TableHead>
                          <TableHead>Summary</TableHead>
                          <TableHead>Status</TableHead>
                        </>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {previewRows.length === 0 ? (
                      <TableRow>
                        <TableCell
                          colSpan={previewShowsErrorColumns ? 5 : 3}
                          className="text-muted-foreground"
                        >
                          No rows in this tab.
                        </TableCell>
                      </TableRow>
                    ) : previewShowsErrorColumns ? (
                      pagedPreviewTableEntries.map((entry) =>
                        entry.kind === "error" ? (
                          <PreviewErrorRow
                            key={entry.key}
                            row={entry.row}
                            error={entry.error}
                          />
                        ) : null,
                      )
                    ) : (
                      pagedPreviewTableEntries.map((entry) =>
                        entry.kind === "summary" ? (
                          <TableRow key={entry.key}>
                            <TableCell>{entry.row.row_number}</TableCell>
                            <TableCell className="max-w-md truncate text-xs">
                              {rowSummary(entry.row)}
                            </TableCell>
                            <TableCell className="capitalize text-xs">
                              {entry.row.classification}
                            </TableCell>
                          </TableRow>
                        ) : null,
                      )
                    )}
                  </TableBody>
                </Table>
              </div>
              {previewTableEntries.length > PREVIEW_ROWS_PER_PAGE ? (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs text-muted-foreground">
                    Rows {(previewPage - 1) * PREVIEW_ROWS_PER_PAGE + 1}–
                    {Math.min(
                      previewPage * PREVIEW_ROWS_PER_PAGE,
                      previewTableEntries.length,
                    )}{" "}
                    of {previewTableEntries.length}
                  </p>
                  <CatalogPagination
                    page={previewPage}
                    total={previewTableEntries.length}
                    perPage={PREVIEW_ROWS_PER_PAGE}
                    hasNext={previewPage < previewPageCount}
                    onPage={setPreviewPage}
                  />
                </div>
              ) : null}
              <PreviewFooter
                canImport={canImport}
                onBack={() => setUiStep("map")}
                onOpenConfirm={() => {
                  setConfirmAcknowledged(false);
                  setConfirmError(null);
                  setConfirmOpen(true);
                  setUiStep("confirm");
                  goToStep("confirm");
                }}
              />
            </div>
          ) : null}

          {uiStep === "completed" && activeJob ? (
            <div className="mt-6 rounded-lg bg-emerald-50 px-4 py-6 text-center dark:bg-emerald-950/30">
              <p className="font-display text-xl font-semibold text-emerald-800 dark:text-emerald-200">
                Import completed
              </p>
              <p className="mt-1 text-sm text-muted-foreground">
                {isImportCounts(activeJob.counts)
                  ? formatImportCountsSummary(activeJob.counts)
                  : null}
              </p>
              <Button type="button" className="mt-4" onClick={resetImport}>
                Import another file
              </Button>
            </div>
          ) : null}
        </section>

        <section className="space-y-6">
          <div className="rounded-xl border border-border bg-card p-6">
            <div className="flex items-center gap-2">
              <HugeiconsIcon icon={Download04Icon} className="size-5 text-primary" />
              <h2 className="font-display text-xl font-semibold">Export data</h2>
            </div>
            <p className="mt-2 text-sm text-muted-foreground">
              CSV and XLSX exports use UTF-8 with BOM. Academic catalog datasets export in full.
              Student academic exports honor the filters below.
            </p>
            {!canExport ? (
              <p className="mt-2 text-sm text-muted-foreground">
                Export requires Library Administrator access.
              </p>
            ) : null}
            <StudentAcademicExportFilters
              state={exportFilters}
              onChange={setExportFilters}
              disabled={!canExport}
              patronOptions={patronOptionsQuery.data}
              patronOptionsError={patronOptionsQuery.isError}
              academicOptions={exportAcademicOptionsQuery.data}
              academicOptionsError={exportAcademicOptionsQuery.isError}
            />
            <ul className="mt-4 divide-y rounded-lg border">
              {DATASET_OPTIONS.map((option) => (
                <li
                  key={option.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                >
                  <div>
                    <p className="text-sm font-semibold">{option.label}</p>
                    <p className="text-xs text-muted-foreground">{option.description}</p>
                  </div>
                  <div className="flex gap-2">
                    {(["csv", "xlsx"] as ExportFormat[]).map((format) => (
                      <Button
                        key={format}
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={!canExport || exportBusy === `${option.id}-${format}`}
                        onClick={() => {
                          const key = `${option.id}-${format}`;
                          setExportBusy(key);
                          void downloadAcademicExport({
                            dataset: option.id,
                            format,
                            filters:
                              option.id === "student_academic"
                                ? buildExportRequestFilters(exportFilters)
                                : undefined,
                          })
                            .then((count) => {
                              toast.success(
                                count != null
                                  ? `Exported ${count} rows as ${format.toUpperCase()}.`
                                  : `Export downloaded (${format.toUpperCase()}).`,
                              );
                              void refreshOverview();
                            })
                            .catch((err: unknown) => {
                              toast.error(
                                err instanceof Error ? err.message : "Export failed.",
                              );
                            })
                            .finally(() => setExportBusy(null));
                        }}
                      >
                        {format.toUpperCase()}
                      </Button>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          </div>

          {canUpdatePrograms ? <ProgramCatalogEditor /> : null}

          <div className="rounded-xl border border-border bg-card p-6">
            <div className="flex items-center gap-2">
              <HugeiconsIcon icon={ArrowReloadHorizontalIcon} className="size-5 text-primary" />
              <h2 className="font-display text-xl font-semibold">Templates</h2>
            </div>
            <p className="mt-2 text-sm text-muted-foreground">
              Download import templates with required columns and sample values.
            </p>
            {!canImport ? (
              <p className="mt-2 text-sm text-muted-foreground">
                Template download requires import permission.
              </p>
            ) : null}
            <ul className="mt-4 space-y-2">
              {DATASET_OPTIONS.map((option) => (
                <li
                  key={option.id}
                  className="flex flex-wrap items-center justify-between gap-2 text-sm"
                >
                  <span>{option.label}</span>
                  <TemplateFormatButtons
                    canImport={canImport}
                    dataset={option.id}
                  />
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>

      <section className="mt-6 rounded-xl border border-border bg-card p-6">
        <h2 className="font-display text-xl font-semibold">Recent activity</h2>
        {loadingOverview && !history ? (
          <Skeleton className="mt-4 h-32 w-full" />
        ) : history?.items.length === 0 ? (
          <p className="mt-4 text-sm text-muted-foreground">No transfers yet.</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <Table className="min-w-[68rem]">
              <TableHeader>
                <TableRow>
                  <TableHead>Job ID</TableHead>
                  <TableHead>When</TableHead>
                  <TableHead>Dataset</TableHead>
                  <TableHead>File</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="min-w-[14rem]">Counts</TableHead>
                  <TableHead>Actor</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {pagedHistoryItems.map((item) => (
                  <TableRow key={item.id}>
                    <TableCell
                      className="max-w-[8rem] truncate font-mono text-xs"
                      title={item.id}
                    >
                      {item.id}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-xs">
                      {formatWhen(item.created_at)}
                    </TableCell>
                    <TableCell className="min-w-[8rem] max-w-[11rem] whitespace-normal text-xs">
                      {datasetLabel(item.dataset)}
                    </TableCell>
                    <TableCell
                      className="max-w-[12rem] truncate text-xs"
                      title={item.filename ?? undefined}
                    >
                      {item.filename ?? "none"}
                    </TableCell>
                    <TableCell className="capitalize text-xs">{item.status}</TableCell>
                    <TableCell className="min-w-[14rem] max-w-[18rem] whitespace-normal break-words text-xs text-muted-foreground">
                      {formatCountsForJob(item.direction, item.counts)}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-xs">
                      {item.actor?.display_name ?? "none"}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => void openHistoryJob(item.id)}
                      >
                        View
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
        {historyItems.length > HISTORY_JOBS_PER_PAGE ? (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">
              Jobs {(historyPage - 1) * HISTORY_JOBS_PER_PAGE + 1}–
              {Math.min(
                historyPage * HISTORY_JOBS_PER_PAGE,
                historyItems.length,
              )}{" "}
              of {historyItems.length}
            </p>
            <CatalogPagination
              page={historyPage}
              total={historyItems.length}
              perPage={HISTORY_JOBS_PER_PAGE}
              hasNext={historyPage < historyPageCount}
              onPage={setHistoryPage}
            />
          </div>
        ) : null}

        {selectedHistoryId ? (
          <div className="mt-6 rounded-lg border bg-muted/30 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold">Job detail</p>
              <div className="flex gap-2">
                {historyDetail?.direction === "import" ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      void downloadImportErrorReport(selectedHistoryId).catch(
                        (err: unknown) =>
                          toast.error(
                            err instanceof Error ? err.message : "Download failed.",
                          ),
                      );
                    }}
                  >
                    Error report
                  </Button>
                ) : historyDetail?.direction === "export" ? (
                  <span className="self-center text-xs text-muted-foreground">
                    Error reports apply to import jobs only.
                  </span>
                ) : null}
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setSelectedHistoryId(null);
                    setHistoryDetail(null);
                  }}
                >
                  Close
                </Button>
              </div>
            </div>
            {historyDetailLoading ? (
              <p className="mt-2 text-sm text-muted-foreground">Loading…</p>
            ) : historyDetail ? (
              <div className="mt-2 space-y-1 text-sm text-muted-foreground">
                <p className="font-mono text-xs">{historyDetail.id}</p>
                <p>
                  {datasetLabel(historyDetail.dataset)} · {historyDetail.status} ·{" "}
                  {formatCountsForJob(historyDetail.direction, historyDetail.counts)}
                </p>
              </div>
            ) : null}
          </div>
        ) : null}
      </section>

      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Confirm import</DialogTitle>
            <DialogDescription>
              Overlays and catalog rows will be written in one transaction. Review the
              expected inserts and updates before you execute.
            </DialogDescription>
          </DialogHeader>
          {activeJob && isImportCounts(activeJob.counts) ? (
            <ul className="space-y-1 text-sm">
              <li>
                Expected inserts:{" "}
                <strong>{countExpectedInserts(activeJob.tabs)}</strong>
              </li>
              <li>
                Expected updates: <strong>{activeJob.counts.to_update}</strong>
              </li>
              <li>
                Unmatched (skipped): <strong>{activeJob.counts.unmatched}</strong>
              </li>
              <li>
                Invalid (skipped): <strong>{activeJob.counts.invalid}</strong>
              </li>
            </ul>
          ) : null}
          {confirmError ? (
            <p className="text-sm text-destructive" role="alert">
              {confirmError}
            </p>
          ) : null}
          <label className="mt-3 flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={confirmAcknowledged}
              onChange={(event) => setConfirmAcknowledged(event.target.checked)}
            />
            <span>
              I reviewed the preview and approve writing valid and update rows to ULMS.
            </span>
          </label>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setConfirmOpen(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              disabled={!confirmAcknowledged || executing || !canImport}
              onClick={() => void runConfirm()}
            >
              {executing ? "Executing…" : "Execute import"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </ModuleFrame>
  );
}

function PreviewErrorRow({
  row,
  error,
}: {
  row: PreviewTabRow;
  error: PreviewRowError;
}) {
  const sourceFile = error.source_file || "none";
  const rowNumber = error.row_number ?? row.row_number;
  const studentId = error.student_id || row.student_id || "none";
  const field = error.field || "none";
  const reason = error.reason;
  return (
    <TableRow>
      <TableCell className="max-w-[8rem] truncate text-xs">{sourceFile}</TableCell>
      <TableCell className="text-xs">{rowNumber}</TableCell>
      <TableCell className="text-xs">{studentId || "none"}</TableCell>
      <TableCell className="text-xs">{field}</TableCell>
      <TableCell className="max-w-md text-xs">{reason}</TableCell>
    </TableRow>
  );
}

function PreviewFooter({
  canImport,
  onBack,
  onOpenConfirm,
}: {
  canImport: boolean;
  onBack: () => void;
  onOpenConfirm: () => void;
}) {
  return (
    <div className="flex flex-wrap justify-between gap-2">
      <Button type="button" variant="outline" onClick={onBack}>
        Edit mapping
      </Button>
      <Button type="button" disabled={!canImport} onClick={onOpenConfirm}>
        Review and confirm
      </Button>
    </div>
  );
}

function TemplateFormatButtons({
  canImport,
  dataset,
}: {
  canImport: boolean;
  dataset: ImportDataset;
}) {
  return (
    <div className="flex gap-2">
      {(["csv", "xlsx"] as ExportFormat[]).map((format) => (
        <Button
          key={format}
          type="button"
          size="sm"
          variant="outline"
          disabled={!canImport}
          onClick={() => {
            void downloadImportTemplate(dataset, format).catch((err: unknown) =>
              toast.error(err instanceof Error ? err.message : "Download failed."),
            );
          }}
        >
          {format.toUpperCase()}
        </Button>
      ))}
    </div>
  );
}