import assert from "node:assert/strict";
import test from "node:test";

import {
  collectionCodeForLabel,
  fitFontSize,
  formatCallNumber,
} from "./format.ts";

const base = {
  showCollection: true,
  showYear: true,
};

test("splits a code plus three tokens", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "CIR",
    override: null,
  });
  assert.deepEqual(result, {
    state: "split",
    lines: ["CIR", "570.72", "R165", "2025"],
  });
});

test("hides the collection and year lines when asked", () => {
  const result = formatCallNumber({
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "cir",
    override: null,
    showCollection: false,
    showYear: false,
  });
  assert.deepEqual(result.lines, ["570.72", "R165"]);
});

test("keeps an unsplittable call number on one line", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 c.2 v.3 2025 Reprint Ed.",
    collectionCode: "CIR",
    override: null,
  });
  assert.equal(result.state, "preserved");
  assert.deepEqual(result.lines, ["CIR 570.72 R165 c.2 v.3 2025 Reprint Ed."]);
});

test("missing call number uses the two warning lines", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "  ",
    collectionCode: "CIR",
    override: null,
  });
  assert.deepEqual(result, { state: "missing", lines: ["NO CALL", "NUMBER"] });
});

test("a non-empty override wins and drops blank lines", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "CIR",
    override: "FIL\n\n959.9\n",
  });
  assert.deepEqual(result, { state: "manual", lines: ["FIL", "959.9"] });
});

test("uses the call number prefix when Koha sends the collection description", () => {
  const rules = [
    { code: "CIR", enabled: true },
    { code: "FIL", enabled: true },
    { code: "UTH", enabled: false },
  ];
  assert.equal(
    collectionCodeForLabel("CIR 823 B223 2024", "Circulation", rules),
    "CIR",
  );
  assert.equal(
    collectionCodeForLabel("fil 959.9 A12 2020", "Collection", rules),
    "FIL",
  );
  assert.equal(
    collectionCodeForLabel("UTH 100 A1 2020", "Undergraduate", rules),
    "Undergraduate",
  );
});

test("a blank override falls through to the Koha call number", () => {
  const result = formatCallNumber({
    ...base,
    callNumber: "CIR 570.72 R165 2025",
    collectionCode: "CIR",
    override: "   ",
  });
  assert.equal(result.state, "split");
});

test("font size steps down until the lines fit", () => {
  const fitted = fitFontSize(["W".repeat(80)], {
    stickerWidthMm: 38,
    upperHeightMm: 39,
    maxFontPt: 15,
    lineHeight: 1.15,
  });
  assert.ok(fitted < 15);
  assert.ok(fitted >= 5);
});

test("a preserved call number that fits stays at the maximum font", () => {
  const fitted = fitFontSize(
    ["CIR 570.72 R165 c.2 v.3 2025 Reprint Ed."],
    {
      stickerWidthMm: 38,
      upperHeightMm: 39,
      maxFontPt: 15,
      lineHeight: 1.15,
    },
  );
  assert.equal(fitted, 15);
});