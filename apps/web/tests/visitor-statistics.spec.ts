import { expect, test, type Page } from "@playwright/test";
import {
  createServer,
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from "node:http";

import type { CurrentUser } from "@/lib/auth/types";

const API_STUB_PORT = 8803;
const ROLE_DEPARTMENT_HEAD = "11111111-1111-4111-8111-111111111103";
const ROLE_AUDITOR = "11111111-1111-4111-8111-111111111106";
const COLLEGE_ID = "33333333-3333-4333-8333-333333333301";
const COLLEGE_DEPARTMENT = {
  id: COLLEGE_ID,
  code: "COLLEGE",
  name: "College Library",
};

let apiStubServer: Server | undefined;

function readCookie(
  header: string | undefined,
  name: string,
): string | undefined {
  if (!header) {
    return undefined;
  }
  for (const part of header.split(";")) {
    const trimmed = part.trim();
    const equals = trimmed.indexOf("=");
    if (equals === -1) {
      continue;
    }
    const key = trimmed.slice(0, equals);
    if (key === name) {
      return decodeURIComponent(trimmed.slice(equals + 1));
    }
  }
  return undefined;
}

function analyticsUser(mode: string): CurrentUser {
  const permissions = ["dashboard.view"];
  let roleId = ROLE_DEPARTMENT_HEAD;
  let roleName = "Department Head";

  if (mode === "no-analytics") {
    return {
      user: {
        id: "22222222-2222-4222-8222-222222222201",
        username: "ada",
        display_name: "Ada Cruz",
        email: "ada@usant.edu.ph",
        initials: "AC",
        status: "active",
      },
      assignments: [
        {
          role: { id: "11111111-1111-4111-8111-111111111104", name: "Librarian" },
          department_id: COLLEGE_ID,
        },
      ],
      permissions,
      departments: [COLLEGE_DEPARTMENT],
      active_department_id: COLLEGE_ID,
      can_select_all_departments: false,
      koha_configured: true,
    };
  }

  permissions.push("attendance.analytics.view");
  if (mode === "auditor") {
    roleId = ROLE_AUDITOR;
    roleName = "Auditor";
    permissions.push("attendance.records.view");
  } else {
    permissions.push("attendance.records.view", "attendance.records.export");
  }

  return {
    user: {
      id: "22222222-2222-4222-8222-222222222201",
      username: "ada",
      display_name: "Ada Cruz",
      email: "ada@usant.edu.ph",
      initials: "AC",
      status: "active",
    },
    assignments: [
      {
        role: { id: roleId, name: roleName },
        department_id: COLLEGE_ID,
      },
    ],
    permissions,
    departments: [COLLEGE_DEPARTMENT],
    active_department_id: COLLEGE_ID,
    can_select_all_departments: false,
    koha_configured: true,
  };
}

const SUMMARY_OK = {
  as_of: "2026-12-12T15:00:00+08:00",
  active_students: 2,
  total_visits: 5,
  unique_visitors: 4,
  completed_hours: 7.5,
  locations: ["Entrance"],
};

const CHARTS_OK = {
  empty: false,
  daily: [
    { date: "2026-12-11", label: "12-11", visits: 3 },
    { date: "2026-12-12", label: "12-12", visits: 2 },
  ],
  monthly: [
    { month: "2026-11-01", label: "Nov", visits: 8 },
    { month: "2026-12-01", label: "Dec", visits: 5 },
  ],
  peak_hours: [
    { hour: 9, label: "9AM", visits: 2 },
    { hour: 15, label: "3PM", visits: 4 },
  ],
  departments: [
    {
      code: "COLLEGE",
      short_label: "College",
      label: "College Library",
      visits: 5,
      share: 100,
    },
  ],
};

const CHARTS_EMPTY = {
  empty: true,
  daily: [
    { date: "2026-12-11", label: "12-11", visits: 0 },
    { date: "2026-12-12", label: "12-12", visits: 0 },
  ],
  monthly: [
    { month: "2026-11-01", label: "Nov", visits: 0 },
    { month: "2026-12-01", label: "Dec", visits: 0 },
  ],
  peak_hours: [
    { hour: 9, label: "9AM", visits: 0 },
    { hour: 15, label: "3PM", visits: 0 },
  ],
  departments: [],
};

const RANKINGS_OK = {
  group: "student",
  omitted_older_visits: false,
  most_visits: [
    {
      rank: 1,
      patron_label: "Bea Santos",
      koha_patron_id: "9",
      visit_count: 3,
      completed_hours: 4.5,
    },
  ],
  most_hours: [
    {
      rank: 1,
      patron_label: "Bea Santos",
      koha_patron_id: "9",
      visit_count: 3,
      completed_hours: 4.5,
    },
  ],
};

const RECORDS_OK = {
  items: [
    {
      visit_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      patron_label: "Bea Santos",
      koha_patron_id: "9",
      location: "Entrance",
      check_in_at: "2026-12-12T09:00:00+08:00",
      check_out_at: "2026-12-12T10:30:00+08:00",
      duration_seconds: 5400,
      duration_kind: "completed",
      visit_status: "completed",
      stale: false,
      period_visit_count: 3,
      period_completed_hours: 4.5,
    },
    {
      visit_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      patron_label: "Cara Lim",
      koha_patron_id: "12",
      location: "Entrance",
      check_in_at: "2026-12-12T11:00:00+08:00",
      check_out_at: null,
      duration_seconds: null,
      duration_kind: "open",
      visit_status: "active",
      stale: true,
      period_visit_count: 1,
      period_completed_hours: 0,
    },
  ],
  page: 1,
  per_page: 25,
  total: 2,
  open_count: 2,
  stale_count: 1,
  as_of: "2026-12-12T15:00:00+08:00",
};

const REPORT_OK = {
  report_id: "daily",
  title: "Daily attendance",
  source: "ULMS attendance",
  generated_at: "2026-12-12T15:00:00+08:00",
  timezone: "Asia/Manila",
  filters: {
    preset: "today",
    location: null,
  },
  inclusion: "Check-ins in range",
  freshness: "live",
  columns: ["date", "check_ins"],
  rows: [{ date: "2026-12-12", check_ins: 5 }],
  summary: { total_check_ins: 5 },
};

const DASHBOARD_OK = {
  generated_at: "2026-12-12T07:00:00Z",
  timezone: "Asia/Manila",
  range: "14d",
  range_start: "2026-11-28",
  range_end: "2026-12-12",
  department: {
    id: COLLEGE_ID,
    name: "College Library",
    branch_mapped: true,
  },
  koha: { status: "connected", checked_at: "2026-12-12T07:00:00Z" },
  postgres: { status: "healthy", checked_at: "2026-12-12T07:00:00Z" },
  snapshots: {
    items: 10,
    active_loans: 4,
    overdue_loans: null,
    open_holds: 2,
    patrons: 8,
  },
  circulation: {
    total: 3,
    days: [{ date: "2026-12-12", checkouts: 3 }],
  },
  comparison: null,
  activity: [],
};

test.beforeAll(async () => {
  apiStubServer = createServer(
    (request: IncomingMessage, response: ServerResponse) => {
      const url = request.url ?? "";
      const pathname = new URL(url, "http://127.0.0.1").pathname;
      const mode =
        readCookie(request.headers.cookie, "analytics_mode") ?? "head";

      if (url === "/api/v1/auth/me" && request.method === "GET") {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(analyticsUser(mode)));
        return;
      }

      if (pathname === "/api/v1/dashboard" && request.method === "GET") {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(DASHBOARD_OK));
        return;
      }

      const search = new URL(url, "http://127.0.0.1").searchParams;
      const customIncomplete =
        search.get("preset") === "custom" &&
        (!search.get("start") || !search.get("end"));

      if (
        pathname === "/api/v1/attendance/analytics/summary" &&
        request.method === "GET"
      ) {
        if (customIncomplete) {
          response.writeHead(422, { "Content-Type": "application/json" });
          response.end(
            JSON.stringify({
              detail: {
                code: "invalid_range",
                message: "Choose a start date and an end date within 366 days.",
              },
            }),
          );
          return;
        }
        if (mode === "summary-fail") {
          response.writeHead(503, { "Content-Type": "application/json" });
          response.end(
            JSON.stringify({
              detail: {
                code: "attendance_unavailable",
                message: "Attendance is unavailable. Try again.",
              },
            }),
          );
          return;
        }
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(SUMMARY_OK));
        return;
      }

      if (
        pathname === "/api/v1/attendance/analytics/charts" &&
        request.method === "GET"
      ) {
        const body = mode === "charts-empty" ? CHARTS_EMPTY : CHARTS_OK;
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(body));
        return;
      }

      if (
        pathname === "/api/v1/attendance/analytics/rankings" &&
        request.method === "GET"
      ) {
        if (customIncomplete) {
          response.writeHead(422, { "Content-Type": "application/json" });
          response.end(
            JSON.stringify({
              detail: {
                code: "invalid_range",
                message: "Choose a start date and an end date within 366 days.",
              },
            }),
          );
          return;
        }
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(RANKINGS_OK));
        return;
      }

      if (
        pathname === "/api/v1/attendance/analytics/records" &&
        request.method === "GET"
      ) {
        if (customIncomplete) {
          response.writeHead(422, { "Content-Type": "application/json" });
          response.end(
            JSON.stringify({
              detail: {
                code: "invalid_range",
                message: "Choose a start date and an end date within 366 days.",
              },
            }),
          );
          return;
        }
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(RECORDS_OK));
        return;
      }

      if (
        pathname.startsWith("/api/v1/attendance/analytics/reports/") &&
        request.method === "GET"
      ) {
        if (customIncomplete) {
          response.writeHead(422, { "Content-Type": "application/json" });
          response.end(
            JSON.stringify({
              detail: {
                code: "invalid_range",
                message: "Choose a start date and an end date within 366 days.",
              },
            }),
          );
          return;
        }
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(REPORT_OK));
        return;
      }

      if (
        pathname.startsWith("/api/v1/attendance/analytics/students/") &&
        request.method === "GET"
      ) {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(
          JSON.stringify({
            koha_patron_id: "9",
            patron_label: "Bea Santos",
            period_visit_count: 3,
            period_completed_hours: 4.5,
            as_of: "2026-12-12T15:00:00+08:00",
            visits: [],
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

async function setMode(page: Page, mode: string) {
  await page.context().addCookies([
    {
      name: "libraryhub_session",
      value: "playwright-analytics-session",
      domain: "127.0.0.1",
      path: "/",
    },
    {
      name: "analytics_mode",
      value: mode,
      domain: "127.0.0.1",
      path: "/",
    },
  ]);
}

test("visitor statistics link is hidden without analytics permission", async ({
  page,
}) => {
  await setMode(page, "no-analytics");
  await page.goto("/dashboard");
  await expect(page.getByRole("link", { name: "Visitor statistics" })).toHaveCount(
    0,
  );
});

function summaryCardsSection(page: Page) {
  return page.locator("div.grid").filter({
    has: page.getByText("Active students", { exact: true }),
  });
}

function reportsCard(page: Page) {
  return page.locator('[data-slot="card"]').filter({
    has: page.locator('[data-slot="card-title"]').filter({ hasText: /^Reports$/ }),
  });
}

test("visitor statistics page shows the heading and four cards", async ({
  page,
}) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  await expect(
    page.getByRole("heading", { name: "Visitor statistics" }),
  ).toBeVisible();
  const summaryCards = summaryCardsSection(page);
  await expect(summaryCards.getByText("Active students")).toBeVisible();
  await expect(summaryCards.getByText("Total visits")).toBeVisible();
  await expect(summaryCards.getByText("Unique visitors")).toBeVisible();
  await expect(summaryCards.getByText("Completed hours", { exact: true })).toBeVisible();
});

function dailyVisitorsCard(page: Page) {
  return page.locator('[data-slot="card"]').filter({
    has: page
      .locator('[data-slot="card-title"]')
      .filter({ hasText: /^Daily visitors \(last 30 days\)$/ }),
  });
}

test("failed summary shows the attendance error and retry", async ({ page }) => {
  await setMode(page, "summary-fail");
  await page.goto("/analytics");
  const summaryCards = summaryCardsSection(page);
  const alerts = summaryCards.getByRole("alert");
  await expect(alerts).toHaveCount(4);
  for (const alert of await alerts.all()) {
    await expect(alert).toContainText("Attendance is unavailable. Try again.");
  }
  await expect(
    summaryCards.getByRole("button", { name: "Try again" }),
  ).toHaveCount(4);

  const dailyChart = dailyVisitorsCard(page);
  await expect(dailyChart).toBeVisible();
  await expect(dailyChart.getByRole("alert")).toHaveCount(0);
});

test("empty charts keep the visitor chart titles", async ({ page }) => {
  await setMode(page, "charts-empty");
  await page.goto("/analytics");
  await expect(
    page.getByText("Daily visitors (last 30 days)", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Monthly visitors (12 months)", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Peak hours (weekday profile)", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Visitors by department", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("No visits in the last 30 days.", { exact: true }),
  ).toBeVisible();
  const chartCards = page.locator('[data-slot="card"]').filter({
    has: page.locator('[data-slot="card-title"]').filter({
      hasText:
        /^(Daily visitors \(last 30 days\)|Monthly visitors \(12 months\)|Peak hours \(weekday profile\)|Visitors by department)$/,
    }),
  });
  await expect(chartCards.locator("table")).toHaveCount(0);
});

test("custom range waits for both dates", async ({ page }) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  await page.getByRole("combobox", { name: "Date range" }).click();
  await page.getByRole("option", { name: "Custom" }).click();
  await expect(
    page.getByText("Choose a start date and an end date.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("Choose a start date and an end date within 366 days.", {
      exact: true,
    }),
  ).toHaveCount(0);
  await expect(
    summaryCardsSection(page).getByRole("button", { name: "Try again" }),
  ).toHaveCount(0);
  await expect(
    page.getByText("Daily visitors (last 30 days)", { exact: true }),
  ).toBeVisible();
  await page.getByLabel("Start").fill("2026-12-01");
  await page.getByLabel("End").fill("2026-12-12");
  await expect(
    page.getByText("Choose a start date and an end date.", { exact: true }),
  ).toHaveCount(0);
  await expect(page.getByText("Total visits", { exact: true })).toBeVisible();
  await expect(
    summaryCardsSection(page).getByText("5", { exact: true }),
  ).toBeVisible();
});

test("department chart shows the live library legend", async ({ page }) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  const department = page.locator('[data-slot="card"]').filter({
    has: page
      .locator('[data-slot="card-title"]')
      .filter({ hasText: /^Visitors by department$/ }),
  });
  await expect(department.getByText("College", { exact: true })).toHaveCount(2);
  await expect(
    department.getByText("College Library", { exact: true }),
  ).toBeVisible();
  await expect(department.getByText("100%", { exact: true })).toBeVisible();
});

test("auditor preview hides download buttons", async ({ page }) => {
  await setMode(page, "auditor");
  await page.goto("/analytics");
  const reports = reportsCard(page);
  await reports.scrollIntoViewIfNeeded();
  await expect(reports.getByRole("button", { name: "Download CSV" })).toHaveCount(
    0,
  );
  await expect(reports.getByRole("button", { name: "Download Excel" })).toHaveCount(
    0,
  );
});

function recordsCard(page: Page) {
  return page.locator('[data-slot="card"]').filter({
    has: page.locator('[data-slot="card-title"]').filter({ hasText: /^Records$/ }),
  });
}

test("records viewer sees the most visits table", async ({ page }) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  await expect(
    page.getByRole("heading", { name: "Most visits" }),
  ).toBeVisible();
});

test("records viewer sees open and stale visit counts", async ({ page }) => {
  await setMode(page, "head");
  await page.goto("/analytics");
  const records = recordsCard(page);
  await records.scrollIntoViewIfNeeded();
  await expect(records.getByText("Open visits", { exact: true })).toBeVisible();
  await expect(records.getByText("Stale visits", { exact: true })).toBeVisible();
  await expect(records.locator("dd").filter({ hasText: /^2$/ })).toBeVisible();
  await expect(records.locator("dd").filter({ hasText: /^1$/ })).toBeVisible();
  await expect(
    records.getByRole("cell", { name: "None", exact: true }),
  ).toBeVisible();
  await expect(records.getByRole("cell", { name: "—", exact: true })).toHaveCount(
    0,
  );
});