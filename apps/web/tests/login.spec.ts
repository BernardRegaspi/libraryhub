import { expect, test, type Page } from "@playwright/test";
import {
  createServer,
  type IncomingMessage,
  type Server,
  type ServerResponse,
} from "node:http";

import type { CurrentUser } from "@/lib/auth/types";

const KOHA_EYEBROW = "Koha sign-in";
const WELCOME_TITLE = "Welcome back";
const KOHA_LINE = "Sign in to continue to your library workspace.";
const USERNAME_LABEL = "Username or card number";
const PASSWORD_LABEL = "Password";
const INVALID_MESSAGE = "Those credentials are not valid.";
const BLOCKED_MESSAGE =
  "This library account cannot sign in. Ask the library for help.";
const WELCOME_ACCOUNT_MESSAGE =
  "You are signed in. A librarian still needs to assign your access.";
const API_ME_PORT = 8799;
const SESSION_COOKIE = {
  name: "libraryhub_session",
  value: "playwright-session",
  domain: "127.0.0.1",
  path: "/",
};

function mockCurrentUser(permissions: string[]): CurrentUser {
  return {
    user: {
      id: "user-ada",
      username: "ada",
      display_name: "Ada Cruz",
      email: "ada@usant.edu.ph",
      initials: "AC",
      status: "active",
    },
    assignments: [],
    permissions,
    departments: [],
    active_department_id: null,
    can_select_all_departments: false,
    koha_configured: true,
  };
}

let authMeServer: Server | undefined;
let authMeUser: CurrentUser | null = null;

test.beforeAll(async () => {
  authMeServer = createServer(
    (request: IncomingMessage, response: ServerResponse) => {
      if (request.url === "/api/v1/auth/me" && authMeUser) {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify(authMeUser));
        return;
      }
      response.writeHead(401);
      response.end();
    },
  );
  await new Promise<void>((resolve, reject) => {
    authMeServer!.once("error", reject);
    authMeServer!.listen(API_ME_PORT, "127.0.0.1", () => resolve());
  });
});

test.afterAll(async () => {
  if (!authMeServer) {
    return;
  }
  await new Promise<void>((resolve, reject) => {
    authMeServer!.close((error) => (error ? reject(error) : resolve()));
  });
});

test.beforeEach(() => {
  authMeUser = null;
});

async function openLogin(page: Page) {
  await page.goto("/login");
}

async function signInWithMock(
  page: Page,
  me: CurrentUser,
  password = "koha-secret",
) {
  authMeUser = me;
  await page.context().addCookies([SESSION_COOKIE]);
  await page.route("**/api/v1/auth/login", (route) =>
    route.fulfill({
      status: 200,
      json: me,
    }),
  );
  await page.getByLabel(USERNAME_LABEL).fill("ada");
  await page.getByLabel(PASSWORD_LABEL).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("shows Koha sign-in copy without SSO or Argon2id", async ({ page }) => {
  await openLogin(page);
  await expect(page.getByText(KOHA_EYEBROW)).toBeVisible();
  await expect(page.getByRole("heading", { name: WELCOME_TITLE })).toBeVisible();
  await expect(page.getByText(KOHA_LINE)).toBeVisible();
  await expect(page.getByLabel(USERNAME_LABEL)).toBeVisible();
  await expect(page.getByLabel(PASSWORD_LABEL)).toBeVisible();
  await expect(page.getByText("University SSO")).toHaveCount(0);
  await expect(page.getByText("Argon2id")).toHaveCount(0);
});

test("toggles password visibility with Show and Hide password", async ({
  page,
}) => {
  await openLogin(page);
  const password = page.getByLabel(PASSWORD_LABEL);
  await expect(password).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Show password" }).click();
  await expect(password).toHaveAttribute("type", "text");
  await expect(page.getByRole("button", { name: "Hide password" })).toBeVisible();
  await page.getByRole("button", { name: "Hide password" }).click();
  await expect(password).toHaveAttribute("type", "password");
});

test("disables submit while login is in flight", async ({ page }) => {
  await openLogin(page);
  let releaseLogin: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => {
    releaseLogin = resolve;
  });
  await page.route("**/api/v1/auth/login", async (route) => {
    await gate;
    await route.fulfill({
      status: 200,
      json: mockCurrentUser(["student.view"]),
    });
  });

  await page.getByLabel(USERNAME_LABEL).fill("ada");
  await page.getByLabel(PASSWORD_LABEL).fill("koha-secret");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Signing in…" })).toBeDisabled();
  releaseLogin?.();
});

test("posts ada and koha-secret to login", async ({ page }) => {
  await openLogin(page);
  const me = mockCurrentUser(["student.view"]);
  await page.route("**/api/v1/auth/login", async (route) => {
    const body = route.request().postDataJSON() as {
      username: string;
      password: string;
    };
    expect(body).toEqual({ username: "ada", password: "koha-secret" });
    authMeUser = me;
    await route.fulfill({
      status: 200,
      json: me,
    });
  });
  await page.context().addCookies([SESSION_COOKIE]);

  await page.getByLabel(USERNAME_LABEL).fill("ada");
  await page.getByLabel(PASSWORD_LABEL).fill("koha-secret");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL("**/student**");
});

test("shows invalid credentials from the API", async ({ page }) => {
  await openLogin(page);
  await page.route("**/api/v1/auth/login", (route) =>
    route.fulfill({
      status: 401,
      json: {
        detail: {
          code: "invalid_credentials",
          message: INVALID_MESSAGE,
        },
      },
    }),
  );

  await page.getByLabel(USERNAME_LABEL).fill("ada");
  await page.getByLabel(PASSWORD_LABEL).fill("wrong");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText(INVALID_MESSAGE)).toBeVisible();
});

test("shows blocked account message from the API", async ({ page }) => {
  await openLogin(page);
  await page.route("**/api/v1/auth/login", (route) =>
    route.fulfill({
      status: 401,
      json: {
        detail: {
          code: "account_blocked",
          message: BLOCKED_MESSAGE,
        },
      },
    }),
  );

  await page.getByLabel(USERNAME_LABEL).fill("ada");
  await page.getByLabel(PASSWORD_LABEL).fill("koha-secret");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText(BLOCKED_MESSAGE)).toBeVisible();
});

test("lands on student when student.view is granted", async ({ page }) => {
  await openLogin(page);
  const me = mockCurrentUser(["student.view"]);
  await signInWithMock(page, me);
  await page.waitForURL("**/student**");
  expect(page.url()).toContain("/student");
});

test("lands on welcome when there are no permissions", async ({ page }) => {
  await openLogin(page);
  await signInWithMock(page, mockCurrentUser([]));
  await page.waitForURL("**/welcome**");
  await expect(page.getByText(WELCOME_ACCOUNT_MESSAGE)).toBeVisible();
});

test("redirects a signed-in student from login to student", async ({ page }) => {
  authMeUser = mockCurrentUser(["student.view"]);
  await page.context().addCookies([SESSION_COOKIE]);
  await page.goto("/login");
  await page.waitForURL("**/student**");
  expect(page.url()).toContain("/student");
});

test("redirects a signed-in user without permissions from login to welcome", async ({
  page,
}) => {
  authMeUser = mockCurrentUser([]);
  await page.context().addCookies([SESSION_COOKIE]);
  await page.goto("/login");
  await page.waitForURL("**/welcome**");
  await expect(page.getByText(WELCOME_ACCOUNT_MESSAGE)).toBeVisible();
});