import assert from "node:assert/strict";
import test from "node:test";

import { visitHistoryExportBody } from "./visit-history-export-body.ts";

test("export converts check-in bounds to ISO like the history list", () => {
  const raw = "2025-06-15T10:30";
  const body = visitHistoryExportBody({
    check_in_from: raw,
    check_in_to: raw,
    status: "",
    device_id: "",
    patron_id: "",
  });
  assert.notEqual(body.check_in_from, raw);
  assert.notEqual(body.check_in_to, raw);
  assert.equal(
    new Date(body.check_in_from!).getTime(),
    new Date(raw).getTime(),
  );
  assert.equal(new Date(body.check_in_to!).getTime(), new Date(raw).getTime());
});