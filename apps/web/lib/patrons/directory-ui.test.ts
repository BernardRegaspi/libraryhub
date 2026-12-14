import assert from "node:assert/strict";
import test from "node:test";

import { PATRON_CLEAR_ALL_FILTERS_LABEL } from "./directory-ui.ts";

test("patron directory clear filters button label", () => {
  assert.equal(PATRON_CLEAR_ALL_FILTERS_LABEL, "Clear all filters");
});