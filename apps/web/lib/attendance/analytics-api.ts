import { ApiError, fetchApi } from "@/lib/api";

import type { AnalyticsPreset } from "./analytics-range";

export type AnalyticsSummary = {
  as_of: string;
  active_students: number;
  total_visits: number;
  unique_visitors: number;
  completed_hours: number;
  locations: string[];
};

export type AnalyticsHourBucket = {
  hour: number;
  check_ins: number;
};

export type AnalyticsWeekdayBucket = {
  weekday: string;
  visits: number;
};

export type AnalyticsDurationBand = {
  band: string;
  label: string;
  visits: number;
};

export type AnalyticsBreakdownRow = {
  key: string;
  label: string;
  visits: number;
  active_open: number;
};

export type AnalyticsCharts = {
  empty: boolean;
  range_label: string;
  hours: AnalyticsHourBucket[];
  weekdays: AnalyticsWeekdayBucket[];
  duration_bands: AnalyticsDurationBand[];
  breakdown_grouping: "department" | "location";
  breakdown: AnalyticsBreakdownRow[];
};

export function fetchAnalyticsSummary(query: string): Promise<AnalyticsSummary> {
  return fetchApi<AnalyticsSummary>(`/attendance/analytics/summary?${query}`);
}

export function fetchAnalyticsCharts(query: string): Promise<AnalyticsCharts> {
  return fetchApi<AnalyticsCharts>(`/attendance/analytics/charts?${query}`);
}

export type AnalyticsRankingRow = {
  rank: number;
  patron_label: string | null;
  koha_patron_id: string;
  visit_count: number;
  completed_hours: number;
};

export type AnalyticsRankings = {
  group: "student" | "faculty_staff";
  omitted_older_visits: boolean;
  most_visits: AnalyticsRankingRow[];
  most_hours: AnalyticsRankingRow[];
};

export type AnalyticsRecordItem = {
  visit_id: string;
  patron_label: string | null;
  koha_patron_id: string;
  location: string;
  check_in_at: string;
  check_out_at: string | null;
  duration_seconds: number | null;
  duration_kind: "completed" | "open" | "none";
  visit_status: string;
  stale: boolean;
  period_visit_count: number;
  period_completed_hours: number;
};

export type AnalyticsRecords = {
  items: AnalyticsRecordItem[];
  page: number;
  per_page: number;
  total: number;
  open_count: number;
  stale_count: number;
  as_of: string;
};

export type AnalyticsStudent = {
  koha_patron_id: string;
  patron_label: string | null;
  period_visit_count: number;
  period_completed_hours: number;
  as_of: string;
  visits: AnalyticsRecordItem[];
};

export function fetchAnalyticsRankings(
  query: string,
): Promise<AnalyticsRankings> {
  return fetchApi<AnalyticsRankings>(`/attendance/analytics/rankings?${query}`);
}

export function fetchAnalyticsRecords(query: string): Promise<AnalyticsRecords> {
  return fetchApi<AnalyticsRecords>(`/attendance/analytics/records?${query}`);
}

export function fetchAnalyticsStudent(
  patronId: string,
  query: string,
): Promise<AnalyticsStudent> {
  return fetchApi<AnalyticsStudent>(
    `/attendance/analytics/students/${encodeURIComponent(patronId)}?${query}`,
  );
}

export type AnalyticsPeakHoursReportSummary = {
  peak_hour: number | null;
  peak_date: string | null;
  peak_weekday: string | null;
};

export type AnalyticsDurationReportSummary = {
  average_hours: number | null;
  median_hours: number | null;
};

export type AnalyticsReport = {
  report_id: string;
  title: string;
  source: string;
  generated_at: string;
  timezone: string;
  filters: {
    preset: string;
    location: string | null;
    start?: string;
    end?: string;
  };
  inclusion: string;
  freshness: string;
  columns: string[];
  rows: Record<string, unknown>[];
  summary: Record<string, unknown>;
};

export type AnalyticsReportSummaryEntry = {
  label: string;
  value: string;
};

