import assert from "node:assert/strict";
import test from "node:test";

import { attendanceTabs } from "./tabs.ts";

test("librarian sees records and kiosk but not device registration", () => {
  const labels = attendanceTabs([
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.devices.view",
  ]).map((tab) => tab.label);
  assert.deepEqual(labels, ["Active", "History", "Exceptions", "Devices", "Kiosk"]);
});

test("auditor sees the record tabs only", () => {
  const labels = attendanceTabs(["attendance.records.view"]).map((tab) => tab.id);
  assert.deepEqual(labels, ["active", "history", "exceptions"]);
});

test("library administrator sees session limits", () => {
  const labels = attendanceTabs([
    "attendance.records.view",
    "attendance.session_limits.manage",
  ]).map((tab) => tab.label);
  assert.equal(labels.includes("Session limits"), true);
});

test("librarian does not see session limits", () => {
  const labels = attendanceTabs([
    "attendance.records.view",
    "attendance.kiosk.access",
    "attendance.devices.view",
  ]).map((tab) => tab.label);
  assert.equal(labels.includes("Session limits"), false);
});