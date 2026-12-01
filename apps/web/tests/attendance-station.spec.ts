import { expect, test } from "@playwright/test";

test("an active station checks in without the staff shell", async ({ page }) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      json: {
        active: true,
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
  await page.route("**/api/v1/attendance/scans", async (route) => {
    const body = route.request().postData() ?? "";
    expect(body).toContain("S-100");
    await route.fulfill({ json: { result: "checked_in" } });
  });

  await page.goto("/attendance/station");
  await expect(page.getByRole("navigation", { name: "Staff" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open menu" })).toHaveCount(0);
  await expect(page.getByText("Library Hub")).toHaveCount(0);
  await expect(
    page.getByText("Enter your ID number to check in or check out."),
  ).toBeVisible();
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Checked in")).toBeVisible();
  await expect(page.getByLabel("ID number")).toHaveValue("");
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

test("refusal and a failed request use the station sentences", async ({
  page,
}) => {
  await page.route("**/api/v1/attendance/kiosk/session", (route) =>
    route.fulfill({
      json: {
        active: true,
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
  await page.goto("/attendance/station");

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({ json: { result: "unable" } }),
  );
  await page.getByLabel("ID number").fill("NOPE");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(
    page.getByText("Unable to process this ID. Please contact library staff."),
  ).toBeVisible();

  await page.route("**/api/v1/attendance/scans", (route) =>
    route.fulfill({
      status: 503,
      json: { detail: { code: "attendance_unavailable" } },
    }),
  );
  await page.getByLabel("ID number").fill("S-100");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Unable to record attendance. Try again.")).toBeVisible();
});