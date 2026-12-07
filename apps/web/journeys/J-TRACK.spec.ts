/**
 * J-TRACK: the sharer tracks an idea, answers the desk and reads the decision (1pc-handoff/03-journeys/J-TRACK.md).
 * Hand-offs only; the detail of each screen is in V-ACC.track.
 * Copy: reference/copy/Status.md (S-06), Inbox.md (S-H5), Home.md (S-03 Needs you), Answer.md (S-R3), Messages.md
 * (S-08), Wall.md. Teams is off (DEC-105): only in-app surfaces are checked, and a line that names Teams or email is
 * checked up to the sentence before. BLD-E008: a board's she/her for a run-time person reads as their first name or
 * "their". The board's straight double quotes around a title are matched with either straight or curly quotes.
 * Cast: Kavya (sharer) is Tanvi, Meera (reviewer) the record's reviewer, Rohan (committee) Manoj, Arjun's build team
 * Gopal's.
 * Seed: T5 (with the desk, not opened, edit open) for the edit window and the withdraw variation; T6 (Harish's three
 * questions, seen, the first answer saved but not sent, a reminder in the Inbox) is answered, the saved answer with two
 * files from S-R3's "+" (row 4a, BLD-B275; made here with lib pdfWith) that the desk reads on S-R2 (row 5b); T7
 * (picked 5 days ago) and T8 (not now) for the decision; T9 (not picked, reversed to picked by Manoj) for the committee; A1 (Aparna's,
 * being built, Gopal asks her to check something) for the build team; V1 (Varun's, shipped, measured) for the end.
 * T7, T8, T9, A1 and V1 are read only.
 */
import { expect, type Locator, type Page } from "@playwright/test";

import {
  BEING_CHECKED,
  carriedFor,
  CHECK_WAITS,
  expectNoSeriousAxeIssues,
  expectNothingToOpen,
  expectWithDesk,
  ideaCard,
  ideaUrl,
  pdfWith,
  questionsOpen,
  runSeconds,
  seeded,
  signInAs,
  snap,
  step,
  whileChecksWait,
  type Person,
} from "./lib";

// --- Patterns for run-time parts of the copy ----------------------------------------------------------------------------

// A day as the app writes it: "Friday 20 November"; in another year "Friday 1 January 2027" (BLD-G021).
const DAY = String.raw`[A-Z][a-z]+day \d{1,2} [A-Z][a-z]+(?: \d{4})?`;
const TIME = String.raw`\d{1,2}(?::\d{2})? (?:am|pm)`; // "11:20 am", "6 pm"
/** When something is due (desk/when.py due()): "7 pm today", "6 pm tomorrow", else "Thursday 19 November, 6 pm". The
 * seed sets T6's deadline at the first 6 pm at least 2 hours after the load (BLD-E067), so "6 pm today" or "6 pm
 * tomorrow"; the day form is for sets due later. */
const DUE = String.raw`(?:${DAY}, ${TIME}|${TIME} (?:today|tomorrow))`;
const LEFT = String.raw`(?:\d+ days?|\d{2}:\d{2}) left`; // "3 days left", "07:38 left"
const OPEN_Q = `["“]`;
const CLOSE_Q = `["”]`;

/** T6's three questions from Harish (club_seed `_review`), in order, with the part each answer goes to. */
const T6_QUESTIONS = [
  "How many folios were held last month?",
  "Which teams see the hold first?",
  "Is there a report that shows the holds?",
] as const;
/** Saved by Tanvi before the journey (not sent); goes with the answers she sends in J-TRACK/4. */
const SAVED_ANSWER = "About 120, mostly in one region.";
/** What Tanvi types for question 2 in J-TRACK/4 and finds under its part in J-TRACK/5. */
const TYPED_ANSWER = "The new folio desk sees the hold first, then the KYC team a day later.";

