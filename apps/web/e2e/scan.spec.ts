/**
 * The scan in the browser (B4): the waiting screen names each step and ends in a plain-words outcome
 * (AT-B4-09/10 screens), the redirect card offers "No, this is an idea" with a reason (AT-B4-07 screens), and
 * a gatekeeper block is edited out: contesting it ("This is not personal data", BLD-082) is retired (DEC-106, R3).
 * axe runs on each state. Fake mode: keyword rules pick the outcome (BLD-073).
 */
import { expect, test, type Page } from "@playwright/test";

import { shareQuickly, expectNoSeriousAxeIssues, PERSONAS, signIn } from "./helpers";

// BLD-A269: each test waits for the scan job's own verdict, then for the page. The scan runs on the worker's job
// queue, which a busy runner drains slowly: once the page still said "Checking for personal details" after a fixed
// 20 s, and the retry passed in 5.8 s (W-629). The page follows a settled scan within a tick of its stream (1 s)
// or its poll (1.5 s), so its own wait stays short.
const SCAN_MS = 60_000;
const PAGE_MS = 15_000;
test.describe.configure({ timeout: 180_000 }); // two scans and two pages in the redirect test, at most

async function quickCapture(page: Page, noticed: string): Promise<string> {
  await signIn(page, PERSONAS.contributor);
  const id = await shareQuickly(page, noticed);
  await page.goto(`/share/${id}/done`);
  await page.waitForURL(/\/done$/);
  return id;
}

/** The scan as scan-status gives it (the view the page shows), until it is done with `outcome`. */
async function scanSettles(page: Page, id: string, outcome: "ready" | "blocked" | "redirect") {
  await expect
    .poll(
      async () => {
        const res = await page.request.get(`/api/submissions/${id}/scan-status`);
        if (!res.ok()) return { http: res.status() };
        const view = (await res.json()) as { state: string; step: string; outcome: string | null };
        return { state: view.state, step: view.step, outcome: view.outcome };
      },
      { message: "the scan job's verdict", timeout: SCAN_MS, intervals: [1_000] },
    )
    .toMatchObject({ state: "done", outcome });
}

test("the waiting screen ends with the summary and suggestions (AT-B4-09 screen)", async ({ page }) => {
  const id = await quickCapture(
    page,
    "Branch staff photocopy every SIP mandate twice before couriering it, which costs a day for each batch.",
  );
  await expect(page.getByRole("heading", { level: 2, name: "Where your idea is now" })).toBeVisible();
  await scanSettles(page, id, "ready");
  const ready = page.getByRole("heading", { level: 3, name: "Your summary is ready" });
  await expect(ready).toBeVisible({ timeout: PAGE_MS });
  await expect(ready).toBeFocused();
  await expect(page.getByText("We suggested answers for some questions you left blank:")).toBeVisible();
  // Each suggestion shows the person's own words it came from (DEC-095).
  await expect(page.getByText("From your words:").first()).toBeVisible();
  await expectNoSeriousAxeIssues(page);
});

test("an IT issue gets a redirect card, and 'No, this is an idea' carries on (AT-B4-07 screen)", async ({
  page,
}) => {
  const id = await quickCapture(
    page,
    "My laptop VPN is not working since Monday and IT has not called me back about it.",
  );
  await scanSettles(page, id, "redirect");
  const card = page.getByRole("heading", { level: 3, name: "Where to take this: IT helpdesk" });
  await expect(card).toBeVisible({ timeout: PAGE_MS });
  await expectNoSeriousAxeIssues(page);
  await page.getByRole("button", { name: "No, this is an idea" }).click();
  await page.getByLabel("Tell us why it is an idea").fill("Too short");
  await page.getByRole("button", { name: "Carry on with my idea" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "at least 15 characters" })).toBeVisible();
  await page
    .getByLabel("Tell us why it is an idea")
    .fill("VPN drops cost the whole ops floor about two hours every day");
  await page.getByRole("button", { name: "Carry on with my idea" }).click();
  await scanSettles(page, id, "ready");
  await expect(page.getByRole("heading", { level: 3, name: "Your summary is ready" })).toBeVisible({
    timeout: PAGE_MS,
  });
  await expectNoSeriousAxeIssues(page);
});

test("an investor block is edited out; it can no longer be contested (DEC-106, R3)", async ({ page }) => {
  const id = await quickCapture(
    page,
    "The investor Pranav Menon called five times because the SIP registration slipped twice this month.",
  );
  // RED COPY (BLD-A269, never to land): the investor scan ends blocked, so this wait must fail with its result.
  await scanSettles(page, id, "ready");
  const blocked = page.getByRole("heading", { level: 3, name: "Please take out some details first" });
  await expect(blocked).toBeVisible({ timeout: PAGE_MS });
  await expect(page.getByRole("button", { name: "Edit my idea" })).toBeVisible();
  await expect(page.getByRole("button", { name: "This is not personal data" })).toHaveCount(0);
  await expectNoSeriousAxeIssues(page);
});
