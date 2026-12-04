/** BLD-D050 pictures (throwaway, never lands). Synthetic people and words only. */
import { expect, test, type Page } from "@playwright/test";

import { CLUB, seededIdea } from "./club";
import { resizeTo, settleMotion, signIn } from "./helpers";

const DIR = `${process.env.TEST_RESULTS || "/tmp"}/shots`;
test.skip(({ viewport }) => viewport?.width !== 1280, "the test sets its own widths");

async function shot(page: Page, name: string) {
  for (const size of [
    { width: 360, height: 800 },
    { width: 1024, height: 768 },
    { width: 1280, height: 740 },
  ]) {
    await resizeTo(page, size);
    await settleMotion(page);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${DIR}/light-${name}-${size.width}.png` });
  }
  await resizeTo(page, { width: 1280, height: 740 });
}

test("pictures of the light", async ({ page }) => {
  test.setTimeout(240_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, CLUB.tanvi);
  for (const key of ["T6", "T8", "T5", "T11"] as const) {
    await page.goto(`/ideas/${(await seededIdea(key)).ref}`);
    await expect(page.locator(".ip-card")).toBeVisible();
    await shot(page, `idea-${key}`);
  }
  for (const [name, path] of [["home", "/home"], ["crew", "/crew"], ["wall", "/wall"]] as const) {
    await page.goto(path);
    await page.waitForTimeout(1_500);
    await shot(page, name);
  }
  const id = `SYN-LS${Date.now().toString(36).toUpperCase()}`;
  await page.context().clearCookies();
  await signIn(page, id, { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Synthetic Light" });
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.focus();
  await shot(page, "tell");
  await box.fill("Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.");
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  await page.waitForTimeout(8_000);
  await page.locator(".cdock textarea").focus();
  await shot(page, "told");
});
