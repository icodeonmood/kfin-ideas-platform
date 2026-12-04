import { expect, test, type Page } from "@playwright/test";

/** The helper as it was on main before BLD-D046. */
async function expectNoSidewaysScroll(page: Page) {
  const size = page.viewportSize()!;
  const over = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(await over()).toBeLessThanOrEqual(0);
  if (size.width <= 320) return;
  await page.setViewportSize({ width: 320, height: size.height });
  try {
    await expect.poll(over, { timeout: 3_000 }).toBeLessThanOrEqual(0);
  } finally {
    await page.setViewportSize(size);
  }
}

/** The helpers every spec leans on, tested on a page of their own. No stack, no words of anyone's. */

const ROUNDS = 8;

test("OLD HELPER, meant to fail: the 320 px check reads the page once it is drawn at 320, and the next step finds it drawn at its own width again", async ({
  page,
}) => {
  // A page as busy as one on a loaded runner: one 40 ms task after another. It counts the layouts it draws.
  await page.setContent(`
    <p id="layout">own</p>
    <script>
      const narrow = matchMedia("(max-width: 340px)");
      window.narrowed = 0;
      narrow.addEventListener("change", () => {
        if (narrow.matches) window.narrowed += 1;
        document.getElementById("layout").textContent = narrow.matches ? "320" : "own";
      });
      const busy = () => {
        const end = performance.now() + 40;
        while (performance.now() < end);
        setTimeout(busy, 0);
      };
      busy();
    </script>`);
  const after: string[] = [];
  for (let i = 0; i < ROUNDS; i += 1) {
    await expectNoSidewaysScroll(page);
    after.push(await page.locator("#layout").evaluate((el) => el.textContent ?? ""));
  }
  expect(after).toEqual(Array<string>(ROUNDS).fill("own"));
  expect(await page.evaluate(() => (window as unknown as { narrowed: number }).narrowed)).toBe(ROUNDS);
});
