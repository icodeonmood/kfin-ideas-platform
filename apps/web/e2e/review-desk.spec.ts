/**
 * The review side in the browser (J-REVIEW, J-COMMITTEE, J-TRACK answer): V-ACC.review, V-ACC.committee and the
 * sharer's Answer screen. Ideas are written straight into this run's database for the seeded sharer, because the
 * share journey is another lane's; everything after that goes through the screens. Synthetic data only.
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { Client } from "pg";

import {
  expectNoSeriousAxeIssues,
  expectNoSidewaysScroll,
  navLabels,
  PERSONAS,
  PHONE_TABS,
  settleMotion,
  signIn,
} from "./helpers";
import { esc } from "./club";
import { expectHeld, expectNoGlideRunning, firstFramePresses, glidingRow, slowGlides } from "./glide";
import { carrying, storageCarries, storageNames, watchRequestUrls } from "./search-words";
import { uniqueWord } from "./unique-word";

const DATABASE_URL =
  process.env.E2E_DATABASE_URL || "postgres://ideas:ideas@localhost:5432/ideas?sslmode=disable";
const REASON = "A clear problem, a real number and a simple fix for the branch team.";
/** Core committee personas no other spec signs in as, one per project since both run at once: each holds the
 * committee role for this spec only. */
const COMMITTEE_MEMBER: Record<string, string> = { desktop: "SYN-00010", "phone-360": "SYN-00009" };
const NOTE = "The SMS vendor changes in March; this goes with that work, not before.";

async function db<T>(fn: (c: Client) => Promise<T>): Promise<T> {
  const c = new Client({ connectionString: DATABASE_URL });
  await c.connect();
  try {
    return await fn(c);
  } finally {
    await c.end();
  }
}

/** Sign a persona in and return their user id and contributor code (one is made if they have none yet). */
async function person(
  browser: Browser,
  persona: string,
  claims?: Record<string, string>,
): Promise<{ page: Page; id: string; code: string }> {
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  await signIn(page, persona, claims);
  const me = (await (await page.request.get("/api/me")).json()) as { email: string };
  const { id, code } = await db(async (c) => {
    const u = await c.query<{ id: string }>("SELECT id FROM users WHERE email = $1", [me.email]);
    const userId = u.rows[0]!.id;
    await c.query(
      "INSERT INTO contributor_map (contributor_code, user_id) VALUES ('CTR-' || substr(md5(random()::text), 1, 6), $1) " +
        "ON CONFLICT (user_id) DO NOTHING",
      [userId],
    );
    const m = await c.query<{ contributor_code: string }>(
      "SELECT contributor_code FROM contributor_map WHERE user_id = $1",
      [userId],
    );
    return { id: userId, code: m.rows[0]!.contributor_code };
  });
  return { page, id, code };
}

/** A shared idea on the desk for `code`, with its sharer as crew lead. */
async function sharedIdea(
  code: string,
  title: string,
  summary = "Investors call the branch because the rejection SMS gives a code, not a reason.",
): Promise<string> {
  return db(async (c) => {
    const r = await c.query<{ idea_id: string; id: string }>(
      "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
        "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, $3, " +
        "'About 40 calls a day at one branch.', ARRAY['Investors'], 'Investor service', 'Hyderabad', 'problem', " +
        "now(), now() + interval '5 days', now() + interval '3 days') RETURNING idea_id, id",
      [code, title, summary],
    );
    await c.query(
      "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES ($1, $2, 'lead', 'shared')",
      [r.rows[0]!.id, code],
    );
    return r.rows[0]!.idea_id;
  });
}

