/** BLD-D051, throwaway, never lands: why the task bar was 92 px and not 88 at 641 px, just after the page opened. Reads the
 * bar as the real test does, then prints every size at once, half a second later, and after a forced new layout.
 * Synthetic people and words only. */
import { expect, test, type Page } from "@playwright/test";

import { resizeTo, signIn } from "./helpers";

const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the test sets its own widths");
test.describe.configure({ timeout: 600_000 });

const sizes = (page: Page) =>
  page.evaluate(() => {
    const r = (el: Element | null) => {
      if (!el) return "none";
      const b = el.getBoundingClientRect();
      return `${b.left.toFixed(1)},${b.top.toFixed(1)} ${b.width.toFixed(1)}x${b.height.toFixed(1)}`;
    };
    const inner = document.querySelector(".tbar-in")!;
    // Boxes first: reading a style could itself put a late one right.
    const boxes = {
      win: `${window.innerWidth}x${window.innerHeight} client=${document.documentElement.clientWidth}`,
      tbar: r(document.querySelector(".tbar")),
      in: r(inner),
      title: r(inner.querySelector(".tbar-t")),
      steps: r(inner.querySelector(".tsteps")),
      li: Array.from(inner.querySelectorAll("li"), (li) => r(li)).join(" | "),
      saved: r(inner.querySelector(".saved")),
      close: r(inner.querySelector(".tbar-close")),
      side: r(document.querySelector(".sbar")),
    };
    const c = getComputedStyle(inner);
    const of = (s: string, p: string) => getComputedStyle(inner.querySelector(s)!).getPropertyValue(p);
    return {
      ...boxes,
      style: `${c.display} pad=${c.padding} gap=${c.gap} cols=${c.gridTemplateColumns} rows=${c.gridTemplateRows}`,
      place: `steps=${of(".tsteps", "grid-column")} saved=${of(".saved", "grid-column")} sgap=${of(".tsteps", "gap")}`,
      close2: `min=${of(".tbar-close", "min-height")} pad=${of(".tbar-close", "padding")} line=${of(".saved", "line-height")}`,
      words: inner.querySelector(".saved")!.textContent,
      fonts: `${document.fonts.status} ${Array.from(document.fonts)
        .filter((f) => f.status !== "unloaded")
        .map((f) => `${f.family}:${f.status}`)
        .join(",")}`,
      sbw: getComputedStyle(document.documentElement).getPropertyValue("--sbw"),
      anims: document.getAnimations().length,
    };
  });

test("BAR the task bar's height just after the page opens", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const person = `SYN-BH${Math.random().toString(36).slice(2, 8).toUpperCase()}${Date.now().toString(36).toUpperCase()}`;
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
  const id = new URL(page.url()).pathname.split("/").pop()!;
  await expect(page.locator(".cdock > .phint")).toHaveText(/^Add a detail any time/, { timeout: 40_000 });
  const bar = page.locator(".tbar-in");
  const heights: Record<string, number> = {};
  for (let n = 0; n < 30; n++) {
    const path = n % 3 === 2 ? `/share/${id}/check` : `/share/${id}`;
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.goto(path);
    await expect(page.getByRole("link", { name: "Save and close" })).toBeVisible();
    await page.evaluate(() => document.documentElement.setAttribute("data-fold", "auto"));
    for (const width of [641, 720]) {
      await resizeTo(page, { width, height: 740 });
      const got = (await bar.boundingBox())!.height;
      const key = `${n % 3 === 2 ? "check" : "tell"}@${width}=${got}`;
      heights[key] = (heights[key] ?? 0) + 1;
      if (got === 88) continue;
      const where = `BAR n=${n} ${path.endsWith("check") ? "check" : "tell"} ${width} first=${got}`;
      console.log(`${where} NOW ${JSON.stringify(await sizes(page))}`);
      console.log(`${where} AFTER-READ ${(await bar.boundingBox())!.height}`);
      await page.waitForTimeout(500);
      console.log(`${where} HALF-SECOND ${(await bar.boundingBox())!.height} ${JSON.stringify(await sizes(page))}`);
      await page.evaluate(() => {
        const t = document.querySelector<HTMLElement>(".tbar")!;
        t.style.display = "none";
        void t.offsetHeight;
        t.style.display = "";
      });
      console.log(`${where} FORCED ${(await bar.boundingBox())!.height}`);
    }
  }
  console.log(`BAR SUM ${JSON.stringify(heights)}`);
});
