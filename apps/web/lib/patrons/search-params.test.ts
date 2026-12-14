import assert from "node:assert/strict";
import test from "node:test";

import { parsePatronSearch, serializePatronSearch } from "./search-params.ts";

test("patron params round trip and drop invalid filters", () => {
  const parsed = parsePatronSearch(
    new URLSearchParams(
      "q=Ada&category_id=ST&library_id=CPL&status=expired&page=2&sort=cardnumber&direction=desc",
    ),
  );
  assert.equal(parsed.q, "Ada");
  assert.equal(parsed.categoryId, "ST");
  assert.equal(parsed.libraryId, "CPL");
  assert.equal(parsed.status, "expired");
  assert.equal(parsed.page, 2);
  assert.equal(parsed.sort, "cardnumber");
  assert.equal(parsed.direction, "desc");
  const again = parsePatronSearch(new URLSearchParams(serializePatronSearch(parsed)));
  assert.deepEqual(again, parsed);
  assert.equal(
    parsePatronSearch(new URLSearchParams("status=maybe&page=0&sort=email")).status,
    "",
  );
  assert.equal(
    parsePatronSearch(new URLSearchParams("status=maybe&page=0&sort=email")).page,
    1,
  );
  assert.equal(
    parsePatronSearch(new URLSearchParams("status=maybe&page=0&sort=email")).sort,
    "surname",
  );
});

test("academic params round-trip and persist when page changes", () => {
  const parsed = parsePatronSearch(
    new URLSearchParams(
      "academic_level=COLLEGE&academic_department=COA&program_code=BSA&year_or_grade=2&strand=STEM&page=2",
    ),
  );
  assert.equal(parsed.academicLevel, "COLLEGE");
  assert.equal(parsed.academicDepartment, "COA");
  assert.equal(parsed.programCode, "BSA");
  assert.equal(parsed.yearOrGrade, "2");
  assert.equal(parsed.strand, "STEM");
  assert.equal(parsed.page, 2);
  const again = parsePatronSearch(new URLSearchParams(serializePatronSearch(parsed)));
  assert.deepEqual(again, parsed);
  const page3 = { ...parsed, page: 3 };
  const serialized = serializePatronSearch(page3);
  assert.match(serialized, /academic_level=COLLEGE/);
  assert.match(serialized, /program_code=BSA/);
  const reparsed = parsePatronSearch(new URLSearchParams(serialized));
  assert.equal(reparsed.page, 3);
  assert.equal(reparsed.academicLevel, "COLLEGE");
  assert.equal(reparsed.programCode, "BSA");
});