/** Side measurement for BLD-D048 (throwaway, never lands): which staff and Ones pages scroll sideways between 600 and
 * 1280 px on main's own code, and what sticks out. Class names and numbers only; the CI stack's synthetic demo people. */
import { test, type Browser, type Page } from "@playwright/test";

import { signIn } from "./helpers";

const WIDTHS = [600, 641, 680, 720, 768, 800, 844, 880, 960, 1024, 1280];

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.describe.configure({ timeout: 300_000 });

async function measure(page: Page, who: string, asked: string) {
  await page.waitForTimeout(1_500);
  const at = new URL(page.url()).pathname.replace(/IDEA-[0-9-]+|[0-9a-f-]{36}/, ":id");
  const wide: string[] = [];
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 740 });
    await page.waitForFunction((w) => window.innerWidth === w, width);
    await page.waitForTimeout(300);
    const r = await page.evaluate(() => {
      const root = document.documentElement;
      const over = root.scrollWidth - root.clientWidth;
      if (over <= 0) return null;
      // What widens the page: it ends past the window, and no box around it clips or scrolls it.
      const clipped = (el: HTMLElement) => {
        for (let p = el.parentElement; p && p !== document.body; p = p.parentElement)
          if (getComputedStyle(p).overflowX !== "visible") return true;
        return false;
      };
      const out = Array.from(document.querySelectorAll<HTMLElement>("body *"))
        .filter((el) => el.getBoundingClientRect().right > root.clientWidth + 1 && !clipped(el))
        .filter((el) => getComputedStyle(el).position !== "fixed")
        .slice(0, 6)
        .map(
          (el) =>
            `${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]}@${Math.round(el.getBoundingClientRect().right)}`,
        );
      return `over=${over} ${out.join(" ")}`;
    });
    if (r) wide.push(`${width}: ${r}`);
  }
  await page.setViewportSize({ width: 1280, height: 740 });
  const name = `PAGE ${who} asked=${asked} at=${at}`;
  console.log(wide.length ? `${name} WIDE\n${wide.map((w) => `  WIDE ${w}`).join("\n")}` : `${name} fits at all ${WIDTHS.length}`);
}

async function walk(browser: Browser, who: string, paths: string[], follow: [string, string][] = []) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 740 } });
  const page = await ctx.newPage();
  try {
    await signIn(page, who);
    for (const path of paths) {
      await page.goto(path);
      await measure(page, who, path);
    }
    for (const [from, link] of follow) {
      await page.goto(from);
      await page.waitForTimeout(1_500);
      const href = await page.evaluate((s) => document.querySelector(s)?.getAttribute("href") ?? null, link);
      if (!href) {
        console.log(`PAGE ${who} from=${from} no link ${link}`);
        continue;
      }
      await page.goto(href);
      await measure(page, who, `${from} > ${link}`);
    }
  } finally {
    await ctx.close();
  }
}

test("review desk and admin", async ({ browser }) => {
  await walk(
    browser,
    "SYN-10002",
    ["/desk?tab=to_review", "/desk?tab=waiting", "/desk?tab=decided"],
    [["/desk?tab=to_review", "a.rd-title"], ["/desk?tab=decided", "a.rd-title"]],
  );
  await walk(browser, "SYN-10006", ["/admin", "/launch", "/delivery", "/ember/compose"]);
});

test("committee and delivery", async ({ browser }) => {
  await walk(
    browser,
    "SYN-10004",
    ["/committee", "/committee?tab=decided", "/delivery"],
    [["/committee", "a.rd-title"], ["/delivery", 'a[href^="/delivery/"]']],
  );
  await walk(browser, "SYN-10008", ["/delivery", "/one"], [["/delivery", 'a[href^="/delivery/"]']]);
});

test("Ones", async ({ browser }) => {
  await walk(
    browser,
    "SYN-10010",
    ["/one", "/profile", "/constellation", "/ember"],
    [["/one", 'a[href^="/ones/"]'], ["/ember", 'a[href^="/ember/"]']],
  );
  await walk(browser, "SYN-10004", ["/constellation"], [["/constellation", 'a[href^="/ones/"]']]);
});