test("V-ACC.review/1, /4–6, /9 and V-ACC.committee/1–2, /4: from the desk to a decision to the committee", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `Rejection SMS codes need plain words (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(sharer.code, title);
  const r = reviewer.page;

  // S-R1: the idea is on the desk under To review
  await r.goto("/desk?tab=to_review");
  await expect(r.getByRole("heading", { level: 1, name: "Review desk" })).toBeVisible();
  await expect(r.getByRole("link", { name: title, exact: true })).toBeVisible();
  await expectNoSeriousAxeIssues(r);
  await expectNoSidewaysScroll(r);

  // S-R2, V-ACC.review/1: the panel opens on Review this idea with one button; Ask is folded away
  await r.getByRole("link", { name: title, exact: true }).click();
  await r.waitForURL(new RegExp(`/desk/ideas/${ideaId}$`));
  await expect(r.getByRole("heading", { name: "Review this idea" })).toBeVisible();
  await expect(r.getByRole("button", { name: "Decide on this idea" })).toBeVisible();
  await expect(r.getByRole("button", { name: /Ask .* first/ })).toHaveAttribute("aria-expanded", "false");
  await expectNoSeriousAxeIssues(r);

  // V-ACC.review/6: Ask about this queues that part's suggestion and changes the bar
  const howOften = r.getByRole("region", { name: "How often" });
  await howOften.getByRole("button", { name: "Ask about this, How often" }).click();
  await expect(howOften.getByRole("button", { name: "Asking, How often" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(r.getByRole("button", { name: /^Ask .* first/ })).toContainText("1 question ready");
  await expect(r.getByRole("button", { name: /Send 1 question to / })).toBeVisible();
  await expect(r.getByRole("button", { name: "Decide without asking" })).toBeVisible();

  // V-ACC.review/5 and /9: Back returns; nothing is sent without a choice and a reason of a line
  await r.getByRole("button", { name: "Decide without asking" }).click();
  await expect(r.getByRole("heading", { name: "Decide on this idea" })).toBeVisible();
  await r.getByRole("button", { name: /Send decision to / }).click();
  await expect(r.getByText("Choose Pick, Not now or Not picked first.")).toBeVisible();
  await expect(r.getByRole("radio", { name: /^Pick/ })).toBeFocused(); // V-FIELDS/3
  await r.getByRole("radio", { name: /^Pick/ }).check();
  await r.getByRole("textbox", { name: "Why are you picking it?" }).fill("Too short");
  await r.getByRole("button", { name: /Send decision to / }).click();
  await expect(r.getByText(/a reason of at least a line, 30 characters or more/)).toBeVisible();
  await expect(r.getByRole("textbox", { name: "Why are you picking it?" })).toBeFocused();

  // L-DECIDE.rules/4 (BLD-B236): a word the product never says warns once, with a plainer way; nothing is sent
  const reason = r.getByRole("textbox", { name: "Why are you picking it?" });
  await reason.fill(`${REASON} It is a duplicate of nothing else we run.`);
  await r.getByRole("button", { name: /Send decision to / }).click();
  await expect(r.getByText(/The product never says “duplicate”/)).toBeVisible();
  await expect(r.getByRole("button", { name: "Send anyway" })).toBeVisible();

  // V-ACC.review/4: Pick with a reason; the sharer has it at once; a 30-day window is open
  await reason.fill(REASON);
  await expect(r.getByRole("button", { name: "Send anyway" })).toHaveCount(0);
  await r.getByRole("button", { name: /Send decision to / }).click();
  await expect(r.getByRole("heading", { name: /Decision sent to / })).toBeVisible();
  await expect(r.getByText(/^Today, .*has it now\.$/)).toBeVisible();
  await expect(r.getByText("Open, 30 days left")).toBeVisible();
  await expect(r.getByText(/^Open until .* When the window closes, the decision stands\.$/)).toBeVisible();
  await expectNoSeriousAxeIssues(r);
  // S-R1, Desk.md: Decided this week lists it, with "Open: {title}"
  await r.goto("/desk?tab=decided");
  await expect(r.getByRole("link", { name: `Open: ${title}` })).toHaveAttribute(
    "href",
    `/desk/ideas/${ideaId}`,
  );
  const sharerSees = (await (await sharer.page.request.get(`/api/ideas/${ideaId}/decision`)).json()) as {
    decision: { label: string; reason: string };
  };
  expect(sharerSees.decision).toMatchObject({ label: "Picked", reason: REASON });

  // S-R4, V-ACC.committee/1, /2, /4: listed with the reason; extend; reverse, final. The committee role is granted for
  // this spec and taken back after it (grants are read on every request).
  const member = await person(browser, COMMITTEE_MEMBER[testInfo.project.name] ?? "SYN-00010");
  await db((c) =>
    c.query(
      "INSERT INTO role_grants (user_id, role) SELECT $1, 'committee' WHERE NOT EXISTS (" +
        "SELECT 1 FROM role_grants WHERE user_id = $1 AND role = 'committee')",
      [member.id],
    ),
  );
  try {
    const m = member.page;
    await m.goto("/committee");
    await expect(m.getByRole("heading", { level: 1, name: "Ones Committee" })).toBeVisible();
    const row = m.getByRole("rowgroup").filter({ hasText: title });
    await expect(row.getByText(REASON)).toBeVisible();
    await expect(row.getByText("30 days left")).toBeVisible();
    await expectNoSeriousAxeIssues(m);
    await row.getByRole("button", { name: `Review the decision on ${title}` }).click();
    await row.getByRole("button", { name: /^Extend to / }).click();
    await expect(row.getByText(/Extended once/)).toBeVisible();
    await row.getByRole("button", { name: "Reverse the decision" }).click();
    const form = m.getByRole("dialog", { name: "Reverse the decision" });
    await expect(form).toBeVisible();
    await expectNoSeriousAxeIssues(m);
    await form.getByRole("radio", { name: /^Not picked/ }).check();
    await form
      .getByRole("textbox", {
        name: /^Your note to .*: why the committee is changing it, in words .* will understand$/,
      })
      .fill(NOTE);
    const sent = m.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/reverse"));
    await form.getByRole("button", { name: /Reverse and tell / }).click();
    const reply = await sent;
    expect(reply.status(), `reverse: ${await reply.text()}`).toBe(200);
    // the reversal is sent and the window tab reloaded without the row before moving to Reversed (S-R4.rules/3)
    await expect(form).toBeHidden();
    const listed = await m.request.get("/api/committee?tab=reversed&sort=closing");
    expect(listed.status(), "the committee's Reversed list").toBe(200);
    expect(JSON.stringify(await listed.json()), "the server lists it under Reversed").toContain(title);
    await expect(m.getByRole("rowgroup").filter({ hasText: title })).toHaveCount(0);
    await m.getByRole("tab", { name: /Reversed/ }).click();
    const reversed = m.getByRole("row", { name: new RegExp(title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) });
    await expect(reversed).toContainText(/Now: Not picked by .+, \w+day \d{1,2} \w+/);
    await expect(reversed).toContainText(/Reversed \w+day \d{1,2} \w+\. Final\. .+ has the note\./);
    await expect(reversed.getByRole("button", { name: `See it, the decision on ${title}` })).toBeVisible();
    const after = (await (await sharer.page.request.get(`/api/ideas/${ideaId}/decision`)).json()) as {
      reversal: { to: string; note: string };
    };
    expect(after.reversal).toMatchObject({ to: "not_picked", note: NOTE });
  } finally {
    await db((c) =>
      c.query("DELETE FROM role_grants WHERE user_id = $1 AND role = 'committee'", [member.id]),
    );
  }
});

test("S-R3: the sharer answers the desk's questions one at a time and sends (V-ACC.review/7–8)", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `Courier slips are signed twice (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(sharer.code, title);

  // V-ACC.review/7: the reviewer sends two questions with 3 days
  const sent = await reviewer.page.request.post(`/api/desk/ideas/${ideaId}/question-sets`, {
    data: {
      questions: [
        { part: "often", text: "Is it 40 calls a day at one branch, or across Hyderabad?" },
        { part: "evidence", text: "Can you add a screenshot of the SMS, with the folio hidden?" },
      ],
      time_to_answer: "3d",
    },
  });
  expect(sent.status()).toBe(201);
  await reviewer.page.goto("/desk?tab=waiting");
  const deskRow = reviewer.page.getByRole("row").filter({ hasText: title });
  await expect(deskRow.getByText(/0 of 2 answered|Not seen yet/)).toBeVisible();
  await expect(deskRow.getByText(/to answer$/)).toBeVisible();
  // S-R1.layout/4, S-R2.panel/3, C-PILL.rules/3: the desk row's clock and the waiting panel's are the board's
  // countdown (Desk .due, a clock in place of the dot)
  await expect(deskRow.locator(".due")).toHaveText(/to answer$/);
  await reviewer.page.goto(`/desk/ideas/${ideaId}`);
  await expect(reviewer.page.locator(".ri-clock .due")).toHaveText(/to answer$/);

  // J-TRACK/3 C-QCARD.places S-H5: the questions reach the sharer's Inbox as the card, under the reader's own
  // header, and the button in the reader's foot opens the Answer screen
  const s = sharer.page;
  await s.goto("/inbox?tab=needs_you");
  await s.getByRole("button", { name: `asked you 2 questions, ${title}` }).click();
  const reader = s.locator(".ibx-read");
  await expect(reader.locator(".qcard-inbox")).toBeVisible();
  await expect(reader.getByText("Is it 40 calls a day at one branch, or across Hyderabad?")).toBeVisible();
  await expect(reader.getByText(/^Answer by .+\.$/)).toHaveCount(1);
  await expect(reader.getByRole("link", { name: "Open the conversation" })).toHaveAttribute(
    "href",
    `/ideas/${ideaId}/conversation`,
  );
  await expectNoSeriousAxeIssues(s);
  await reader.getByRole("link", { name: "Answer the questions" }).click();

  // S-R3: one question at a time, skip, check and send
  await expect(s).toHaveURL(new RegExp(`/ideas/${ideaId}/answer$`));
  await expect(s.getByRole("heading", { name: "Answer the review desk" })).toBeVisible();
  // S-R3.layout/1, C-PILL.rules/3: the review bar's clock is the Answer board's countdown
  await expect(s.locator(".ans-due .due")).toHaveText(/left to answer$/);
  await expect(s.getByRole("button", { name: "Question 1, not answered yet" })).toBeVisible();
  await expectNoSeriousAxeIssues(s);
  await expectNoSidewaysScroll(s);
  // B3: the first save is dropped; the screen says so, tries again on its own, and the message clears once saved
  let dropped = false;
  await s.route("**/api/questions/*/answer", (route) => {
    if (dropped) return route.fallback();
    dropped = true;
    return route.abort();
  });
  await s.getByRole("textbox", { name: "Your answer to question 1" }).fill("Our Hyderabad branch alone.");
  await expect(s.getByText("Couldn’t save that. Try again.")).toBeVisible();
  await expect(s.getByText(/· Saved$/)).toBeVisible({ timeout: 15_000 });
  await expect(s.getByText("Couldn’t save that. Try again.")).toHaveCount(0);
  await s.unroute("**/api/questions/*/answer");
  await s.getByRole("button", { name: "Next" }).click();
  await expect(s.getByRole("button", { name: "Question 1, answered" })).toBeVisible();
  await s.getByRole("button", { name: "Skip for now" }).click();
  await expect(s.getByRole("heading", { name: "Check your answers" })).toBeVisible();
  await expect(s.getByText("Not answered. It stays open until the deadline.")).toBeVisible();
  await expect(s.getByRole("button", { name: "Change your answer to question 1" })).toBeVisible();
  await s.getByRole("button", { name: /Send 1 answer to / }).click();
  await expect(s.getByRole("heading", { name: "Your answers are with the review desk" })).toBeVisible();
  // The Sent list is the server's own copy of each answer (B3)
  await expect(s.getByText("Our Hyderabad branch alone.", { exact: true })).toBeVisible();
  await expect(s.getByText(/^Sent to .+, \d{1,2}(?::\d{2})? (?:am|pm)$/)).toBeVisible();
  await expect(s.getByRole("link", { name: "See your idea" })).toHaveAttribute("href", `/ideas/${ideaId}`);
  await expectNoSeriousAxeIssues(s);
  await expectNoSidewaysScroll(s);

  // V-ACC.review/8: the answer is under its part on the reviewer's page
  await reviewer.page.goto(`/desk/ideas/${ideaId}`);
  await expect(reviewer.page.getByText("Our Hyderabad branch alone.")).toBeVisible();
});

