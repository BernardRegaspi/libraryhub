import assert from "node:assert/strict";
import test from "node:test";

import { presetLabel } from "./analytics-range.ts";
import {
  analyticsGroupSelectLabel,
  analyticsLocationSelectLabel,
  analyticsReportSelectLabel,
  analyticsStatusSelectLabel,
} from "./analytics-select-labels.ts";

test("analytics select labels map raw values to spec copy", () => {
  assert.equal(presetLabel("today"), "Today");
  assert.equal(presetLabel("yesterday"), "Yesterday");
  assert.equal(presetLabel("this_week"), "This Week");
  assert.equal(presetLabel("this_month"), "This Month");
  assert.equal(presetLabel("custom"), "Custom");

  assert.equal(analyticsLocationSelectLabel("all"), "All locations");
  assert.equal(analyticsLocationSelectLabel("Main"), "Main");

  assert.equal(analyticsGroupSelectLabel("student"), "Students");
  assert.equal(analyticsGroupSelectLabel("faculty_staff"), "Faculty / staff");

  assert.equal(analyticsStatusSelectLabel("all"), "All statuses");
  assert.equal(analyticsStatusSelectLabel("needs_review"), "Needs review");

  assert.equal(analyticsReportSelectLabel("daily"), "Daily attendance");
  assert.equal(
    analyticsReportSelectLabel("breakdown"),
    "Department or location attendance",
  );
});