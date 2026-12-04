/** BLD-D048 pictures (throwaway, never lands). Synthetic people and words only. */
import { expect, test, type Page } from "@playwright/test";

import { PERSONAS, resizeTo, signIn } from "./helpers";

const DIR = `${process.env.TEST_RESULTS || "/tmp"}/shots`;
const AT: [number, "auto" | "open"][] = [
  [641, "auto"], [768, "auto"], [844, "auto"], [880, "auto"], [900, "auto"], [1280, "auto"],
  [641, "open"], [880, "open"], [1000, "open"], [1080, "open"],
];
const WORDS = "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.describe.configure({ timeout: 300_000 });

async function shots(page: Page, name: string) {
  for (const [width, side] of AT) {
    await page.evaluate((f) => document.documentElement.setAttribute("data-fold", f), side);
    await resizeTo(page, { width, height: 420 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${DIR}/${name}-${width}-${side}.png` });
    const m = await page.evaluate(() => {
      const r = (q: string) => document.querySelector(q)?.getBoundingClientRect();
      return { bar: r(".tbar")?.width, h: r(".tbar-in")?.height, close: r(".tbar-close")?.right, page: document.body.getBoundingClientRect().right, saved: r(".saved")?.width, steps: r(".tsteps")?.width };
    });
    console.log(`SHOT ${name} ${width} ${side} ${JSON.stringify(m)}`);
  }
}

test("pictures: Tell it, Check it, Admin", async ({ page, browser }) => {
  const id = `SYN-BS${Date.now().toString(36).toUpperCase()}`;
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, id, { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Synthetic Shots" });
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  const draft = new URL(page.url()).pathname.split("/").pop()!;
  await page.waitForTimeout(8_000);
  await shots(page, "tell");
  await page.goto(`/share/${draft}/check`);
  await page.getByRole("button", { name: "Change the title", exact: true }).waitFor();
  await shots(page, "check");
  await page.locator(".saved").evaluate((el) => el.lastChild!.replaceWith("Saved Wednesday, 10:59 pm"));
  await shots(page, "long");
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 740 }, reducedMotion: "reduce" });
  const admin = await ctx.newPage();
  await signIn(admin, PERSONAS.admin);
  await admin.goto("/admin");
  const h = admin.getByRole("heading", { level: 2, name: "Kill switches" });
  for (const [width, side] of AT) {
    await admin.evaluate((f) => document.documentElement.setAttribute("data-fold", f), side);
    await resizeTo(admin, { width, height: 700 });
    await h.evaluate((el) => el.scrollIntoView());
    await admin.waitForTimeout(300);
    await admin.screenshot({ path: `${DIR}/admin-${width}-${side}.png` });
    const t = await admin.evaluate(() =>
      Array.from(document.querySelectorAll("table"), (el) => {
        const sec = el.closest("section")!.getBoundingClientRect().width;
        const w = el.style.width;
        el.style.width = "min-content";
        const min = el.getBoundingClientRect().width;
        el.style.width = w;
        return `${el.caption?.textContent?.slice(0, 24)}:${Math.round(el.getBoundingClientRect().width)}/${Math.round(sec)} min ${Math.round(min)}`;
      }),
    );
    console.log(`TABLES ${width} ${side} ${t.join(" | ")}`);
  }
  await ctx.close();
});
