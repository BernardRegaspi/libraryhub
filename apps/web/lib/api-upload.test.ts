import assert from "node:assert/strict";
import test from "node:test";

import { uploadPercent } from "./api-upload.ts";

test("uploadPercent returns 50 for half of a known total", () => {
  assert.equal(uploadPercent(50, 100), 50);
});

test("uploadPercent clamps a loaded value above the total to 100", () => {
  assert.equal(uploadPercent(150, 100), 100);
});

test("uploadPercent returns null when the total is missing or not positive", () => {
  assert.equal(uploadPercent(10, 0), null);
  assert.equal(uploadPercent(10, -1), null);
  assert.equal(uploadPercent(10, Number.NaN), null);
  assert.equal(uploadPercent(Number.NaN, 100), null);
});