import type { DashboardPayload } from "./types.ts";

export type DashboardBlock =
  | "koha-alert"
  | "unmapped"
  | "snapshots"
  | "source"
  | "circulation"
  | "circulation-empty"
  | "comparison"
  | "activity"
  | "status";

export type SnapshotKey =
  | "items"
  | "active_loans"
  | "overdue_loans"
  | "open_holds"
  | "patrons";

export type SnapshotCard = {
  key: SnapshotKey;
  label: string;
  value: number;
};

const SNAPSHOT_LABELS: { key: SnapshotKey; label: string }[] = [
  { key: "items", label: "Items in collection" },
  { key: "active_loans", label: "Active loans" },
  { key: "overdue_loans", label: "Overdue loans" },
  { key: "open_holds", label: "Open holds" },
  { key: "patrons", label: "Registered patrons" },
];

const QUICK_PERMISSIONS = [
  "circulation.view",
  "patrons.view",
  "inventory.view",
  "reports.view",
];

export function snapshotCards(payload: DashboardPayload): SnapshotCard[] {
  const cards: SnapshotCard[] = [];
  for (const item of SNAPSHOT_LABELS) {
    const value = payload.snapshots[item.key];
    if (value !== null) {
      cards.push({ key: item.key, label: item.label, value });
    }
  }
  return cards;
}

export function dashboardBlocks(payload: DashboardPayload): DashboardBlock[] {
  const blocks: DashboardBlock[] = [];
  if (payload.koha.status === "unavailable") {
    blocks.push("koha-alert");
  }
  if (payload.department.id !== null && !payload.department.branch_mapped) {
    blocks.push("unmapped");
  }
  if (snapshotCards(payload).length > 0) {
    blocks.push("snapshots", "source");
  }
  if (payload.circulation !== null) {
    blocks.push(payload.circulation.total === 0 ? "circulation-empty" : "circulation");
  }
  if (payload.comparison !== null) {
    blocks.push("comparison");
  }
  blocks.push("activity", "status");
  return blocks;
}

export function showQuickActions(
  payload: DashboardPayload,
  permissions: string[],
): boolean {
  if (payload.comparison !== null) {
    return false;
  }
  return QUICK_PERMISSIONS.some((code) => permissions.includes(code));
}