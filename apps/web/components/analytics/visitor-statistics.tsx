"use client";

import Link from "next/link";
import {
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, XAxis, YAxis } from "recharts";

import { apiErrorMessage } from "@/components/circulation/api-error";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  exportAnalyticsReport,
  fetchAnalyticsCharts,
  fetchAnalyticsRankings,
  fetchAnalyticsRecords,
  fetchAnalyticsReport,
  fetchAnalyticsStudent,
  fetchAnalyticsSummary,
  type AnalyticsCharts,
  type AnalyticsExportFormat,
  type AnalyticsRankingRow,
  type AnalyticsRecordItem,
  analyticsReportSummaryEntries,
  isAnalyticsReportPreviewEmpty,
  type AnalyticsReport,
  type AnalyticsStudent,
} from "@/lib/attendance/analytics-api";
import {
  ANALYTICS_PRESET_OPTIONS,
  analyticsQuery,
  presetLabel,
  type AnalyticsPreset,
} from "@/lib/attendance/analytics-range";
import {
  ANALYTICS_GROUP_OPTIONS,
  ANALYTICS_REPORT_OPTIONS,
  ANALYTICS_STATUS_OPTIONS,
  analyticsGroupSelectLabel,
  analyticsLocationSelectLabel,
  analyticsReportSelectLabel,
  analyticsStatusSelectLabel,
  type AnalyticsRankingGroup,
  type AnalyticsRecordsStatus,
} from "@/lib/attendance/analytics-select-labels";
import {
  formatAttendanceTimestamp,
  formatElapsed,
  visitDisplayName,
} from "@/lib/attendance/format";

type VisitorStatisticsProps = {
  permissions: string[];
};

const RECORDS_VIEW_PERMISSION = "attendance.records.view";
const RECORDS_EXPORT_PERMISSION = "attendance.records.export";

const RECORDS_ONLY_REPORT_IDS = new Set([
  "student_history",
  "active",
  "stale",
]);

const REPORT_COLUMN_LABELS: Record<string, string> = {
  koha_patron_id: "Patron id",
  patron_label: "Name",
  unique_visitors: "Unique visitors",
  completed_hours: "Completed hours",
  check_ins: "Check-ins",
  check_in_at: "Check-in",
  check_out_at: "Check-out",
  duration_seconds: "Duration",
  elapsed_seconds: "Elapsed",
  visit_status: "Status",
  active_open: "Active open",
};

function visibleReportOptions(canViewRecords: boolean) {
  return ANALYTICS_REPORT_OPTIONS.filter(
    (option) =>
      canViewRecords || !RECORDS_ONLY_REPORT_IDS.has(option.id),
  );
}

function reportColumnLabel(key: string): string {
  return (
    REPORT_COLUMN_LABELS[key] ??
    key
      .split("_")
      .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
      .join(" ")
  );
}

function formatReportFilters(filters: AnalyticsReport["filters"]): string {
  const preset =
    filters.preset === "custom"
      ? "Custom"
      : presetLabel(filters.preset as AnalyticsPreset);
  const parts = [`Preset ${preset.toLowerCase()}`];
  if (filters.start) {
    parts.push(`start ${filters.start}`);
  }
  if (filters.end) {
    parts.push(`end ${filters.end}`);
  }
  parts.push(
    filters.location ? `location ${filters.location}` : "all locations",
  );
  return parts.join(", ");
}

function reportMetadataLine(report: AnalyticsReport): string {
  const segments = [
    report.title,
    report.source,
    `Generated ${formatAttendanceTimestamp(report.generated_at)} ${report.timezone}`,
    formatReportFilters(report.filters),
    report.inclusion,
  ];
  if (report.freshness === "computed_at_generation") {
    segments.push("Computed at generation time.");
  }
  return segments.join(". ");
}

function formatReportCell(column: string, value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  if (column === "check_in_at" || column === "check_out_at") {
    return formatAttendanceTimestamp(String(value));
  }
  if (
    (column === "duration_seconds" || column === "elapsed_seconds") &&
    typeof value === "number"
  ) {
    return formatDurationSeconds(value);
  }
  if (column === "completed_hours" && typeof value === "number") {
    return formatHoursValue(value);
  }
  if (column === "stale" && typeof value === "boolean") {
    return value ? "Yes" : "No";
  }
  if (column === "visit_status" && typeof value === "string") {
    return VISIT_STATUS_LABELS[value] ?? value;
  }
  if (typeof value === "number") {
    return value.toLocaleString();
  }
  return String(value);
}

const VISIT_STATUS_LABELS: Record<string, string> = {
  active: "Active",
  completed: "Completed",
  needs_review: "Needs review",
  corrected: "Corrected",
};

function formatHoursValue(value: number): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function appendAnalyticsParams(
  baseQuery: string,
  extra: Record<string, string | undefined>,
): string {
  const params = new URLSearchParams(baseQuery);
  for (const [key, raw] of Object.entries(extra)) {
    const value = raw?.trim();
    if (value) {
      params.set(key, value);
    }
  }
  return params.toString();
}

