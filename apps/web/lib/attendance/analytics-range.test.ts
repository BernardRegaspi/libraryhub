import assert from "node:assert/strict";
import test from "node:test";

import {
  analyticsQuery,
  customRangeProblem,
  presetLabel,
} from "./analytics-range.ts";

test("preset labels match the visitor statistics selects", () => {
  assert.equal(presetLabel("today"), "Today");
  assert.equal(presetLabel("yesterday"), "Yesterday");
  assert.equal(presetLabel("this_week"), "This Week");
  assert.equal(presetLabel("this_month"), "This Month");
  assert.equal(presetLabel("custom"), "Custom");
});

test("query string omits department and empty location", () => {
  const query = analyticsQuery({
    preset: "today",
    location: "all",
  });
  assert.equal(query, "preset=today");
  assert.equal(query.includes("department"), false);
});

test("custom range waits until both dates are chosen", () => {
  assert.equal(customRangeProblem("", ""), "missing");
  assert.equal(customRangeProblem("2026-12-01", ""), "missing");
  assert.equal(customRangeProblem("2026-12-01", "2026-12-12"), null);
  assert.equal(customRangeProblem("2026-12-12", "2026-12-01"), "invalid");
  assert.equal(customRangeProblem("2025-01-01", "2026-12-31"), "invalid");
});