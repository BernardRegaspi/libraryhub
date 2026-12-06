export type RangeKey = "today" | "7d" | "14d" | "30d";

export const RANGE_OPTIONS: { value: RangeKey; label: string }[] = [
  { value: "today", label: "Today" },
  { value: "7d", label: "Last 7 days" },
  { value: "14d", label: "Last 14 days" },
  { value: "30d", label: "Last 30 days" },
];

export type DashboardDepartment = {
  id: string | null;
  name: string;
  branch_mapped: boolean;
};

export type DashboardStatus = {
  status: string;
  checked_at: string | null;
};

export type DashboardSnapshots = {
  items: number | null;
  active_loans: number | null;
  overdue_loans: number | null;
  open_holds: number | null;
  patrons: number | null;
};

export type CirculationDay = {
  date: string;
  checkouts: number;
};

export type DashboardCirculation = {
  total: number;
  days: CirculationDay[];
};

export type ComparisonRow = {
  department_id: string;
  name: string;
  code: string;
  branch_mapped: boolean;
  active_loans: number | null;
  overdue_loans: number | null;
};

export type ActivityRow = {
  id: string;
  action: string;
  occurred_at: string;
  actor_name: string;
};

/** JSON shape from `DashboardOut`. */
export type DashboardPayload = {
  generated_at: string;
  timezone: string;
  range: RangeKey | string;
  range_start: string;
  range_end: string;
  department: DashboardDepartment;
  koha: DashboardStatus;
  postgres: DashboardStatus;
  snapshots: DashboardSnapshots;
  circulation: DashboardCirculation | null;
  comparison: ComparisonRow[] | null;
  activity: ActivityRow[];
};