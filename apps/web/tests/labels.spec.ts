import { expect, test, type Page } from "@playwright/test";
import {
  createServer,
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from "node:http";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { CurrentUser } from "@/lib/auth/types";
import { templateToPayload } from "@/lib/labels/api";
import { DEFAULT_TEMPLATE } from "@/lib/labels/layout";

const API_STUB_PORT = 8801;
const COLLEGE_ID = "33333333-3333-4333-8333-333333333301";
const COLLEGE_DEPARTMENT = {
  id: COLLEGE_ID,
  code: "COLLEGE",
  name: "College Library",
};
const SESSION_COOKIE = {
  name: "libraryhub_session",
  value: "playwright-labels-session",
  domain: "127.0.0.1",
  path: "/",
};

const LABEL_ITEMS = [
  {
    item_id: 1001,
    barcode: "3900001001001",
    call_number: "CIR 570.72 R165 2025",
    collection_code: "CIR",
    title: "Research methods in education",
    author: "R. Rivera",
    isbn: "978-0-123456-78-9",
    item_type_id: "BOOK",
    item_type_label: "Book",
    material: "Paper",
    location: "Stacks",
    publication_year: 2025,
    home_library_id: "COLLEGE",
    department_name: "College Library",
  },
  {
    item_id: 1002,
    barcode: "3900001001002",
    call_number: "ZZZ 020 L55 2020",
    collection_code: "ZZZ",
    title: "Library science handbook",
    author: "L. Lee",
    isbn: "978-0-987654-32-1",
    item_type_id: "BOOK",
    item_type_label: "Book",
    material: "Paper",
    location: "Stacks",
    publication_year: 2020,
    home_library_id: "COLLEGE",
    department_name: "College Library",
  },
];

const LABEL_CONFIG = {
  template: templateToPayload(DEFAULT_TEMPLATE),
  legend: [
    {
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      group: "general",
      group_name: "General",
      code: "CIR",
      display_name: "Circulating",
      color: "#FFFFFF",
      enabled: true,
    },
  ],
  fields: {
    search: ["author", "barcode", "call_number", "item_id", "title"],
    filters: [
      "collection",
      "item_type",
      "location",
      "material",
      "publication_year",
    ],
    sort: ["call_number"],
  },
};

const LABELS_CSS = readFileSync(
  join(process.cwd(), "app/(app)/labels/labels.css"),
  "utf8",
);

let apiStubServer: Server | undefined;
let authMeUser: CurrentUser | null = null;

function labelsUser(permissions: string[]): CurrentUser {
  return {
    user: {
      id: "22222222-2222-4222-8222-222222222201",
      username: "ada",
      display_name: "Ada Cruz",
      email: "ada@usant.edu.ph",
      initials: "AC",
      status: "active",
    },
    assignments: [],
    permissions,
    departments: [COLLEGE_DEPARTMENT],
    active_department_id: COLLEGE_ID,
    can_select_all_departments: false,
    koha_configured: true,
  };
}

test.beforeAll(async () => {
  apiStubServer = createServer(
    (request: IncomingMessage, response: ServerResponse) => {
      const url = request.url ?? "";

      if (url === "/api/v1/auth/me" && request.method === "GET") {
        if (authMeUser) {
          response.writeHead(200, { "Content-Type": "application/json" });
          response.end(JSON.stringify(authMeUser));
          return;
        }
        response.writeHead(401);
        response.end();
        return;
      }

      if (url === "/api/v1/labels/config" && request.method === "GET") {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(LABEL_CONFIG));
        return;
      }

      if (url === "/api/v1/labels/prints" && request.method === "POST") {
        request.resume();
        response.writeHead(204);
        response.end();
        return;
      }

      if (url.startsWith("/api/v1/labels/items") && request.method === "GET") {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(
          JSON.stringify({
            items: LABEL_ITEMS,
            page: 1,
            per_page: 25,
            total: LABEL_ITEMS.length,
            sorted_on_page: false,
          }),
        );
        return;
      }

      response.writeHead(404);
      response.end();
    },
  );
  await new Promise<void>((resolve, reject) => {
    apiStubServer!.once("error", reject);
    apiStubServer!.listen(API_STUB_PORT, "127.0.0.1", () => resolve());
  });
});