function readFiniteNumberOrNull(value: unknown): number | null {
  if (value === null) {
    return null;
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  return null;
}

function readStringOrNull(value: unknown): string | null {
  if (value === null) {
    return null;
  }
  if (typeof value === "string") {
    return value;
  }
  return null;
}

function formatReportHoursValue(value: number): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function peakHoursReportSummary(
  summary: Record<string, unknown>,
): AnalyticsPeakHoursReportSummary {
  return {
    peak_hour: readFiniteNumberOrNull(summary.peak_hour),
    peak_date: readStringOrNull(summary.peak_date),
    peak_weekday: readStringOrNull(summary.peak_weekday),
  };
}

export function durationReportSummary(
  summary: Record<string, unknown>,
): AnalyticsDurationReportSummary {
  return {
    average_hours: readFiniteNumberOrNull(summary.average_hours),
    median_hours: readFiniteNumberOrNull(summary.median_hours),
  };
}

export function isDurationReportPreviewEmpty(report: AnalyticsReport): boolean {
  if (report.report_id !== "duration") {
    return false;
  }
  const summary = durationReportSummary(report.summary);
  return summary.average_hours === null && summary.median_hours === null;
}

export function isAnalyticsReportPreviewEmpty(report: AnalyticsReport): boolean {
  if (isDurationReportPreviewEmpty(report)) {
    return true;
  }
  return report.rows.length === 0;
}

export function analyticsReportSummaryEntries(
  report: AnalyticsReport,
): AnalyticsReportSummaryEntry[] {
  if (report.report_id === "peak_hours") {
    const summary = peakHoursReportSummary(report.summary);
    const entries: AnalyticsReportSummaryEntry[] = [];
    if (summary.peak_hour !== null) {
      entries.push({
        label: "Peak hour",
        value: String(summary.peak_hour),
      });
    }
    if (summary.peak_date !== null) {
      entries.push({
        label: "Peak visiting day",
        value: summary.peak_date,
      });
    }
    if (summary.peak_weekday !== null) {
      entries.push({
        label: "Peak weekday",
        value: summary.peak_weekday,
      });
    }
    return entries;
  }

  if (report.report_id === "duration") {
    const summary = durationReportSummary(report.summary);
    if (summary.average_hours === null || summary.median_hours === null) {
      return [];
    }
    return [
      {
        label: "Average duration",
        value: `${formatReportHoursValue(summary.average_hours)} hours`,
      },
      {
        label: "Median duration",
        value: `${formatReportHoursValue(summary.median_hours)} hours`,
      },
    ];
  }

  return [];
}

export type AnalyticsExportFormat = "csv" | "xlsx";

export function fetchAnalyticsReport(
  reportId: string,
  query: string,
): Promise<AnalyticsReport> {
  return fetchApi<AnalyticsReport>(
    `/attendance/analytics/reports/${encodeURIComponent(reportId)}?${query}`,
  );
}

const CSRF_COOKIE = "libraryhub_csrf";

function readCsrfCookie(): string | undefined {
  if (typeof document === "undefined") {
    return undefined;
  }
  const match = document.cookie.match(
    new RegExp(`(?:^|; )${CSRF_COOKIE}=([^;]*)`),
  );
  if (!match) {
    return undefined;
  }
  return decodeURIComponent(match[1]);
}

function parseContentDispositionFilename(disposition: string): string | undefined {
  const match = disposition.match(/filename="([^"]+)"/);
  return match?.[1];
}

export type AnalyticsExportInput = {
  report_id: string;
  format: AnalyticsExportFormat;
  preset: AnalyticsPreset;
  start?: string;
  end?: string;
  location?: string;
};

export async function exportAnalyticsReport(
  input: AnalyticsExportInput,
): Promise<{ blob: Blob; filename: string }> {
  const body: Record<string, string> = {
    report_id: input.report_id,
    format: input.format,
    preset: input.preset,
  };
  if (input.preset === "custom") {
    if (input.start) {
      body.start = input.start;
    }
    if (input.end) {
      body.end = input.end;
    }
  }
  const location = input.location?.trim();
  if (location && location !== "all") {
    body.location = location;
  }

  const accept =
    input.format === "csv"
      ? "text/csv"
      : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

  const csrf = readCsrfCookie();
  const response = await fetch("/api/v1/attendance/analytics/exports", {
    method: "POST",
    headers: {
      Accept: accept,
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    credentials: "include",
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let detail: { message?: string } | undefined;
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      try {
        const parsed = (await response.json()) as {
          detail?: { message?: string };
        };
        detail = parsed.detail;
      } catch {
        // Non-JSON error bodies are ignored.
      }
    }
    throw new ApiError(response.status, detail);
  }

  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename =
    parseContentDispositionFilename(disposition) ??
    `attendance-${input.report_id}.${input.format}`;
  return { blob, filename };
}