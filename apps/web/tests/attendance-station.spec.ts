import { expect, test, type Page } from "@playwright/test";

const TAP_TITLE = "Tap your university ID";
const TAP_DETAIL =
  "Hold your card flat on the reader below the screen. Your time in or time out is recorded automatically.";
const HELP_TITLE = "We couldn't record this scan";
const HELP_DETAIL =
  "Please see the library staff at the help desk. They will sort it out with you.";
const LOGIN_DETAIL = "You have successfully logged in to the library.";
const LOGOUT_DETAIL = "Your library logout has been recorded successfully.";

async function activeStation(page: Page) {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      json: {
        active: true,
        library_name: "USANT Library",
        department_name: "College Library",
        location: "Entrance",
        device_name: "Front desk",
        expires_at: "2026-11-28T18:00:00+08:00",
        can_submit: true,
      },
    }),
  );
  await page.route("**/api/v1/attendance/kiosk/heartbeat", (route) =>
    route.fulfill({ status: 204 }),
  );
}

test("an active station focuses the field and logs in by name", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postDataJSON() as { cardnumber: string };
    expect(body.cardnumber).toBe("S-100");
    await route.fulfill({
      json: { result: "checked_in", patron_label: "Ada Cruz" },
    });
  });

  await page.goto("/attendance/station");
  await expect(page.getByRole("navigation", { name: "Staff" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open menu" })).toHaveCount(0);
  await expect(page.getByText("Library Hub")).toHaveCount(0);
  await expect(page.getByText("USANT Library")).toBeVisible();
  await expect(page.getByText("College Library")).toBeVisible();
  await expect(page.getByText("Entrance")).toBeVisible();
  await expect(page.getByRole("heading", { name: TAP_TITLE })).toBeVisible();
  await expect(page.getByText(TAP_DETAIL)).toBeVisible();
  const field = page.getByLabel("Card number");
  await expect(field).toBeFocused();
  await page.keyboard.type("S-100");
  await expect(field).toHaveValue("S-100");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Welcome, Ada Cruz!", { exact: true })).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toBeVisible();
  await expect(field).toHaveValue("");
  await expect(field).toBeFocused();
  await expect(page.getByRole("button", { name: "Staff" })).toBeVisible();
  await expect(
    page.getByText(
      "This station records library entry and exit only. For book loans, go to the circulation desk.",
    ),
  ).toBeVisible();
});

test("a login with no label says Welcome", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "checked_in" } }),
  );
  await page.goto("/attendance/station");
  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("Welcome!", { exact: true })).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toBeVisible();
});

test("a logout uses the label from the scan", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({
      json: { result: "checked_out", patron_label: "Ada Cruz" },
    }),
  );
  await page.goto("/attendance/station");
  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("Thank you, Ada Cruz!", { exact: true })).toBeVisible();
  await expect(page.getByText(LOGOUT_DETAIL)).toBeVisible();
});

test("a dead session offers staff sign-in and no unlock form", async ({ page }) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      status: 401,
      json: { detail: { code: "kiosk_inactive" } },
    }),
  );
  await page.goto("/attendance/station");
  await expect(
    page.getByText("This station is not active. Please contact library staff."),
  ).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Staff" })).toHaveAttribute(
    "href",
    "/login?next=%2Fattendance",
  );
});

test("refusal and a failed request use the help-desk sentence", async ({ page }) => {
  await activeStation(page);
  await page.goto("/attendance/station");

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "unable" } }),
  );
  await page.getByLabel("Card number").fill("NOPE");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText(HELP_TITLE)).toBeVisible();
  await expect(page.getByText(HELP_DETAIL)).toBeVisible();
  await expect(page.getByText("Welcome!", { exact: true })).toHaveCount(0);

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: { code: "attendance_unavailable" } },
    }),
  );
  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText(HELP_TITLE)).toBeVisible();
  await expect(page.getByText(HELP_DETAIL)).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toHaveCount(0);
});