test.afterAll(async () => {
  if (!apiStubServer) {
    return;
  }
  await new Promise<void>((resolve, reject) => {
    apiStubServer!.close((error) => (error ? reject(error) : resolve()));
  });
});

test.beforeEach(async ({ page }) => {
  authMeUser = null;
  await page.context().addCookies([SESSION_COOKIE]);
});

async function openLabels(page: Page, permissions: string[]) {
  authMeUser = labelsUser(permissions);
  await page.goto("/labels");
}

test("renders the A4 sheet with mapped and hatched strips", async ({ page }) => {
  await openLabels(page, ["labels.view", "labels.print"]);
  await expect(page.getByText("Title", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Collection", { exact: true }).first()).toBeVisible();

  await expect(
    page.getByRole("heading", {
      name: "Call Number Labels & Sticker Printing",
    }),
  ).toBeVisible();

  for (const item of LABEL_ITEMS) {
    await page
      .getByRole("checkbox", {
        name: `Select item ${item.barcode}`,
        exact: true,
      })
      .check();
  }

  const sheet = page.locator(".label-sheet").first();
  await expect(sheet).toBeVisible();
  await expect(sheet).toHaveAttribute("style", /width:\s*210mm/);
  await expect(sheet).toHaveAttribute("style", /height:\s*297mm/);

  const stickers = sheet.locator(".label-sticker");
  await expect(stickers).toHaveCount(2);

  const hatchedStrip = await stickers
    .filter({ hasText: "ZZZ" })
    .evaluate((sticker) => (sticker as HTMLElement).style.background);
  expect(hatchedStrip).toContain("repeating-linear-gradient");

  const seam = await stickers.evaluateAll((nodes) => {
    const boxes = nodes.map((node) => node.getBoundingClientRect());
    if (boxes.length < 2) {
      return null;
    }
    return Math.abs(boxes[1].left - boxes[0].right);
  });
  expect(seam).not.toBeNull();
  expect(seam!).toBeLessThanOrEqual(2);

  expect(LABELS_CSS).toContain("#label-print-root");
  expect(LABELS_CSS).toContain("body > *:not(#label-print-root)");
  expect(LABELS_CSS).toContain("print-color-adjust: exact");
  expect(LABELS_CSS).not.toContain("visibility: hidden");
});

function pdfPageCount(pdf: Buffer): number {
  const text = pdf.toString("latin1");
  return text.match(/\/Type\s*\/Page(?![s])/g)?.length ?? 0;
}

test("prints one sheet for the test page and for the label page", async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.print = () => {};
  });
  await openLabels(page, ["labels.view", "labels.print"]);
  await expect(page.getByRole("button", { name: "Print test page" })).toBeEnabled();
  await page.getByRole("button", { name: "Print test page" }).click();
  await expect(page.locator("#label-print-root .label-sheet")).toHaveCount(1);
  const testPdf = await page.pdf({
    preferCSSPageSize: true,
    printBackground: true,
  });
  expect(pdfPageCount(testPdf)).toBe(1);

  for (const item of LABEL_ITEMS) {
    await page
      .getByRole("checkbox", {
        name: `Select item ${item.barcode}`,
        exact: true,
      })
      .check();
  }
  await page.getByRole("button", { name: "Print Labels" }).click();
  await page.getByRole("button", { name: "Print now" }).click();
  await expect(page.locator("#label-print-root .label-sticker")).toHaveCount(2);
  const labelPdf = await page.pdf({
    preferCSSPageSize: true,
    printBackground: true,
  });
  expect(pdfPageCount(labelPdf)).toBe(1);
});

test("disables Print Labels without labels.print", async ({ page }) => {
  await openLabels(page, ["labels.view"]);

  await expect(page.getByRole("button", { name: "Print Labels" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Select All" })).toBeDisabled();
  for (const item of LABEL_ITEMS) {
    await expect(
      page.getByRole("checkbox", {
        name: `Select item ${item.barcode}`,
        exact: true,
      }),
    ).toBeDisabled();
  }
});