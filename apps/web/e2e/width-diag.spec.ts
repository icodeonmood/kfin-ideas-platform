import { expect, test, type Browser, type Locator, type Page } from "@playwright/test";

import { PERSONAS, setSwitch, signIn } from "./helpers";
import { uniqueWord } from "./unique-word";
import { personWithFlag, removeFlagRows, sql } from "./variants-lib";
import { answer, openAsSharer, openPicker, PLUS } from "./wd-attach";
import { DRAFT, MATCHES, serveDraft } from "./wd-check";
import { REF, serveIdea } from "./wd-edit";
import { answerTeamUp, IDEA as TU_IDEA, TITLE as TU_TITLE } from "./wd-teamup";

/**
 * BLD-D046 (throwaway, never lands; lane E's ask of 4 Dec): are words someone has typed still there when the page
 * crosses a width where its layout swaps (640, 720 or 759 px), and when it comes back? Every box is typed in, the
 * width changes, the page is read, the width changes back, the page is read again. Synthetic words and people only.
 */
type Size = { width: number; height: number };
type Cross = { name: string; from: Size; to: Size };
const DESK = { width: 1280, height: 720 };
const PHONE = { width: 390, height: 844 };
const CROSSES: Cross[] = [
  { name: "window narrowed, 1280 to 600", from: DESK, to: { width: 600, height: 720 } },
  { name: "zoom to 200%, 1280 to 640", from: DESK, to: { width: 640, height: 360 } },
  { name: "phone turned, 390 to 844", from: PHONE, to: { width: 844, height: 390 } },
];
const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

type Box = {
  screen: string;
  box: string;
  /** Opens the box, ready to type in. `narrow`: the page is at phone width. */
  open(page: Page, narrow: boolean, browser: Browser): Promise<Locator>;
  /** Only these crossings ("desk" or "phone" as the start). */
  only?: "desk" | "phone";
  link?: boolean;
};

/** A new synthetic person, signed in, with a contributor code. */
async function newPerson(page: Page): Promise<string> {
  const id = `SYN-WD${Math.random().toString(36).slice(2, 8).toUpperCase()}${Date.now().toString(36).toUpperCase()}`;
  const email = `${id.toLowerCase()}@kfintech.example`;
  await signIn(page, id, { employeeId: id, email, name: "Synthetic Width" });
  return codeOf(email);
}
async function codeOf(email: string): Promise<string> {
  const [u] = await sql<{ id: string }>("SELECT id FROM users WHERE lower(email) = lower($1)", [email]);
  await sql(
    "INSERT INTO contributor_map (contributor_code, user_id) VALUES ('CTR-' || substr(md5(random()::text), 1, 6), $1) " +
      "ON CONFLICT (user_id) DO NOTHING",
    [u!.id],
  );
  const [m] = await sql<{ contributor_code: string }>(
    "SELECT contributor_code FROM contributor_map WHERE user_id = $1",
    [u!.id],
  );
  return m!.contributor_code;
}
async function sharedIdea(code: string, title: string): Promise<string> {
  const [r] = await sql<{ idea_id: string; id: string }>(
    "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
      "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, " +
      "'Investors call the branch because the rejection SMS gives a code, not a reason.', " +
      "'About 40 calls a day at one branch.', ARRAY['Investors'], 'Investor service', 'Hyderabad', 'problem', " +
      "now(), now() + interval '5 days', now() + interval '3 days') RETURNING idea_id, id",
    [code, title],
  );
  await sql(
    "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES ($1, $2, 'lead', 'shared')",
    [r!.id, code],
  );
  return r!.idea_id;
}
async function as<T>(browser: Browser, go: (p: Page) => Promise<T>): Promise<T> {
  const ctx = await browser.newContext();
  try {
    return await go(await ctx.newPage());
  } finally {
    await ctx.close();
  }
}

/** Tell it's conversation with one message told and its draft built (or kept, with the assistant off). */
async function told(page: Page, narrow: boolean) {
  await newPerson(page);
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await page.waitForTimeout(1_800); // saved, and the box's own button is ready
  await page.getByRole("button", { name: "Start my draft" }).click();
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  const id = new URL(page.url()).pathname.split("/").pop()!;
  await expect
    .poll(
      async () => {
        const d = (await (await page.request.get(`/api/drafts/${id}`)).json()) as { run?: { state: string } | null };
        return d.run?.state ?? "none";
      },
      { timeout: 40_000 },
    )
    .not.toBe("running");
  await expect(page.getByText(WORDS).first()).toBeVisible();
  await page.waitForTimeout(700);
  if (narrow) return;
}
const more = (page: Page) => page.locator(".cdock textarea").first();
const sheetOpen = async (page: Page, narrow: boolean) => {
  if (narrow) await page.locator(".dpeek").click();
};
const inPanel = async (page: Page, narrow: boolean, change: RegExp, name: string) => {
  await told(page, narrow);
  await sheetOpen(page, narrow);
  const panel = page.locator(".canvas, .dsheet");
  await panel.getByRole("button", { name: change }).click({ timeout: 8_000 });
  return panel.getByRole("textbox", { name });
};