test("a scan that fails without a body reuses the idempotency key", async ({ page }) => {
  await activeStation(page);
  const keys: string[] = [];
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postDataJSON() as { idempotency_key: string };
    keys.push(body.idempotency_key);
    if (keys.length === 1) {
      await route.abort("failed");
      return;
    }
    await route.fulfill({
      json: {
        result: keys.length === 2 ? "checked_in" : "checked_out",
        patron_label: "Ada Cruz",
      },
    });
  });

  await page.goto("/attendance/station");
  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText(HELP_TITLE)).toBeVisible();
  await expect(page.getByText(HELP_DETAIL)).toBeVisible();
  await expect(page.getByText(LOGIN_DETAIL)).toHaveCount(0);

  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("Welcome, Ada Cruz!", { exact: true })).toBeVisible();

  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("Thank you, Ada Cruz!", { exact: true })).toBeVisible();

  expect(keys).toHaveLength(3);
  expect(keys[0]).toBe(keys[1]);
  expect(keys[2]).not.toBe(keys[1]);
});

test("an ID typed during a scan is sent when the response arrives", async ({ page }) => {
  await activeStation(page);
  const bodies: { cardnumber: string; idempotency_key: string }[] = [];
  let releaseFirst: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => {
    releaseFirst = resolve;
  });
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postDataJSON() as {
      cardnumber: string;
      idempotency_key: string;
    };
    bodies.push(body);
    if (bodies.length === 1) {
      await gate;
      await route.fulfill({
        json: { result: "checked_in", patron_label: "Ada Cruz" },
      });
      return;
    }
    await route.fulfill({
      json: { result: "checked_out", patron_label: "Bea Santos" },
    });
  });

  await page.goto("/attendance/station");
  const field = page.getByLabel("Card number");
  await field.fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("Checking your ID")).toBeVisible();
  await field.fill("S-200");
  releaseFirst?.();
  await expect(page.getByText("Thank you, Bea Santos!", { exact: true })).toBeVisible();
  await expect(page.getByText("Welcome, Ada Cruz!", { exact: true })).toHaveCount(0);
  expect(bodies.map((body) => body.cardnumber)).toEqual(["S-100", "S-200"]);
  expect(bodies[0]?.idempotency_key).not.toBe(bodies[1]?.idempotency_key);
});

test("a closed library scan shows the automatic logout sentences", async ({ page }) => {
  await activeStation(page);
  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "library_closed" } }),
  );
  await page.goto("/attendance/station");
  await page.getByLabel("Card number").fill("S-100");
  await page.getByRole("button", { name: "Record my visit" }).click();
  await expect(page.getByText("The library is closed.", { exact: true })).toBeVisible();
  await expect(
    page.getByText(
      "Students and faculty were logged out automatically. Please see library staff if you need help.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Staff" })).toBeVisible();
});

test("the clock shows local hours, minutes, and seconds", async ({ page }) => {
  await activeStation(page);
  await page.goto("/attendance/station");
  const clock = page.getByTestId("station-clock");
  await expect(clock).toHaveText(/^\d{1,2}:\d{2}:\d{2} (AM|PM)$/);
  const first = (await clock.textContent()) ?? "";
  await expect(clock).not.toHaveText(first, { timeout: 2500 });
});

test("the header uses the university seal on a parchment full-screen page", async ({
  page,
}) => {
  await activeStation(page);
  await page.goto("/attendance/station");
  const seal = page.getByRole("img", {
    name: "Official seal of the University of Saint Anthony",
  });
  await expect(seal).toBeVisible();
  await expect(seal).toHaveAttribute("src", /usant_logo_new\.png/);
  const station = page.getByTestId("attendance-station");
  await expect(station).toHaveCSS("background-color", "rgb(246, 243, 236)");
  const box = await station.boundingBox();
  const viewport = page.viewportSize();
  expect(box).not.toBeNull();
  expect(viewport).not.toBeNull();
  expect(box?.height ?? 0).toBeGreaterThanOrEqual((viewport?.height ?? 0) - 1);
  await expect(page.getByRole("navigation", { name: "Staff" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open menu" })).toHaveCount(0);
});