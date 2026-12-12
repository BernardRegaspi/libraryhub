import { fetchApi } from "@/lib/api";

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