function formatDurationSeconds(seconds: number): string {
  const hours = Math.floor(seconds / 3_600);
  const minutes = Math.floor((seconds % 3_600) / 60);
  if (hours > 0) {
    return `${hours}h ${minutes}m`;
  }
  return `${minutes}m`;
}

function formatAnalyticsCheckoutAt(value: string | null | undefined): string {
  if (!value) {
    return "None";
  }
  return formatAttendanceTimestamp(value);
}

function visitDurationLabel(
  item: AnalyticsRecordItem,
  nowMs: number,
): string {
  if (item.duration_kind === "open") {
    return `${formatElapsed(item.check_in_at, nowMs)} Open`;
  }
  if (
    item.duration_kind === "completed" &&
    item.duration_seconds !== null
  ) {
    return formatDurationSeconds(item.duration_seconds);
  }
  return "None";
}

function StaleBadge() {
  return (
    <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-300">
      Stale
    </span>
  );
}

function activateRowKeyboard(
  event: KeyboardEvent<HTMLTableRowElement>,
  action: () => void,
) {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    action();
  }
}

const HOUR_CHART_CONFIG = {
  check_ins: { label: "Check-ins", color: "var(--chart-1)" },
} satisfies ChartConfig;

const VISITS_CHART_CONFIG = {
  visits: { label: "Visits", color: "var(--chart-1)" },
} satisfies ChartConfig;

const SUMMARY_CARDS = [
  {
    key: "active_students" as const,
    title: "Active students",
    hint: "Visits open now",
    format: (value: number) => value.toLocaleString(),
  },
  {
    key: "total_visits" as const,
    title: "Total visits",
    hint: undefined,
    format: (value: number) => value.toLocaleString(),
  },
  {
    key: "unique_visitors" as const,
    title: "Unique visitors",
    hint: undefined,
    format: (value: number) => value.toLocaleString(),
  },
  {
    key: "completed_hours" as const,
    title: "Completed hours",
    hint: undefined,
    format: (value: number) =>
      value.toLocaleString(undefined, { maximumFractionDigits: 2 }),
  },
];

function breakdownChartTitle(grouping: AnalyticsCharts["breakdown_grouping"]): string {
  return grouping === "department"
    ? "Visits by department"
    : "Visits by location";
}

function breakdownAxisLabel(
  grouping: AnalyticsCharts["breakdown_grouping"],
): string {
  return grouping === "department" ? "Department" : "Location";
}

function LoadingText() {
  return <p className="text-sm text-muted-foreground">Loading</p>;
}

function EmptyText() {
  return (
    <p className="text-sm text-muted-foreground">No visits in this range.</p>
  );
}