test('S-R3, C-FILE.row, L-QUESTIONS.answer, BLD-B275: a file-only answer through the "+" is checked, listed and sent', async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const NAME = "branch-call-log.md"; // a small synthetic text file (.md: .txt is not an allowed type)
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `Rejection SMS gives a code only (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(sharer.code, title);
  const sent = await reviewer.page.request.post(`/api/desk/ideas/${ideaId}/question-sets`, {
    data: {
      questions: [{ part: "evidence", text: "Can you add the branch call log for last week?" }],
      time_to_answer: "3d",
    },
  });
  expect(sent.status()).toBe(201);

  const s = sharer.page;
  await s.goto(`/ideas/${ideaId}/answer`);
  // C-PROMPT.anatomy/2, DEC-124: the "+" in the box's tool row, with the Answer board's name and tooltip (it opens
  // files only, BLD-B275)
  const plus = s.getByRole("button", { name: "Attach files to this answer" });
  await expect(plus).toBeVisible();
  await expect(plus).toHaveAttribute("title", "Attach files");
  await expect(s.getByRole("button", { name: "Skip for now" })).toBeVisible();
  // The upload makes the answer's row first (an empty save), then carries its id and never `for` (BLD-B274). The
  // browser does not hand the test a multipart body with a file in it, so the form's fields are pinned by the unit
  // test (`answerUploadForm`) and the stored row by the query at the end (the answer's id, purpose "idea")
  const upload = s.waitForRequest((r) => r.url().endsWith("/api/files") && r.method() === "POST");
  const chooser = s.waitForEvent("filechooser");
  await plus.click();
  await (
    await chooser
  ).setFiles({ name: NAME, mimeType: "text/markdown", buffer: Buffer.from("The call log for week 47.") });
  expect((await upload).headers()["content-type"] ?? "").toContain("multipart/form-data");
  await expect(plus).toBeFocused(); // focus stays on the "+" after picking
  // C-FILE.row: the row, named by its file, reaches Checked as the screen asks again
  const row = s.getByRole("list", { name: "Your files" }).getByRole("listitem").filter({ hasText: NAME });
  await expect(row.getByText("Checked", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(row.getByRole("button", { name: `Remove ${NAME}` })).toBeVisible();
  // A file and no words is answered (the worker's _has_content)
  await expect(s.getByRole("button", { name: "Question 1, answered" })).toBeVisible();
  await expectNoSeriousAxeIssues(s);
  await s.getByRole("button", { name: "Next" }).click();
  await expect(s.getByRole("heading", { name: "Check your answers" })).toBeVisible();
  await expect(s.getByText("One file attached.", { exact: true })).toBeVisible();
  await s.getByRole("button", { name: /Send 1 answer to / }).click();
  await expect(s.getByRole("heading", { name: "Your answers are with the review desk" })).toBeVisible();
  await expect(s.getByText("One file attached.", { exact: true })).toBeVisible();
  const held = await db((c) =>
    c.query<{ purpose: string; sent: boolean }>(
      "SELECT a.purpose, an.sent_at IS NOT NULL AS sent FROM attachments a JOIN answers an ON an.id = a.answer_id " +
        "JOIN ideas i ON i.id = a.idea_uuid WHERE i.idea_id = $1",
      [ideaId],
    ),
  );
  expect(held.rows).toEqual([{ purpose: "idea", sent: true }]);
});

test('S-R3, C-PROMPT.anatomy/2, C-PROMPT.voice, BLD-B276: "Say your answer" follows the "+" in the answer box', async ({
  browser,
}, testInfo) => {
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `Rejection SMS gives a code only (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(sharer.code, title);
  const sent = await reviewer.page.request.post(`/api/desk/ideas/${ideaId}/question-sets`, {
    data: {
      questions: [{ part: "often", text: "How many calls a week reach the branch about it?" }],
      time_to_answer: "3d",
    },
  });
  expect(sent.status()).toBe(201);

  const s = sharer.page;
  await s.goto(`/ideas/${ideaId}/answer`);
  // The tool row reads the "+", then the mic (C-PROMPT.anatomy/2), with the Answer board's names; nothing is
  // recorded until the person presses it. No note is recorded here: lane C's capture is tested on its own
  const mic = s.getByRole("button", { name: "Say your answer", exact: true });
  await expect(mic).toBeVisible();
  await expect(mic).toHaveAttribute("aria-pressed", "false");
  const tools = s.locator(".ans-tools > button");
  await expect(tools).toHaveCount(2);
  await expect(tools.nth(0)).toHaveAttribute("aria-label", "Attach files to this answer");
  await expect(tools.nth(1)).toHaveAttribute("aria-label", "Say your answer");
  // BLD-B279: both sit inside the box's frame (lane D's Field slot, BLD-D029), the mic at its foot on the right
  await expect(s.locator(".fld-frame .fld-tools .ans-tools > button")).toHaveCount(2);
  // BLD-B290: the box sizes itself to its text on first paint, so the frame and the mic are read only once two
  // reads in a row agree (the :400 flake read the mic mid-layout, under the "+")
  const geometry = async () =>
    JSON.stringify(
      await Promise.all([
        s.locator(".ans-box .fld-frame").boundingBox(),
        tools.nth(0).boundingBox(),
        tools.nth(1).boundingBox(),
      ]),
    );
  let last = "";
  await expect
    .poll(async () => {
      const now = await geometry();
      const same = now === last;
      last = now;
      return same;
    })
    .toBe(true);
  const frame = (await s.locator(".ans-box .fld-frame").boundingBox())!;
  for (const b of [(await tools.nth(0).boundingBox())!, (await tools.nth(1).boundingBox())!]) {
    expect(b.x).toBeGreaterThanOrEqual(frame.x);
    expect(b.y).toBeGreaterThanOrEqual(frame.y);
    expect(b.x + b.width).toBeLessThanOrEqual(frame.x + frame.width);
    expect(b.y + b.height).toBeLessThanOrEqual(frame.y + frame.height);
  }
  const micAt = (await tools.nth(1).boundingBox())!;
  expect(frame.x + frame.width - (micAt.x + micAt.width)).toBeLessThan(12);
  expect(frame.y + frame.height - (micAt.y + micAt.height)).toBeLessThan(12);
  const answerBox = s.getByPlaceholder("Type your answer, or tap the mic and say it");
  await expect(answerBox).toBeVisible();
  // BLD-B290 (week-of-30-Nov (2)): the box grows with its text up to its cap, then scrolls; the mic stays at its foot
  const size = () =>
    answerBox.evaluate((el: HTMLTextAreaElement) => ({
      h: el.getBoundingClientRect().height,
      max: parseFloat(getComputedStyle(el).maxHeight),
      scroll: el.scrollHeight,
      client: el.clientHeight,
    }));
  const empty = await size();
  await answerBox.fill(Array.from({ length: 12 }, (_, i) => `Line ${i + 1} of the answer.`).join("\n"));
  await expect.poll(async () => (await size()).h).toBeGreaterThan(empty.h + 40);
  await answerBox.fill(Array.from({ length: 80 }, (_, i) => `Line ${i + 1} of the answer.`).join("\n"));
  await expect.poll(async () => (await size()).h).toBeLessThanOrEqual(empty.max + 1);
  const capped = await size();
  expect(capped.scroll).toBeGreaterThan(capped.client);
  const grownFrame = (await s.locator(".ans-box .fld-frame").boundingBox())!;
  const grownMic = (await tools.nth(1).boundingBox())!;
  expect(grownFrame.y + grownFrame.height - (grownMic.y + grownMic.height)).toBeLessThan(12);
  await answerBox.fill("");
  // DEC-108: before the first recording, the screen says where the voice goes, with no vendor's name
  await expect(
    s.getByText(
      "Your voice note goes to an Indian speech service to turn it into text. You can check the text before you send it.",
      { exact: true },
    ),
  ).toBeVisible();
  await expectNoSeriousAxeIssues(s);
  // Typing still works beside it, and the box keeps its keys
  await s.getByRole("textbox", { name: "Your answer to question 1" }).fill("About 15 calls a week.");
  await expect(s.getByRole("button", { name: "Next" })).toBeVisible();
});

