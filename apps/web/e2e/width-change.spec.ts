/**
 * BLD-D047 in the browser: words someone is typing are still there when the page crosses a width where its layout
 * changes, and when it comes back: a window made narrow, the same width as a 200% zoom, and a phone turned on its side.
 * The box is on screen with the cursor in it each time, and nothing is saved or sent by the change. Every box here lost
 * its words before. The rules of who draws what, and "Hide it" in between, are in the unit tests. Synthetic words only.
 */
import { expect, test, type Browser, type Locator, type Page } from "@playwright/test";

import {
  expectNoSeriousAxeIssues,
  expectNoSidewaysScroll,
  openAccountMenu,
  PERSONAS,
  resizeTo,
  signIn,
} from "./helpers";
import { uniqueWord } from "./unique-word";
import { personWithFlag, removeFlagRows, sql } from "./variants-lib";

type Size = { width: number; height: number };
const DESK: Size = { width: 1280, height: 720 };
const PHONE: Size = { width: 390, height: 844 };
const CROSSINGS: [Size, Size][] = [
  [DESK, { width: 600, height: 720 }],
  [DESK, { width: 640, height: 360 }],
  [PHONE, { width: 844, height: 390 }],
];
const WIDTHS = [320, 360, 640, 720, 1440];
const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");

/** Types in the box, crosses each width there and back, and looks each time. */
async function staysThrough(page: Page, box: () => Locator, words: () => string) {
  const sent: string[] = [];
  let typed = "";
  page.on("request", (r) => {
    if (typed && r.method() !== "GET" && (r.postData() ?? "").includes(typed))
      sent.push(`${r.method()} ${new URL(r.url()).pathname}`);
  });
  for (const [from, to] of CROSSINGS) {
    await resizeTo(page, from);
    typed = words();
    await box().fill(typed);
    for (const size of [to, from]) {
      await resizeTo(page, size);
      const where = `at ${size.width} px, typed at ${from.width} px`;
      await expect(box(), where).toBeVisible();
      await expect(box(), where).toHaveValue(typed);
      await expect(box(), where).toBeFocused();
    }
  }
  expect(sent, "nothing is saved or sent by a change of width").toEqual([]);
}

/** The open box at every width the suite checks: no serious accessibility fault and no sideways scroll. */
async function axeAtEachWidth(page: Page) {
  for (const width of WIDTHS) {
    await resizeTo(page, { width, height: 740 });
    await expectNoSeriousAxeIssues(page);
  }
}

const some = () => `Synthetic words that stay ${uniqueWord()}`;

/** The words are in no box, nowhere on the page, and nowhere the browser keeps things for the site. */
async function gone(page: Page, words: string, when: string) {
  const all = await page.evaluate(() =>
    JSON.stringify([
      Array.from(document.querySelectorAll<HTMLInputElement>("input, textarea"), (box) => box.value),
      document.body.textContent,
      Object.entries(localStorage),
      Object.entries(sessionStorage),
      history.state,
    ]),
  );
  expect(all, when).not.toContain(words);
}

/** Goes to a page as the site's own links do: the document, and anything held in it, stays. */
async function follow(page: Page, to: string) {
  await page.evaluate((href) => {
    (window as unknown as { next: { router: { push(href: string): void } } }).next.router.push(href);
  }, to);
  await page.waitForURL((url) => url.pathname === to);
}

async function newPerson(page: Page): Promise<string> {
  const id = `SYN-WC${Math.random().toString(36).slice(2, 8).toUpperCase()}${Date.now().toString(36).toUpperCase()}`;
  const email = `${id.toLowerCase()}@kfintech.example`;
  await signIn(page, id, { employeeId: id, email, name: "Synthetic Width" });
  const [me] = await sql<{ id: string }>("SELECT id FROM users WHERE lower(email) = lower($1)", [email]);
  expect(me, "the person exists once signed in").toBeTruthy();
  return me!.id;
}

/** A draft told on this device, with its first build over. */
async function tell(page: Page): Promise<string> {
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  const id = new URL(page.url()).pathname.split("/").pop()!;
  await built(page, id);
  return id;
}

/** The build is over: on the server, and then on the page, which hears of it a moment later. Until it has, the line under
 * the box and the conversation still change (BLD-D051). */