function esc(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** The part of the Wall under a heading: the region it names, or else the innermost section that holds it. */
function wallPart(page: Page, heading: RegExp): Locator {
  return page
    .getByRole("region", { name: heading })
    .or(
      page
        .locator("section")
        .filter({ has: page.getByRole("heading", { name: heading }) })
        .last(),
    )
    .first();
}

/** The text of `loc` once it matches `re`: its first group, or the whole match when `re` has no group. */
async function capture(loc: Locator, re: RegExp): Promise<string> {
  await expect(loc).toHaveText(re);
  const m = (await loc.innerText()).replace(/\s+/g, " ").trim().match(re);
  if (!m) throw new Error(`no match for ${re}`);
  return m[1] ?? m[0];
}

/** An Inbox item, by the start of its accessible name: "{sender} {what}, {idea title}, …" (Inbox.md Controls). */
function inboxItem(page: Page, sender: string, what: string, title: string): Locator {
  return page.getByRole("button", { name: new RegExp(`^${esc(sender)} ${what}, ${esc(title)}, `) });
}

async function openInbox(page: Page, who: Person, tab?: RegExp): Promise<void> {
  await signInAs(page, who);
  await page.goto("/inbox");
  await expect(page.getByRole("heading", { level: 1, name: "Inbox" })).toBeVisible();
  if (tab) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(page.getByRole("tab", { name: tab, selected: true })).toBeVisible();
  }
}

// --- J-TRACK.steps ---------------------------------------------------------------------------------------------------

step(
  "J-TRACK/1",
  "S-06",
  "With the review desk: the reference, when the desk looks, and Edit or Withdraw while the window is open",
  { needs: ["S-06", "C-TRACK", "L-SUBMIT"] },
  async ({ page }) => {
    const t5 = await seeded("T5");
    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t5));
    await expect(page.getByRole("heading", { level: 1, name: t5.title })).toBeVisible();
    await expect(page.getByText(t5.ref ?? "", { exact: true }).first()).toBeVisible();
    await expect(ideaCard(page).getByText("With the review desk", { exact: true })).toBeVisible();
    await expect(
      page.getByText(new RegExp(`^The review desk will look at it by ${DAY}\\.`)).first(),
    ).toBeVisible();
    // L-SUBMIT.edit: open until the desk opens it, at most 3 days, with the countdown.
    await expect(
      page
        .getByText(
          new RegExp(
            `^Open to changes until ${DAY}\\. Edit or withdraw it any time before the review desk opens it\\.`,
          ),
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByText(new RegExp(`^${LEFT}$`)).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Edit it" })).toHaveAttribute(
      "href",
      new RegExp(`${esc(ideaUrl(t5, "/edit"))}$`),
    );
    await expect(page.getByRole("button", { name: "Withdraw" })).toBeVisible();
  },
);

step(
  "J-TRACK/2",
  "S-H5",
  "The desk's questions reach the Inbox's Needs you and Home's Needs you, each with the countdown",
  { needs: ["S-H5", "C-INBOX-READER", "L-INBOX", "L-QUESTIONS", "L-NOTIFY", "S-03"] },
  async ({ page }) => {
    const t6 = await seeded("T6");
    await openInbox(page, "tanvi", /^Needs you/);
    const item = inboxItem(page, "The review desk", "asked you 3 questions", t6.title);
    await expect(item).toContainText(new RegExp(LEFT));
    await item.click();
    await expect(page.getByText("Questions from the review desk", { exact: true }).first()).toBeVisible();
    for (const q of T6_QUESTIONS) await expect(page.getByText(q, { exact: true }).first()).toBeVisible();
    await expect(page.getByText(new RegExp(`^Answer by ${DUE}\\.$`)).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Answer the questions" })).toBeVisible();

    // Home's Needs you carries the same questions and the same clock (S-03, Home.md).
    await page.goto("/home");
    await expect(page.getByRole("heading", { level: 2, name: "Needs you" })).toBeVisible();
    await expect(page.getByText("3 questions from the review desk").first()).toBeVisible();
    await expect(
      page.getByText(new RegExp(`^Asked about ${OPEN_Q}${esc(t6.title)}${CLOSE_Q}$`)).first(),
    ).toBeVisible();
    await expect(page.getByText(T6_QUESTIONS[0], { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Answer the questions" }).first()).toHaveAttribute(
      "href",
      new RegExp(`${esc(ideaUrl(t6, "/answer"))}$`),
    );
  },
);

step(
  "J-TRACK/3",
  "S-06",
  "The questions are a card on the idea and in its conversation, with one deadline; the idea is closed to edits",
  { needs: ["S-06", "C-QCARD", "L-SUBMIT", "L-QUESTIONS", "S-08", "L-CONVO"] },
  async ({ page }) => {
    const t6 = await seeded("T6");
    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t6));
    await expect(page.getByText("Needs you", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("The review desk has 3 questions for you", { exact: true })).toBeVisible();
    for (const q of T6_QUESTIONS) await expect(page.getByText(q, { exact: true }).first()).toBeVisible();
    const deadline = await capture(
      page.getByText(/^Answer by .*One at a time, typed or spoken\.$/).first(),
      new RegExp(`^Answer by (${DUE})\\. One at a time, typed or spoken\\.$`),
    );
    // L-SUBMIT.edit/5: opened by the desk, so locked; no Withdraw.
    await expect(
      page
        .getByText(
          new RegExp(
            `^The review desk opened it on ${DAY}, so the idea itself can’t be changed now\\. Write to them in the conversation\\.$`,
          ),
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Withdraw" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Answer the questions" }).first()).toHaveAttribute(
      "href",
      new RegExp(`${esc(ideaUrl(t6, "/answer"))}$`),
    );

    // The conversation shows the same card and the same deadline (S-08, Messages.md).
    await page.getByRole("link", { name: "Open the conversation" }).first().click();
    await page.waitForURL(new RegExp(`${esc(ideaUrl(t6, "/conversation"))}$`));
    // DEC-111: the sharer's conversation names the review desk, not the reviewer (lane F's S-08, bc3fa36b).
    await expect(
      page.getByText("The review desk has 3 questions about your idea", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText(
        `Answer by ${deadline}. One at a time, typed or spoken, and each answer is added to its part of your idea.`,
      ),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: "Answer the questions" }).first()).toBeVisible();
  },
);

