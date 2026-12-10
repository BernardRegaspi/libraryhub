import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_TEMPLATE,
  gridSize,
  pageCount,
  pageSlots,
  paperSize,
  sheetOrigin,
} from "./layout.ts";
import type { LabelTemplate } from "./types.ts";

test("default A4 portrait is 210 by 297", () => {
  assert.deepEqual(paperSize(DEFAULT_TEMPLATE), { widthMm: 210, heightMm: 297 });
});

test("landscape swaps the paper sides", () => {
  const landscape: LabelTemplate = { ...DEFAULT_TEMPLATE, orientation: "landscape" };
  assert.deepEqual(paperSize(landscape), { widthMm: 297, heightMm: 210 });
});

test("five by four stickers share the border", () => {
  const grid = gridSize(DEFAULT_TEMPLATE);
  assert.equal(grid.widthMm, 5 * (38 - 0.3) + 0.3);
  assert.equal(grid.heightMm, 4 * (60 - 0.3) + 0.3);
});

test("centered origin keeps the grid on the page", () => {
  const origin = sheetOrigin(DEFAULT_TEMPLATE);
  const grid = gridSize(DEFAULT_TEMPLATE);
  const paper = paperSize(DEFAULT_TEMPLATE);
  assert.ok(origin.fits);
  assert.ok(Math.abs(origin.leftMm - (paper.widthMm - grid.widthMm) / 2) < 0.001);
});

test("start alignment uses margins and offsets", () => {
  const shifted: LabelTemplate = {
    ...DEFAULT_TEMPLATE,
    horizontalAlign: "start",
    verticalAlign: "start",
    marginLeftMm: 10,
    marginTopMm: 20,
    offsetXMm: 1,
    offsetYMm: -1,
  };
  assert.deepEqual(sheetOrigin(shifted), { leftMm: 11, topMm: 19, fits: true });
});

test("starting slot consumes pages before the stickers", () => {
  const template: LabelTemplate = { ...DEFAULT_TEMPLATE, startPosition: 21 };
  assert.equal(pageCount(1, template), 2);
  assert.equal(pageSlots(["only"], 0, template).filter(Boolean).length, 0);
  assert.equal(pageSlots(["only"], 1, template)[0], "only");
});

test("a short last page leaves empty slots", () => {
  const slots = pageSlots(["a", "b"], 0, DEFAULT_TEMPLATE);
  assert.equal(slots.length, 20);
  assert.deepEqual(slots.slice(0, 2), ["a", "b"]);
  assert.equal(slots[2], null);
});