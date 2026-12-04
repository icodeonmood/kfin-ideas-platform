import { expect, test, type Page } from "@playwright/test";
import { Client } from "pg";

import { PERSONAS, signIn } from "./helpers";

// THROWAWAY (BLD-G016), never merged. A slowed CPU widens the gap between the page's load and its hydration; each way of
// pressing is tried the same number of times and counted.
const TRIES = 10;

async function slowed(page: Page) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 10 });
}

async function count(tries: number, one: () => Promise<boolean>): Promise<number> {
  let good = 0;
  for (let i = 0; i < tries; i++) if (await one()) good++;
  return good;
}

const seen = (page: Page, name: string) =>
  page
    .getByRole("heading", { level: 1, name })
    .waitFor({ timeout: 8_000 })
    .then(() => true)
    .catch(() => false);

test.describe("launch", () => {
  test.use({ reducedMotion: "reduce" });
  for (const way of ["Enter at once", "Enter once Start is focused", "click at once"] as const)
    test(`launch: ${way}`, async ({ page }) => {
      test.setTimeout(400_000);
      await signIn(page, PERSONAS.admin);
      await slowed(page);
      const good = await count(TRIES, async () => {
        await page.goto("/display/launch");
        const start = page.getByRole("button", { name: "Start" });
        if (way === "Enter once Start is focused") await expect(start).toBeFocused({ timeout: 20_000 });
        if (way === "click at once") await start.click();
        else await page.keyboard.press("Enter");
        return seen(page, "1% Club");
      });
      console.log(`G016 launch, ${way}: ${good} of ${TRIES} started`);
      if (way === "Enter once Start is focused") expect(good).toBe(TRIES);
    });
});

test.describe("office", () => {
  test.use({ reducedMotion: "reduce" });
  for (const way of ["clock at once", "clock once the skip link is inert"] as const)
    test(`office: ${way}`, async ({ browser }) => {
      test.setTimeout(400_000);
      const good = await count(TRIES, async () => {
        const context = await browser.newContext({ reducedMotion: "reduce" });
        const page = await context.newPage();
        await signIn(page, PERSONAS.admin);
        let asked = 0;
        await page.route("**/api/display/office", (route) => {
          asked++;
          return route.fulfill({ json: { paused: false, ones: [] } });
        });
        await page.clock.install();
        await slowed(page);
        await page.goto("/display/office?seconds=20");
        if (way !== "clock at once")
          await expect(page.locator(".skip-link")).toHaveAttribute("inert", "", { timeout: 20_000 });
        await page.evaluate(() => ((window as unknown as { __sameLoad: boolean }).__sameLoad = true));
        await page.clock.runFor(180_000);
        await page.waitForTimeout(3_000);
        await context.close();
        return asked > 0;
      });
      console.log(`G016 office, ${way}: ${good} of ${TRIES} refreshed`);
      if (way !== "clock at once") expect(good).toBe(TRIES);
    });
});

test("the pool someoneElse used to pick from", async () => {
  const c = new Client({ connectionString: process.env.E2E_DATABASE_URL });
  await c.connect();
  const pool = await c.query("SELECT count(*)::int AS n FROM users WHERE active AND id NOT IN (SELECT user_id FROM ones)");
  await c.end();
  console.log(`G016 pool: ${pool.rows[0].n} active people who are not Ones`);
});