/** The files Tanvi adds to her saved answer with S-R3's "+" (J-TRACK/4a), which the desk reads (J-TRACK/5b). */
type AnswerFiles = { counts: string; found: string };
/** S-R3's "+": the Answer board's name and tooltip, not DEC-124's one name, because it opens files only (BLD-B275,
 * approved by lane D). */
const ATTACH_ANSWER = "Attach files to this answer";
const ATTACH_TIP = "Attach files";
/** S-R3's mic after the "+" (BLD-B276) and the box's placeholder: the Answer board's words. */
const SAY_ANSWER = "Say your answer";
const ANSWER_PLACEHOLDER = "Type your answer, or tap the mic and say it";
/** DEC-108: before a device's first recording the screen says where the voice goes, naming no vendor. */
const VOICE_NOTICE =
  "Your voice note goes to an Indian speech service to turn it into text. You can check the text before you send it.";

step(
  "J-TRACK/4a",
  "S-R3",
  'The "+" and the mic on an answer: the mic follows the "+" and records nothing until pressed; a file that checks and one with a customer detail go with the saved answer',
  {
    needs: [
      "S-R3",
      "C-PROMPT.attach",
      "C-PROMPT.voice",
      "C-FILE",
      "L-QUESTIONS",
      "L-HIDE",
      "BLD-B275",
      "BLD-B276",
    ],
    changes: ["T6"],
  },
  async ({ page }, info) => {
    info.setTimeout(120_000); // two files, each scanned and checked
    const t6 = await seeded("T6");
    const carried = carriedFor<AnswerFiles>("J-TRACK");
    // File names are masked like any words (L-HIDE): a long number beside "folio" reads as a folio number, so the
    // run's tag is short letters and digits and no name says "folio".
    const tag = runSeconds().toString(36);
    const counts = `held-count-october-${tag}.pdf`;
    const found = `courier-callback-notes-${tag}.pdf`;
    carried.counts = counts;
    carried.found = found;
    const rows = page.getByRole("list", { name: "Your files" }).getByRole("listitem");
    const plus = page.getByRole("button", { name: ATTACH_ANSWER });
    /** The "+" under the answer box opens the system's file chooser: files only on S-R3 (BLD-B275 (2)). */
    async function add(name: string, text: string): Promise<void> {
      const chooser = page.waitForEvent("filechooser");
      await plus.click();
      await (await chooser).setFiles({ name, mimeType: "application/pdf", buffer: pdfWith(text) });
    }

    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t6, "/answer"));
    await expect(page.getByRole("button", { name: "Question 1, answered" })).toBeVisible();
    await expect(page.getByText(T6_QUESTIONS[0], { exact: true }).first()).toBeVisible();
    await expect(plus).toHaveAttribute("title", ATTACH_TIP);

    // The box's tool row reads the "+", then the mic (C-PROMPT.anatomy/2, BLD-B276). Nothing records until
    // she presses it, and before her first note the screen says where the voice goes (DEC-108). No note is
    // recorded here: J-TRACK/4 reads her saved answer word for word; lane C tests the capture on its own.
    const tools = page.locator(".ans-tools > button");
    await expect(tools).toHaveCount(2);
    await expect(tools.nth(0)).toHaveAccessibleName(ATTACH_ANSWER);
    await expect(tools.nth(1)).toHaveAccessibleName(SAY_ANSWER);
    await expect(tools.nth(1)).toHaveAttribute("aria-pressed", "false");
    const box = page.getByRole("textbox", { name: "Your answer to question 1" });
    await expect(box).toHaveAttribute("placeholder", ANSWER_PLACEHOLDER);
    await expect(box).toHaveValue(SAVED_ANSWER);
    await expect(page.getByText(VOICE_NOTICE, { exact: true })).toBeVisible();

    // The count she saved, as a file with the saved answer: scanned, then checked (DEC-107).
    await add(counts, "Held folios by region, October: about 120, mostly in one region.");
    await expect(rows.filter({ hasText: counts }).getByText("Checked", { exact: true })).toBeVisible({
      timeout: 30_000,
    });
    // A file with a customer detail (a synthetic number, as J-RECOVER/8) is marked with who may open it and stays;
    // it does not hold back Send (BLD-B275 (6)), which J-TRACK/4 then does.
    await add(found, "Investor called back on 9800000012 about the held folio.");
    await expect(
      rows
        .filter({ hasText: found })
        .getByText(/Only you, the review desk and the Ones Committee can open it\./),
    ).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "Question 1, answered" })).toBeVisible();
    await expectNoSeriousAxeIssues(page);
  },
);