function ErrorRetry({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-destructive" role="alert">
        {apiErrorMessage(error)}
      </p>
      <Button type="button" variant="outline" size="sm" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

type ChartSectionProps = {
  title: string;
  rangeLabel: string | undefined;
  loading: boolean;
  error: unknown;
  empty: boolean;
  hasData: boolean;
  onRetry: () => void;
  chart: ReactNode;
  table: ReactNode;
};

function ChartSection({
  title,
  rangeLabel,
  loading,
  error,
  empty,
  hasData,
  onRetry,
  chart,
  table,
}: ChartSectionProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {rangeLabel ? <CardDescription>{rangeLabel}</CardDescription> : null}
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {loading && !hasData ? (
          <LoadingText />
        ) : error && !hasData ? (
          <ErrorRetry error={error} onRetry={onRetry} />
        ) : empty ? (
          <EmptyText />
        ) : (
          <>
            {chart}
            {table}
          </>
        )}
        {error && hasData ? (
          <ErrorRetry error={error} onRetry={onRetry} />
        ) : null}
      </CardContent>
    </Card>
  );
}

export function VisitorStatistics({ permissions }: VisitorStatisticsProps) {
  const canViewRecords = permissions.includes(RECORDS_VIEW_PERMISSION);
  const canExportReports = permissions.includes(RECORDS_EXPORT_PERMISSION);

  const [preset, setPreset] = useState<AnalyticsPreset>("today");
  const [customStart, setCustomStart] = useState("");
  const [customEnd, setCustomEnd] = useState("");
  const [location, setLocation] = useState("all");
  const [rankingGroup, setRankingGroup] =
    useState<AnalyticsRankingGroup>("student");
  const [recordsStatus, setRecordsStatus] =
    useState<AnalyticsRecordsStatus>("all");
  const [recordsSearch, setRecordsSearch] = useState("");
  const recordsFilterKey = useMemo(
    () => `${preset}|${customStart}|${customEnd}|${location}`,
    [preset, customStart, customEnd, location],
  );
  const [recordsPageByFilter, setRecordsPageByFilter] = useState({
    key: recordsFilterKey,
    page: 1,
  });
  const [prevRecordsFilterKey, setPrevRecordsFilterKey] =
    useState(recordsFilterKey);
  if (recordsFilterKey !== prevRecordsFilterKey) {
    setPrevRecordsFilterKey(recordsFilterKey);
    setRecordsPageByFilter({ key: recordsFilterKey, page: 1 });
  }
  const recordsPage =
    recordsPageByFilter.key === recordsFilterKey
      ? recordsPageByFilter.page
      : 1;
  const setRecordsPage = (page: number | ((current: number) => number)) => {
    setRecordsPageByFilter((current) => {
      const nextPage =
        typeof page === "function"
          ? page(current.key === recordsFilterKey ? current.page : 1)
          : page;
      return { key: recordsFilterKey, page: nextPage };
    });
  };
  const [sheetOpen, setSheetOpen] = useState(false);
  const [selectedPatronId, setSelectedPatronId] = useState<string | null>(null);
  const [studentSheetFromRecords, setStudentSheetFromRecords] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [reportId, setReportId] = useState("daily");
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [exportingFormat, setExportingFormat] =
    useState<AnalyticsExportFormat | null>(null);

  const activeReportId =
    !canViewRecords && RECORDS_ONLY_REPORT_IDS.has(reportId)
      ? "daily"
      : reportId;

  useEffect(() => {
    if (!canViewRecords) {
      return;
    }
    const timer = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, [canViewRecords]);

  const queryString = useMemo(
    () =>
      analyticsQuery({
        preset,
        start: customStart || undefined,
        end: customEnd || undefined,
        location,
      }),
    [preset, customStart, customEnd, location],
  );

  const rankingsQueryString = useMemo(
    () =>
      appendAnalyticsParams(queryString, {
        group: rankingGroup,
      }),
    [queryString, rankingGroup],
  );

  const recordsQueryString = useMemo(
    () =>
      appendAnalyticsParams(queryString, {
        status: recordsStatus === "all" ? undefined : recordsStatus,
        q: recordsSearch.trim() || undefined,
        page: String(recordsPage),
      }),
    [queryString, recordsStatus, recordsSearch, recordsPage],
  );

  const studentQueryString = useMemo(() => {
    if (!studentSheetFromRecords) {
      return queryString;
    }
    return appendAnalyticsParams(queryString, {
      status: recordsStatus === "all" ? undefined : recordsStatus,
    });
  }, [queryString, recordsStatus, studentSheetFromRecords]);

  const summaryQuery = useQuery({
    queryKey: ["attendance", "analytics", "summary", queryString],
    queryFn: () => fetchAnalyticsSummary(queryString),
    placeholderData: (previous) => previous,
    retry: false,
  });

  const chartsQuery = useQuery({
    queryKey: ["attendance", "analytics", "charts", queryString],
    queryFn: () => fetchAnalyticsCharts(queryString),
    placeholderData: (previous) => previous,
    retry: false,
  });

  const rankingsQuery = useQuery({
    queryKey: ["attendance", "analytics", "rankings", rankingsQueryString],
    queryFn: () => fetchAnalyticsRankings(rankingsQueryString),
    enabled: canViewRecords,
    placeholderData: (previous) => previous,
    retry: false,
  });

  const recordsQuery = useQuery({
    queryKey: ["attendance", "analytics", "records", recordsQueryString],
    queryFn: () => fetchAnalyticsRecords(recordsQueryString),
    enabled: canViewRecords,
    placeholderData: (previous) => previous,
    retry: false,
  });

  const studentQuery = useQuery({
    queryKey: [
      "attendance",
      "analytics",
      "student",
      selectedPatronId,
      studentQueryString,
    ],
    queryFn: () =>
      fetchAnalyticsStudent(selectedPatronId!, studentQueryString),
    enabled: canViewRecords && sheetOpen && selectedPatronId !== null,
    retry: false,
  });

  const reportQuery = useQuery({
    queryKey: ["attendance", "analytics", "report", activeReportId, queryString],
    queryFn: () => fetchAnalyticsReport(activeReportId, queryString),
    placeholderData: (previous) => previous,
    retry: false,
  });

  const summary = summaryQuery.isPlaceholderData
    ? undefined
    : summaryQuery.data;
  const charts = chartsQuery.isPlaceholderData ? undefined : chartsQuery.data;
  const locations = summary?.locations ?? [];
  const rangeSummaryEmpty =
    summary !== undefined && summary.total_visits === 0;

  const summaryLoading =
    summaryQuery.isPending || summaryQuery.isPlaceholderData;
  const summaryError = summaryQuery.isError ? summaryQuery.error : null;
  const summaryFailed =
    summaryError !== null && summary === undefined && !summaryLoading;
  const chartsLoading =
    chartsQuery.isPending || chartsQuery.isPlaceholderData;
  const chartsError = chartsQuery.isError ? chartsQuery.error : null;
  const chartsEmpty = charts?.empty ?? false;

  const rankings = rankingsQuery.isPlaceholderData
    ? undefined
    : rankingsQuery.data;
  const rankingsLoading =
    rankingsQuery.isPending || rankingsQuery.isPlaceholderData;
  const rankingsError = rankingsQuery.isError ? rankingsQuery.error : null;

  const records = recordsQuery.isPlaceholderData ? undefined : recordsQuery.data;
  const recordsLoading =
    recordsQuery.isPending || recordsQuery.isPlaceholderData;
  const recordsError = recordsQuery.isError ? recordsQuery.error : null;
  const recordsEmpty =
    records !== undefined && records.total === 0 && !recordsLoading;

  const student = studentQuery.data;
  const studentLoading = studentQuery.isPending;
  const studentError = studentQuery.isError ? studentQuery.error : null;

  const report = reportQuery.isPlaceholderData ? undefined : reportQuery.data;
  const reportLoading =
    reportQuery.isPending || reportQuery.isPlaceholderData;
  const reportError = reportQuery.isError ? reportQuery.error : null;
  const reportEmpty =
    report !== undefined &&
    isAnalyticsReportPreviewEmpty(report) &&
    !reportLoading;

  const reportOptions = useMemo(
    () => visibleReportOptions(canViewRecords),
    [canViewRecords],
  );

  const runReportExport = async (format: AnalyticsExportFormat) => {
    if (!canExportReports || exportingFormat) {
      return;
    }
    setExportingFormat(format);
    setDownloadError(null);
    try {
      const { blob, filename } = await exportAnalyticsReport({
        report_id: activeReportId,
        format,
        preset,
        start: preset === "custom" ? customStart || undefined : undefined,
        end: preset === "custom" ? customEnd || undefined : undefined,
        location,
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setDownloadError(apiErrorMessage(err));
    } finally {
      setExportingFormat(null);
    }
  };

  const openStudentSheet = (patronId: string, fromRecords: boolean) => {
    setStudentSheetFromRecords(fromRecords);
    setSelectedPatronId(patronId);
    setSheetOpen(true);
  };

  const recordsTotalPages =
    records && records.per_page > 0
      ? Math.max(1, Math.ceil(records.total / records.per_page))
      : 1;

  const sheetTitle = selectedPatronId
    ? visitDisplayName(
        student?.patron_label ??
          rankings?.most_visits.find(
            (row) => row.koha_patron_id === selectedPatronId,
          )?.patron_label ??
          rankings?.most_hours.find(
            (row) => row.koha_patron_id === selectedPatronId,
          )?.patron_label ??
          records?.items.find(
            (row) => row.koha_patron_id === selectedPatronId,
          )?.patron_label,
        selectedPatronId,
      )
    : "";

  return (
    <>
      <ModuleFrame
        eyebrow="Insights"
        title="Visitor statistics"
        description="Visit counts, open visits, and completed hours from attendance records."
        hideModuleSentence
      />
      <div className="flex w-full min-w-0 flex-col gap-6 px-4 pb-8 sm:px-6 lg:px-8">
        <div className="flex min-w-0 flex-col gap-3">
          <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
            <div className="flex min-w-0 flex-col gap-1">
              <label
                htmlFor="analytics-date-preset"
                className="text-xs font-medium text-muted-foreground"
              >
                Date range
              </label>
              <Select
                value={preset}
                onValueChange={(value) => {
                  if (value == null) {
                    return;
                  }
                  setPreset(value as AnalyticsPreset);
                }}
              >
                <SelectTrigger
                  id="analytics-date-preset"
                  className="h-9 w-full min-w-0 text-sm sm:w-44"
                >
                  <SelectValue>
                    {(value: string | null) =>
                      value ? presetLabel(value as AnalyticsPreset) : ""
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {ANALYTICS_PRESET_OPTIONS.map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                      {option.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            {preset === "custom" ? (
              <>
                <div className="flex min-w-0 flex-col gap-1">
                  <label
                    htmlFor="analytics-start"
                    className="text-xs font-medium text-muted-foreground"
                  >
                    Start
                  </label>
                  <Input
                    id="analytics-start"
                    type="date"
                    className="h-9 w-full sm:w-40"
                    value={customStart}
                    onChange={(event) => setCustomStart(event.target.value)}
                  />
                </div>
                <div className="flex min-w-0 flex-col gap-1">
                  <label
                    htmlFor="analytics-end"
                    className="text-xs font-medium text-muted-foreground"
                  >
                    End
                  </label>
                  <Input
                    id="analytics-end"
                    type="date"
                    className="h-9 w-full sm:w-40"
                    value={customEnd}
                    onChange={(event) => setCustomEnd(event.target.value)}
                  />
                </div>
              </>
            ) : null}
            <div className="flex min-w-0 flex-col gap-1">
              <label
                htmlFor="analytics-location"
                className="text-xs font-medium text-muted-foreground"
              >
                Location
              </label>
              <Select
                value={location}
                onValueChange={(value) => {
                  if (value == null) {
                    return;
                  }
                  setLocation(value);
                }}
              >
                <SelectTrigger
                  id="analytics-location"
                  className="h-9 w-full min-w-0 text-sm sm:w-48"
                >
                  <SelectValue>
                    {(value: string | null) =>
                      analyticsLocationSelectLabel(value)
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All locations</SelectItem>
                  {locations.map((item) => (
                    <SelectItem key={item} value={item}>
                      {item}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          {summary?.as_of ? (
            <p className="text-xs text-muted-foreground">
              As of {formatAttendanceTimestamp(summary.as_of)}
            </p>
          ) : null}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {SUMMARY_CARDS.map((card) => {
            const value = summary?.[card.key];
            const showValue = value !== undefined && !summaryLoading;
            const showEmptyText =
              card.key !== "active_students" && showValue && rangeSummaryEmpty;
            return (
              <Card key={card.key} className="p-4">
                <p className="text-sm font-medium text-foreground">{card.title}</p>
                {card.hint ? (
                  <p className="mt-0.5 text-xs text-muted-foreground">{card.hint}</p>
                ) : null}
                <div className="mt-3">
                  {summaryLoading ? (
                    <LoadingText />
                  ) : summaryFailed || (summaryError && value === undefined) ? (
                    <ErrorRetry
                      error={summaryError}
                      onRetry={() => void summaryQuery.refetch()}
                    />
                  ) : showValue ? (
                    <div className="flex flex-col gap-2">
                      <p className="font-display text-3xl font-semibold tabular-nums tracking-tight text-foreground">
                        {card.format(value)}
                      </p>
                      {showEmptyText ? <EmptyText /> : null}
                    </div>
                  ) : (
                    <LoadingText />
                  )}
                </div>
                {summaryError && value !== undefined ? (
                  <div className="mt-3">
                    <ErrorRetry
                      error={summaryError}
                      onRetry={() => void summaryQuery.refetch()}
                    />
                  </div>
                ) : null}
              </Card>
            );
          })}
        </div>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <ChartSection
            title="Check-ins by hour"
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(charts && !charts.empty && charts.hours.length > 0)}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={HOUR_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.hours ?? []} accessibilityLayer>
                  <XAxis dataKey="hour" label={{ value: "Hour", position: "insideBottom", offset: -4 }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Check-ins", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="check_ins"
                    fill="var(--color-check_ins)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  { header: "Hour", cell: (row) => String((row as { hour: number }).hour) },
                  { header: "Check-ins", cell: (row) => String((row as { check_ins: number }).check_ins) },
                ]}
                rows={charts?.hours ?? []}
              />
            }
          />

          <ChartSection
            title="Visits by weekday"
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(charts && !charts.empty && charts.weekdays.length > 0)}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={VISITS_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.weekdays ?? []} accessibilityLayer>
                  <XAxis dataKey="weekday" label={{ value: "Weekday", position: "insideBottom", offset: -4 }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Visits", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="visits"
                    fill="var(--color-visits)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  { header: "Weekday", cell: (row) => (row as { weekday: string }).weekday },
                  { header: "Visits", cell: (row) => String((row as { visits: number }).visits) },
                ]}
                rows={charts?.weekdays ?? []}
              />
            }
          />

          <ChartSection
            title="Visit duration"
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(
              charts && !charts.empty && charts.duration_bands.length > 0,
            )}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={VISITS_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.duration_bands ?? []} accessibilityLayer>
                  <XAxis dataKey="label" interval={0} angle={-25} textAnchor="end" height={56} label={{ value: "Duration", position: "insideBottom", offset: -4 }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Visits", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="visits"
                    fill="var(--color-visits)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  { header: "Duration", cell: (row) => (row as { label: string }).label },
                  { header: "Visits", cell: (row) => String((row as { visits: number }).visits) },
                ]}
                rows={charts?.duration_bands ?? []}
              />
            }
          />

          <ChartSection
            title={
              charts
                ? breakdownChartTitle(charts.breakdown_grouping)
                : "Visits by location"
            }
            rangeLabel={charts?.range_label}
            loading={chartsLoading}
            error={chartsError}
            empty={chartsEmpty}
            hasData={Boolean(charts && !charts.empty && charts.breakdown.length > 0)}
            onRetry={() => void chartsQuery.refetch()}
            chart={
              <ChartContainer
                config={VISITS_CHART_CONFIG}
                className="aspect-[5/2] max-h-64 w-full"
              >
                <BarChart data={charts?.breakdown ?? []} accessibilityLayer>
                  <XAxis dataKey="label" interval={0} angle={-25} textAnchor="end" height={56} label={{
                    value: charts ? breakdownAxisLabel(charts.breakdown_grouping) : "Location",
                    position: "insideBottom",
                    offset: -4,
                  }} />
                  <YAxis allowDecimals={false} width={32} label={{ value: "Visits", angle: -90, position: "insideLeft" }} />
                  <ChartTooltip content={<ChartTooltipContent />} />
                  <Bar
                    dataKey="visits"
                    fill="var(--color-visits)"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ChartContainer>
            }
            table={
              <BucketTable
                columns={[
                  {
                    header: charts
                      ? breakdownAxisLabel(charts.breakdown_grouping)
                      : "Location",
                    cell: (row) => (row as { label: string }).label,
                  },
                  { header: "Visits", cell: (row) => String((row as { visits: number }).visits) },
                ]}
                rows={charts?.breakdown ?? []}
              />
            }
          />
        </div>

        {canViewRecords ? (
          <>
            <Card>
              <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
                <div className="flex min-w-0 flex-col gap-1">
                  <label
                    htmlFor="analytics-ranking-group"
                    className="text-xs font-medium text-muted-foreground"
                  >
                    Group
                  </label>
                  <Select
                    value={rankingGroup}
                    onValueChange={(value) => {
                      if (value == null) {
                        return;
                      }
                      setRankingGroup(value as AnalyticsRankingGroup);
                    }}
                  >
                    <SelectTrigger
                      id="analytics-ranking-group"
                      className="h-9 w-full min-w-0 text-sm sm:w-52"
                    >
                      <SelectValue>
                        {(value: string | null) =>
                          analyticsGroupSelectLabel(value)
                        }
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      {ANALYTICS_GROUP_OPTIONS.map((option) => (
                        <SelectItem key={option.value} value={option.value}>
                          {option.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                {rankings?.omitted_older_visits ? (
                  <p className="text-sm text-muted-foreground">
                    Older visits were left out because Koha could not classify
                    them.
                  </p>
                ) : null}
                {rankingsError && !rankings ? (
                  <ErrorRetry
                    error={rankingsError}
                    onRetry={() => void rankingsQuery.refetch()}
                  />
                ) : (
                  <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                    <RankingsTable
                      title="Most visits"
                      loading={rankingsLoading}
                      empty={
                        rankings !== undefined &&
                        rankings.most_visits.length === 0
                      }
                      rows={rankings?.most_visits ?? []}
                      columns="visits_first"
                      onSelectRow={(row) =>
                        openStudentSheet(row.koha_patron_id, false)
                      }
                    />
                    <RankingsTable
                      title="Most completed hours"
                      loading={rankingsLoading}
                      empty={
                        rankings !== undefined &&
                        rankings.most_hours.length === 0
                      }
                      rows={rankings?.most_hours ?? []}
                      columns="hours_first"
                      onSelectRow={(row) =>
                        openStudentSheet(row.koha_patron_id, false)
                      }
                    />
                  </div>
                )}
                {rankingsError && rankings ? (
                  <ErrorRetry
                    error={rankingsError}
                    onRetry={() => void rankingsQuery.refetch()}
                  />
                ) : null}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Records</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
                  <div className="flex min-w-0 flex-col gap-1">
                    <label
                      htmlFor="analytics-records-status"
                      className="text-xs font-medium text-muted-foreground"
                    >
                      Status
                    </label>
                    <Select
                      value={recordsStatus}
                      onValueChange={(value) => {
                        if (value == null) {
                          return;
                        }
                        setRecordsStatus(value as AnalyticsRecordsStatus);
                        setRecordsPage(1);
                      }}
                    >
                      <SelectTrigger
                        id="analytics-records-status"
                        className="h-9 w-full min-w-0 text-sm sm:w-44"
                      >
                        <SelectValue>
                          {(value: string | null) =>
                            analyticsStatusSelectLabel(value)
                          }
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        {ANALYTICS_STATUS_OPTIONS.map((option) => (
                          <SelectItem key={option.value} value={option.value}>
                            {option.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="flex min-w-0 flex-col gap-1 sm:min-w-[12rem] sm:flex-1">
                    <label
                      htmlFor="analytics-records-search"
                      className="text-xs font-medium text-muted-foreground"
                    >
                      Student
                    </label>
                    <Input
                      id="analytics-records-search"
                      className="h-9 w-full"
                      value={recordsSearch}
                      onChange={(event) => {
                        setRecordsSearch(event.target.value);
                        setRecordsPage(1);
                      }}
                    />
                  </div>
                </div>

                {records?.as_of || records !== undefined ? (
                  <dl className="flex flex-wrap items-baseline gap-x-4 gap-y-2 text-xs">
                    {records?.as_of ? (
                      <div>
                        <dt className="sr-only">As of</dt>
                        <dd className="text-muted-foreground">
                          As of {formatAttendanceTimestamp(records.as_of)}
                        </dd>
                      </div>
                    ) : null}
                    {records !== undefined ? (
                      <>
                        <div>
                          <dt className="text-muted-foreground">Open visits</dt>
                          <dd className="font-medium tabular-nums text-foreground">
                            {records.open_count.toLocaleString()}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-muted-foreground">Stale visits</dt>
                          <dd className="font-medium tabular-nums text-foreground">
                            {records.stale_count.toLocaleString()}
                          </dd>
                        </div>
                      </>
                    ) : null}
                  </dl>
                ) : null}

                {recordsLoading && !records ? (
                  <LoadingText />
                ) : recordsError && !records ? (
                  <ErrorRetry
                    error={recordsError}
                    onRetry={() => void recordsQuery.refetch()}
                  />
                ) : recordsEmpty ? (
                  <EmptyText />
                ) : (
                  <RecordsTable
                    items={records?.items ?? []}
                    nowMs={nowMs}
                    onSelectRow={(item) =>
                      openStudentSheet(item.koha_patron_id, true)
                    }
                  />
                )}

                {recordsError && records ? (
                  <ErrorRetry
                    error={recordsError}
                    onRetry={() => void recordsQuery.refetch()}
                  />
                ) : null}

                {records && records.total > 0 ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={records.page <= 1 || recordsLoading}
                      onClick={() =>
                        setRecordsPage((page) => Math.max(1, page - 1))
                      }
                    >
                      Previous
                    </Button>
                    <span className="text-sm text-muted-foreground">
                      Page {records.page} of {recordsTotalPages}
                    </span>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={
                        records.page >= recordsTotalPages || recordsLoading
                      }
                      onClick={() => setRecordsPage((page) => page + 1)}
                    >
                      Next
                    </Button>
                  </div>
                ) : null}
              </CardContent>
            </Card>

            <StudentDetailSheet
              open={sheetOpen}
              onOpenChange={(open) => {
                setSheetOpen(open);
                if (!open) {
                  setSelectedPatronId(null);
                  setStudentSheetFromRecords(false);
                }
              }}
              title={sheetTitle}
              patronId={selectedPatronId}
              student={student}
              loading={studentLoading}
              error={studentError}
              onRetry={() => void studentQuery.refetch()}
              nowMs={nowMs}
            />
          </>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle>Reports</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
              <div className="flex min-w-0 flex-col gap-1 sm:min-w-[14rem] sm:flex-1">
                <label
                  htmlFor="analytics-report"
                  className="text-xs font-medium text-muted-foreground"
                >
                  Report
                </label>
                <Select
                  value={activeReportId}
                  onValueChange={(value) => {
                    if (value == null) {
                      return;
                    }
                    setReportId(value);
                    setDownloadError(null);
                  }}
                >
                  <SelectTrigger
                    id="analytics-report"
                    className="h-9 w-full min-w-0 text-sm"
                  >
                    <SelectValue>
                      {(value: string | null) =>
                        analyticsReportSelectLabel(value)
                      }
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    {reportOptions.map((option) => (
                      <SelectItem key={option.id} value={option.id}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {canExportReports ? (
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={exportingFormat !== null}
                    onClick={() => void runReportExport("csv")}
                  >
                    Download CSV
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={exportingFormat !== null}
                    onClick={() => void runReportExport("xlsx")}
                  >
                    Download Excel
                  </Button>
                </div>
              ) : null}
            </div>
            {downloadError ? (
              <p className="text-sm text-destructive" role="alert">
                {downloadError}
              </p>
            ) : null}
            {report ? (
              <p className="text-sm text-muted-foreground">
                {reportMetadataLine(report)}
              </p>
            ) : null}
            {report && !reportEmpty ? (
              <ReportSummaryDetails report={report} />
            ) : null}
            {reportLoading && !report ? (
              <LoadingText />
            ) : reportError && !report ? (
              <ErrorRetry
                error={reportError}
                onRetry={() => void reportQuery.refetch()}
              />
            ) : reportEmpty ? (
              <EmptyText />
            ) : report ? (
              <ReportPreviewTable report={report} />
            ) : null}
            {reportError && report ? (
              <ErrorRetry
                error={reportError}
                onRetry={() => void reportQuery.refetch()}
              />
            ) : null}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

function ReportSummaryDetails({ report }: { report: AnalyticsReport }) {
  const entries = analyticsReportSummaryEntries(report);
  if (entries.length === 0) {
    return null;
  }
  return (
    <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
      {entries.map((entry) => (
        <div key={entry.label}>
          <dt className="text-muted-foreground">{entry.label}</dt>
          <dd className="font-medium tabular-nums text-foreground">
            {entry.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function ReportPreviewTable({ report }: { report: AnalyticsReport }) {
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <Table>
        <TableHeader>
          <TableRow>
            {report.columns.map((column) => (
              <TableHead key={column}>{reportColumnLabel(column)}</TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {report.rows.map((row, index) => (
            <TableRow key={index}>
              {report.columns.map((column) => (
                <TableCell key={column}>
                  {formatReportCell(column, row[column])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function BucketTable({
  columns,
  rows,
}: {
  columns: { header: string; cell: (row: unknown) => string }[];
  rows: unknown[];
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          {columns.map((column) => (
            <TableHead key={column.header}>{column.header}</TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row, index) => (
          <TableRow key={index}>
            {columns.map((column) => (
              <TableCell key={column.header}>{column.cell(row)}</TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type RankingsTableProps = {
  title: string;
  loading: boolean;
  empty: boolean;
  rows: AnalyticsRankingRow[];
  columns: "visits_first" | "hours_first";
  onSelectRow: (row: AnalyticsRankingRow) => void;
};

function RankingsTable({
  title,
  loading,
  empty,
  rows,
  columns,
  onSelectRow,
}: RankingsTableProps) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-sm font-medium text-foreground">{title}</h3>
      {loading ? (
        <LoadingText />
      ) : empty ? (
        <EmptyText />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Rank</TableHead>
              <TableHead>Name</TableHead>
              <TableHead>Patron id</TableHead>
              {columns === "visits_first" ? (
                <>
                  <TableHead>Visits</TableHead>
                  <TableHead>Completed hours</TableHead>
                </>
              ) : (
                <>
                  <TableHead>Completed hours</TableHead>
                  <TableHead>Visits</TableHead>
                </>
              )}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow
                key={row.koha_patron_id}
                tabIndex={0}
                className="cursor-pointer hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                onClick={() => onSelectRow(row)}
                onKeyDown={(event) =>
                  activateRowKeyboard(event, () => onSelectRow(row))
                }
              >
                <TableCell>{row.rank}</TableCell>
                <TableCell>
                  {visitDisplayName(row.patron_label, row.koha_patron_id)}
                </TableCell>
                <TableCell>{row.koha_patron_id}</TableCell>
                {columns === "visits_first" ? (
                  <>
                    <TableCell>{row.visit_count}</TableCell>
                    <TableCell>{formatHoursValue(row.completed_hours)}</TableCell>
                  </>
                ) : (
                  <>
                    <TableCell>{formatHoursValue(row.completed_hours)}</TableCell>
                    <TableCell>{row.visit_count}</TableCell>
                  </>
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}

type RecordsTableProps = {
  items: AnalyticsRecordItem[];
  nowMs: number;
  onSelectRow?: (item: AnalyticsRecordItem) => void;
};

function RecordsTable({ items, nowMs, onSelectRow }: RecordsTableProps) {
  const interactive = Boolean(onSelectRow);
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Student</TableHead>
            <TableHead>Patron id</TableHead>
            <TableHead>Location</TableHead>
            <TableHead>Check-in</TableHead>
            <TableHead>Check-out</TableHead>
            <TableHead>Duration</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Visits</TableHead>
            <TableHead>Completed hours</TableHead>
            <TableHead> </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((item) => (
            <TableRow
              key={item.visit_id}
              tabIndex={interactive ? 0 : undefined}
              className={
                interactive
                  ? "cursor-pointer hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                  : undefined
              }
              onClick={
                interactive && onSelectRow
                  ? () => onSelectRow(item)
                  : undefined
              }
              onKeyDown={
                interactive && onSelectRow
                  ? (event) =>
                      activateRowKeyboard(event, () => onSelectRow(item))
                  : undefined
              }
            >
              <TableCell className="font-medium">
                {visitDisplayName(item.patron_label, item.koha_patron_id)}
              </TableCell>
              <TableCell>{item.koha_patron_id}</TableCell>
              <TableCell>{item.location}</TableCell>
              <TableCell>
                {formatAttendanceTimestamp(item.check_in_at)}
              </TableCell>
              <TableCell>
                {formatAnalyticsCheckoutAt(item.check_out_at)}
              </TableCell>
              <TableCell>{visitDurationLabel(item, nowMs)}</TableCell>
              <TableCell>
                <span className="inline-flex flex-wrap items-center gap-2">
                  {VISIT_STATUS_LABELS[item.visit_status] ?? item.visit_status}
                  {item.stale ? <StaleBadge /> : null}
                </span>
              </TableCell>
              <TableCell>{item.period_visit_count}</TableCell>
              <TableCell>
                {formatHoursValue(item.period_completed_hours)}
              </TableCell>
              <TableCell>
                {item.stale ? (
                  <Link
                    href="/attendance?tab=exceptions"
                    className="text-sm font-medium text-primary underline-offset-4 hover:underline"
                    onClick={(event) => event.stopPropagation()}
                  >
                    Review on Attendance
                  </Link>
                ) : null}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

type StudentDetailSheetProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  patronId: string | null;
  student: AnalyticsStudent | undefined;
  loading: boolean;
  error: unknown;
  onRetry: () => void;
  nowMs: number;
};

function StudentDetailSheet({
  open,
  onOpenChange,
  title,
  patronId,
  student,
  loading,
  error,
  onRetry,
  nowMs,
}: StudentDetailSheetProps) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="w-full gap-0 overflow-y-auto p-5 sm:max-w-lg">
        <div className="space-y-5">
          <div className="flex flex-col gap-1 pr-8">
            <SheetTitle className="text-base">{title}</SheetTitle>
            <SheetDescription>
              Visit history for the selected filters.
            </SheetDescription>
          </div>
          <div className="flex flex-col gap-4">
          {loading && !student ? (
            <LoadingText />
          ) : error && !student ? (
            <ErrorRetry error={error} onRetry={onRetry} />
          ) : student ? (
            <>
              <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-muted-foreground">Patron id</dt>
                  <dd className="font-medium tabular-nums text-foreground">
                    {student.koha_patron_id}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Visits in range</dt>
                  <dd className="font-medium tabular-nums text-foreground">
                    {student.period_visit_count}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Completed hours</dt>
                  <dd className="font-medium tabular-nums text-foreground">
                    {formatHoursValue(student.period_completed_hours)}
                  </dd>
                </div>
                {student.as_of ? (
                  <div>
                    <dt className="text-muted-foreground">As of</dt>
                    <dd className="text-foreground">
                      {formatAttendanceTimestamp(student.as_of)}
                    </dd>
                  </div>
                ) : null}
              </dl>
              {student.visits.length === 0 ? (
                <EmptyText />
              ) : (
                <RecordsTable items={student.visits} nowMs={nowMs} />
              )}
            </>
          ) : patronId ? (
            <LoadingText />
          ) : null}
          {error && student ? (
            <ErrorRetry error={error} onRetry={onRetry} />
          ) : null}
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}