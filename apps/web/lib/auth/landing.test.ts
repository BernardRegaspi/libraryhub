import assert from "node:assert/strict";
import test from "node:test";

import { landingPath } from "./landing.ts";

test("library administrator permissions land on the dashboard", () => {
  const path = landingPath(
    ["catalog.view", "dashboard.view", "staff.view"],
    null,
  );
  assert.equal(path, "/dashboard");
});