/** S-R3 on a phone held at 320 × 640, one question waiting (lane D's narrow-width checks). */
async function answerAt320(browser: Browser, project: string): Promise<Page> {
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const ideaId = await sharedIdea(
    sharer.code,
    `Rejection SMS gives a code only (${project} ${uniqueWord()})`,
  );
  const sent = await reviewer.page.request.post(`/api/desk/ideas/${ideaId}/question-sets`, {
    data: {
      questions: [{ part: "often", text: "How many calls a week reach the branch about it?" }],
      time_to_answer: "3d",
    },
  });
  expect(sent.status()).toBe(201);
  const s = sharer.page;
  await s.setViewportSize({ width: 320, height: 640 });
  await s.goto(`/ideas/${ideaId}/answer`);
  await expect(s.getByRole("textbox", { name: "Your answer to question 1" })).toBeVisible();
  await settleMotion(s);
  return s;
}

test("BLD-D034, C-PHONE-TABS.nav, S-R3: at 320px the phone bar shows Answer in full, Back reads Home in full, and the two keep their 8px", async ({
  browser,
}, testInfo) => {
  test.skip(testInfo.project.name !== "phone-360", "the compact bar is a phone's");
  const s = await answerAt320(browser, testInfo.project.name);
  const bar = s.locator(".pnav");
  await expect(bar.locator(".pnav-t")).toHaveText("Answer");
  await expect(bar.locator(".pback span")).toHaveText("Home");
  const m = await bar.evaluate((el) => {
    const title = el.querySelector<HTMLElement>(".pnav-t")!;
    const back = el.querySelector<HTMLElement>(".pback")!;
    const label = back.querySelector<HTMLElement>("span")!;
    const t = title.getBoundingClientRect();
    const b = el.getBoundingClientRect();
    return {
      title: {
        scroll: title.scrollWidth,
        client: title.clientWidth,
        left: t.left,
        centre: t.left + t.width / 2,
      },
      label: { scroll: label.scrollWidth, client: label.clientWidth },
      backRight: back.getBoundingClientRect().right,
      barCentre: b.left + b.width / 2,
    };
  });
  expect(m.title.scroll, "the title is not cut").toBeLessThanOrEqual(m.title.client);
  expect(m.label.scroll, "Back's label is not cut").toBeLessThanOrEqual(m.label.client);
  expect(m.title.left - m.backRight, "Back and the title never touch").toBeGreaterThanOrEqual(7.5);
  expect(Math.abs(m.title.centre - m.barCentre), "the title stays centred").toBeLessThanOrEqual(1);
  await expectNoSeriousAxeIssues(s);
});

test("BLD-D037, C-FIELD.tools, S-R3: at 320px the \"+\" and the mic sit on their own row under the words, at the end; the words take the frame's width; a focused tool's ring stays 2px inside the frame", async ({
  browser,
}, testInfo) => {
  test.skip(testInfo.project.name !== "phone-360", "the narrow frame is a phone's");
  const s = await answerAt320(browser, testInfo.project.name);
  const box = s.getByRole("textbox", { name: "Your answer to question 1" });
  const m = await s.locator(".ans-box .fld-frame").evaluate((frame) => {
    const r = (e: Element) => {
      const b = e.getBoundingClientRect();
      return { left: b.left, right: b.right, top: b.top, bottom: b.bottom, width: b.width };
    };
    return {
      frame: r(frame),
      wrap: r(frame.parentElement!),
      text: r(frame.querySelector("textarea")!),
      tools: [...frame.querySelectorAll(".fld-tools button")].map(r),
    };
  });
  // The frame keeps its place's width; the words take all of it inside the 1px border
  expect(Math.abs(m.frame.width - m.wrap.width), "the frame keeps its width").toBeLessThanOrEqual(0.5);
  expect(m.text.width, "the words take the frame's width").toBeGreaterThanOrEqual(m.frame.width - 2.5);
  expect(m.text.width, "from 125px beside the tools").toBeGreaterThanOrEqual(220);
  expect(m.tools).toHaveLength(2);
  for (const t of m.tools)
    expect(t.top, "the tools' row is under the words").toBeGreaterThanOrEqual(m.text.bottom);
  expect(m.frame.right - m.tools[1]!.right, "the tools sit at the end").toBeLessThan(12);
  expect(m.tools[0]!.left).toBeGreaterThan(m.frame.left + m.frame.width / 2);
  // Tab from the words to each tool: its ring (2px, 2px out) stays at least 2px inside the frame's border box
  await box.focus();
  for (const name of ["Attach files to this answer", "Say your answer"]) {
    await s.keyboard.press("Tab");
    const tool = s.getByRole("button", { name, exact: true });
    await expect(tool).toBeFocused();
    const ring = await tool.evaluate((el) => {
      const cs = getComputedStyle(el);
      const out = Number.parseFloat(cs.outlineWidth) + Number.parseFloat(cs.outlineOffset);
      const b = el.getBoundingClientRect();
      const f = el.closest(".fld-frame")!.getBoundingClientRect();
      return {
        style: cs.outlineStyle,
        left: b.left - out - f.left,
        right: f.right - (b.right + out),
        top: b.top - out - f.top,
        bottom: f.bottom - (b.bottom + out),
      };
    });
    expect(ring.style, `${name}: a ring shows`).not.toBe("none");
    for (const side of ["left", "right", "top", "bottom"] as const)
      expect(ring[side], `${name}: ${side}`).toBeGreaterThanOrEqual(2);
  }
  await expectNoSeriousAxeIssues(s);
});

