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