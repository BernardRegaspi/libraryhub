import assert from "node:assert/strict";
import test from "node:test";
import { nextImportStep } from "./stepper.ts";

test("preview cannot jump to completed without confirm", () => {
  assert.equal(nextImportStep("preview", "confirm"), "confirm");
  assert.equal(nextImportStep("upload", "completed"), "upload");
});