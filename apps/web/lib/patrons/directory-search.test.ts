import assert from "node:assert/strict";
import test from "node:test";

import {
  applyPatronDirectoryFilters,
  clipPatronQuery,
  filterPatronDirectoryItems,
  loadPatronDirectoryCorpus,
  paginatePatronDirectoryItems,
  patronDirectoryCommitNeeded,
  patronDirectoryFilterState,
  patronMatchesDirectoryQuery,
} from "./directory-search.ts";
import { parsePatronSearch } from "./search-params.ts";
import type { PatronDirectoryItem } from "./types.ts";

function patron(
  overrides: Partial<PatronDirectoryItem> & Pick<PatronDirectoryItem, "patron_id">,
): PatronDirectoryItem {
  return {
    firstname: null,
    surname: null,
    preferred_name: null,
    cardnumber: null,
    category_id: null,
    category_name: null,
    library_id: null,
    library_name: null,
    expiry_date: null,
    expired: 0,
    restricted: 0,
    patron_card_lost: 0,
    checkouts_count: 0,
    overdues_count: 0,
    ...overrides,
  };
}

test("clipPatronQuery keeps at most 80 characters", () => {
  assert.equal(clipPatronQuery("Ada"), "Ada");
  assert.equal(clipPatronQuery("x".repeat(81)).length, 80);
});

test("patron directory filters ignore the typed search text", () => {
  const committed = parsePatronSearch(
    new URLSearchParams("q=bernard&status=active&library_id=CPL&page=3"),
  );
  const filters = patronDirectoryFilterState(committed);
  assert.equal(filters.q, "");
  assert.equal(filters.status, "active");
  assert.equal(filters.libraryId, "CPL");
  assert.equal(filters.page, 1);
});

test("typing a name matches loaded patrons without changing filter state", () => {
  const rows = [
    patron({
      patron_id: 1,
      firstname: "Lanz",
      surname: "Bernard",
      cardnumber: "187151846",
    }),
    patron({
      patron_id: 2,
      firstname: "Ada",
      surname: "Cruz",
      cardnumber: "20001",
    }),
  ];
  assert.equal(patronMatchesDirectoryQuery(rows[0]!, "bernard"), true);
  assert.equal(patronMatchesDirectoryQuery(rows[1]!, "bernard"), false);
  assert.deepEqual(
    filterPatronDirectoryItems(rows, "bernard").map((row) => row.patron_id),
    [1],
  );
  assert.deepEqual(
    filterPatronDirectoryItems(rows, "187151846").map((row) => row.patron_id),
    [1],
  );
});

test("local search paginates the filtered patron rows", () => {
  const rows = Array.from({ length: 25 }, (_, index) =>
    patron({ patron_id: index + 1, surname: "Bernard" }),
  );
  const page = paginatePatronDirectoryItems(rows, 2, 20);
  assert.equal(page.items.length, 5);
  assert.equal(page.items[0]?.patron_id, 21);
  assert.equal(page.total, 25);
  assert.equal(page.hasNext, false);
});

test("loading the search corpus walks every filter page and skips q", async () => {
  const seen: string[] = [];
  const progress: number[][] = [];
  const items = await loadPatronDirectoryCorpus(
    parsePatronSearch(new URLSearchParams("q=bernard&status=active")),
    async (query) => {
      seen.push(query);
      const params = new URLSearchParams(query);
      assert.equal(params.get("q"), null);
      assert.equal(params.get("status"), "active");
      const page = Number(params.get("page"));
      if (page === 1) {
        return {
          items: [patron({ patron_id: 1, surname: "Bernard" })],
          has_next: true,
        };
      }
      return {
        items: [patron({ patron_id: 2, surname: "Cruz" })],
        has_next: false,
      };
    },
    (loaded) => {
      progress.push(loaded.map((row) => row.patron_id));
    },
  );
  assert.equal(seen.length, 2);
  assert.deepEqual(progress, [[1], [1, 2]]);
  assert.deepEqual(
    items.map((row) => row.patron_id),
    [1, 2],
  );
});

test("aborting corpus load stops further page fetches", async () => {
  const controller = new AbortController();
  const seen: string[] = [];
  await assert.rejects(
    () =>
      loadPatronDirectoryCorpus(
        parsePatronSearch(new URLSearchParams("status=active")),
        async (query) => {
          seen.push(query);
          controller.abort();
          return {
            items: [patron({ patron_id: 1, surname: "Bernard" })],
            has_next: true,
          };
        },
        undefined,
        controller.signal,
      ),
    (error: unknown) =>
      error instanceof DOMException && error.name === "AbortError",
  );
  assert.equal(seen.length, 1);
});

test("applying patron filters keeps the current page reset and does not need q", () => {
  const committed = parsePatronSearch(
    new URLSearchParams("category_id=ST&page=3"),
  );
  const next = applyPatronDirectoryFilters(committed, "", {
    categoryId: "Faculty",
  });
  assert.equal(next.q, "");
  assert.equal(next.categoryId, "Faculty");
  assert.equal(next.page, 1);
});

test("reapplying the same committed filters does not need another fetch", () => {
  const committed = parsePatronSearch(new URLSearchParams("status=active"));
  const next = applyPatronDirectoryFilters(committed, "", {
    status: "active",
  });
  assert.equal(patronDirectoryCommitNeeded(committed, next), false);
});
