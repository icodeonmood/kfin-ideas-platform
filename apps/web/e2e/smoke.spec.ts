import { expect, request as playwrightRequest, test } from "@playwright/test";

import { expectNoSeriousAxeIssues } from "./helpers";

test("signed-out visitors on a page land on sign in, which is keyboard reachable and passes axe", async ({
  page,
}) => {
  await page.goto("/my-ideas");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fmy-ideas/);
  await expect(page.getByRole("heading", { level: 1, name: "Sign in to 1% Club" })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to main content" })).toBeFocused();
  await expectNoSeriousAxeIssues(page);
});

test("health endpoint answers 200", async ({ request }) => {
  const res = await request.get("/api/health");
  expect(res.status()).toBe(200);
  expect(await res.json()).toEqual({ status: "ok" });
});

test("the email logos load with no session, as a mail client fetches them; so do the pages' logo files", async ({
  baseURL,
}) => {
  const fresh = await playwrightRequest.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  // The lock-up on its own paper tile, and the supplied on-dark one for mail apps in dark mode (DEC-101, DEC-172)
  for (const logo of ["email-logo-on-paper@2x.png", "email-logo-on-dark@2x.png"]) {
    const res = await fresh.get(`/brand/${logo}`, { maxRedirects: 0 });
    expect(res.status(), logo).toBe(200);
    expect(res.headers()["content-type"]).toContain("image/png");
  }
  // Landing and Sign in draw the logo before anyone has signed in (DEC-172)
  for (const logo of ["logo-horizontal-on-light.svg", "logo-stacked-on-dark.svg", "key-share.svg"]) {
    const res = await fresh.get(`/brand/${logo}`, { maxRedirects: 0 });
    expect(res.status(), logo).toBe(200);
    expect(res.headers()["content-type"]).toContain("image/svg+xml");
  }
  // The Spark mark's files are gone (DELTA section 3)
  expect((await fresh.get("/brand/email-mark-ink@2x.png", { maxRedirects: 0 })).status()).toBe(404);
  await fresh.dispose();
});