step(
  "J-TRACK/4",
  "S-R3",
  "Answers one at a time: the saved answer, a typed one and a skip; Send 2 answers to the review desk",
  { needs: ["S-R3", "L-QUESTIONS"], changes: ["T6"] },
  async ({ page }) => {
    const t6 = await seeded("T6");
    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t6, "/answer"));
    await expect(page.getByRole("heading", { level: 1, name: "Answer the review desk" })).toBeVisible();
    await expect(
      page
        .getByText(
          new RegExp(
            `^The review desk has 3 questions about ${OPEN_Q}${esc(t6.title)}${CLOSE_Q}\\. Answer them one at a time\\. Skip any you can’t answer yet and come back before you send\\.$`,
          ),
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Question 1, answered" })).toBeVisible();

    await page.getByRole("button", { name: "Question 2, not answered yet" }).click();
    await expect(page.getByText(T6_QUESTIONS[1], { exact: true }).first()).toBeVisible();
    const box = page.getByRole("textbox", {
      name: /^(Your answer to question 2|Type your answer, or tap the mic and say it)$/,
    });
    await box.fill(TYPED_ANSWER);
    await box.press("Enter");
    await expect(page.getByText(T6_QUESTIONS[2], { exact: true }).first()).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await page.getByRole("button", { name: "Check your answers and send" }).click();

    // Checking: what she gave, word for word, and what stays open.
    await expect(page.getByText("Check your answers", { exact: true }).first()).toBeVisible();
    await expect(page.getByText(SAVED_ANSWER, { exact: true })).toBeVisible();
    await expect(page.getByText(TYPED_ANSWER, { exact: true })).toBeVisible();
    await expect(page.getByText("Not answered. It stays open until the deadline.")).toBeVisible();
    await page.getByRole("button", { name: "Send 2 answers to the review desk" }).click();

    await expect(page.getByText(new RegExp(`^Sent to the review desk, ${TIME}$`)).first()).toBeVisible();
    await expect(page.getByText("Your answers are with the review desk", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "See your idea" })).toHaveAttribute(
      "href",
      new RegExp(`${esc(ideaUrl(t6))}$`),
    );
  },
);