async function checkIt(page: Page, narrow: boolean, part?: string) {
  await signIn(page, PERSONAS.contributor);
  await serveDraft(page);
  await answerTeamUp(page);
  await page.goto(`/share/${DRAFT}/check`);
  await expect(
    page.getByRole("heading", { level: 1, name: narrow ? "Check it, then send it" : "Is this how you’d put it?" }),
  ).toBeVisible();
  if (part && !narrow) await page.getByRole("button", { name: new RegExp(`^(?:\\d )?${part}\\b`) }).click();
}
async function editPage(page: Page) {
  await signIn(page, PERSONAS.contributor);
  await serveIdea(page);
  await page.goto(`/ideas/${REF}/edit`);
  await expect(page.getByRole("heading", { level: 1, name: "Edit your problem" })).toBeVisible();
}
async function deskIdea(page: Page, browser: Browser): Promise<void> {
  const id = await as(browser, async (p) =>
    sharedIdea(await newPerson(p), `Synthetic width idea ${uniqueWord()}`),
  );
  await signIn(page, PERSONAS.reviewer);
  await page.goto(`/desk/ideas/${id}`);
  await expect(page.getByRole("heading", { name: "Review this idea" })).toBeVisible();
}
async function teamUpRequest(page: Page, narrow: boolean, browser: Browser, press: boolean) {
  const title = `Synthetic width idea ${uniqueWord()}`;
  const id = await sharedIdea(await newPerson(page), title);
  await as(browser, async (p) => {
    await newPerson(p);
    const res = await p.request.post(`/api/ideas/${id}/team-up`, {
      data: { note: "Synthetic: I take these calls at our branch every day and can bring the call log." },
    });
    expect(res.status(), await res.text()).toBe(201);
  });
  const row = page.getByRole("button", { name: new RegExp(title) }).first();
  await expect(async () => {
    await page.goto("/inbox");
    await expect(row).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 40_000 });
  if (press || narrow) await row.click();
  await page.getByRole("button", { name: "Decline", exact: true }).click();
  return page.getByRole("textbox", { name: /why, if you like/ });
}

const TELL: Box[] = [
  {
    screen: "Tell it, first words",
    box: "main box",
    open: async (page) => {
      await newPerson(page);
      await page.goto("/share?new=1");
      return page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
    },
  },
  {
    screen: "Tell it, the draft",
    box: "main box",
    open: async (page, narrow) => {
      await told(page, narrow);
      return more(page);
    },
  },
  {
    screen: "Tell it, the draft",
    box: "Edit on a sent message",
    open: async (page, narrow) => {
      await told(page, narrow);
      await page.getByRole("button", { name: "Edit", exact: true }).first().click();
      return page.getByRole("textbox", { name: "Edit", exact: true });
    },
  },
  {
    screen: "Tell it, the draft",
    box: "the title, changed by hand",
    open: (page, narrow) => inPanel(page, narrow, /^Change the title$/, "Title"),
  },
  {
    screen: "Tell it, the draft",
    box: "Who it affects, changed by hand",
    open: (page, narrow) => inPanel(page, narrow, /^Change Who it affects$/, "Who it affects"),
  },
  {
    screen: "Tell it, the draft",
    box: "Area, changed by hand",
    open: (page, narrow) => inPanel(page, narrow, /^Change Area$/, "Area"),
  },
  {
    screen: "Tell it, the draft",
    box: "How often, changed by hand",
    open: (page, narrow) => inPanel(page, narrow, /^Change How often$/, "How often"),
  },
];

