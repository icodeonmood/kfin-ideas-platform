/**
 * BLD-C283, DEC-166 in the browser (the lead's ask, Sun 6 Dec 2026). The first telling (S-04) has no Move to Review;
 * Tell it (S-04B) has a bar fixed to the screen's foot with "Clear" on its left and Move to Review on its right. The
 * bar is the shell's dock with `fixed`: in main's slot at every width, measured (`--dock-h`), so the conversation and
 * the box end above it at any width or zoom. Clear asks in place, then archives the draft (it is kept, not deleted)
 * and goes Home. The pictures it saves are for lane D's look review. A real stack; synthetic words only.
 */
import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { expectNoSeriousAxeIssues, expectNoSidewaysScroll, PERSONAS, resizeTo, signIn } from "./helpers";

const isPhone = (info: TestInfo) => info.project.name === "phone-360";
const ASK = "Clear this draft? You won’t be able to open it again.";

async function ownDraft(page: Page): Promise<string> {
  const made = await page.request.post("/api/drafts", {
    data: {
      channel: "web",
      via: "typed",
      text: "Synthetic: visitors wait at reception because no meeting room shows as free on the screen.",
    },
    headers: {
      "Idempotency-Key": `e2e-c283-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    },
  });
  expect(made.status(), "make the person's draft").toBeLessThan(300);
  return ((await made.json()) as { draft: { id: string } }).draft.id;
}

/** The draft's Tell it, once its Move to Review is the link on to Check it (the run done). */
async function openDraft(page: Page): Promise<string> {
  const id = await ownDraft(page);
  await page.goto(`/share/${id}`);
  await expect(bar(page).getByRole("link", { name: "Move to Review" })).toBeVisible({ timeout: 30_000 });
  return id;
}

const bar = (page: Page) => page.locator("main#main > .dock-root > .dock.cbar");

/** With no bar on the screen (S-04), nothing is measured as a dock and the draft strip's foot is the screen's. */
function stripOnTheFoot(page: Page) {
  return page.evaluate(() => {
    const strip = document.querySelector(".cz .dsheet")!.getBoundingClientRect();
    return {
      docked: document.documentElement.hasAttribute("data-dock"),
      onTheFoot: Math.abs(strip.bottom - window.innerHeight) <= 1,
    };
  });
}

/** Where the bar is, what the page measured for it, and where the box and the thread end. */
function measure(page: Page) {
  return page.evaluate(() => {
    const rect = (el: Element | null) => (el ? el.getBoundingClientRect() : null);
    const dock = rect(document.querySelector(".dock.cbar"))!;
    const named = (name: string) =>
      [...document.querySelectorAll<HTMLElement>(".dock.cbar a, .dock.cbar button")].find(
        (b) => (b.textContent ?? "").trim() === name,
      ) ?? null;
    const html = document.documentElement;
    return {
      dock: {
        top: dock.top,
        bottom: dock.bottom,
        left: dock.left,
        right: dock.right,
        width: dock.width,
        height: dock.height,
      },
      screen: { height: window.innerHeight },
      dockH: html.style.getPropertyValue("--dock-h"),
      flagged: html.hasAttribute("data-dock"),
      clear: rect(named("Clear")),
      move: rect(named("Move to Review")),
      box: rect(document.querySelector(".cz .cdock .prompt")),
      main: rect(document.querySelector("main#main")),
    };
  });
}

/**
 * The bar spans main's slot: from the sidebar's edge (0 on a phone) to the page's right edge, where a scroll bar
 * starts (`right: 0` stops at it; main stops there too). foundation.css sets `scrollbar-gutter: stable` on html, so
 * CI's Chromium keeps a 15px gutter that `html.clientWidth` still counts; main's own edges are the measure. After a
 * resize main slides into place, so the edges are waited for. The checks are soft: one run names every edge that is
 * out.
 */
async function expectBarAtTheFoot(page: Page) {
  await expect
    .poll(
      async () => {
        const m = await measure(page);
        return {
          measured: m.flagged && m.dockH === `${Math.ceil(m.dock.height)}px`,
          left: Math.abs(m.dock.left - m.main!.left) <= 1,
          right: Math.abs(m.dock.right - m.main!.right) <= 1,
        };
      },
      { timeout: 10_000 },
    )
    .toEqual({ measured: true, left: true, right: true });
  const m = await measure(page);
  expect.soft(Math.abs(m.dock.bottom - m.screen.height), "on the screen's foot").toBeLessThanOrEqual(1);
  expect.soft(m.clear!.right, "Clear on the left").toBeLessThan(m.move!.left);
  expect.soft(m.clear!.height, "Clear's target is at least 44px tall").toBeGreaterThanOrEqual(44);
  expect.soft(m.move!.right, "Move to Review at the right").toBeGreaterThan(m.dock.left + m.dock.width * 0.5);
  // Nothing of the box ends under the bar, before or after the page scrolls to its end.
  expect.soft(m.box!.bottom, "the box ends above the bar").toBeLessThanOrEqual(m.dock.top + 1);
  await page.mouse.wheel(0, 4_000);
  const end = await measure(page);
  expect.soft(Math.abs(end.dock.bottom - end.screen.height)).toBeLessThanOrEqual(1);
  expect.soft(end.box!.bottom, "still above it at the page's end").toBeLessThanOrEqual(end.dock.top + 1);
}

test.describe("DEC-166 (BLD-C283): Move to Review only on Tell it, in a bar at the screen's foot", () => {
  test("S-04, the first telling: no Move to Review and no dock; Ctrl+Enter stays here", async ({ page }) => {
    await signIn(page, PERSONAS.contributor);
    await page.goto("/share?new=1");
    const box = page.getByRole("textbox", { name: "Describe the problem" });
    await box.fill("Synthetic: visitors wait at reception because no meeting room shows as free.");
    await expect(page.getByText(/Saved at \d/)).toBeVisible({ timeout: 15_000 }); // the draft made on the pause
    await expect(page.getByRole("link", { name: "Move to Review" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Move to Review" })).toHaveCount(0);
    await expect(page.locator(".dock")).toHaveCount(0);
    await box.press("Control+Enter");
    await page.waitForTimeout(500);
    expect(new URL(page.url()).pathname).toBe("/share");
    await expectNoSeriousAxeIssues(page);
  });

  test("S-04B: the bar is fixed to the foot, Clear left and Move to Review right, nothing under it; axe", async ({
    page,
  }, info) => {
    await signIn(page, PERSONAS.contributor);
    await openDraft(page);
    await expect(page.getByRole("link", { name: "Move to Review" })).toHaveCount(1);
    const move = bar(page).getByRole("link", { name: "Move to Review" });
    await expect(move).toHaveAttribute("href", /\/share\/[0-9a-f-]{36}\/check$/);
    if (!isPhone(info))
      await expect(move).toHaveAccessibleDescription("Looks right? Check the sorting and send it.");
    await expectBarAtTheFoot(page);
    await page.screenshot({ path: info.outputPath(`c283-bar-${info.project.name}.png`) }); // before axe's resizes
    await expectNoSeriousAxeIssues(page);
  });

  test("S-04B at 200% zoom (1280 × 800 and 1440 × 900 desks) and at 320px: the bar fits, the box ends above it", async ({
    page,
  }, info) => {
    test.skip(isPhone(info), "the desk's zoom and the narrowest phone, once");
    await signIn(page, PERSONAS.contributor);
    await openDraft(page);
    for (const [name, size] of [
      ["zoom-200", { width: 640, height: 400 }],
      ["zoom-200-1440", { width: 720, height: 450 }],
      ["w320", { width: 320, height: 640 }],
    ] as const) {
      await resizeTo(page, size);
      await expectBarAtTheFoot(page);
      await expectNoSidewaysScroll(page);
      await page.screenshot({ path: info.outputPath(`c283-bar-${name}.png`) });
    }
  });

  test("a phone's S-04 has no bar, so the draft strip sits on the screen's foot (360, 320); on S-04B it sits on the bar", async ({
    page,
  }, info) => {
    test.skip(!isPhone(info), "the draft strip is the phone's");
    // A new synthetic person, so the first look has no earlier draft; then one, for C285's card.
    const id = `SYN-EC283S${Date.now().toString(36).toUpperCase()}`;
    await signIn(page, id, {
      employeeId: id,
      email: `${id.toLowerCase()}@kfintech.example`,
      name: "Synthetic Strip",
    });
    for (const [name, earlier] of [
      ["no-draft", false],
      ["earlier-draft", true],
    ] as const) {
      const made = earlier ? await ownDraft(page) : null;
      await resizeTo(page, { width: 360, height: 740 });
      await page.goto(earlier ? "/share" : "/share?new=1"); // as c285-earlier-draft.spec opens the card
      if (earlier)
        await expect(page.getByRole("region", { name: "Your earlier draft" })).toBeVisible({
          timeout: 15_000,
        });
      for (const size of [
        { width: 360, height: 740 },
        { width: 320, height: 640 },
      ]) {
        await resizeTo(page, size);
        await expect(page.locator(".cz .dsheet")).toBeVisible({ timeout: 15_000 });
        await expect
          .poll(() => stripOnTheFoot(page), { timeout: 10_000, message: `${name} at ${size.width}` })
          .toEqual({ docked: false, onTheFoot: true });
        await page.screenshot({ path: info.outputPath(`c283-strip-s04-${name}-${size.width}.png`) });
      }
      if (made) {
        await page.goto(`/share/${made}`);
        await expect(bar(page).getByRole("link", { name: "Move to Review" })).toBeVisible({
          timeout: 30_000,
        });
        await expect
          .poll(
            () =>
              page.evaluate(() => {
                const strip = document.querySelector(".cz .dsheet")!.getBoundingClientRect().bottom;
                const top = document.querySelector(".dock.cbar")!.getBoundingClientRect().top;
                return Math.abs(strip - top) <= 1;
              }),
            { timeout: 10_000, message: "S-04B: the strip sits on the bar" },
          )
          .toBe(true);
        await page.screenshot({ path: info.outputPath("c283-strip-s04b-320.png") });
      }
    }
  });

  test("Clear asks first: Keep it has the focus, Escape keeps the draft; Clear archives it and goes Home", async ({
    page,
  }, info) => {
    await signIn(page, PERSONAS.contributor);
    const id = await openDraft(page);
    const clear = bar(page).getByRole("button", { name: "Clear", exact: true });
    await clear.focus();
    await page.screenshot({ path: info.outputPath(`c283-clear-focus-${info.project.name}.png`) });
    await clear.click();
    const ask = bar(page).getByRole("group", { name: ASK });
    await expect(ask).toBeVisible();
    await expect(ask.getByRole("button", { name: "Keep it" })).toBeFocused();
    await expect(page.getByRole("link", { name: "Move to Review" })).toHaveCount(0);
    await page.screenshot({ path: info.outputPath(`c283-ask-${info.project.name}.png`) }); // before axe's resizes
    await expectNoSeriousAxeIssues(page);
    await page.keyboard.press("Escape");
    await expect(ask).toHaveCount(0);
    await expect(clear).toBeFocused();

    await clear.click();
    await bar(page)
      .getByRole("group", { name: ASK })
      .getByRole("button", { name: "Clear", exact: true })
      .click();
    await page.waitForURL((url) => url.pathname === "/" || url.pathname === "/home");
    // Archived, not deleted (L-DRAFT.autosave/8): the archived list has it; the live list does not.
    const archived = await page.request.get("/api/drafts?archived=1");
    expect(archived.status()).toBe(200);
    const kept = (await archived.json()) as { items: Array<{ id: string }> };
    expect(kept.items.map((d) => d.id)).toContain(id);
    const live = (await (await page.request.get("/api/drafts")).json()) as { items: Array<{ id: string }> };
    expect(live.items.map((d) => d.id)).not.toContain(id);
    await expect(page.locator(".dock")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.hasAttribute("data-dock"))).toBe(false);
  });

  test("a desk at 1440 and 1024: the thread's last message and the focused box sit above the bar, for the look review", async ({
    page,
  }, info) => {
    test.skip(isPhone(info), "the phone's own scroll rule is lane D's BLD-D028 check");
    await signIn(page, PERSONAS.contributor);
    await openDraft(page);
    const box = page.getByRole("textbox", {
      name: "Add a detail, like how often it happens or what you tried",
    });
    for (const size of [
      { width: 1440, height: 900 },
      { width: 1024, height: 600 },
    ]) {
      await resizeTo(page, size);
      await box.focus();
      await box.fill("Synthetic: it happens every morning at the front desk.");
      await expect(box, `${size.width}: the box keeps its focus`).toBeFocused();
      await expect(
        page.locator(".cz .cdock .prompt .sendw .send").first(),
        `${size.width}: typed words turn the send on`,
      ).toHaveClass(/(^|\s)on(\s|$)/);
      const m = await measure(page);
      expect(m.box!.bottom, `${size.width}: the focused box ends above the bar`).toBeLessThanOrEqual(
        m.dock.top + 1,
      );
      // On a wide desk the thread scrolls inside its own box; at its end the last message is all above the bar.
      // Under 1,100px the page scrolls as one column (compose.css), so the page is scrolled until the conversation's
      // end meets the bar, as a person reading the last message would; the page must reach that far.
      const last = await page.evaluate((oneColumn) => {
        const thread = document.querySelector(".cz .thread")!;
        thread.scrollTop = thread.scrollHeight;
        const bar = () => document.querySelector(".dock.cbar")!.getBoundingClientRect().top;
        const convo = () => document.querySelector(".cz .convo")!.getBoundingClientRect().bottom;
        if (oneColumn && convo() > bar()) window.scrollBy({ top: convo() - bar(), behavior: "instant" });
        const msgs = thread.querySelectorAll(".msg");
        return {
          bar: bar(),
          convo: convo(),
          thread: thread.getBoundingClientRect().bottom,
          message: msgs[msgs.length - 1]!.getBoundingClientRect().bottom,
        };
      }, size.width <= 1100);
      expect(last.convo, `${size.width}: the conversation's end reaches the bar's top`).toBeLessThanOrEqual(
        last.bar + 1,
      );
      expect(last.thread, `${size.width}: the thread ends above the bar`).toBeLessThanOrEqual(last.bar + 1);
      expect(last.message, `${size.width}: and so does its last message`).toBeLessThanOrEqual(last.bar + 1);
      await page.screenshot({ path: info.outputPath(`c283-field-above-bar-${size.width}.png`) });
    }
  });
});
