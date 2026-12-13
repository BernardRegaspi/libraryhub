export type AnalyticsRankingGroup = "student" | "faculty_staff";

export type AnalyticsRecordsStatus =
  | "all"
  | "active"
  | "completed"
  | "needs_review"
  | "corrected";

export const ANALYTICS_GROUP_OPTIONS: {
  value: AnalyticsRankingGroup;
  label: string;
}[] = [
  { value: "student", label: "Students" },
  { value: "faculty_staff", label: "Faculty / staff" },
];

export const ANALYTICS_STATUS_OPTIONS: {
  value: AnalyticsRecordsStatus;
  label: string;
}[] = [
  { value: "all", label: "All statuses" },
  { value: "active", label: "Active" },
  { value: "completed", label: "Completed" },
  { value: "needs_review", label: "Needs review" },
  { value: "corrected", label: "Corrected" },
];

export const ANALYTICS_REPORT_OPTIONS: { id: string; label: string }[] = [
  { id: "daily", label: "Daily attendance" },
  { id: "monthly", label: "Monthly attendance" },
  { id: "peak_hours", label: "Peak visiting hours" },
  { id: "breakdown", label: "Department or location attendance" },
  { id: "active", label: "Active visits" },
  { id: "stale", label: "Stale and unclosed visits" },
  { id: "student_history", label: "Student attendance history" },
  { id: "library_hours", label: "Total library hours" },
  { id: "duration", label: "Average and median duration" },
];

export function analyticsLocationSelectLabel(value: string | null): string {
  if (value == null || value === "all") {
    return "All locations";
  }
  return value;
}

function selectOptionLabel<T extends string>(
  value: string | null,
  options: readonly { value: T; label: string }[],
): string {
  if (value == null) {
    return "";
  }
  return options.find((option) => option.value === value)?.label ?? value;
}

export function analyticsGroupSelectLabel(value: string | null): string {
  return selectOptionLabel(value, ANALYTICS_GROUP_OPTIONS);
}

export function analyticsStatusSelectLabel(value: string | null): string {
  return selectOptionLabel(value, ANALYTICS_STATUS_OPTIONS);
}

export function analyticsReportSelectLabel(value: string | null): string {
  if (value == null) {
    return "";
  }
  return (
    ANALYTICS_REPORT_OPTIONS.find((option) => option.id === value)?.label ??
    value
  );
}