const REST: Box[] = [
  {
    screen: "Home",
    box: "main box",
    open: async (page) => {
      await newPerson(page);
      await page.goto("/home");
      return page.locator("main textarea").first();
    },
  },
  {
    screen: "Tell it, first words",
    box: "the link box under the +",
    link: true,
    open: async (page) => {
      await newPerson(page);
      await page.goto("/share?new=1");
      await page.getByRole("button", { name: PLUS }).first().click();
      return page.getByRole("textbox", { name: "Or paste a link to a page, file or idea" });
    },
  },
  {
    screen: "Check it",
    box: "title",
    open: async (page, narrow) => {
      await checkIt(page, narrow);
      await page.getByRole("button", { name: "Change the title" }).click();
      return page.getByRole("textbox", { name: "Title" });
    },
  },
  {
    screen: "Check it",
    box: "how often",
    open: async (page, narrow) => {
      await checkIt(page, narrow);
      await page.getByRole("button", { name: "Change how often" }).click();
      return page.getByRole("textbox", { name: "How often" });
    },
  },
  {
    screen: "Check it",
    box: "what happens",
    open: async (page, narrow) => {
      await checkIt(page, narrow);
      await page.getByRole("button", { name: "Change what happens" }).click();
      return page.getByRole("textbox", { name: "What happens" });
    },
  },
  {
    screen: "Check it",
    box: "My fix (the sheet)",
    open: async (page, narrow) => {
      await checkIt(page, narrow, "Your fix");
      await page.getByRole("button", { name: "Add your fix" }).click();
      return page.getByRole("dialog", { name: "Your fix" }).getByRole("textbox", { name: "How would you solve it?" });
    },
  },
  {
    screen: "Check it",
    box: "who would help",
    open: async (page, narrow) => {
      await checkIt(page, narrow, "Who would help");
      return page.getByRole("textbox", { name: /^Who would help, in your own words/ });
    },
  },
  {
    screen: "Check it",
    box: "proof link",
    link: true,
    open: async (page, narrow) => {
      await checkIt(page, narrow, "Proof");
      return page.getByRole("textbox", { name: /Paste a link, or attach files/ });
    },
  },
  {
    screen: "Check it",
    box: "note to the lead (team-up sheet)",
    open: async (page, narrow) => {
      await checkIt(page, narrow, "Similar ideas");
      await page.getByRole("button", { name: `Team up on ${MATCHES[0]!.idea.title}` }).click();
      return page.getByRole("dialog", { name: /^Team up with/ }).getByRole("textbox");
    },
  },
  {
    screen: "Edit after sharing",
    box: "title",
    open: async (page, narrow) => {
      await editPage(page);
      await page.getByRole("button", { name: narrow ? "Change title" : "Change the title" }).click();
      return page.getByRole("textbox", { name: "Title" });
    },
  },
  {
    screen: "Edit after sharing",
    box: "what happens",
    open: async (page) => {
      await editPage(page);
      await page.getByRole("button", { name: "Change what happens" }).click();
      return page.getByRole("textbox", { name: "What happens" });
    },
  },
  {
    screen: "Edit after sharing",
    box: "My fix (the sheet)",
    open: async (page) => {
      await editPage(page);
      await page.getByRole("button", { name: "Add your fix" }).click();
      return page.getByRole("dialog", { name: "Your fix" }).getByRole("textbox", { name: "How would you solve it?" });
    },
  },
  {
    screen: "Edit after sharing",
    box: "proof link",
    link: true,
    open: async (page) => {
      await editPage(page);
      return page.getByRole("textbox", { name: /paste a link/i });
    },
  },
  {
    screen: "Review desk, an idea",
    box: "question to the sharer",
    open: async (page, _narrow, browser) => {
      await deskIdea(page, browser);
      const ask = page.getByRole("button", { name: /^Ask .* first/ });
      if ((await ask.getAttribute("aria-expanded")) === "false") await ask.click();
      return page.getByRole("textbox", { name: /What would you like to ask/ });
    },
  },
  {
    screen: "Review desk, an idea",
    box: "decision reason",
    open: async (page, _narrow, browser) => {
      await deskIdea(page, browser);
      await page.getByRole("button", { name: "Decide on this idea" }).click();
      await page.getByRole("radio", { name: /^Pick/ }).check();
      return page.getByRole("textbox", { name: "Why are you picking it?" });
    },
  },
  {
    screen: "Answer the review desk",
    box: "answer to question 1",
    open: async (page, _narrow, browser) => {
      const id = await sharedIdea(await newPerson(page), `Synthetic width idea ${uniqueWord()}`);
      await as(browser, async (p) => {
        await signIn(p, PERSONAS.reviewer);
        const res = await p.request.post(`/api/desk/ideas/${id}/question-sets`, {
          data: {
            questions: [{ part: "often", text: "Is it 40 calls a day at one branch, or across Hyderabad?" }],
            time_to_answer: "3d",
          },
        });
        expect(res.status(), await res.text()).toBe(201);
      });
      await page.goto(`/ideas/${id}/answer`);
      return page.getByRole("textbox", { name: "Your answer to question 1" });
    },
  },
  {
    screen: "Conversation",
    box: "message",
    open: async (page) => {
      await signIn(page, PERSONAS.contributor);
      await answer(page);
      await openAsSharer(page);
      return page.getByRole("textbox", { name: "Message the review desk" });
    },
  },
  {
    screen: "Conversation",
    box: "the link box under the +",
    link: true,
    open: async (page) => {
      await signIn(page, PERSONAS.contributor);
      await answer(page);
      await openAsSharer(page);
      const picker = await openPicker(page);
      return picker.getByRole("textbox", { name: "Or paste a link to a page, file or idea" });
    },
  },
  {
    screen: "Team-up sheet (on its own page)",
    box: "note to the lead",
    open: async (page) => {
      await signIn(page, PERSONAS.contributor);
      await answerTeamUp(page);
      await page.goto("/kit/team-up");
      await page.getByRole("button", { name: `Team up on ${TU_TITLE}` }).click();
      expect(TU_IDEA).toBeTruthy();
      return page.getByRole("dialog", { name: "Team up with Ravi" }).getByRole("textbox", { name: "Your note to Ravi" });
    },
  },
  {
    screen: "Inbox, a team-up request the person pressed",
    box: "reason for declining",
    open: (page, narrow, browser) => teamUpRequest(page, narrow, browser, true),
  },
  {
    screen: "Inbox, a team-up request open by itself",
    box: "reason for declining",
    only: "desk",
    open: (page, narrow, browser) => teamUpRequest(page, narrow, browser, false),
  },
];

