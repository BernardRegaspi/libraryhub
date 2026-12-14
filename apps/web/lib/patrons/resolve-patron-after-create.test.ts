import assert from "node:assert/strict";
import test from "node:test";

import { resolvePatronIdAfterFailedCreate } from "./resolve-patron-after-create.ts";

test("resolvePatronIdAfterFailedCreate uses patron_id from error detail", async () => {
  assert.equal(
    await resolvePatronIdAfterFailedCreate(
      { code: "invalid_academic", message: "Bad academic", patron_id: 42 },
      "",
    ),
    42,
  );
  assert.equal(
    await resolvePatronIdAfterFailedCreate(
      { code: "academic_conflict", message: "Conflict", patron_id: "99" },
      "",
    ),
    99,
  );
});

test("resolvePatronIdAfterFailedCreate returns null without id or cardnumber", async () => {
  assert.equal(
    await resolvePatronIdAfterFailedCreate(
      { code: "invalid_academic", message: "Bad academic" },
      "",
    ),
    null,
  );
  assert.equal(
    await resolvePatronIdAfterFailedCreate(
      { code: "invalid_academic", message: "Bad academic" },
      "   ",
    ),
    null,
  );
});