step(
  "J-TRACK/5",
  "S-06",
  "Sent. The review desk has your answers: each answer under its part of the idea (DEC-111)",
  { needs: ["S-06", "L-QUESTIONS", "S-R3"] },
  async ({ page }) => {
    const t6 = await seeded("T6");
    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t6));
    await expect(page.getByText(/^Sent\. The review desk has your answers\./).first()).toBeVisible();
    await expect(
      page.getByText(/Each answer was added to its part of your idea, under What you shared\./).first(),
    ).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "What you shared" })).toBeVisible();
    // The answers from J-TRACK/4, word for word, each with where it came from (S-06.layout/5).
    await expect(page.getByText(SAVED_ANSWER, { exact: true }).first()).toBeVisible();
    await expect(page.getByText(TYPED_ANSWER, { exact: true }).first()).toBeVisible();
    await expect(page.getByText(new RegExp(`^From your answer to the review desk, ${DAY}$`))).toHaveCount(2);
    await expect(page.getByRole("link", { name: "Open the conversation" }).first()).toBeVisible();
  },
);

step(
  "J-TRACK/5b",
  "S-R2",
  "The review desk reads the files with Tanvi's answer on S-R2; the one with a customer detail is marked",
  { needs: ["S-R2", "L-QUESTIONS", "L-HIDE", "BLD-B275"], after: ["J-TRACK/4a", "J-TRACK/4"] },
  async ({ page }) => {
    const t6 = await seeded("T6");
    const { counts, found } = carriedFor<AnswerFiles>("J-TRACK");
    expect(counts && found, "J-TRACK/4a's files").toBeTruthy();
    // Harish asked T6's questions; the desk reads an answer's files on S-R2 in DESK_SEES (DEC-107: a file with a
    // customer detail opens for the sharer, the review desk and the Ones Committee only).
    await signInAs(page, "harish");
    await page.goto(`/desk/ideas/${t6.ref ?? t6.uuid}`);
    const files = page.getByRole("list", { name: "Files with this answer" }).getByRole("listitem");
    await expect(files.filter({ hasText: counts ?? "" })).toBeVisible();
    await expect(files.filter({ hasText: counts ?? "" })).not.toContainText("Has a customer detail");
    await expect(files.filter({ hasText: found ?? "" })).toContainText("Has a customer detail");
    await expectNoSeriousAxeIssues(page);
  },
);

step(
  "J-TRACK/6",
  "S-H5",
  "A reminder before the deadline: the Inbox item says how long is left and leads to Answer the questions",
  { needs: ["S-H5", "C-INBOX-READER", "L-INBOX", "L-QUESTIONS", "L-NOTIFY"] },
  async ({ page }) => {
    const t6 = await seeded("T6");
    await openInbox(page, "tanvi");
    // L-INBOX.kinds "Answer reminder" (row text NOT DRAWN), from the review desk as a whole (DEC-111); its countdown
    // follows the one rule (BLD-A225): days, or HH:MM under a day.
    const reminders = inboxItem(
      page,
      "The review desk",
      String.raw`${LEFT} to answer the review desk’s questions`,
      t6.title,
    );
    // L-QUESTIONS.clock/2 reminds 1 day and 2 hours before the deadline, once each. The seed records the day-before
    // one at the load (club_seed `_day_before`); a walk that crosses 4 pm or 6 pm office time also meets the sweep's
    // next one: "2 hours before" at 4 pm for a load just before it, or "1 day before" at 6 pm for a load between 4 and
    // 6 pm, whose deadline is 6 pm the next day. So Tanvi's Inbox holds one or two, and both lead to the questions.
    const item = reminders.first();
    await expect(item).toBeVisible();
    expect(await reminders.count(), "one reminder per threshold").toBeLessThanOrEqual(2);
    await item.click();
    await expect(page.getByRole("link", { name: "Answer the questions" })).toHaveAttribute(
      "href",
      new RegExp(`${esc(ideaUrl(t6, "/answer"))}$`),
    );
  },
);

