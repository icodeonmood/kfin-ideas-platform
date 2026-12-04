import { expect, test } from "@playwright/test";

import { PERSONAS, signIn } from "./helpers";

// THROWAWAY (BLD-G016), never merged. Each try is a new browser context, as in the real test: sign in, open the launch
// screen, press. The page writes down when Start got the focus, what had it when Enter came down, and each page load.
type Note = { what: string; at: number; on: string };
type Noted = Window & { __notes: Note[] };
const TRIES = 30;

test.describe.configure({ mode: "parallel" });
test.use({ reducedMotion: "reduce" });

for (const slow of [0, 400] as const)
  for (const way of ["Enter at once", "Enter once focused", "click at once"] as const)
    for (const part of [1, 2] as const)
      test(`${way}, scripts +${slow} ms, part ${part}`, async ({ browser }) => {
        test.setTimeout(900_000);
        let good = 0;
        const lost: string[] = [];
        const margins: number[] = [];
        for (let i = 0; i < TRIES; i++) {
          const context = await browser.newContext({ reducedMotion: "reduce" });
          const page = await context.newPage();
          await signIn(page, PERSONAS.admin);
          let loads = 0;
          page.on("framenavigated", (f) => {
            if (f === page.mainFrame()) loads++;
          });
          await page.addInitScript(() => {
            const w = window as unknown as Noted;
            w.__notes = [];
            const note = (what: string, el: EventTarget | Element | null) =>
              w.__notes.push({
                what,
                at: Math.round(performance.now()),
                on: el instanceof Element ? `${el.tagName}:${(el.textContent ?? "").trim().slice(0, 12)}` : "none",
              });
            document.addEventListener("focusin", (e) => note("focus", e.target), true);
            document.addEventListener("keydown", () => note("keydown", document.activeElement), true);
            document.addEventListener("click", (e) => note("click", e.target), true);
            window.addEventListener("load", () => note("load", null));
          });
          if (slow)
            await page.route("**/_next/static/**/*.js", async (route) => {
              await new Promise((r) => setTimeout(r, slow));
              await route.continue();
            });
          await page.goto("/display/launch");
          const start = page.getByRole("button", { name: "Start" });
          if (way === "Enter once focused") await expect(start).toBeFocused({ timeout: 20_000 });
          if (way === "click at once") await start.click();
          else await page.keyboard.press("Enter");
          const ok = await page
            .getByRole("heading", { level: 1, name: "1% Club" })
            .waitFor({ timeout: 5_000 })
            .then(() => true)
            .catch(() => false);
          const notes = await page.evaluate(() => (window as unknown as Noted).__notes);
          const focus = notes.find((n) => n.what === "focus" && n.on.startsWith("BUTTON:Start"));
          const press = notes.find((n) => n.what === (way === "click at once" ? "click" : "keydown"));
          if (focus && press) margins.push(press.at - focus.at);
          if (ok) good++;
          else lost.push(`loads ${loads} ${JSON.stringify(notes)}`);
          await context.close();
        }
        margins.sort((a, b) => a - b);
        console.log(
          `G016 ${way}, +${slow} ms, part ${part}: ${good} of ${TRIES} started; press after focus, ms: ` +
            `min ${margins[0]}, median ${margins[Math.floor(margins.length / 2)]}, max ${margins.at(-1)}`,
        );
        for (const l of lost.slice(0, 5)) console.log(`G016 LOST ${way} +${slow}: ${l}`);
        if (way === "Enter once focused") expect(good).toBe(TRIES);
      });
