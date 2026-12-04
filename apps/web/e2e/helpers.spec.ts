import { expect, test } from "@playwright/test";

import { expectNoSidewaysScroll } from "./helpers";

/** The helpers every spec leans on, tested on a page of their own. No stack, no words of anyone's. */

const ROUNDS = 8;

test("WCAG 1.4.10, BLD-D046: the 320 px check reads the page once it is drawn at 320, and the next step finds it drawn at its own width again", async ({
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
