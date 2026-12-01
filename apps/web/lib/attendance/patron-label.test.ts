import assert from "node:assert/strict";
import test from "node:test";

import { patronFilterLabel } from "./patron-label.ts";

test("preferred name appears in the patron filter label", () => {
  assert.equal(
    patronFilterLabel({
      preferred_name: "Ace",
      firstname: "Ada",
      surname: "Cruz",
      patron_id: 4,
    }),
    "Ace · ID 4",
  );
});

test("card number alone does not appear in the filter label", () => {
  const card = "CARD-998877";
  const label = patronFilterLabel({
    preferred_name: "",
    firstname: "",
    surname: "",
    patron_id: 99,
  });
  assert.equal(label, "ID 99");
  assert.ok(!label.includes(card));
});