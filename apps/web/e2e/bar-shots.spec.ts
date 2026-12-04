/** Is the line under Tell it's box printed over the conversation? (throwaway, never lands). Synthetic words only. */
import { expect, test, type Page } from "@playwright/test";

import { resizeTo, signIn } from "./helpers";

const DIR = `${process.env.TEST_RESULTS || "/tmp"}/shots`;
const SIZES: [number, number][] = [
  [360, 640],
  [360, 800],
  [412, 915],
  [640, 800],
  [641, 740],
  [768, 1024],
  [900, 740],
  [1024, 768],
  [1100, 740],
  [1101, 740],
  [1280, 740],
];
const WORDS = "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";
const MORE = [
  "Synthetic: it happens about thirty times a day at the branch, most of all on the day after a big redemption run.",
  "Synthetic: each call takes four minutes, because the person has to open the folio first and then read the code out.",
  "Synthetic: we tried a printed list of the codes at the desk, and it was out of date within a month.",
  "Synthetic: the same code means one thing for a redemption and another for a switch, so people guess.",
];

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.describe.configure({ timeout: 600_000 });

async function look(page: Page, name: string) {
  for (const [width, height] of SIZES) {
    await resizeTo(page, { width, height });
    await page.waitForTimeout(400);
    const out = await page.evaluate(async () => {
      const lines = (root: Element | null) => {
        const all: DOMRect[] = [];
        if (!root) return all;
        const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let n = walk.nextNode(); n; n = walk.nextNode()) {
          if (!n.textContent?.trim()) continue;
          const r = document.createRange();
          r.selectNodeContents(n);
          all.push(...Array.from(r.getClientRects()).filter((b) => b.width > 2 && b.height > 2));
        }
        return all;
      };
      const thread = document.querySelector(".thread")!;
      const box = thread.getBoundingClientRect();
      const own = getComputedStyle(thread).overflowY !== "visible";
      const hits: string[] = [];
      let first = -1;
      let positions = 0;
      const max = document.documentElement.scrollHeight - window.innerHeight;
      for (let y = 0; y <= Math.max(0, max); y += 15) {
        window.scrollTo(0, y);
        await new Promise((r) => requestAnimationFrame(() => r(null)));
        positions += 1;
        const hint = lines(document.querySelector(".phint"));
        const text = lines(thread).filter((b) => !own || (b.top < box.bottom && b.bottom > box.top));
        const over = hint.some((h) =>
          text.some((t) => t.left < h.right - 1 && t.right > h.left + 1 && t.top < h.bottom - 3 && t.bottom > h.top + 3),
        );
        if (over) {
          hits.push(String(y));
          if (first < 0) first = y;
        }
      }
      return { own, positions, hits: hits.length, first, middle: hits[Math.floor(hits.length / 2)] ?? null, max, thread: Math.round(box.height) };
    });
    console.log(`HINT ${name} ${width}x${height} ${JSON.stringify(out)}`);
    await page.evaluate((y) => window.scrollTo(0, y), out.middle === null ? 0 : Number(out.middle));
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${DIR}/hint-${name}-${width}x${height}.png` });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${DIR}/hint-${name}-${width}x${height}-top.png` });
    await page.evaluate(() => (document.querySelector(".canvas") ?? document.querySelector(".cdock"))!.scrollIntoView({ block: "center" }));
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${DIR}/hint-${name}-${width}x${height}-end.png` });
  }
  await resizeTo(page, { width: 1280, height: 740 });
}

test("the line under the box", async ({ page }) => {
  const id = `SYN-HT${Date.now().toString(36).toUpperCase()}`;
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, id, { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Synthetic Hint" });
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  await page.waitForTimeout(8_000);
  await look(page, "one");
  const add = page.getByRole("textbox", { name: "Add a detail, like how often it happens or what you tried" });
  for (const words of MORE) {
    await add.fill(words);
    await add.press("Enter");
    await expect(page.locator(".thread").getByText(words)).toBeVisible();
    await page.waitForTimeout(6_000);
  }
  await look(page, "five");
  await page.locator(".cz").evaluate((el) => el.classList.add("capture"));
  await look(page, "capture");
});
