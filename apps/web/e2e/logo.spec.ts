/**
 * The 1% Club logo, the Balance Mark "1 % CLUB", where the Spark mark stood (DEC-172; lane D's BLD-D058, lane G's
 * BLD-G023; 1pc-logo-handoff DELTA.md, section 9). Nothing else moves.
 * - Check 4, nothing is stretched: each logo draws at its file's own width over height (horizontal 3.40, stacked
 *   0.84, symbol 0.61), at its placement's height and never under its smallest (20, 40 and 16 px), and its file loads.
 * - Check 5, names unchanged: the side bar's, the phone top row's and the public header's link is "1% Club, Home"
 *   from its label; the top bar's on Landing and Sign in is "1% Club", now from the logo's alt (DELTA section 4, L2).
 * - Check 8, reduced motion: with the setting on, nothing on the landing mark moves; without it, it draws once.
 * - A place the pack did not list (W-663): the system avatar. The old office screen's lock-up is checked in
 *   tests/unit/logo.test.ts, since that screen rests while `ones.public` is off.
 * - The old mark is gone where it stood: neither of its two rings, nor its parts' classes. axe on every page opened.
 * - The tab icon is the supplied tile, and /favicon.ico answers (DELTA section 8, trap 4).
 * Two pictures for lane D (W-663): the sign-in panel at 1440 wide and the landing figure once it has drawn.
 * Synthetic people only: `make seed` personas, and one new synthetic employee for the privacy notice.
 */
import { expect, test, type Locator, type Page, type TestInfo } from "@playwright/test";

import { expectNoSeriousAxeIssues, PERSONAS, settleMotion, signIn } from "./helpers";

const isPhone = (info: TestInfo) => info.project.name === "phone-360";

type Lockup = "horizontal" | "stacked" | "symbol";
/** Width over height, from each file's viewBox (the same numbers as LOGO_RATIO; logo.test.ts reads the files). */
const RATIO: Record<Lockup, number> = { horizontal: 357 / 105, stacked: 200 / 237, symbol: 67.6 / 110 };
/** The smallest height each still reads at (DELTA section 5). */
const MIN_HEIGHT: Record<Lockup, number> = { horizontal: 20, stacked: 40, symbol: 16 };
const FIGURE_NAME = "The 1% Club mark: two crescents either side of a split slash";

/** A logo: the file for its lock-up and tone, loaded, drawn at the file's proportions, at its height if one is given. */
async function expectLogo(img: Locator, lockup: Lockup, tone: string, height?: number): Promise<void> {
  await expect(img).toBeVisible();
  await expect(img).toHaveAttribute("src", `/brand/logo-${lockup}-${tone}.svg`);
  const loaded = await img.evaluate((el) => {
    const image = el as HTMLImageElement;
    return image.complete && image.naturalWidth > 0;
  });
  expect(loaded, `logo-${lockup}-${tone}.svg loads`).toBe(true);
  const box = (await img.boundingBox())!;
  const drawn = `logo-${lockup}-${tone}.svg drawn ${box.width} by ${box.height}`;
  expect(Math.abs(box.width / box.height - RATIO[lockup]) / RATIO[lockup], drawn).toBeLessThan(0.02);
  expect(box.height, drawn).toBeGreaterThanOrEqual(MIN_HEIGHT[lockup] - 0.5);
  if (height !== undefined) expect(Math.abs(box.height - height), drawn).toBeLessThanOrEqual(0.5);
}

/** Neither ring of the old mark, nor its parts' classes. The spark icon shares its box but has no ring (DELTA section 6). */
async function expectNoOldMark(page: Page): Promise<void> {
  await expect(page.locator('svg[viewBox="0 0 200 240"] circle[r="34"]')).toHaveCount(0);
  await expect(page.locator(".mark-zero, .mark-spark, .mark-ember, .ld-sp, .ld-sd")).toHaveCount(0);
}