/** The S1 question card (at 0% on the live side), for lane C's BLD-C266. */
let flagged: string | null = null;
const S1: Box[] = [
  {
    screen: "Tell it, the S1 question card",
    box: "answer to question 1",
    open: async (page) => {
      flagged = await personWithFlag(page, "s1", test.info());
      await page.goto("/share?new=1");
      const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
      await box.fill(WORDS);
      await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
      await box.press("Enter");
      await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
      const name = "How often does it happen, roughly?";
      const card = page.getByRole("group", { name });
      await expect(card).toBeVisible();
      await page.waitForTimeout(1_000);
      return card.getByRole("textbox", { name });
    },
  },
];

/** Where the typed words are now: in a box on screen, in a box that is folded away, shown as saved text, or nowhere. */
function look(page: Page, text: string) {
  return page.evaluate((words) => {
    const all = [...document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea")];
    const held = all.filter((el) => el.value === words);
    const where = held.length
      ? held.some((el) => el.checkVisibility())
        ? "kept"
        : "kept, folded away"
      : document.body.innerText.includes(words)
        ? "shown as text"
        : "LOST";
    const texts = all.filter(
      (el) => el.checkVisibility() && (el.tagName === "TEXTAREA" || ["text", "url", "search", ""].includes(el.type)),
    );
    return { where, boxes: texts.map((el) => el.value.slice(0, 40)) };
  }, text);
}

function cases(boxes: Box[], assistant: string) {
  for (const b of boxes)
    for (const c of CROSSES) {
      const narrow = c.from.width <= 640;
      if (b.only && b.only !== (narrow ? "phone" : "desk")) continue;
      test(`WIDTH ${assistant}: ${b.screen}, ${b.box}: ${c.name}`, async ({ page, browser }, info) => {
        test.setTimeout(120_000);
        await page.setViewportSize(c.from);
        const row = { assistant, screen: b.screen, box: b.box, cross: c.name, i: info.repeatEachIndex };
        let box: Locator;
        try {
          box = await b.open(page, narrow, browser);
          await expect(box).toBeVisible();
        } catch (err) {
          console.log(`WD ${JSON.stringify({ ...row, error: String(err).split("\n")[0]!.slice(0, 160) })}`);
          throw err;
        }
        await page.waitForTimeout(400);
        const text = b.link ? `https://example.com/${uniqueWord()}` : `Synthetic words kept or lost ${uniqueWord()}`;
        const sent: string[] = [];
        page.on("request", (r) => {
          if (r.method() !== "GET" && (r.postData() ?? "").includes(text))
            sent.push(`${r.method()} ${new URL(r.url()).pathname.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, "…")}`);
        });
        await box.fill(text);
        await page.waitForTimeout(100);
        const before = await look(page, text);
        await page.setViewportSize(c.to);
        await page.waitForTimeout(900);
        const there = await look(page, text);
        await page.setViewportSize(c.from);
        await page.waitForTimeout(900);
        const back = await look(page, text);
        console.log(
          `WD ${JSON.stringify({
            ...row,
            before: before.where,
            there: there.where,
            back: back.where,
            sent: [...new Set(sent)],
            boxesThere: there.boxes,
            boxesBack: back.boxes,
          })}`,
        );
      });
    }
}

if (process.env.WIDTH_AI === "off") {
  test.describe("assistant off", () => {
    test.beforeAll(async ({ browser }) => {
      await setSwitch(browser, "ai.all", "off");
      await new Promise((r) => setTimeout(r, 11_000)); // the worker reads switches through a 10-second cache
    });
    cases(TELL, "assistant off");
  });
} else {
  test.describe("assistant on", () => {
    cases(TELL, "assistant on");
    cases(REST, "assistant on");
  });
  test.describe("S1 on", () => {
    test.afterEach(async () => {
      await removeFlagRows(flagged);
      flagged = null;
    });
    cases(S1, "assistant on, S1 on");
  });
}