async function built(page: Page, id: string) {
  await expect
    .poll(
      async () =>
        ((await (await page.request.get(`/api/drafts/${id}`)).json()) as { run?: { state: string } | null })
          .run?.state ?? "none",
      { timeout: 40_000 },
    )
    .not.toBe("running");
  await expect(page.locator(".cdock > .phint")).toHaveText(
    "Add a detail any time. It goes straight into the draft.",
    { timeout: 40_000 },
  );
}

async function withCode(userId: string): Promise<string> {
  await sql(
    "INSERT INTO contributor_map (contributor_code, user_id) VALUES ('CTR-' || substr(md5(random()::text), 1, 6), $1) " +
      "ON CONFLICT (user_id) DO NOTHING",
    [userId],
  );
  const [m] = await sql<{ contributor_code: string }>(
    "SELECT contributor_code FROM contributor_map WHERE user_id = $1",
    [userId],
  );
  return m!.contributor_code;
}

async function asAnother<T>(browser: Browser, go: (page: Page) => Promise<T>): Promise<T> {
  const ctx = await browser.newContext();
  try {
    return await go(await ctx.newPage());
  } finally {
    await ctx.close();
  }
}

/** Between the phone's layout and a full desk: a tablet held upright, a laptop at 150% or 200% zoom. The side bar opened by
 * hand stays open at any width, and takes 180 px more than folded. From 880 px folded the task bar is one line and a table
 * is a table, as before; with the side bar open, once there is as much room. */
const BETWEEN: { width: number; side: "auto" | "open"; asBefore: boolean }[] = [
  { width: 641, side: "auto", asBefore: false },
  { width: 720, side: "auto", asBefore: false },
  { width: 768, side: "auto", asBefore: false },
  { width: 844, side: "auto", asBefore: false },
  { width: 880, side: "auto", asBefore: true },
  { width: 900, side: "auto", asBefore: true },
  { width: 641, side: "open", asBefore: false },
  { width: 720, side: "open", asBefore: false },
  { width: 880, side: "open", asBefore: false },
  { width: 1000, side: "open", asBefore: false },
  { width: 1080, side: "open", asBefore: true },
];

/** The new width has reached every part. With less motion on, each change is a transition of 0.01 ms, and what is passed
 * down, like the side bar's width, takes a frame for each step. So the two frames of `resizeTo` can be too few: for a
 * moment the task bar had its old spacing around its new lines, 92 px and not 88 (BLD-D051). */
const settled = (page: Page) =>
  page.waitForFunction(() => {
    void document.body.offsetHeight; // the bar goes by its own width, so it changes only once that is laid out
    return !document.getAnimations().some((a) => a instanceof CSSTransition);
  });

async function between(page: Page, { width, side }: { width: number; side: "auto" | "open" }) {
  await page.evaluate((fold) => document.documentElement.setAttribute("data-fold", fold), side);
  await resizeTo(page, { width, height: 740 });
  await settled(page);
  return `at ${width} px, side bar ${side === "open" ? "open" : "folded"}`;
}

/** What ends past the page's right edge. The page is narrower than the window where a scroll bar takes room, and a headless
 * browser keeps that room without counting it in `clientWidth`, so the page's own box is the edge. */
const past = (parts: Locator) =>
  parts.evaluateAll((all) => {
    const edge = document.body.getBoundingClientRect().right;
    return all.filter((el) => el.getBoundingClientRect().right > edge).map((el) => el.textContent);
  });