test.describe("DELTA section 9: the logo where the Spark mark was", () => {
  test("L2 and L3 on Landing: the top bar's link is still 1% Club, from the logo; the figure is the new mark", async ({
    page,
  }, info) => {
    if (!isPhone(info)) await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    const brand = page.locator(".ld-brand");
    await expect(brand).toHaveAccessibleName("1% Club");
    await expect(brand).toHaveAttribute("href", "/");
    await expect(brand.locator("img")).toHaveCount(1);
    await expect(brand.locator("img")).toHaveAttribute("alt", "1% Club");
    await expect(brand).toHaveText(""); // one logo per view: the lock-up carries the name, nothing types it
    await expectLogo(brand.locator("img"), "horizontal", "on-light", isPhone(info) ? 22 : 24);

    // The figure's name is the one string that changes; the legend's three lines stay word for word
    const mark = page.getByRole("img", { name: FIGURE_NAME, exact: true });
    await expect(mark).toHaveCount(1);
    await expect(mark).toHaveAttribute("viewBox", "27 5 67.6 110");
    const figure = page.locator("figure").filter({ has: mark });
    const keys = figure.locator("figcaption .ld-k");
    await expect(keys).toHaveText([
      "A problem someone noticed",
      "Sharing it: the 1%",
      "The fix a team builds",
    ]);
    for (const [i, part] of ["problem", "share", "fix"].entries()) {
      const key = keys.nth(i).locator("img");
      await expect(key).toHaveAttribute("src", `/brand/key-${part}.svg`);
      await expect(key).toHaveAttribute("alt", "");
      const box = (await key.boundingBox())!;
      expect([box.width, box.height]).toEqual(isPhone(info) ? [20, 20] : [24, 24]);
    }
    await figure.scrollIntoViewIfNeeded();
    await settleMotion(page);
    await figure.screenshot({ path: info.outputPath(`logo-landing-figure-${info.project.name}.png`) });
    await expectNoOldMark(page);
    await expectNoSeriousAxeIssues(page);
  });

  test("L2 and L4 on Sign in: the top bar's link is still 1% Club; on a desk the panel shows the stacked lock-up", async ({
    page,
  }, info) => {
    if (!isPhone(info)) await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/sign-in");
    await expect(page.getByRole("heading", { level: 1, name: "Sign in to 1% Club" })).toBeVisible();
    const brand = page.locator(".si-brand");
    await expect(brand).toHaveAccessibleName("1% Club");
    await expect(brand.locator("img")).toHaveAttribute("alt", "1% Club");
    await expect(brand).toHaveText("");
    await expectLogo(brand.locator("img"), "horizontal", "on-light", isPhone(info) ? 22 : 24);
    if (!isPhone(info)) {
      // L4: the stacked lock-up on Club Black, decorative; "1% spark. 99% sweat." stays beside it (DELTA section 6)
      const panel = page.locator("aside.si-lit");
      await expect(panel.getByText("1% spark. 99% sweat.", { exact: true })).toBeVisible();
      const lit = panel.locator("img.si-lit-mark");
      await expect(lit).toHaveAttribute("alt", "");
      await expectLogo(lit, "stacked", "on-dark");
      await settleMotion(page);
      await page.screenshot({ path: info.outputPath("logo-sign-in-1440.png") });
    }
    await expectNoOldMark(page);
    await expectNoSeriousAxeIssues(page);
  });

  test("L1, L1b and L2 signed in: the side bar's (on a phone, the top row's) link is still 1% Club, Home", async ({
    page,
  }, info) => {
    await signIn(page, PERSONAS.contributor);
    await page.goto("/home");
    if (isPhone(info)) {
      const brand = page.locator(".ptop-brand");
      await expect(brand).toHaveAccessibleName("1% Club, Home");
      await expect(brand.locator("img")).toHaveAttribute("alt", "");
      await expectLogo(brand.locator("img"), "horizontal", "on-light", 22);
    } else {
      const nav = page.getByRole("navigation", { name: "Main" });
      const brand = nav.locator(".sb-brand");
      await expect(brand).toHaveAccessibleName("1% Club, Home");
      await expect(brand.locator('img:not([alt=""])')).toHaveCount(0); // the link's label is its name
      await expectLogo(brand.locator(".sb-logo-full"), "horizontal", "on-light", 24);
      await expect(brand.locator(".sb-logo-mark")).toBeHidden();
      await nav.getByRole("button", { name: "Fold the side bar" }).click();
      await expectLogo(brand.locator(".sb-logo-mark"), "symbol", "on-light", 28);
      await expect(brand.locator(".sb-logo-full")).toBeHidden();
      await expect(brand).toHaveAccessibleName("1% Club, Home");
      await nav.getByRole("button", { name: "Open the side bar" }).click();
      await expectLogo(brand.locator(".sb-logo-full"), "horizontal", "on-light", 24);
    }
    await expectNoOldMark(page);
    await expectNoSeriousAxeIssues(page);
  });

  test("L2 on the privacy notice's public header: the link is still 1% Club, Home", async ({
    page,
  }, info) => {
    const id = `SYN-L${Date.now().toString(36).toUpperCase()}`;
    await page.goto("/sign-in");
    await page.getByRole("button", { name: "Use single sign-on" }).click();
    await page.locator('input[name="username"]').fill(id);
    await page
      .locator('textarea[name="claims"]')
      .fill(
        JSON.stringify({
          employeeId: id,
          email: `${id.toLowerCase()}@kfintech.example`,
          name: "Synthetic Newcomer",
        }),
      );
    await page.locator('input[type="submit"]').click();
    await page.waitForURL(/\/privacy-notice/);
    const brand = page.locator(".pub-brand");
    await expect(brand).toHaveAccessibleName("1% Club, Home");
    await expect(brand.locator("img")).toHaveAttribute("alt", "");
    await expectLogo(brand.locator("img"), "horizontal", "on-light", isPhone(info) ? 22 : 24);
    await expectNoOldMark(page);
    await expectNoSeriousAxeIssues(page);
  });

  test("the system avatar on the kit page: the logo's symbol on the ink disc, the disc named 1% Club", async ({
    page,
  }) => {
    await signIn(page, PERSONAS.contributor);
    await page.goto("/kit");
    await expect(page.getByRole("heading", { level: 1, name: "Components" })).toBeVisible();
    const avatar = page.locator(".av-sys");
    await expect(avatar).toHaveCount(1);
    await expect(avatar).toHaveAccessibleName("1% Club");
    await expect(avatar.locator("img")).toHaveAttribute("alt", "");
    await expectLogo(avatar.locator("img"), "symbol", "on-dark", 18); // half the 36px disc
    await expectNoOldMark(page);
  });

  test("L7: the tab icon is the supplied tile, and /favicon.ico answers", async ({ page, request }) => {
    await page.goto("/");
    const hrefs = await page
      .locator('link[rel~="icon"]')
      .evaluateAll((links) => links.map((l) => (l as HTMLLinkElement).href));
    expect(hrefs.length, "the page names a tab icon").toBeGreaterThan(0);
    const tile = await (await request.get("/brand/favicon.svg")).text();
    expect(tile).toContain("<svg");
    for (const href of hrefs) {
      const res = await request.get(href);
      expect(res.status(), href).toBe(200);
      if (res.headers()["content-type"]?.includes("svg")) expect(await res.text(), href).toBe(tile);
    }
    const ico = await request.get("/favicon.ico");
    expect(ico.status()).toBe(200);
    expect(ico.headers()["content-type"]).toMatch(/icon/);
  });
});

test.describe("DELTA section 9, check 8: the landing mark and reduced motion", () => {
  const mark = (page: Page) => page.getByRole("img", { name: FIGURE_NAME, exact: true });
  const animations = (page: Page, running = false) =>
    mark(page).evaluate(
      (svg, onlyRunning) =>
        svg.getAnimations({ subtree: true }).filter((a) => !onlyRunning || a.playState === "running").length,
      running,
    );

  test("without the setting, the mark draws once, then stands still", async ({ page }) => {
    await page.goto("/");
    await expect(mark(page)).toBeVisible();
    expect(await animations(page)).toBe(4); // the two halves of the slash, then the two crescents
    await settleMotion(page);
    expect(await animations(page, true)).toBe(0);
  });

  test.describe("with reduced motion", () => {
    test.use({ reducedMotion: "reduce" });
    test("the mark is simply there: nothing on it moves", async ({ page }) => {
      await page.goto("/");
      await expect(mark(page)).toBeVisible();
      expect(await animations(page)).toBe(0);
      await expectNoSeriousAxeIssues(page);
    });
  });
});
