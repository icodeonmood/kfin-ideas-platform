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
  await expect
    .poll(
      async () =>
        ((await (await page.request.get(`/api/drafts/${id}`)).json()) as { run?: { state: string } | null })
          .run?.state ?? "none",
      { timeout: 40_000 },
    )
    .not.toBe("running");
  return id;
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

async function between(page: Page, { width, side }: { width: number; side: "auto" | "open" }) {
  await page.evaluate((fold) => document.documentElement.setAttribute("data-fold", fold), side);
  await resizeTo(page, { width, height: 740 });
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
  // The side bar opens and folds at once, so a width is settled as soon as it is drawn.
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