test.describe("WCAG 1.4.10: the page fits between the phone's layout and a full desk (BLD-D048)", () => {
  // The side bar opens and folds at once, so a width is settled within a few frames.
  test.beforeEach(({ page }) => page.emulateMedia({ reducedMotion: "reduce" }));

  test("C-TASKBAR on Tell it and Check it: every part of the bar is on the page, whatever the save status says", async ({
    page,
  }) => {
    test.setTimeout(180_000);
    await newPerson(page);
    const id = await tell(page);
    const bar = page.locator(".tbar-in");
    const parts = bar.locator(".tbar-t, li, a, .saved");
    const status = bar.locator(".saved");
    const height = async () => (await bar.boundingBox())!.height;
    for (const path of [`/share/${id}`, `/share/${id}/check`]) {
      await page.goto(path);
      await expect(page.getByRole("link", { name: "Save and close" })).toBeVisible();
      for (const at of BETWEEN) {
        const where = `${path} ${await between(page, at)}`;
        expect(await past(parts), where).toEqual([]);
        expect(await height(), where).toBe(at.asBefore ? 64 : 88);
        if (at.asBefore)
          expect((await status.boundingBox())!.height, `${where}: one line of status`).toBeLessThan(30);
        await expectNoSidewaysScroll(page);
      }
      // A phone on its side, whose scroll bar lies over the page: one line.
      const overlay = await page.addStyleTag({ content: "html { scrollbar-gutter: auto !important; }" });
      await between(page, { width: 844, side: "auto" });
      expect(await height()).toBe(64);
      expect(await past(parts)).toEqual([]);
      await overlay.evaluate((el) => (el as HTMLElement).remove());
      // The longest words the status can hold: they take a second line of their own, and the bar is no taller, but for the
      // narrowest page with the side bar open.
      await status.evaluate((el) => el.lastChild!.replaceWith("Saved Wednesday, 10:59 pm"));
      for (const at of BETWEEN) {
        const where = `${path} ${await between(page, at)}, saved on an earlier day`;
        expect(await past(parts), where).toEqual([]);
        if (at.width > 641) expect(await height(), where).toBe(at.asBefore ? 64 : 88);
      }
    }
    // Check it's parts stick right under the bar, never behind it.
    await between(page, { width: 768, side: "auto" });
    await page.evaluate(() => window.scrollTo(0, 400));
    const rail = page.locator(".ck-rail");
    await expect.poll(async () => (await rail.boundingBox())!.y).toBeGreaterThanOrEqual(88);
  });

  test("Admin: every part of every table is on the page; a table from 880 px; axe", async ({ page }) => {
    test.setTimeout(120_000);
    await signIn(page, PERSONAS.admin);
    await page.goto("/admin");
    const switches = page.getByRole("table", { name: "Kill switches and their state" });
    await expect(switches.getByRole("button").first()).toBeVisible();
    for (const at of BETWEEN) {
      const where = await between(page, at);
      expect(await past(page.locator("main table :is(th, td, button, a)")), where).toEqual([]);
      await expect(switches, where).toHaveCSS("display", at.asBefore ? "table" : "block");
      await expectNoSeriousAxeIssues(page);
    }
  });
});

/** Where the page stands when words of the conversation are behind the lines under Tell it's box: up to five places. */
const behindTheLines = (page: Page) =>
  page.evaluate(async () => {
    const rects = (root: Element) => {
      const range = document.createRange();
      range.selectNodeContents(root);
      return Array.from(range.getClientRects()).filter((r) => r.width > 2 && r.height > 2);
    };
    const all: number[] = [];
    const last = document.documentElement.scrollHeight - window.innerHeight;
    for (let y = 0; y <= last; y += 15) {
      window.scrollTo(0, y);
      await new Promise((r) => requestAnimationFrame(r));
      const lines = Array.from(document.querySelectorAll(".cdock > p")).flatMap(rects);
      const words = Array.from(document.querySelectorAll(".tin p")).flatMap(rects);
      const over = (a: DOMRect, b: DOMRect) =>
        a.left < b.right - 8 && b.left < a.right - 8 && a.top < b.bottom - 6 && b.top < a.bottom - 6;
      if (lines.some((l) => words.some((w) => over(l, w)))) all.push(y);
    }
    if (!all.length) return all;
    return [...new Set([0, 0.25, 0.5, 0.75, 1].map((at) => all[Math.floor((all.length - 1) * at)]!))];
  });

/** The lines under the box in two pictures, with the conversation behind them and without it. `apart`: the furthest any
 * colour value is from the other picture's, of 255. `contrast`: WCAG 1.4.3's ratio where the ground of a line is darkest,
 * read from the picture, because axe sees neither the box's glow nor the page's colours. */
