import { expect, test, type Page } from "@playwright/test";
import {
  createServer,
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from "node:http";

import type { CurrentUser } from "@/lib/auth/types";

const API_STUB_PORT = 8800;
const GATE_MESSAGE = "Only a super administrator can assign roles.";
const SESSION_COOKIE = {
  name: "libraryhub_session",
  value: "playwright-staff-session",
  domain: "127.0.0.1",
  path: "/",
};
const CSRF_COOKIE = {
  name: "libraryhub_csrf",
  value: "playwright-staff-csrf",
  domain: "127.0.0.1",
  path: "/",
};

const ROLE_SUPER = "11111111-1111-4111-8111-111111111101";
const ROLE_LIBRARIAN = "11111111-1111-4111-8111-111111111104";
const ROLE_STUDENT = "11111111-1111-4111-8111-111111111105";
const ADA_ID = "22222222-2222-4222-8222-222222222201";
const COLLEGE_ID = "33333333-3333-4333-8333-333333333301";

const COLLEGE_DEPARTMENT = {
  id: COLLEGE_ID,
  code: "COLLEGE",
  name: "College Library",
};

let apiStubServer: Server | undefined;
let authMeUser: CurrentUser | null = null;
let lastRolePut: { role_id: string; department_id: string | null } | null = null;

function superAdministratorMe(): CurrentUser {
  return {
    user: {
      id: "44444444-4444-4444-8444-444444444401",
      username: "m.reyes",
      display_name: "Maria Reyes",
      email: "m.reyes@usant.edu.ph",
      initials: "MR",
      status: "active",
    },
    assignments: [
      {
        role: { id: ROLE_SUPER, name: "Super Administrator" },
        department_id: null,
      },
    ],
    permissions: ["staff.view", "dashboard.view"],
    departments: [COLLEGE_DEPARTMENT],
    active_department_id: null,
    can_select_all_departments: true,
    koha_configured: true,
  };
}

function libraryAdministratorMe(): CurrentUser {
  return {
    user: {
      id: "55555555-5555-4555-8555-555555555501",
      username: "libadmin",
      display_name: "Lib Admin",
      email: "libadmin@usant.edu.ph",
      initials: "LA",
      status: "active",
    },
    assignments: [
      {
        role: { id: "11111111-1111-4111-8111-111111111102", name: "Library Administrator" },
        department_id: null,
      },
    ],
    permissions: ["staff.view", "dashboard.view"],
    departments: [],
    active_department_id: null,
    can_select_all_departments: false,
    koha_configured: true,
  };
}

function staffUsersPayload() {
  return {
    items: [
      {
        id: ADA_ID,
        display_name: "Ada Cruz",
        username: "ada",
        status: "active",
        assignments: [],
      },
    ],
    total: 1,
    roles: [
      { id: ROLE_SUPER, name: "Super Administrator" },
      { id: "11111111-1111-4111-8111-111111111102", name: "Library Administrator" },
      { id: "11111111-1111-4111-8111-111111111103", name: "Department Head" },
      { id: ROLE_LIBRARIAN, name: "Librarian" },
      { id: ROLE_STUDENT, name: "Student" },
      { id: "11111111-1111-4111-8111-111111111106", name: "Auditor" },
    ],
    departments: [COLLEGE_DEPARTMENT],
  };
}

function readJsonBody(
  request: IncomingMessage,
): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => {
      try {
        const raw = Buffer.concat(chunks).toString("utf8");
        resolve(raw ? (JSON.parse(raw) as Record<string, unknown>) : {});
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

      if (url.startsWith("/api/v1/staff/users") && request.method === "GET") {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(staffUsersPayload()));
        return;
      }

      const putMatch = url.match(
        /^\/api\/v1\/staff\/users\/([^/]+)\/role$/,
      );
      if (putMatch && request.method === "PUT") {
        const body = (await readJsonBody(request)) as {
          role_id?: string;
          department_id?: string | null;
        };
        lastRolePut = {
          role_id: body.role_id ?? "",
          department_id: body.department_id ?? null,
        };
        response.writeHead(204);
        response.end();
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
  lastRolePut = null;
  await page.context().addCookies([SESSION_COOKIE, CSRF_COOKIE]);
});

async function openStaff(page: Page, me: CurrentUser) {
  authMeUser = me;
  await page.goto("/staff");
}

test("super administrator assigns Librarian with a department", async ({
  page,
}) => {
  await openStaff(page, superAdministratorMe());

  await expect(page.getByText("Ada Cruz")).toBeVisible();
  const roleSelect = page.getByLabel("Role", { exact: true });
  await expect(roleSelect).toBeVisible();

  await roleSelect.click();
  await page.getByRole("option", { name: "Librarian" }).click();
  const departmentSelect = page.getByLabel("Department", { exact: true });
  await expect(departmentSelect).toBeVisible();

  await roleSelect.click();
  await page.getByRole("option", { name: "Student" }).click();
  await expect(departmentSelect).toHaveCount(0);

  await roleSelect.click();
  await page.getByRole("option", { name: "Librarian" }).click();
  await expect(page.getByLabel("Department", { exact: true })).toBeVisible();
  await page.getByLabel("Department", { exact: true }).click();
  await page.getByRole("option", { name: "College Library" }).click();

  await page.getByRole("button", { name: "Save", exact: true }).click();

  await expect.poll(() => lastRolePut).toEqual({
    role_id: ROLE_LIBRARIAN,
    department_id: COLLEGE_ID,
  });
});

test("library administrator sees the super-administrator gate", async ({
  page,
}) => {
  await openStaff(page, libraryAdministratorMe());

  await expect(page.getByText(GATE_MESSAGE)).toBeVisible();
  await expect(page.getByLabel("Role", { exact: true })).toHaveCount(0);
});