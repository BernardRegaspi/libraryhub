import { expect, test, type Page } from "@playwright/test";
import {
  createServer,
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from "node:http";

import type { CurrentUser } from "@/lib/auth/types";

const API_STUB_PORT = 8802;
const COLLEGE_ID = "33333333-3333-4333-8333-333333333301";
const COLLEGE_DEPARTMENT = {
  id: COLLEGE_ID,
  code: "COLLEGE",
  name: "College Library",
};
const SESSION_COOKIE = {
  name: "libraryhub_session",
  value: "playwright-attendance-session",
  domain: "127.0.0.1",
  path: "/",
};
const CSRF_COOKIE = {
  name: "libraryhub_csrf",
  value: "playwright-attendance-csrf",
  domain: "127.0.0.1",
  path: "/",
};

const SESSION_LIMITS_DEFAULT = {
  student_limit_hours: null,
  faculty_limit_hours: null,
  updated_at: null,
  updated_by: null,
};

let apiStubServer: Server | undefined;
let authMeUser: CurrentUser | null = null;
let savedBody: {
  student_limit_hours: number | null;
  faculty_limit_hours: number | null;
} | null = null;
let sessionLimitsGetFails = false;

function attendanceUser(permissions: string[]): CurrentUser {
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

function readJsonBody(
  request: IncomingMessage,
): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk) => chunks.push(chunk));
    request.on("end", () => {
      const raw = Buffer.concat(chunks).toString("utf8");
      if (!raw) {
        resolve({});
        return;
      }
      try {
        resolve(JSON.parse(raw) as Record<string, unknown>);
      } catch (error) {
        reject(error);
      }
    });
    request.on("error", reject);
  });
}

test.beforeAll(async () => {
  apiStubServer = createServer(
    async (request: IncomingMessage, response: ServerResponse) => {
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

      if (
        url === "/api/v1/attendance/visits/active" &&
        request.method === "GET"
      ) {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify({ items: [] }));
        return;
      }

      if (
        url === "/api/v1/attendance/session-limits" &&
        request.method === "GET"
      ) {
        if (sessionLimitsGetFails) {
          response.writeHead(500, { "Content-Type": "application/json" });
          response.end(JSON.stringify({ detail: "Session limits unavailable" }));
          return;
        }
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(SESSION_LIMITS_DEFAULT));
        return;
      }

      if (
        url === "/api/v1/attendance/session-limits" &&
        request.method === "PUT"
      ) {
        const body = await readJsonBody(request);
        savedBody = {
          student_limit_hours:
            (body.student_limit_hours as number | null) ?? null,
          faculty_limit_hours:
            (body.faculty_limit_hours as number | null) ?? null,
        };
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(
          JSON.stringify({
            ...SESSION_LIMITS_DEFAULT,
            student_limit_hours: savedBody.student_limit_hours,
            faculty_limit_hours: savedBody.faculty_limit_hours,
            updated_at: "2026-12-12T12:00:00+08:00",
            updated_by: authMeUser?.user.id ?? null,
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
  savedBody = null;
  sessionLimitsGetFails = false;
  await page.context().addCookies([SESSION_COOKIE, CSRF_COOKIE]);
  await page.route(/\/api\/v1\/attendance\//, async (route) => {
    const incoming = route.request();
    const path = new URL(incoming.url());
    const target = `http://127.0.0.1:${API_STUB_PORT}${path.pathname}${path.search}`;
    const headers: Record<string, string> = {};
    for (const [key, value] of Object.entries(incoming.headers())) {
      headers[key] = value;
    }
    const response = await fetch(target, {
      method: incoming.method(),
      headers,
      body:
        incoming.method() === "GET" || incoming.method() === "HEAD"
          ? undefined
          : incoming.postDataBuffer() ?? undefined,
    });
    const body = await response.text();
    await route.fulfill({
      status: response.status,
      headers: Object.fromEntries(response.headers.entries()),
      body,
    });
  });
});

async function openDesk(page: Page, permissions: string[]) {
  authMeUser = attendanceUser(permissions);
  await page.goto("/attendance");
}

test("session limits tab is absent without manage permission", async ({
  page,
}) => {
  await openDesk(page, ["attendance.records.view"]);
  await expect(page.getByRole("button", { name: "Active" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Session limits" })).toHaveCount(
    0,
  );
});

test("failed session limits load does not offer save", async ({ page }) => {
  sessionLimitsGetFails = true;
  await openDesk(page, [
    "attendance.records.view",
    "attendance.session_limits.manage",
  ]);
  await page.getByRole("button", { name: "Session limits" }).click();
  await expect(page).toHaveURL(/tab=limits/);
  await expect(
    page.getByRole("alert").filter({ hasText: "API request failed:" }),
  ).toBeVisible();
  await expect(page.getByText("Not saved yet.")).toHaveCount(0);
  await expect(page.getByLabel("Students")).toHaveCount(0);
  await expect(page.getByLabel("Faculty / staff")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save", exact: true })).toHaveCount(
    0,
  );
  expect(savedBody).toBeNull();
});

test("save sends both selected session limits", async ({ page }) => {
  await openDesk(page, [
    "attendance.records.view",
    "attendance.session_limits.manage",
  ]);
  await page.getByRole("button", { name: "Session limits" }).click();
  await expect(page).toHaveURL(/tab=limits/);
  await expect(page.getByText("Not saved yet.")).toBeVisible();
  await expect(page.getByLabel("Students")).toContainText("No limit");
  await expect(page.getByLabel("Faculty / staff")).toContainText("No limit");
  await page.getByLabel("Students").click();
  await page.getByRole("option", { name: "4 hours" }).click();
  await expect(page.getByLabel("Students")).toContainText("4 hours");
  await page.getByLabel("Faculty / staff").click();
  await page.getByRole("option", { name: "5 hours" }).click();
  await expect(page.getByLabel("Faculty / staff")).toContainText("5 hours");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  expect(savedBody).toEqual({
    student_limit_hours: 4,
    faculty_limit_hours: 5,
  });
});