async function underTheBox(page: Page) {
  const { clip, lines } = await page.locator(".cdock > p").evaluateAll((all) => {
    const shown = all.filter((p) => p.getBoundingClientRect().height > 0);
    const boxes = shown.map((p) => p.getBoundingClientRect());
    const x = Math.floor(Math.min(...boxes.map((r) => r.left)));
    const y = Math.floor(Math.min(...boxes.map((r) => r.top)));
    const right = Math.ceil(Math.max(...boxes.map((r) => r.right)));
    const bottom = Math.ceil(Math.max(...boxes.map((r) => r.bottom)));
    return {
      clip: { x, y, width: right - x, height: bottom - y },
      lines: shown.map((p) => {
        const words = document.createRange();
        words.selectNodeContents(p);
        return {
          colour: getComputedStyle(p).color.match(/\d+/g)!.map(Number),
          rows: Array.from(words.getClientRects(), (r) => [r.left - x, r.top - y, r.right - x, r.bottom - y]),
        };
      }),
    };
  });
  const shown = await page.screenshot({ clip });
  const words = page.locator(".tin");
  await words.evaluate((el) => (el.style.visibility = "hidden"));
  const hidden = await page.screenshot({ clip });
  await words.evaluate((el) => (el.style.visibility = ""));
  return page.evaluate(
    async ({ pngs, lines }) => {
      const pixels = async (png: string) => {
        const bytes = Uint8Array.from(atob(png), (c) => c.charCodeAt(0));
        const picture = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
        const canvas = new OffscreenCanvas(picture.width, picture.height).getContext("2d")!;
        canvas.drawImage(picture, 0, 0);
        return canvas.getImageData(0, 0, picture.width, picture.height);
      };
      const light = (rgb: ArrayLike<number>) => {
        const [r, g, b] = [rgb[0]!, rgb[1]!, rgb[2]!].map((v) => {
          const c = v / 255;
          return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
      };
      const [a, b] = [await pixels(pngs[0]!), await pixels(pngs[1]!)];
      let apart = 0;
      a.data.forEach((v, i) => (apart = Math.max(apart, Math.abs(v - b.data[i]!))));
      let contrast = 21;
      for (const { colour, rows } of lines)
        for (const [left, top, right, bottom] of rows)
          for (let x = Math.ceil(left!); x + 12 <= right!; x += 12) {
            // 12 px of a row: most of it is ground
            const seen: number[] = [];
            for (let y = Math.ceil(top!); y < Math.floor(bottom!); y++)
              for (let i = (y * a.width + x) * 4; i < (y * a.width + x + 12) * 4; i += 4)
                seen.push(light(a.data.subarray(i, i + 3)));
            const ground = seen.sort((m, n) => m - n)[Math.floor(seen.length / 2)]!;
            contrast = Math.min(contrast, (ground + 0.05) / (light(colour) + 0.05));
          }
      return { apart, contrast };
    },
    { pngs: [shown.toString("base64"), hidden.toString("base64")], lines },
  );
}

test.describe("S-04B, WCAG 1.4.3: the conversation never shows through the lines under the box (BLD-D049)", () => {
  const DETAILS = [
    "Synthetic: it happens about thirty times a day at the branch, most of all on the day after a big redemption run.",
    "Synthetic: each call takes four minutes, because the person has to open the folio and then read the code out.",
    "Synthetic: we tried a printed list of the codes at the desk, and it was out of date within a month.",
    "Synthetic: the same code means one thing for a redemption and another for a switch, so people guess.",
  ];
  test.beforeEach(async ({ page }) => {
    test.setTimeout(240_000);
    await page.emulateMedia({ reducedMotion: "reduce" });
  });

  /** At every place where words are behind the lines: nothing of them shows, and each line can be read. The cursor is in
   * the box, where its glow is strongest. */
  async function reads(page: Page, size: Size) {
    await resizeTo(page, size);
    await page.locator(".cdock").getByRole("textbox").focus();
    const places = await behindTheLines(page);
    const where = `${size.width}x${size.height}`;
    expect(places.length, `${where}: words go behind the lines somewhere`).toBeGreaterThan(0);
    for (const y of places) {
      await page.evaluate((to) => window.scrollTo(0, to), y);
      const { apart, contrast } = await underTheBox(page);
      expect(apart, `${where}, scrolled to ${y}: what shows through`).toBeLessThanOrEqual(2);
      expect(contrast, `${where}, scrolled to ${y}: the lines' contrast`).toBeGreaterThanOrEqual(4.5);
    }
  }

  test("one message on a phone: the promise under the box can be read, and no press goes through it", async ({
    page,
  }) => {
    await newPerson(page);
    await tell(page);
    await expect(page.getByText("Nothing is shared until you send it.")).toBeAttached();
    await reads(page, { width: 360, height: 640 });
    await reads(page, { width: 360, height: 800 });
    const under = await page
      .locator(".cdock .vnotice")
      .evaluate(
        (el) => el.closest(".prompt")!.getBoundingClientRect().bottom - el.getBoundingClientRect().bottom,
      );
    expect(under, "room under the voice note's line, inside the box (BLD-D050)").toBeGreaterThanOrEqual(12);

    await resizeTo(page, { width: 360, height: 800 });
    const next = page.locator(".nexts button").first();
    await next.evaluate((el) => el.addEventListener("click", () => (el.dataset.pressed = "yes")));
    /** Scrolls until the button is behind the lines, or clear of everything, and says where its middle is then. */
    const scrollTo = (state: "behind" | "clear") =>
      next.evaluate(async (button, want) => {
        const last = document.documentElement.scrollHeight - window.innerHeight;
        for (let y = 0; y <= last; y += 4) {
          window.scrollTo(0, y);
          await new Promise((r) => requestAnimationFrame(r));
          const b = button.getBoundingClientRect();
          const at = { x: b.left + b.width / 2, y: b.top + b.height / 2 };
          if (want === "behind") {
            const lines = Array.from(document.querySelectorAll(".cdock > p"), (p) =>
              p.getBoundingClientRect(),
            );
            if (lines.some((l) => l.top < at.y && at.y < l.bottom && l.left < at.x && at.x < l.right))
              return at;
          } else {
            const edges = [
              [at.x, b.top + 4],
              [at.x, b.bottom - 4],
              [b.left + 8, at.y],
              [b.right - 8, at.y],
            ];
            if (edges.every(([x, h]) => button.contains(document.elementFromPoint(x!, h!)))) return at;
          }
        }
        return null;
      }, state);
    const hidden = await scrollTo("behind");
    expect(hidden, "the button goes behind the lines somewhere").not.toBeNull();
    await page.mouse.click(hidden!.x, hidden!.y);
    await expect(next, "a press on the lines").not.toHaveAttribute("data-pressed", "yes");
    const clear = await scrollTo("clear");
    expect(clear, "the button can be scrolled clear of the box and the bar").not.toBeNull();
    await page.mouse.click(clear!.x, clear!.y);
    await expect(next, "a press on the button").toHaveAttribute("data-pressed", "yes");
    await resizeTo(page, { width: 360, height: 800 });
    await expectNoSeriousAxeIssues(page);

    // A title of one line makes the sheet lower, and leaves room between it and the box's lines (BLD-D050).
    await page.locator(".dpeek-t").evaluate((el) => (el.textContent = "Codes confuse people"));
    const { room, open } = await page.evaluate(() => {
      const dock = document.querySelector(".cdock")!;
      const bottom = dock.getBoundingClientRect().bottom;
      const sheet = document.querySelector(".dsheet")!.getBoundingClientRect().top;
      return {
        room: sheet - bottom,
        open: sheet - bottom + parseFloat(getComputedStyle(dock, "::before").bottom),
      };
    });
    expect(room, "there is room between the lines and a lower sheet").toBeGreaterThan(0);
    expect(open, "none of it shows the conversation").toBeLessThanOrEqual(0);
  });

  test("a long conversation, from a phone to 1,100 px; wider than that only the line's grey changes", async ({
    page,
  }) => {
    await newPerson(page);
    const id = await tell(page);
    const box = page.getByRole("textbox", {
      name: "Add a detail, like how often it happens or what you tried",
    });
    for (const words of DETAILS) {
      await box.fill(words);
      await box.press("Enter");
      await expect(page.locator(".thread").getByText(words)).toBeVisible();
      await built(page, id);
    }
    for (const size of [
      { width: 360, height: 800 },
      { width: 412, height: 915 },
      { width: 640, height: 800 },
      { width: 641, height: 740 },
      { width: 768, height: 1024 },
      { width: 1024, height: 768 },
      { width: 1100, height: 740 },
    ])
      await reads(page, size);
    for (const width of [1101, 1280]) {
      await resizeTo(page, { width, height: 740 });
      const behind = await page.locator(".cdock").evaluate((el) => getComputedStyle(el, "::before").content);
      expect(behind, `${width} px: nothing is put behind the box`).toBe("none");
      await box.focus();
      const { contrast } = await underTheBox(page);
      expect(contrast, `${width} px: the line's contrast`).toBeGreaterThanOrEqual(4.5);
    }
    // With the assistant off (Capture first, DEC-125) the conversation is as wide as the page allows. `ai.all` is one
    // switch for every test that runs now, so the page takes only the layout here.
    await page.locator(".cz").evaluate((el) => el.classList.add("capture"));
    await reads(page, { width: 768, height: 1024 });
    await reads(page, { width: 1100, height: 740 });
  });
});

test.describe("typed words stay when the window crosses a width where the layout changes (BLD-D047)", () => {
  test.beforeEach(() => test.setTimeout(120_000));

  test("S-04B C-DRAFT-PANEL: the title changed by hand", async ({ page }) => {
    await newPerson(page);
    await tell(page);
    await page.getByRole("button", { name: "Change the title", exact: true }).click();
    await staysThrough(page, () => page.getByRole("textbox", { name: "Title", exact: true }), some);
    await axeAtEachWidth(page);
  });

  test("S-04B, flag S1: the answer to a question", async ({ page }, info) => {
    const userId = await personWithFlag(page, "s1", info);
    try {
      await tell(page);
      const name = "How often does it happen, roughly?";
      await expect(page.getByRole("group", { name })).toBeVisible();
      await staysThrough(page, () => page.getByRole("group", { name }).getByRole("textbox", { name }), some);
      await axeAtEachWidth(page);
    } finally {
      await removeFlagRows(userId);
    }
  });

  test("S-05 part 1: the title, what happens and how often", async ({ page }) => {
    await newPerson(page);
    const id = await tell(page);
    await page.goto(`/share/${id}/check`);
    for (const [change, label] of [
      ["Change the title", "Title"],
      ["Change what happens", "What happens"],
      ["Change how often", "How often"],
    ] as const) {
      await resizeTo(page, DESK);
      await page.getByRole("button", { name: change, exact: true }).click();
      const box = () => page.getByRole("textbox", { name: label, exact: true });
      await staysThrough(page, box, some);
      if (label === "Title") await axeAtEachWidth(page);
      await box().press("Escape");
      await expect(box()).toHaveCount(0);
    }
  });

  test("S-05 part 4: the proof link; a desk opens on that part", async ({ page }) => {
    await newPerson(page);
    const id = await tell(page);
    await page.goto(`/share/${id}/check`);
    await page.getByRole("button", { name: /^(?:\d )?Proof\b/ }).click();
    await staysThrough(
      page,
      () => page.getByRole("textbox", { name: /Paste a link, or attach files/ }),
      () => `https://example.com/${uniqueWord()}`,
    );
  });

  test("S-05 part 3 C-SHEET-TEAMUP: the note to the lead, with its sheet", async ({ page }) => {
    const idea = {
      id: "IDEA-2026-001412",
      title: "Rejection SMS codes confuse investors",
      status: "with_review_desk",
      area: "Investor service",
      city: "Hyderabad",
      shared_at: "2026-11-09T10:00:00+05:30",
      lead: { id: "u-ravi", name: "Ravi Nair", first_name: "Ravi", initials: "RN" },
      crew_faces: [],
      crew_count: 1,
      in_their_words: "Investors get a code, not a reason, and then they call us.",
      hue: 1,
    };
    await newPerson(page);
    const id = await tell(page);
    await page.route(`**/api/ideas/${id}/similar`, (route) =>
      route.fulfill({ json: [{ idea, strength: "close", reason: "Close match: same SMS, same calls" }] }),
    );
    await page.route(`**/api/ideas/${idea.id}/team-up`, (route) =>
      route.fulfill({
        json: {
          idea_id: idea.id,
          lead: idea.lead,
          me: null,
          can_team_up: true,
          why_not: null,
          request: null,
          after: null,
        },
      }),
    );
    await page.route(`**/api/ideas/${idea.id}/team-up/draft-note`, (route) =>
      route.fulfill({
        json: {
          note: "I shared an idea close to yours.",
          own_ideas: [],
          idea: { id: idea.id, title: idea.title },
          lead: idea.lead,
          min_chars: 30,
          max_chars: 600,
        },
      }),
    );
    await page.goto(`/share/${id}/check`);
    await page.getByRole("button", { name: /^(?:\d )?Similar ideas\b/ }).click();
    await page.getByRole("button", { name: `Team up on ${idea.title}` }).click();
    const note = () => page.getByRole("dialog", { name: "Team up with Ravi" }).getByRole("textbox");
    await staysThrough(page, note, some);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: `Team up on ${idea.title}` })).toBeFocused();
  });

  test("words typed and not saved go with the page: another draft, a send, signing out (non-negotiable 4)", async ({
    page,
  }) => {
    await newPerson(page);
    const first = await tell(page);
    const second = await tell(page);
    const sorted = await page.request.patch(`/api/drafts/${first}/sorting`, {
      data: {
        affects: ["Investors"],
        kind: "problem",
        area: "Investor service",
        brings: ["saves_time"],
        confirm: true,
      },
    });
    expect(sorted.status(), await sorted.text()).toBe(200);
    const title = () => page.getByRole("textbox", { name: "Title", exact: true });
    const openTitle = () => page.getByRole("button", { name: "Change the title", exact: true }).click();

    const inTitle = some();
    await openTitle();
    await title().fill(inTitle);
    await follow(page, `/share/${first}`);
    await openTitle();
    await gone(page, inTitle, "another draft");
    await follow(page, `/share/${second}`);
    await openTitle();
    await gone(page, inTitle, "the first draft again");

    const link = () => page.getByRole("textbox", { name: /Paste a link, or attach files/ });
    const inLink = `https://example.com/${uniqueWord()}`;
    await follow(page, `/share/${second}/check`);
    await page.getByRole("button", { name: /^(?:\d )?Proof\b/ }).click();
    await link().fill(inLink);
    await follow(page, `/share/${first}/check`);
    await page.getByRole("button", { name: /^(?:\d )?Proof\b/ }).click();
    await expect(link()).toHaveValue("");
    await gone(page, inLink, "another draft's Check it");

    await link().fill(inLink);
    await page.getByRole("button", { name: /^(?:\d )?Send it\b/ }).click();
    await page.getByRole("button", { name: "Submit" }).click();
    await page.waitForURL(/\/ideas\/IDEA-/);
    await gone(page, inLink, "sent");

    await follow(page, `/share/${second}`);
    await openTitle();
    await title().fill(inTitle);
    await openAccountMenu(page);
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL((url) => !url.pathname.startsWith("/share"));
    await gone(page, inTitle, "signed out");
    await newPerson(page);
    await page.goto("/share");
    await expect(page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ })).toBeVisible();
    await gone(page, inTitle, "the next person in this browser");
  });

  test("S-H2B: the reason for declining, on an item that opened by itself", async ({ page, browser }) => {
    const lead = await withCode(await newPerson(page));
    const title = `Synthetic width idea ${uniqueWord()}`;
    const [made] = await sql<{ idea_id: string; id: string }>(
      "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
        "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, " +
        "'Investors call the branch because the rejection SMS gives a code, not a reason.', " +
        "'About 40 calls a day at one branch.', ARRAY['Investors'], 'Investor service', 'Hyderabad', 'problem', " +
        "now(), now() + interval '5 days', now() + interval '3 days') RETURNING idea_id, id",
      [lead, title],
    );
    await sql(
      "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES ($1, $2, 'lead', 'shared')",
      [made!.id, lead],
    );
    await asAnother(browser, async (other) => {
      await withCode(await newPerson(other));
      const res = await other.request.post(`/api/ideas/${made!.idea_id}/team-up`, {
        data: { note: "Synthetic: I take these calls at our branch every day and can bring the call log." },
      });
      expect(res.status(), await res.text()).toBe(201);
    });
    await expect(async () => {
      await page.goto("/inbox");
      await expect(page.getByRole("button", { name: new RegExp(title) }).first()).toBeVisible({
        timeout: 2_000,
      });
    }).toPass({ timeout: 40_000 });
    await page.getByRole("button", { name: "Decline", exact: true }).click();
    await staysThrough(page, () => page.getByRole("textbox", { name: /why, if you like/ }), some);
    await axeAtEachWidth(page);
  });
});