step(
  "J-TRACK/7",
  "S-06",
  "The decision arrives in the Inbox and the idea's page shows it with the reason word for word",
  { needs: ["S-H5", "C-INBOX-READER", "L-INBOX", "S-06", "L-DECIDE"] },
  async ({ page }) => {
    const t7 = await seeded("T7");
    const t8 = await seeded("T8");
    await openInbox(page, "tanvi");
    await inboxItem(page, "The review desk", "picked your idea", t7.title).click();
    await page.getByRole("link", { name: "Read the decision" }).click();
    await page.waitForURL(new RegExp(`${esc(ideaUrl(t7))}$`));

    await expect(page.getByText("Picked", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Picked. A team is being chosen to build it.").first()).toBeVisible();
    await expect(
      page
        .getByText(
          new RegExp(`^The review desk picked it on ${DAY}\\. The build team is chosen by ${DAY}\\.$`),
        )
        .first(),
    ).toBeVisible();
    // L-DECIDE.rules/3, BLD-E004: the reason, word for word, in the app.
    await expect(
      page
        .getByText(
          "This is a clear problem with a simple fix. The wording needs compliance sign-off, which the team can get.",
        )
        .first(),
    ).toBeVisible();

    // Not now names the date it comes back.
    await page.goto(ideaUrl(t8));
    await expect(
      page.getByText(new RegExp(`^Not now\\. The review desk looks at it again on ${DAY}\\.$`)).first(),
    ).toBeVisible();
    await expect(
      page
        .getByText(
          "The right idea, but fees need a pricing policy first. We will look again once that is in place.",
        )
        .first(),
    ).toBeVisible();
  },
);

step(
  "J-TRACK/8",
  "S-06",
  "The committee's window on the page; a reversal arrives with the note and the new decision, final",
  { needs: ["S-06", "L-COMMITTEE", "S-H5", "C-INBOX-READER", "L-INBOX"] },
  async ({ page }) => {
    const t7 = await seeded("T7");
    const t9 = await seeded("T9");
    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t7));
    // The seed's window ends 25 days after the run; in late December that is next year, which the page writes
    // ("Friday 1 January 2027", desk/when.py day()).
    await expect(
      page
        .getByText(
          new RegExp(
            `^The Ones Committee can review this decision until ${DAY}\\. If they change it, their note comes to your Inbox\\. After that, it stands\\.$`,
          ),
        )
        .first(),
    ).toBeVisible();

    // The reversal: Inbox → Read the note → the page with the new decision (S-06 "Reversed by the Ones Committee").
    // DEC-113 (BLD-A231): the sharer reads the Ones Committee as one, never the member's name, with no avatar.
    await page.goto("/inbox");
    await inboxItem(page, "The Ones Committee", "reversed a decision on your idea", t9.title).click();
    await expect(page.locator(".ibx-from.noav")).toContainText(
      /^The Ones Committee reversed a decision on your idea/,
    );
    await page.getByRole("link", { name: "Read the note" }).click();
    await page.waitForURL(new RegExp(`${esc(ideaUrl(t9))}$`));
    await expect(page.getByText("The Ones Committee changed the decision to picked").first()).toBeVisible();
    await expect(
      page
        .getByText(
          "“We can ask the exchange to move the reminder. Failed dividends cost more than the change.”",
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByText("The committee’s note to you").first()).toBeVisible();
    await expect(page.getByText(new RegExp(`the review desk, ${DAY}`)).first()).toBeVisible();
    await expect(page.getByText(/^This is final\./).first()).toBeVisible();
  },
);

step(
  "J-TRACK/9",
  "S-08",
  "Picked and building: the build team asks the sharer to check something by a date, in the conversation",
  { needs: ["S-H5", "C-INBOX-READER", "L-INBOX", "S-08", "L-CONVO", "L-DECIDE"] },
  async ({ page }) => {
    const a1 = await seeded("A1");
    await openInbox(page, "aparna", /^Needs you/);
    const item = inboxItem(page, "Gopal Iyengar", "asked you to check new messages", a1.title);
    await expect(item).toContainText(/By [A-Z][a-z]{2}, \d{1,2} [A-Z][a-z]{2}/);
    await item.click();
    await page.getByRole("link", { name: "Open the conversation" }).click();
    await page.waitForURL(new RegExp(`${esc(ideaUrl(a1, "/conversation"))}$`));

    await expect(page.getByRole("heading", { level: 1, name: a1.title })).toBeVisible();
    await expect(page.getByText("Your idea, being built by Gopal Iyengar’s team").first()).toBeVisible();
    await expect(
      page
        .getByText("The first pre-filled forms are ready to try. Please check them before Thursday.")
        .first(),
    ).toBeVisible();
    await expect(
      page.getByText("You, the build team and the review desk see this conversation."),
    ).toBeVisible();
    await expect(page.getByRole("textbox", { name: "Message the build team" })).toBeVisible();
  },
);

step(
  "J-TRACK/10",
  "S-06",
  "Shipped and measured: the track ends at Shipped, the Wall carries the measured difference, and the sharer is a One",
  { needs: ["S-06", "C-TRACK", "S-WALL", "L-WALL", "L-IMPACT", "L-ONES"] },
  async ({ page }) => {
    const v1 = await seeded("V1");
    await signInAs(page, "varun");
    await page.goto(ideaUrl(v1));
    await expect(page.getByRole("heading", { level: 1, name: v1.title })).toBeVisible();
    // C-TRACK.anatomy: a stage's state is its read-out suffix; at Shipped every stage is done and none is "now".
    const track = page.getByRole("list", { name: "Where it is" }).filter({ visible: true });
    await expect(track.getByText("Shipped, done", { exact: true })).toBeVisible();
    await expect(track.getByText(/, now$/)).toHaveCount(0);

    // S-WALL.impact: the live-fixes table, with the measured sentence and when it was measured.
    await page.goto("/wall");
    const impact = wallPart(
      page,
      /^(?:The Ones leaderboard|What shipped ideas (?:have )?changed(?: so far)?\.?)$/,
    );
    const row = impact.getByRole("row", { name: new RegExp(esc(v1.title)) });
    await expect(
      row.getByText("620 hours a month saved; bounced payouts down by a third", { exact: true }),
    ).toBeVisible();
    await expect(row).toContainText("30 days");

    // S-WALL.ones: Varun's card, his number beside his name ("No. 11", or the big 11 over it), and his brief.
    const ones = wallPart(page, /^The Ones$/);
    await expect(ones.getByText("Varun Chopra", { exact: true })).toBeVisible();
    await expect(ones).toContainText(
      /(?:^|\s|No\.\s?)11\s+Varun Chopra\b|\bVarun Chopra\b\W{0,3}No\.\s?11\b/,
      { useInnerText: true },
    );
    await expect(
      ones.getByText("Stopped wrong bank details before a payout goes out.", { exact: true }),
    ).toBeVisible();
  },
);

// --- Variation: withdraw at step 1, then restore -------------------------------------------------------------------------

step(
  "J-TRACK/v1",
  "S-06",
  "Withdraw while the window is open: back in your drafts, nobody else sees it; Restore it shares it again (Checking, then with the review desk)",
  { needs: ["S-06", "L-SUBMIT"], changes: ["T5"] },
  async ({ page }, info) => {
    info.setTimeout(150_000); // the wait for the check job below can take up to 120 s of it
    const t5 = await seeded("T5");
    await signInAs(page, "tanvi");
    await page.goto(ideaUrl(t5));
    // S-06.rules/2: confirms in place on the card, with an optional reason and "Withdraw it".
    await page.getByRole("button", { name: "Withdraw" }).click();
    await page.getByRole("button", { name: "Withdraw it" }).click();

    await expect(page.getByText("Withdrawn", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Withdrawn. It’s back in your drafts.").first()).toBeVisible();
    await expect(
      page
        .getByText(
          "Nobody else can see it now. No reason given. Restoring shares it again as it was, and the review desk gets it back.",
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByText("Withdrawn before review").first()).toBeVisible();

    await page.getByRole("button", { name: "Restore it" }).click();
    // L-SUBMIT.withdraw/3 and its lifecycle: restored, it is shared again (Checking) with the same reference, and one
    // submit.check job, run by this stack's worker (WORKER_ROLES has jobs), hands it to the review desk.
    await expect(page.getByRole("button", { name: "Restore it" })).toHaveCount(0);
    await expect(page.getByText(t5.ref ?? "", { exact: true }).first()).toBeVisible();
    await expectWithDesk(page);
  },
);

// --- Variation: an answer whose only file is still being checked (DEC-144 (2); BLD-G013) ------------------------------

/**
 * Z1 is Zoya's, with Harish's two questions overdue (J-REVIEW's record, which J-REVIEW/A4 gives 2 more days). One
 * worker runs the files in order, so A4 is done by now; a set past its deadline can still be answered anyway (only a
 * closed one can't, desk/asking.py). Z1 is J-TRACK's too for this row: it adds an answer and undoes nothing, and no
 * journey reads Z1 after J-TRACK (lane E, 1 Dec 2026).
 */
const Z1_QUESTION = "What would a distributor pay per report?"; // club_seed `_review`, Harish's first

/** A file's row under an answer, as whoever is signed in reads it (S-06, S-08 and S-R2 name the list the same). */
function answerFile(scope: Page | Locator, name: string): Locator {
  return scope
    .getByRole("list", { name: "Files with this answer" })
    .getByRole("listitem")
    .filter({ hasText: name });
}

step(
  "J-TRACK/v2",
  "S-R3",
  "Zoya answers with only a file, still being checked: Send doesn't wait for it; she and Harish read her answer at once, its file Being checked, never a blank answer",
  {
    needs: ["S-R3", "S-R2", "S-06", "S-08", "C-FILE", "L-QUESTIONS", "BLD-B287", "BLD-B286", "BLD-F114"],
    changes: ["Z1"],
  },
  async ({ page, browser }, info) => {
    // Two admin visits, an upload and two sign-ins: past the default 60 s, and the switch must go back on.
    info.setTimeout(150_000);
    const z1 = await seeded("Z1");
    // Seeded sent and overdue, and J-REVIEW/A4 only reminds Zoya and gives 2 more days: in the ordered run they are
    // open here, so a closed set is a break to report, not a step to skip (BLD-G014, lane A's M2 on BLD-G013).
    expect(await questionsOpen(z1), "Z1's questions are open to answer").toBe(true);
    const name = `report-price-survey-${runSeconds().toString(36)}.pdf`;

    await whileChecksWait(browser, async () => {
      await signInAs(page, "zoya");
      await page.goto(ideaUrl(z1, "/answer"));
      await expect(page.getByRole("heading", { level: 1, name: "Answer the review desk" })).toBeVisible();
      await expect(page.getByText(Z1_QUESTION, { exact: true }).first()).toBeVisible();
      const chooser = page.waitForEvent("filechooser");
      await page.getByRole("button", { name: ATTACH_ANSWER }).click();
      const survey = pdfWith("Distributors would pay about 500 rupees a report (a survey of 14).");
      await (await chooser).setFiles({ name, mimeType: "application/pdf", buffer: survey });
      // Stored, its check waiting (BLD-C237): the question counts as answered all the same (BLD-B287).
      const yours = page.getByRole("list", { name: "Your files" });
      const row = yours.getByRole("listitem").filter({ hasText: name });
      await expect(row).toContainText(CHECK_WAITS, { timeout: 30_000 });
      await expect(page.getByRole("button", { name: "Question 1, answered" })).toBeVisible();

      await page.getByRole("button", { name: "Check your answers and send" }).click();
      await page.getByRole("button", { name: "Send 1 answer to the review desk" }).click();
      await expect(page.getByText(new RegExp(`^Sent to the review desk, ${TIME}$`)).first()).toBeVisible();
      await expect(page.getByText("Your answers are with the review desk", { exact: true })).toBeVisible();

      // Zoya reads her own answer at once, never as a blank one: its file's row says Being checked, with nothing to
      // open, in the conversation (BLD-F114) and under What you shared on her idea (BLD-B287).
      await page.goto(ideaUrl(z1, "/conversation"));
      await expect(answerFile(page, name)).toContainText(BEING_CHECKED);
      await expectNothingToOpen(answerFile(page, name));
      await page.goto(ideaUrl(z1));
      const shared = page.getByRole("region", { name: "What you shared" });
      await expect(answerFile(shared, name)).toContainText(BEING_CHECKED);
      await expectNothingToOpen(answerFile(shared, name));
      // The answer itself, innermost of the items holding that row, says where it came from (S-06.layout/5). `has`
      // is read inside each item, so its locator starts from the page.
      const answer = shared.getByRole("listitem").filter({ has: answerFile(page, name) });
      await expect(answer.last()).toContainText(/From your answer to the review desk, /);
      await expectNoSeriousAxeIssues(page);
      await snap(page, info, "J-TRACK/v2", "S-06", "zoya");

      // The desk has the answer while its file is still being checked: a grey row, nothing to open (BLD-B286).
      const context = await browser.newContext();
      const desk = await context.newPage();
      try {
        await signInAs(desk, "harish");
        await desk.goto(`/desk/ideas/${z1.ref ?? z1.uuid}`);
        await expect(answerFile(desk, name).getByText(BEING_CHECKED, { exact: true })).toBeVisible();
        await expectNothingToOpen(answerFile(desk, name));
        await expectNoSeriousAxeIssues(desk);
      } finally {
        await snap(desk, info, "J-TRACK/v2", "S-R2", "harish");
        await context.close();
      }
    });
  },
);
