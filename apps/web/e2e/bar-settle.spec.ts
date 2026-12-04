/** BLD-D051, throwaway, never lands: the bar's height with the old wait and with the new one, in turns on the same page,
 * and frame by frame after the window changed width, with less motion on and off. Synthetic people and words only. */
/* eslint-disable no-console */
import { expect, test, type Page } from "@playwright/test";

import { resizeTo, signIn } from "./helpers";

const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the test sets its own widths");
test.describe.configure({ timeout: 600_000 });

const settled = (page: Page) =>
  page.waitForFunction(() => {
    void document.body.offsetHeight;
    return !document.getAnimations().some((a) => a instanceof CSSTransition);
  });

async function draft(page: Page) {
  const person = `SYN-BS${Math.random().toString(36).slice(2, 8).toUpperCase()}${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, person, {
    employeeId: person,
    email: `${person.toLowerCase()}@kfintech.example`,
    name: "Synthetic Bar",
  });
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  await expect(page.locator(".cdock > .phint")).toHaveText(/^Add a detail any time/, { timeout: 40_000 });
  return new URL(page.url()).pathname;
}

async function open(page: Page, path: string) {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(path);
  await expect(page.getByRole("link", { name: "Save and close" })).toBeVisible();
  await page.evaluate(() => document.documentElement.setAttribute("data-fold", "auto"));
}

test("SETTLE the old wait and the new one, in turns", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const path = await draft(page);
  const heights: Record<string, number> = {};
  let longest = 0;
  for (let n = 0; n < 40; n++) {
    await open(page, path);
    await resizeTo(page, { width: 641, height: 740 });
    const wait = n % 2 ? "new" : "old";
    if (n % 2) {
      const from = Date.now();
      await settled(page);
      longest = Math.max(longest, Date.now() - from);
    }
    const key = `${wait}=${(await page.locator(".tbar-in").boundingBox())!.height}`;
    heights[key] = (heights[key] ?? 0) + 1;
  }
  console.log(`SETTLE SUM ${JSON.stringify(heights)} longest=${longest}ms`);
});

for (const motion of ["reduce", "no-preference"] as const)
  test(`FRAMES after the window changes width, ${motion}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: motion });
    const path = await draft(page);
    for (let n = 0; n < 3; n++) {
      await open(page, path);
      await page.waitForTimeout(1_500);
      await page.evaluate(() => {
        const w = window as unknown as { seen: string[]; what: string[] };
        w.seen = [];
        w.what = [];
        let from = 0;
        const look = (now: number) => {
          if (window.innerWidth === 641) {
            from ||= now;
            const bar = document.querySelector(".tbar-in")!.getBoundingClientRect();
            const side = document.querySelector(".sbar")!.getBoundingClientRect();
            const moving = document.getAnimations().filter((a) => a instanceof CSSTransition) as CSSTransition[];
            w.seen.push(
              `${Math.round(now - from)}ms bar=${bar.width.toFixed(0)}x${bar.height.toFixed(1)} side=${side.width.toFixed(0)} t=${moving.length}`,
            );
            if (w.seen.length <= 8)
              w.what.push(
                `${w.seen.length}: ${moving
                  .slice(0, 14)
                  .map((a) => {
                    const el = (a.effect as KeyframeEffect).target as Element;
                    return `${el.tagName.toLowerCase()}.${String(el.getAttribute("class") ?? "").split(" ")[0]}/${a.transitionProperty}`;
                  })
                  .join(" ")}`,
              );
          }
          if (w.seen.length < 45) requestAnimationFrame(look);
        };
        requestAnimationFrame(look);
      });
      await page.setViewportSize({ width: 641, height: 740 });
      await page.waitForTimeout(1_500);
      const got = await page.evaluate(() => {
        const w = window as unknown as { seen: string[]; what: string[] };
        return { seen: w.seen, what: w.what };
      });
      // Only the frames where something changed.
      const changes = got.seen.filter(
        (s, i) => !i || s.replace(/^\S+ /, "") !== got.seen[i - 1]!.replace(/^\S+ /, ""),
      );
      console.log(`FRAMES ${motion} ${n}: ${changes.join(" ; ")}`);
      if (!n) console.log(`WHAT ${motion}\n  ${got.what.join("\n  ")}`);
    }
  });
