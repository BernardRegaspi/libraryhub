import assert from "node:assert/strict";
import test from "node:test";

import {
  dashboardBlocks,
  showQuickActions,
  snapshotCards,
} from "./blocks.ts";
import type { DashboardPayload } from "./types.ts";

function payload(overrides: Partial<DashboardPayload> = {}): DashboardPayload {
  return {
    generated_at: "2026-12-06T02:00:00Z",
    timezone: "Asia/Manila",
    range: "14d",
    range_start: "2026-11-23",
    range_end: "2026-12-06",
    department: { id: "dept", name: "College Library", branch_mapped: true },
    koha: { status: "connected", checked_at: "2026-12-06T02:00:00Z" },
    postgres: { status: "healthy", checked_at: "2026-12-06T02:00:00Z" },
    snapshots: {
      items: 10,
      active_loans: 4,
      overdue_loans: null,
      open_holds: 2,
      patrons: 8,
    },
    circulation: {
      total: 3,
      days: [{ date: "2026-12-06", checkouts: 3 }],
    },
    comparison: null,
    activity: [],
    ...overrides,
  };
}

test("connected payload shows the present metrics and hides null cards", () => {
  const view = payload();
  assert.deepEqual(dashboardBlocks(view), [
    "snapshots",
    "source",
    "circulation",
    "activity",
    "status",
  ]);
  assert.deepEqual(
    snapshotCards(view).map((card) => card.key),
    ["items", "active_loans", "open_holds", "patrons"],
  );
  assert.equal(dashboardBlocks(view).includes("attendance" as never), false);
});

test("a zero series stays on the page", () => {
  const blocks = dashboardBlocks(
    payload({
      circulation: {
        total: 0,
        days: [{ date: "2026-12-06", checkouts: 0 }],
      },
    }),
  );
  assert.equal(blocks.includes("circulation-empty"), true);
  assert.equal(blocks.includes("circulation"), false);
});

test("unavailable koha keeps activity and drops koha blocks", () => {
  const blocks = dashboardBlocks(
    payload({
      koha: { status: "unavailable", checked_at: "2026-12-06T02:00:00Z" },
      snapshots: {
        items: null,
        active_loans: null,
        overdue_loans: null,
        open_holds: null,
        patrons: null,
      },
      circulation: null,
      comparison: null,
    }),
  );
  assert.deepEqual(blocks, ["koha-alert", "activity", "status"]);
});

test("an unmapped department shows the notice and not the koha alert", () => {
  const blocks = dashboardBlocks(
    payload({
      department: { id: "dept", name: "College Library", branch_mapped: false },
      koha: { status: "not_checked", checked_at: null },
      snapshots: {
        items: null,
        active_loans: null,
        overdue_loans: null,
        open_holds: null,
        patrons: null,
      },
      circulation: null,
    }),
  );
  assert.equal(blocks.includes("unmapped"), true);
  assert.equal(blocks.includes("koha-alert"), false);
  assert.equal(blocks.includes("snapshots"), false);
});

test("comparison replaces quick actions", () => {
  const withComparison = payload({
    comparison: [
      {
        department_id: "a",
        name: "Alpha",
        code: "A",
        branch_mapped: true,
        active_loans: 2,
        overdue_loans: 1,
      },
    ],
  });
  assert.equal(dashboardBlocks(withComparison).includes("comparison"), true);
  assert.equal(
    showQuickActions(withComparison, ["circulation.view"]),
    false,
  );
  assert.equal(showQuickActions(payload(), ["circulation.view"]), true);
  assert.equal(showQuickActions(payload(), ["dashboard.view"]), false);
});