test("V-ACC.review/14: a reviewer opening their own idea cannot act on it", async ({ browser }, testInfo) => {
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `A reviewer's own idea (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(reviewer.code, title);
  await reviewer.page.goto(`/desk/ideas/${ideaId}`);
  await expect(reviewer.page.getByRole("heading", { name: "Your own idea" })).toBeVisible();
  await expect(reviewer.page.getByRole("button", { name: "Decide on this idea" })).toHaveCount(0);
  await expect(reviewer.page.getByRole("button", { name: /^Ask about / })).toHaveCount(0);
});

/** Ideas the "Hide this" test made. Removed after it with what a hide leaves behind: the sharer's Inbox item, the
 * values sealed in the vault under the idea's hide scope (DRAFT-<uuid>), then the idea, whose rows go with it
 * (BLD-B247). */
const hideMade: string[] = [];
test.afterEach(async () => {
  if (!hideMade.length) return;
  const refs = hideMade.splice(0);
  await db(async (c) => {
    const ids = (
      await c.query<{ id: string }>(
        "SELECT id::text AS id FROM ideas WHERE idea_id = ANY($1) " +
          "OR merged_into IN (SELECT id FROM ideas WHERE idea_id = ANY($1))", // a draft merged in has no reference
        [refs],
      )
    ).rows.map((r) => r.id);
    if (!ids.length) return;
    await c.query("DELETE FROM notifications WHERE idea_uuid = ANY($1::uuid[])", [ids]);
    await c.query("DELETE FROM pseudonym_vault WHERE scope_id = ANY($1)", [ids.map((id) => `DRAFT-${id}`)]);
    await c.query("DELETE FROM ideas WHERE id = ANY($1::uuid[])", [ids]);
  });
});

/** Select `words` inside the one text of a part that offers "Hide this", as a reviewer's drag would. */
async function selectIn(p: Page, part: string, words: string) {
  await p
    .getByRole("region", { name: part })
    .locator("[data-hide-key]")
    .first()
    .evaluate((el, w) => {
      const node = el.firstChild as Text;
      const at = node.data.indexOf(w);
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at + w.length);
      const sel = document.getSelection()!;
      sel.removeAllRanges();
      sel.addRange(range);
    }, words);
}

test("L-HIDE.rules/7, J-REVIEW/2–3: a reviewer hides a name the checks missed, and every copy reads masked", async ({
  browser,
}, testInfo) => {
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `A missed name on the desk (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(
    sharer.code,
    title,
    "Investors call the branch because the rejection SMS gives a code. Lakshmi Narayanan called four times.",
  );
  hideMade.push(ideaId);
  const r = reviewer.page;
  await r.goto(`/desk/ideas/${ideaId}`);
  const problem = r.getByRole("region", { name: "The problem" });

  // too little selected: refused in plain words, nothing changes
  await selectIn(r, "The problem", "a ");
  await problem.getByRole("button", { name: "Hide this" }).click();
  await expect(problem.getByRole("alert")).toHaveText("Select at least 3 letters or numbers.");

  // the name: masked at once, the page read again
  await selectIn(r, "The problem", "Lakshmi Narayanan");
  await problem.getByRole("button", { name: "Hide this" }).click();
  await expect(problem).toContainText("••••an called four times.");
  await expect(problem).not.toContainText("Lakshmi Narayanan");
  await expect(problem.getByRole("button", { name: "Hide this" })).toHaveCount(0);
  await expectNoSeriousAxeIssues(r);
});

test("L-HIDE.rules/7, J-REVIEW/2–3: a reviewer hides a number mid-text from the keyboard alone (WCAG 2.1.1, 4.1.3)", async ({
  browser,
}, testInfo) => {
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `A missed number on the desk (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(
    sharer.code,
    title,
    "Ring 9876501234 back: investors call the branch because the rejection SMS gives a code.",
  );
  hideMade.push(ideaId);
  const r = reviewer.page;
  await r.goto(`/desk/ideas/${ideaId}`);
  const problem = r.getByRole("region", { name: "The problem" });
  const text = problem.getByRole("group", { name: "The problem, text" });
  await text.focus();

  // the caret moves with the arrows (the first one starts it at the text's start), then Shift extends from there
  for (let i = 0; i < "Ring ".length; i += 1) await r.keyboard.press("ArrowRight");
  for (let i = 0; i < "9876501234".length; i += 1) await r.keyboard.press("Shift+ArrowRight");
  await expect.poll(() => r.evaluate(() => document.getSelection()?.toString())).toBe("9876501234");
  const hideButton = problem.getByRole("button", { name: "Hide this" });
  await expect(hideButton).toBeVisible();
  await expect(r.getByText("Hide this is next. Press Tab.", { exact: true })).toBeAttached();

  // Enter moves to "Hide this"; Enter there hides exactly the selected number
  await r.keyboard.press("Enter");
  await expect(hideButton).toBeFocused();
  const posted = r.waitForRequest((req) => req.method() === "POST" && req.url().endsWith(`/${ideaId}/hide`));
  await r.keyboard.press("Enter");
  expect((await posted).postDataJSON()).toMatchObject({
    start: 5,
    end: 15,
    units: "utf16",
    selected: "9876501234",
  });
  await expect(problem).not.toContainText("9876501234");
  await expect(problem).toContainText("••••34 back: investors call the branch");
  await expect(r.getByText("Hidden from everyone.", { exact: true })).toBeAttached();
  await expect(text).toBeFocused();
  await expectNoSeriousAxeIssues(r);
});

test("L-HIDE.rules/7, L-MERGE.request/5, BLD-B295: a reviewer hides a name in a draft merged into the idea", async ({
  browser,
}, testInfo) => {
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const ideaId = await sharedIdea(
    sharer.code,
    `An idea with a draft merged in (${testInfo.project.name} ${uniqueWord()})`,
  );
  hideMade.push(ideaId);
  // The draft as the merge leaves it (lane F's `apply_lead_merge`): merged, and never given a reference
  const draft = await db(async (c) => {
    const r = await c.query<{ id: string; first: string }>(
      "INSERT INTO ideas (contributor_code, status, title, summary, kind, merged_into) SELECT $1, 'merged', " +
        "'Rejected redemptions bring calls', 'Lakshmi Narayanan called the branch four times.', 'problem', id " +
        "FROM ideas WHERE idea_id = $2 RETURNING id::text AS id, (SELECT coalesce(u.first_name, split_part(u.name, " +
        "' ', 1)) FROM contributor_map m JOIN users u ON u.id = m.user_id WHERE m.contributor_code = $1) AS first",
      [sharer.code, ideaId],
    );
    return r.rows[0]!;
  });
  const r = reviewer.page;
  await r.goto(`/desk/ideas/${ideaId}`);
  // named by its sharer alone: there is no reference to give
  const part = r.getByRole("region", { name: `${draft.first}’s idea`, exact: true });
  await expect(part).toContainText("Lakshmi Narayanan called the branch four times.");

  await selectIn(r, `${draft.first}’s idea`, "Lakshmi Narayanan");
  const posted = r.waitForResponse(
    (res) => res.request().method() === "POST" && res.url().endsWith(`/api/desk/ideas/${draft.id}/hide`),
  );
  await part.getByRole("button", { name: "Hide this" }).click();
  expect((await posted).status()).toBe(200);
  await expect(part).toContainText("called the branch four times.");
  await expect(part).not.toContainText("Lakshmi Narayanan");
  await expect(r.getByText("Hidden from everyone.", { exact: true })).toBeAttached();
  await expectNoSeriousAxeIssues(r);
});

/** C-SORTS: "Decide by" pressed on a desktop; on a phone the one cycler reads "Sorted by decide by". */
async function expectDecideBy(p: Page): Promise<void> {
  const wide = p.getByRole("button", { name: "Decide by", exact: true });
  if (await wide.isVisible()) await expect(wide).toHaveAttribute("aria-pressed", "true");
  else await expect(p.getByRole("button", { name: "Sorted by decide by", exact: true })).toBeVisible();
}

test("DEC-110, S-R1.rules/4 (J-BROWSE/4, /6): the desk's search stays in the tab; no request URL and no address holds it", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  // A word no other idea on the desk holds, so the search finds this one alone
  const words = `Zebra${Date.now() % 100_000}Kestrel`;
  const title = `${words} branch form needs a plain reason (${testInfo.project.name})`;
  const ideaId = await sharedIdea(sharer.code, title);
  const r = reviewer.page;
  const asked = watchRequestUrls(r);
  const box = r.getByRole("searchbox", { name: "Search the desk" });
  const link = r.getByRole("link", { name: title, exact: true });
  await r.goto("/desk?tab=to_review&sort=decide_by");
  await expect(r.getByRole("heading", { level: 1, name: "Review desk" })).toBeVisible();
  const kept = await storageNames(r);
  await expect(box).toHaveAttribute("autocomplete", "off");
  await box.fill(words);
  await box.press("Enter");
  await expect(link).toBeVisible();
  await expect(r.getByRole("link", { name: /Rejection SMS codes need plain words/ })).toHaveCount(0);
  expect(new URL(r.url()).search).toBe("?tab=to_review&sort=decide_by");

  // Browser Back from the idea: the same tab, sort and search, the row focused
  await link.click();
  await r.waitForURL(new RegExp(`/desk/ideas/${ideaId}$`));
  await r.goBack();
  await expect(box).toHaveValue(words);
  await expect(link).toBeFocused();
  await expect(r.getByRole("tab", { name: /^To review/, selected: true })).toBeVisible();
  await expectDecideBy(r);

  // The page's own Back link brings the search back too (J-BROWSE/3, "browser or the page's own link")
  await link.click();
  await r.waitForURL(new RegExp(`/desk/ideas/${ideaId}$`));
  await r.locator(".ri-head a.back").click();
  await r.waitForURL(/\/desk\?/);
  await expect(box).toHaveValue(words);
  await expect(link).toBeVisible();

  // A reload keeps it
  await r.reload();
  await expect(box).toHaveValue(words);
  await expect(link).toBeVisible();
  await expect(r.getByRole("tab", { name: /^To review/, selected: true })).toBeVisible();

  // Not one request URL held the words, raw or encoded; nothing new in localStorage or a cookie
  expect(asked.filter(carrying(words))).toEqual([]);
  expect(carrying(words)(r.url())).toBe(false);
  expect(await storageNames(r)).toEqual(kept);
  expect(await storageCarries(r, words)).toBe(false);

  // The link pasted into another browser: the tab and sort apply, the search does not (J-BROWSE/6)
  const other = await person(browser, PERSONAS.reviewer);
  await other.page.goto(r.url());
  await expect(other.page.getByRole("tab", { name: /^To review/, selected: true })).toBeVisible();
  await expectDecideBy(other.page);
  await expect(other.page.getByRole("searchbox", { name: "Search the desk" })).toHaveValue("");
  await other.page.context().close();
});

test("DEC-121, S-R2: a committee-only member opens the reviewer's idea and its Listen", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `Branch slips ask for the same form twice (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(sharer.code, title);
  // A decided idea, as the Ones Committee meets it (J-COMMITTEE/1–2): the reviewer opens it and picks it
  await reviewer.page.goto(`/desk/ideas/${ideaId}`);
  const decided = await reviewer.page.request.post(`/api/desk/ideas/${ideaId}/decision`, {
    data: { choice: "pick", reason: REASON },
  });
  expect(decided.status(), `decision: ${await decided.text()}`).toBe(201);
  // An idea still with the desk, with a similar idea beside it: the reviewer is offered Decide, Ask, worth and Merge
  // on it (S-R2.panel, S-R2.similar), so the committee member's zero below is the role at work, not an empty page
  const onDesk = `Branch slips ask for the PAN twice (${testInfo.project.name} ${uniqueWord()})`;
  const onDeskId = await sharedIdea(sharer.code, onDesk);
  const similar = `Branch slips repeat the address box (${testInfo.project.name} ${uniqueWord()})`;
  const similarId = await sharedIdea(sharer.code, similar);
  await db((c) =>
    c.query(
      "INSERT INTO similar_links (idea_uuid, other_idea_uuid, strength, reason) SELECT a.id, b.id, 'close', " +
        "'Same branch slip' FROM ideas a, ideas b WHERE a.idea_id = $1 AND b.idea_id = $2",
      [onDeskId, similarId],
    ),
  );
  await reviewer.page.goto(`/desk/ideas/${onDeskId}`);
  await expect(reviewer.page.getByRole("button", { name: "Decide on this idea" })).toBeVisible();
  await expect(reviewer.page.getByRole("button", { name: `Merge with ${similar}` })).toBeVisible();

  // A synthetic member who holds `committee` and nothing else (BLD-B270): made on this first sign-in, so no other
  // spec signs in as them. The role is given for this test and taken back after it (grants are read on every
  // request); only the grant this test inserted is deleted.
  const id = `SYN-C${Date.now().toString(36).toUpperCase()}${testInfo.project.name === "desktop" ? "D" : "P"}`;
  const ctx = await browser.newContext();
  const m = await ctx.newPage();
  await signIn(m, id, {
    employeeId: id,
    email: `${id.toLowerCase()}@kfintech.example`,
    name: "Synthetic Committee Member",
  });
  const me = (await (await m.request.get("/api/me")).json()) as { email: string };
  const grant = await db(
    async (c) =>
      (
        await c.query<{ id: string }>(
          "INSERT INTO role_grants (user_id, role) SELECT id, 'committee' FROM users WHERE email = $1 " +
            "RETURNING id::text AS id",
          [me.email],
        )
      ).rows[0]!.id,
  );
  try {
    const held = await db((c) =>
      c.query<{ role: string }>(
        "SELECT g.role FROM role_grants g JOIN users u ON u.id = g.user_id WHERE u.email = $1 " +
          "AND (g.valid_to IS NULL OR g.valid_to > now())",
        [me.email],
      ),
    );
    expect(held.rows.map((r) => r.role)).toEqual(["committee"]);

    // S-R2 opens for them, with the strip "Listen to the whole idea", and no desk action
    await m.goto(`/desk/ideas/${ideaId}`);
    await expect(m).toHaveURL(new RegExp(`/desk/ideas/${ideaId}$`));
    await expect(m.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(m.getByRole("heading", { name: "Listen to the whole idea" })).toBeVisible();
    await expect(m.getByRole("button", { name: "Decide on this idea" })).toHaveCount(0);
    // C-LISTEN, L-LISTEN: the desk's script answers them
    const listen = await m.request.get(`/api/desk/ideas/${ideaId}/listen`);
    expect(listen.status(), `listen: ${await listen.text()}`).toBe(200);
    // BLD-B270, S-R2: on the idea still with the desk they read it, and are offered none of the desk's actions
    // (`can_act` holds only for the review desk)
    await m.goto(`/desk/ideas/${onDeskId}`);
    await expect(m.getByRole("heading", { level: 1, name: onDesk })).toBeVisible();
    await expect(m.getByRole("heading", { name: "Review this idea" })).toBeVisible();
    await expect(m.getByRole("button", { name: "Decide on this idea" })).toHaveCount(0);
    await expect(m.getByRole("button", { name: /^Ask about this/ })).toHaveCount(0);
    await expect(m.getByRole("button", { name: /^Ask .* first/ })).toHaveCount(0);
    await expect(m.getByRole("button", { name: /what it’s worth$/ })).toHaveCount(0);
    await expect(m.getByRole("button", { name: /^Merge with / })).toHaveCount(0);
    // C-SIDEBAR: their sidebar is as before (Ones Committee, no Review desk); a phone's tabs are everyone's
    await m.goto("/home");
    expect(await navLabels(m)).toEqual(
      testInfo.project.name === "phone-360"
        ? PHONE_TABS
        : ["Share a problem", "Home", "Find your crew", "Wall", "Inbox", "Ones Committee"],
    );
  } finally {
    await db((c) => c.query("DELETE FROM role_grants WHERE id = $1::bigint", [grant]));
    await ctx.close();
  }
});

test("BLD-B272, S-R2.panel, J-REVIEW/A1: a queued question is still there after a reload, and removing it is kept too", async ({
  browser,
}, testInfo) => {
  test.setTimeout(90_000);
  const sharer = await person(browser, PERSONAS.contributor);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const title = `Nominee page goes missing from branch slips (${testInfo.project.name} ${uniqueWord()})`;
  const ideaId = await sharedIdea(sharer.code, title);
  const similar = `Branch slips drop the nominee page (${testInfo.project.name} ${uniqueWord()})`;
  const similarId = await sharedIdea(sharer.code, similar);
  await db((c) =>
    c.query(
      "INSERT INTO similar_links (idea_uuid, other_idea_uuid, strength, reason) SELECT a.id, b.id, 'close', " +
        "'Same branch slip' FROM ideas a, ideas b WHERE a.idea_id = $1 AND b.idea_id = $2",
      [ideaId, similarId],
    ),
  );
  const r = reviewer.page;
  const queueSaved = () =>
    r.waitForResponse(
      (res) =>
        res.request().method() === "PUT" &&
        new URL(res.url()).pathname === `/api/desk/ideas/${ideaId}/question-sets/queued`,
    );
  await r.goto(`/desk/ideas/${ideaId}`);
  await expect(r.getByRole("heading", { name: "Review this idea" })).toBeVisible();

  // BLD-B273, F-SPACE.targets (WCAG 2.5.8): S-R2's Similar ideas keep every target 24 × 24 px or spaced clear
  await expect(r.getByRole("button", { name: `Merge with ${similar}` })).toBeAttached();
  const targets = await new AxeBuilder({ page: r }).include(".ri-sim").withRules(["target-size"]).analyze();
  expect(
    targets.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
    "S-R2 Similar ideas, target size",
  ).toEqual([]);

  // Ask about this queues the part's suggestion; the page saves the queue once the changes pause
  const howOften = r.getByRole("region", { name: "How often" });
  const saved = queueSaved();
  await howOften.getByRole("button", { name: "Ask about this, How often" }).click();
  await expect(r.getByRole("button", { name: /^Ask .* first/ })).toContainText("1 question ready");
  expect((await saved).status(), "the queue is saved").toBe(200);

  // Back on the page later, the question is still queued, ready to send (the Ask section folded, S-R2.panel/2)
  await r.reload();
  await expect(r.getByRole("heading", { name: "Review this idea" })).toBeVisible();
  await expect(r.getByRole("button", { name: /^Ask .* first/ })).toContainText("1 question ready");
  await expect(r.getByRole("button", { name: /^Ask .* first/ })).toHaveAttribute("aria-expanded", "false");
  await expect(r.getByRole("button", { name: /Send 1 question to / })).toBeVisible();
  await expect(howOften.getByRole("button", { name: "Asking, How often" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expectNoSeriousAxeIssues(r);

  // Removing it is saved the same way: the next visit opens with nothing queued
  await r.getByRole("button", { name: /^Ask .* first/ }).click();
  const removed = queueSaved();
  await r.getByRole("button", { name: /^Remove: / }).click();
  expect((await removed).status(), "the emptied queue is saved").toBe(200);
  await r.reload();
  await expect(r.getByRole("button", { name: "Decide on this idea" })).toBeVisible();
  await expect(r.getByRole("button", { name: /^Ask .* first/ })).not.toContainText("ready");
});

/**
 * BLD-D038: an idea that sorts first by Area ("Accounts") and last by decide-by (20 days out), so a re-sort between the
 * two moves its row a long way down the desk, from a place on screen.
 */
async function glideIdea(code: string, title: string): Promise<string> {
  return db(async (c) => {
    const r = await c.query<{ idea_id: string; id: string }>(
      "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
        "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, $3, " +
        "'About 40 calls a day at one branch.', ARRAY['Investors'], 'Accounts', 'Hyderabad', 'problem', " +
        "now(), now() + interval '20 days', now() + interval '3 days') RETURNING idea_id, id",
      [code, title, "Branch slips ask for the folio number twice, so investors fill the form again."],
    );
    await c.query(
      "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES ($1, $2, 'lead', 'shared')",
      [r.rows[0]!.id, code],
    );
    return r.rows[0]!.idea_id;
  });
}

/** The desk's rows, desktop table and phone cards alike (S-R1.rules/6). */
const DESK_ROWS = ".rd-table tbody";

/** The reviewer on To review sorted by Area, with the glide idea on screen. The list read on arrival comes from the
 * page's own code, so once it lands the page has hydrated and a press is the page's (as BLD-A252's spec waits). */
async function deskByArea(browser: Browser, title: string): Promise<Page> {
  const sharer = await person(browser, PERSONAS.contributor);
  await glideIdea(sharer.code, title);
  const reviewer = await person(browser, PERSONAS.reviewer);
  const r = reviewer.page;
  const arrived = r.waitForResponse(
    (res) => new URL(res.url()).pathname === "/api/desk" && res.request().method() === "GET" && res.ok(),
  );
  await r.goto("/desk?tab=to_review&sort=area");
  await arrived;
  await expect(r.getByRole("heading", { level: 1, name: "Review desk" })).toBeVisible();
  await expect(r.getByRole("main").getByRole("link", { name: title, exact: true })).toBeVisible();
  await r.locator(`${DESK_ROWS} tr`).first().scrollIntoViewIfNeeded();
  return r;
}

/** C-SORTS to `to`, waiting for that list's read: its pressed button on a desktop; on a phone the one cycler steps
 * there through its three sorts (time left, decide by, area). On To review, time left and decide by order the rows
 * alike. */
async function deskSort(p: Page, to: "Decide by" | "Area"): Promise<void> {
  const wide = p.getByRole("button", { name: to, exact: true });
  const phone = !(await wide.isVisible());
  const want = to === "Area" ? "area" : phone ? "time_left" : "decide_by";
  const listed = p.waitForResponse((res) => {
    const u = new URL(res.url());
    return (
      u.pathname === "/api/desk" &&
      res.request().method() === "GET" &&
      res.ok() &&
      u.searchParams.get("sort") === want
    );
  });
  if (!phone) await wide.click();
  else
    for (const from of to === "Area" ? ["time left", "decide by"] : ["area"])
      await p.getByRole("button", { name: `Sorted by ${from}`, exact: true }).click();
  await listed;
}

test("BLD-D038, F-MOTION.rules/5 (J-BROWSE/4): a press holds the gliding row; the click opens it", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const title = `Accounts slips ask for the folio twice (${testInfo.project.name} ${uniqueWord()})`;
  const r = await deskByArea(browser, title);
  await slowGlides(r);

  // Area to Decide by: rows glide to their new places; the press lands on a row's link where it is drawn
  await deskSort(r, "Decide by");
  const row = await glidingRow(r, DESK_ROWS);
  await r.mouse.move(row.x, row.y);
  await r.mouse.down();
  await expectHeld(r, DESK_ROWS, row);
  await r.mouse.up();
  await r.waitForURL(new RegExp(`/desk/ideas/${esc(row.id)}$`), { timeout: 10_000 });
});

test("BLD-D045 measure: presses in the glide's first frames", async ({ browser }, testInfo) => {
  test.setTimeout(400_000);
  const r = await deskByArea(browser, `Accounts slips ask for the folio twice (${testInfo.project.name} ${uniqueWord()})`);
  await firstFramePresses(r, DESK_ROWS, ["Decide by", "Area"]);
});

test("BLD-D044, F-MOTION.rules/5 (J-BROWSE/4): a press at full speed holds the row; the click opens it", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const title = `Accounts slips ask for the PAN twice (${testInfo.project.name} ${uniqueWord()})`;
  const r = await deskByArea(browser, title);
  const speed = await slowGlides(r);

  // 30 ms into the glide a row moves more than its link's height in one frame at a person's speed
  await deskSort(r, "Decide by");
  const row = await glidingRow(r, DESK_ROWS, { from: 30 });
  await speed(1);
  await r.mouse.move(row.x, row.y);
  await r.mouse.down();
  await expectHeld(r, DESK_ROWS, row);
  await r.mouse.up();
  await r.waitForURL(new RegExp(`/desk/ideas/${esc(row.id)}$`), { timeout: 10_000 });
});

test("BLD-D038, F-MOTION.rules/5 (J-BROWSE/4): a key or the wheel ends the desk's glide at once", async ({
  browser,
}, testInfo) => {
  test.setTimeout(120_000);
  const title = `Accounts slips repeat the PAN box (${testInfo.project.name} ${uniqueWord()})`;
  const r = await deskByArea(browser, title);
  await slowGlides(r);

  // A key (Shift) during the glide: nothing still runs on the next frame
  await deskSort(r, "Decide by");
  await glidingRow(r, DESK_ROWS, { hit: false });
  await r.keyboard.press("Shift");
  await expectNoGlideRunning(r, DESK_ROWS);

  // A fresh glide, back to Area: the wheel ends it the same way
  await deskSort(r, "Area");
  await glidingRow(r, DESK_ROWS, { hit: false });
  await r.mouse.wheel(0, 1);
  await expectNoGlideRunning(r, DESK_ROWS);
});

/** Between a phone and a wide window: a laptop at 200% zoom, a tablet held upright, a phone on its side. */
const BETWEEN = [641, 720, 768, 800, 844, 879, 880];

/** The window at a new width, once the page is drawn at it: `setViewportSize` can return before that. */
async function atWidth(p: Page, width: number): Promise<void> {
  await p.setViewportSize({ width, height: p.viewportSize()!.height });
  await p.waitForFunction((w) => window.innerWidth === w, width);
  await p.evaluate(
    () => new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))),
  );
}

/** Each width at which the page moves sideways when it is pushed, or a cell, link or button of the list is past the
 * page's edge. Motion is off in these tests: the side bar's width glides when the window changes. */
async function offTheSide(p: Page, list: string, widths = BETWEEN): Promise<string[]> {
  const off: string[] = [];
  const size = p.viewportSize()!;
  for (const width of widths) {
    await atWidth(p, width);
    const { moved, past } = await p.evaluate(() => {
      window.scrollTo({ left: 10_000, behavior: "instant" });
      const x = window.scrollX;
      window.scrollTo({ left: 0, behavior: "instant" });
      // Where the page ends: short of the window by the scrollbar's room, which the window's own width leaves out
      const edge = document.body.getBoundingClientRect().right;
      const parts = Array.from(document.querySelectorAll(".rd-table tbody :is(td, a, button)"));
      const out = parts.filter((el) => {
        const box = el.getBoundingClientRect();
        return box.left < 0 || box.right > edge + 0.5;
      });
      return { moved: Math.round(x), past: out.length };
    });
    if (moved || past)
      off.push(`${list}, ${width} px: the page moves ${moved} px, ${past} parts past its edge`);
  }
  await p.setViewportSize(size);
  return off;
}

/** The list's rows as they stand: side by side in a table, or a card each. */
async function shapeAt(p: Page, width: number): Promise<string> {
  const size = p.viewportSize()!;
  await atWidth(p, width);
  const row = p.locator(`${DESK_ROWS} tr`).first();
  const display = await row.evaluate((el) => getComputedStyle(el).display);
  await p.setViewportSize(size);
  return `${width} px: ${display === "table-row" ? "table" : "cards"}`;
}

test("BLD-B294, V-ACC.visual (S-R1.rules/6, S-R4): the desk and the committee fit every window between a phone and a wide one", async ({
  browser,
}, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "the test sets its own widths");
  test.setTimeout(180_000);
  // A long first name: "Remind Venkateswara" is the widest button the desk shows
  const id = `SYN-V${Date.now().toString(36).toUpperCase()}`;
  const sharer = await person(browser, id, {
    employeeId: id,
    email: `${id.toLowerCase()}@kfintech.example`,
    name: "Venkateswara Raghunathan",
  });
  const reviewer = await person(browser, PERSONAS.reviewer);
  const r = reviewer.page;
  await r.emulateMedia({ reducedMotion: "reduce" });
  // Six letters are enough to tell a second try's rows apart, and no wider than the words around them
  const title = (about: string) => `Redemption slips ${about} (${uniqueWord().slice(-6)})`;

  const review = title("reach the branch a day late");
  await sharedIdea(sharer.code, review);
  // Questions that are five hours overdue
  const waiting = title("give a code and not a reason");
  const waitingId = await sharedIdea(sharer.code, waiting);
  const asked = await r.request.post(`/api/desk/ideas/${waitingId}/question-sets`, {
    data: {
      questions: [{ part: "often", text: "How many calls a week reach the branch about it?" }],
      time_to_answer: "3d",
    },
  });
  expect(asked.status(), `questions: ${await asked.text()}`).toBe(201);
  await db((c) =>
    c.query(
      "UPDATE question_sets SET sent_at = now() - interval '3 days', due_at = now() - interval '5 hours' " +
        "WHERE idea_uuid = (SELECT id FROM ideas WHERE idea_id = $1)",
      [waitingId],
    ),
  );
  // A Friday: the date's own width changes with the day, and this test is not about that
  await db((c) =>
    c.query(
      "UPDATE ideas SET decide_by = date_trunc('week', now()) + interval '11 days 6 hours' WHERE idea_id = $1",
      [waitingId],
    ),
  );
  const decided = title("are printed twice at the counter");
  const decidedId = await sharedIdea(sharer.code, decided);
  await r.goto(`/desk/ideas/${decidedId}`);
  const sent = await r.request.post(`/api/desk/ideas/${decidedId}/decision`, {
    data: { choice: "pick", reason: REASON },
  });
  expect(sent.status(), `decision: ${await sent.text()}`).toBe(201);

  // S-R1: each list, at each width
  const off: string[] = [];
  const shapes: string[] = [];
  for (const [tab, name] of [
    ["to_review", review],
    ["decided", decided],
    ["waiting", waiting],
  ] as const) {
    await r.goto(`/desk?tab=${tab}`);
    // Only this test's rows: the list is as wide as its longest word, and other tests share the desk
    const box = r.getByRole("searchbox", { name: "Search the desk" });
    await box.fill("Venkateswara");
    await box.press("Enter");
    await expect(r.locator(`${DESK_ROWS} tr`).filter({ hasNotText: "Venkateswara" })).toHaveCount(0);
    await expect(r.getByRole("main").getByRole("link", { name, exact: true })).toBeVisible();
    off.push(...(await offTheSide(r, `desk ${tab}`)));
    for (const width of [640, 864, 880, 1280]) shapes.push(`${tab}, ${await shapeAt(r, width)}`);
  }
  const remind = r.getByRole("button", { name: `Remind Venkateswara: ${waiting}` });
  await expect(remind).toBeVisible();

  // WCAG 2.1.1, 2.4.3: from the row's title the next stop is its button, whole on the screen
  await atWidth(r, 720);
  await r.getByRole("main").getByRole("link", { name: waiting, exact: true }).focus();
  await r.keyboard.press("Tab");
  await expect(remind).toBeFocused();
  await expect.soft(remind).toBeInViewport({ ratio: 0.95 }); // a part of a pixel is rounded away

  // The side bar opened by hand stays open at these widths and takes 180 px more of them
  await atWidth(r, 1000);
  await r.getByRole("button", { name: "Open the side bar" }).click();
  await expect(r.getByRole("button", { name: "Fold the side bar" })).toBeVisible();
  off.push(...(await offTheSide(r, "desk waiting, side bar open", [641, 768, 900, 1000, 1059, 1060, 1101])));

  // S-R4: the committee's list is the same table; a row opened in it, then its Reverse form
  const mid = `SYN-W${Date.now().toString(36).toUpperCase()}`;
  const member = await person(browser, mid, {
    employeeId: mid,
    email: `${mid.toLowerCase()}@kfintech.example`,
    name: "Synthetic Committee Member",
  });
  await db((c) => c.query("INSERT INTO role_grants (user_id, role) VALUES ($1, 'committee')", [member.id]));
  try {
    const m = member.page;
    await m.emulateMedia({ reducedMotion: "reduce" });
    await m.goto("/committee");
    const row = m.getByRole("rowgroup").filter({ hasText: decided });
    await expect(row.getByText(REASON)).toBeVisible();
    off.push(...(await offTheSide(m, "committee")));
    for (const width of [640, 864, 880, 1280]) shapes.push(`committee, ${await shapeAt(m, width)}`);
    await row.getByRole("button", { name: `Review the decision on ${decided}` }).click();
    await expect(row.getByRole("button", { name: "Reverse the decision" })).toBeVisible();
    off.push(...(await offTheSide(m, "committee, a row open")));
    await row.getByRole("button", { name: "Reverse the decision" }).click();
    await expect(m.getByRole("dialog", { name: "Reverse the decision" })).toBeVisible();
    off.push(...(await offTheSide(m, "committee, the Reverse form open")));
    await atWidth(m, 720);
    await expectNoSeriousAxeIssues(m);
  } finally {
    await db((c) =>
      c.query("DELETE FROM role_grants WHERE user_id = $1 AND role = 'committee'", [member.id]),
    );
  }

  expect.soft(off, "no list goes sideways").toEqual([]);
  // A phone and a wide window are as they were
  const lists = ["to_review", "decided", "waiting", "committee"];
  expect
    .soft(shapes)
    .toEqual(
      lists.flatMap((l) => [
        `${l}, 640 px: cards`,
        `${l}, 864 px: cards`,
        `${l}, 880 px: table`,
        `${l}, 1280 px: table`,
      ]),
    );
  // The waiting list's cards beside the open side bar, then in the window of a 200% zoom
  for (const width of [1000, 720]) {
    await atWidth(r, width);
    await expectNoSeriousAxeIssues(r);
  }
});
