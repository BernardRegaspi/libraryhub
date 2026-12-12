import assert from "node:assert/strict";
import test from "node:test";

import { STAFF_NAV } from "./nav.ts";

test("visitor statistics is an Insights item gated by analytics view", () => {
  const item = STAFF_NAV.find((entry) => entry.href === "/analytics");
  assert.ok(item);
  assert.equal(item.group, "Insights");
  assert.equal(item.label, "Visitor statistics");
  assert.equal(item.permission, "attendance.analytics.view");
});

test("reports stays on the reports permission", () => {
  const item = STAFF_NAV.find((entry) => entry.href === "/reports");
  assert.ok(item);
  assert.equal(item.permission, "reports.view");
});