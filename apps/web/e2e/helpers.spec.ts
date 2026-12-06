import { expect, test, type Page } from "@playwright/test";

import { expectNoSidewaysScroll } from "./helpers";

/** The helpers every spec leans on, tested on a page of their own. No stack, no words of anyone's. */

type Size = { width: number; height: number };

/** The same page on a runner so busy that it takes each new size 150 ms after it was given one. */
function late(page: Page): Page {
  let last: Promise<unknown> = Promise.resolve();
  const setViewportSize = async (size: Size) => {
    last = last
      .then(() => new Promise((r) => setTimeout(r, 150)))
      .then(() => page.setViewportSize(size))
      .catch(() => undefined); // the test is over
  };
  return new Proxy(page, {
    get(target, key) {
      if (key === "setViewportSize") return setViewportSize;
      const value: unknown = Reflect.get(target, key);
      return typeof value === "function" ? value.bind(target) : value;
    },
  });
}

/** A page that draws one layout up to 340 px and another above, and keeps each one it has drawn. */
const layouts = (wide: string) => `
  <style>@media (max-width: 340px) { #part { width: ${wide}; } }</style>
  <p id="part">own</p>
  <script>
    window.drawn = [];
    matchMedia("(max-width: 340px)").addEventListener("change", (e) => {
      window.drawn.push(e.matches ? "320" : "own");
    });
  </script>`;

test("WCAG 1.4.10, BLD-D046: the 320 px check reads the page once it is drawn at 320, and leaves it drawn at its own width", async ({
  page,
}) => {
  await page.setContent(layouts("auto"));
  await expectNoSidewaysScroll(late(page));
  expect(await page.evaluate(() => (window as unknown as { drawn: string[] }).drawn)).toEqual(["320", "own"]);
});

test("WCAG 1.4.10, BLD-D046: a part too wide only at 320 px is found, however late the page takes its size", async ({
  page,
}) => {
  await page.setContent(layouts("500px"));
  await expect(expectNoSidewaysScroll(late(page))).rejects.toThrow("sideways scroll at 320 px");
});
