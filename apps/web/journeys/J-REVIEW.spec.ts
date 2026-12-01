/**
 * J-REVIEW: a reviewer reads an idea and decides (1pc-handoff/03-journeys/J-REVIEW.md). Hand-offs only; the detail of
 * each screen is in V-ACC.review (lane B).
 * Copy: reference/copy/Desk.md (S-R1), DeskIdea.md (S-R2, C-LISTEN, C-WORTH, C-PREVIEW, C-SHEET-MERGE), Status.md and
 * Inbox.md (what the sharer reads). BLD-E008: the boards' she/her for the sharer reads as the sharer's first name.
 * Cast: Kavya (sharer) is the record's sharer, Meera (reviewer) the record's reviewer, Ravi the other idea's sharer.
 * Seed: J-REVIEW changes only its own records (lib SEED); R1 is J-SIMILAR's and J-TEAMUP's and is never touched here.
 * P1 (Pallavi's, with the desk, never opened, nothing asked) walks the main path and is picked: row 1 is its first
 * open, which closes Pallavi's edit window (L-REVIEW.open/1), and "Decide on this idea" takes the panel to Deciding.
 * The ask path (A1 to A3) has a record of its own, K1 (Kiran's, at To review, never opened, no question set; lane E):
 * A1 is K1's first open, and "Ask about this" on How often queues that part's suggestion. A question set can't be
 * queued before the first open (L-REVIEW.open/1, L-QUESTIONS.ask/4), so the seed has none.
 * Z1 (Zoya's, with Harish, questions overdue) is the clock (A4); B1 (Bhavesh's, with Lavanya, both answered)
 * has its answers read (A5); Bhavesh writes to the desk with two files still being checked, one of which fails
 * (F1, F2; DEC-144 (2)); then Lavanya picks it with email switched off (6s). The merge previews Z1 from
 * T6's page (T6 is J-TRACK's and lists Z1 as similar; read only here). The desk merge (M3) joins F2
 * (Faisal's) and J2 (Jatin's), both opened by Lavanya and listing each other as similar; F2 was shared first,
 * so it leads by default (L-MERGE.desk/2).
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, type Browser, type Locator, type Page, type TestInfo } from "@playwright/test";

import { restoreSwitches, setSwitch, type SwitchState } from "../e2e/helpers";
import { withSwitchLock } from "../e2e/switch-lock";
import {
  addFailingFile,
  addFile,
  BEING_CHECKED,
  carriedFor,
  CHECK_WAITS,
  CHECKED_FOR_DETAILS,
  CHECKS_RUN_WITHIN,
  CLUB_EMAIL,
  DIDNT_PASS,
  expectClubMail,
  expectDeskCard,
  expectNoMail,
  expectNoSeriousAxeIssues,
  expectNothingToOpen,
  ideaUrl,
  mailLink,
  mailTo,
  runSeconds,
  seeded,
  signInAs,
  snap,
  step,
  whileChecksWait,
  type Person,
  type StepRef,
} from "./lib";

// --- Patterns for run-time parts of the copy ----------------------------------------------------------------------------

const DAY = String.raw`[A-Z][a-z]+day \d{1,2} [A-Z][a-z]+`; // "Wednesday 16 December"
const DAY_Y = String.raw`${DAY}(?: \d{4})?`; // "Tuesday 16 February 2027"
const TIME = String.raw`\d{1,2}(?::\d{2})? (?:am|pm)`; // "11:20 am", "6 pm"
const REF = String.raw`IDEA-\d{4}-\d{6}`;
const COUNTDOWN = String.raw`(?:\d+ days?|\d{2}:\d{2})`; // "3 days", "07:38"

/** The reason Lavanya gives when she picks P1 (J-REVIEW/6); Pallavi reads it word for word (J-REVIEW/6, /7). */
const REASON =
  "Distributors re-send these papers because the check list is kept in two places. One list fixes it.";
/** The reason Lavanya gives when she picks B1 with email off (J-REVIEW/6s); Bhavesh reads it in the app. */
const REASON_B1 =
  "Courier returns get lost in a paper log. One scan and a search box find any of them in seconds.";
const WORTH_NOTE =
  "Every distributor desk re-checks these papers, so I counted the hours across all of them.";
const WORTH_HOURS = "40 to 60";

function esc(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** S-R2 for an idea (P-ROUTES.screens: `/desk/ideas/:id`, the reference once shared). */
function deskUrl(idea: { ref: string | null; uuid: string }): string {
  return `/desk/ideas/${idea.ref ?? idea.uuid}`;
}

function rowFor(page: Page, title: string): Locator {
  return page.getByRole("row", { name: new RegExp(esc(title)) });
}

/** A control the board draws as a link and a lane may build as a button (or the other way round). */
function action(scope: Page | Locator, name: string): Locator {
  return scope.getByRole("button", { name, exact: true }).or(scope.getByRole("link", { name, exact: true }));
}

/** "Ask about How often" on the board; "Ask about this" inside the part's own region is the same control. */
function askAbout(page: Page, part: string): Locator {
  return page
    .getByRole("button", { name: `Ask about ${part}`, exact: true })
    .or(page.getByRole("region", { name: part, exact: true }).getByRole("button", { name: /^Ask/ }));
}

/** The text of `loc` once it matches `re`: its first group, or the whole match when `re` has no group. */
async function capture(loc: Locator, re: RegExp): Promise<string> {
  await expect(loc).toHaveText(re);
  const m = (await loc.innerText()).replace(/\s+/g, " ").trim().match(re);
  if (!m) throw new Error(`no match for ${re}`);
  return m[1] ?? m[0];
}

async function openDesk(page: Page, who: Person, tab: RegExp): Promise<void> {
  await signInAs(page, who);
  await page.goto("/desk");
  await expect(page.getByRole("heading", { level: 1, name: "Review desk" })).toBeVisible();
  await page.getByRole("tab", { name: tab }).click();
  await expect(page.getByRole("tab", { name: tab, selected: true })).toBeVisible();
}

/** The other person in a step (the sharer reading what the reviewer sent), in a context of their own. */
async function asOther(
  browser: Browser,
  info: TestInfo,
  who: Person,
  at: { ref: StepRef; screen: string },
  fn: (page: Page) => Promise<void>,
): Promise<void> {
  const context = await browser.newContext();
  const other = await context.newPage();
  try {
    await signInAs(other, who);
    await fn(other);
  } finally {
    await snap(other, info, at.ref, at.screen, who);
    await context.close();
  }
}

// --- J-REVIEW.main: open, read, decide (P1, Lavanya; Pallavi shared it) ----------------------------------------------

/** The panel's way into Deciding with nothing asked (J-REVIEW/5). */
function decideButton(page: Page): Locator {
  return page.getByRole("button", { name: "Decide on this idea", exact: true }).first();
}

step(
  "J-REVIEW/1",
  "S-R1",
  "To review lists the idea with its clock; Open lands on the idea and the sharer's edit window is closed",
  { needs: ["S-R1", "S-R2", "L-REVIEW", "C-TABS", "C-SORTS", "S-06", "L-SUBMIT"], changes: ["P1"] },
  async ({ page, browser }, info) => {
    const p1 = await seeded("P1");
    await openDesk(page, "lavanya", /^To review/);
    await expect(page.getByRole("button", { name: "Time left" })).toHaveAttribute("aria-pressed", "true");
    const row = rowFor(page, p1.title);
    await expect(row).toContainText("Pallavi Joshi, Distributor services, Mumbai");
    // Nothing has been asked yet (L-QUESTIONS).
    await expect(row).toContainText("No questions asked");
    await expect(row).toContainText(new RegExp(`${COUNTDOWN} to decide|Overdue by`));
    await expect(row).toContainText(new RegExp(DAY));

    await action(row, `Open: ${p1.title}`).click();
    await page.waitForURL(new RegExp(`${esc(deskUrl(p1))}$`));
    await expect(page.getByRole("heading", { level: 1, name: p1.title })).toBeVisible();
    // The row's sharer line carries into the heading block (S-R2.layout/2); BLD-E008 for the board's "by her".
    await expect(
      page
        .getByText(
          new RegExp(
            `^Shared ${DAY} by Pallavi Joshi, Distributor services, Mumbai\\. Sorting confirmed by (?:Pallavi|them): a problem to fix, Distributor services, saves time\\.$`,
          ),
        )
        .first(),
    ).toBeVisible();

    // L-REVIEW.open/1: P1 was never opened; now it is, the sharer's page is closed to edits and points to the conversation.
    await asOther(browser, info, "pallavi", { ref: "J-REVIEW/1", screen: "S-06" }, async (sharer) => {
      await sharer.goto(ideaUrl(p1));
      await expect(
        sharer
          .getByText(
            new RegExp(
              `^The review desk opened it on ${DAY}, so the idea itself can’t be changed now\\. Write to them in the conversation\\.$`,
            ),
          )
          .first(),
      ).toBeVisible();
      await expect(sharer.getByRole("button", { name: "Withdraw" })).toHaveCount(0);
    });
  },
);

step(
  "J-REVIEW/2",
  "S-R2",
  "Reads the idea: listen, the sharer's own words, each part as shared",
  { needs: ["S-R2", "C-LISTEN", "L-LISTEN", "L-REVIEW"] },
  async ({ page }) => {
    const p1 = await seeded("P1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(p1));
    await expect(page.getByText("Listen to the whole idea").first()).toBeVisible();
    await expect(page.getByRole("button", { name: /^Play the whole idea, / })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Attachments and artefacts" })).toBeVisible();
    await expect(page.getByText("Everything that came with the idea").first()).toBeVisible();

    // "Her own words" (BLD-E008): the sharer's words as written, before the draft.
    await expect(page.getByText(/^(?:Pallavi’s|Their) own words$/)).toBeVisible();
    await expect(
      page.getByText(/^As (?:Pallavi|they) wrote them on [A-Z][a-z]+, before the draft\./).first(),
    ).toBeVisible();
    await action(page, "Read").click();
    await expect(
      page.getByText("Distributors send the same empanelment papers two or three times."),
    ).toBeVisible();

    // The parts carry what the sharer gave; the way on is the panel.
    for (const part of ["The problem", "How often", "Who it affects", "What it’s worth", "Attached", "Fix"]) {
      await expect(page.getByRole("heading", { name: part, exact: true })).toBeVisible();
    }
    await expect(
      page
        .getByText(
          "Distributors are asked for empanelment papers they already sent, because the check list is kept in two places.",
        )
        .first(),
    ).toBeVisible();
    await expect(decideButton(page)).toBeVisible();
  },
);

step(
  "J-REVIEW/3",
  "S-R2",
  "Revise what it's worth: the reviewer's figures and note reach the sharer's Inbox and page",
  {
    needs: ["S-R2", "C-WORTH", "L-WORTH", "S-H5", "C-INBOX-READER", "L-INBOX", "S-06"],
    changes: ["P1"],
  },
  async ({ page, browser }, info) => {
    const p1 = await seeded("P1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(p1));
    await page.getByRole("button", { name: /^(Revise|Change) what it’s worth$/ }).click();
    await expect(page.getByText("Pallavi sees what you changed, with your note.")).toBeVisible();
    await page.getByRole("textbox", { name: /hours a month/i }).fill(WORTH_HOURS);
    await page.getByRole("textbox", { name: /^Note/ }).fill(WORTH_NOTE);
    await page.getByRole("button", { name: "Save", exact: true }).click();

    // The board's "She sees your figures next to hers." (BLD-E008): "theirs", or the name where a lane kept it.
    await expect(
      page.getByText(
        /^You’ve revised what it’s worth\. Pallavi sees your figures next to (?:theirs|Pallavi’s) when you decide\.$/,
      ),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Change what it’s worth" })).toBeVisible();
    await expect(page.getByText(`${WORTH_HOURS} hours a month`).first()).toBeVisible();

    // L-WORTH/3–4: the sharer is told at once, and sees both figures with the note.
    await asOther(browser, info, "pallavi", { ref: "J-REVIEW/3", screen: "S-H5" }, async (sharer) => {
      await sharer.goto("/inbox");
      await sharer
        .getByRole("button", {
          name: new RegExp(`^The review desk revised what your idea is worth, ${esc(p1.title)}`),
        })
        .click();
      await sharer.goto(ideaUrl(p1));
      await expect(sharer.getByText(`${WORTH_HOURS} hours a month`).first()).toBeVisible();
      await expect(sharer.getByText(WORTH_NOTE).first()).toBeVisible();
    });
  },
);

step(
  "J-REVIEW/4",
  "S-R2",
  "Similar ideas: each with its sharer and why it matches; Preview opens it in place; Merge is the way on",
  { needs: ["S-R2", "C-PREVIEW", "L-MERGE"] },
  async ({ page }) => {
    // T6 lists Z1 as similar (club_seed similar_links); both read only here.
    const t6 = await seeded("T6");
    const z1 = await seeded("Z1");
    await signInAs(page, "harish");
    await page.goto(deskUrl(t6));
    await expect(page.getByRole("heading", { level: 2, name: "Similar ideas" })).toBeVisible();
    await expect(
      page.getByText("The same problem, raised by others. Merge them so one team builds one fix.").first(),
    ).toBeVisible();
    await expect(
      page
        .getByText(new RegExp(`^${esc(z1.ref ?? "")}, Zoya Mirza, Sales, Mumbai\\. \\d+ on its crew$`))
        .first(),
    ).toBeVisible();
    await expect(page.getByText("Related: distributors waiting on us").first()).toBeVisible();

    await page.getByRole("button", { name: `Preview ${z1.title}` }).click();
    const preview = page.getByRole("dialog");
    await expect(preview).toContainText(z1.title);
    await preview.getByRole("button", { name: "Close the preview" }).click();
    await expect(preview).toBeHidden();
    await expect(page.getByRole("button", { name: `Merge with ${z1.title}` })).toBeEnabled();
    // BLD-B273, F-SPACE.targets (WCAG 2.5.8): every target in Similar ideas is 24 × 24 px or spaced clear of the next.
    const targets = await new AxeBuilder({ page }).include(".ri-sim").withRules(["target-size"]).analyze();
    expect(
      targets.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
      "Similar ideas, target size",
    ).toEqual([]);
  },
);

/** The board's "She sees your figures next to hers." after BLD-E008: "theirs", or the name where a lane kept it. */
const NEXT_TO_THEIRS = String.raw`Pallavi sees your figures next to (?:theirs|Pallavi’s)`;

step(
  "J-REVIEW/5",
  "S-R2",
  "Decide turns the panel to Deciding: three choices, the committee's window, Send; Back returns",
  { needs: ["S-R2", "L-REVIEW", "L-DECIDE"] },
  async ({ page }) => {
    const p1 = await seeded("P1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(p1));
    await expect(page.getByRole("heading", { name: "Review this idea" })).toBeVisible();
    // After J-REVIEW/3 the line says what was revised; the board's line otherwise.
    await expect(
      page
        .getByText(
          new RegExp(
            `^(?:Clear enough\\? Decide now\\. If it’s worth more than Pallavi could put into numbers, revise what it’s worth first\\. ${NEXT_TO_THEIRS}\\.|You’ve revised what it’s worth\\. ${NEXT_TO_THEIRS} when you decide\\.)$`,
          ),
        )
        .first(),
    ).toBeVisible();
    // S-R2.panel.ask: collapsed by default.
    await expect(page.getByRole("button", { name: /^Ask Pallavi first/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );

    // Nothing asked, so the way on is "Decide on this idea" (L-REVIEW.panel, J-REVIEW/5).
    await decideButton(page).click();
    await expect(page.getByRole("heading", { name: "Decide on this idea" })).toBeVisible();
    await expect(
      page.getByText("Pallavi reads your decision and your reason as soon as you send it."),
    ).toBeVisible();
    await expect(
      page.getByRole("radio", { name: /^Pick\s*Take it forward\. A build team is chosen next\.$/ }),
    ).toBeVisible();
    await expect(
      page.getByRole("radio", {
        name: /^Not now\s*Right problem, wrong time\. It comes back on a date you set\.$/,
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("radio", {
        name: /^Not picked\s*It won’t go ahead\. Say what happens to Pallavi’s words\.$/,
      }),
    ).toBeVisible();
    await expect(
      page
        .getByText(
          new RegExp(
            `^The Ones Committee can review it for 30 days\\. Until ${DAY_Y} they can reverse it, with a note that goes to Pallavi\\. After that, it stands\\.$`,
          ),
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Send decision to Pallavi" })).toBeVisible();
    // Back with nothing sent returns to where Lavanya came from (L-REVIEW.panel).
    await page.getByRole("button", { name: "Back", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Review this idea" })).toBeVisible();
    await expect(decideButton(page)).toBeVisible();
  },
);

step(
  "J-REVIEW/6",
  "S-R2",
  "Pick with a reason and Send decision to Pallavi: Pallavi reads it at once, with the committee's date",
  { needs: ["S-R2", "L-DECIDE", "L-COMMITTEE", "S-06"], changes: ["P1"] },
  async ({ page, browser }, info) => {
    const p1 = await seeded("P1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(p1));
    await decideButton(page).click();
    await page.getByRole("radio", { name: /^Pick/ }).click();
    await page.getByRole("textbox", { name: "Why are you picking it?" }).fill(REASON);
    await expect(page.getByText("Pallavi reads this word for word.")).toBeVisible();
    const until = await capture(
      page.getByText(/^The Ones Committee can review it for 30 days\./).first(),
      new RegExp(`Until (${DAY_Y}) they can reverse it`),
    );
    await page.getByRole("button", { name: "Send decision to Pallavi" }).click();
    await expect(page.getByRole("heading", { name: "Decision sent to Pallavi" })).toBeVisible();

    // L-DECIDE.rules/3, /5: the reason word for word, at once, in the app; the window's date as the reviewer saw it.
    // DEC-111: Pallavi is on neither the review desk nor the Ones Committee, so S-06 says "The review desk", not Lavanya.
    await asOther(browser, info, "pallavi", { ref: "J-REVIEW/6", screen: "S-06" }, async (sharer) => {
      await sharer.goto(ideaUrl(p1));
      await expect(sharer.getByText("Picked. A team is being chosen to build it.").first()).toBeVisible();
      // The Pick's team-chosen-by date, which the asked line repeats (L-DECIDE/6).
      const teamBy = await capture(
        sharer.getByText(new RegExp(`^The review desk picked it on ${DAY}\\b.*\\.$`)).first(),
        new RegExp(`The build team is chosen by [A-Z][a-z]+day (\\d{1,2} [A-Z][a-z]+)`),
      );
      await expect(sharer.getByText(REASON).first()).toBeVisible();
      await expect(
        sharer
          .getByText(
            `The Ones Committee can review this decision until ${until}. If they change it, their note comes to your Inbox. After that, it stands.`,
          )
          .first(),
      ).toBeVisible();

      // L-DECIDE/6 (DEC-111: it ships at launch): the sharer asks to join; the button gives way to the drawn line
      // (Status.dc.html:899) with the same date, and there is no Undo at launch although the board draws one.
      const ask = sharer.getByRole("button", { name: "Ask to join the build team" });
      await expect(ask).toBeVisible();
      await ask.click();
      await expect(
        sharer.getByText(`Asked. The build lead replies by ${teamBy}.`, { exact: true }),
      ).toBeVisible();
      await expect(ask).toHaveCount(0);
      await expect(sharer.getByRole("button", { name: /^Undo\b/ })).toHaveCount(0);
    });
  },
);

step(
  "J-REVIEW/7",
  "S-R2",
  "Decision sent to Pallavi with the committee's window; the idea is under Decided this week with the same date",
  { needs: ["S-R2", "S-R1", "L-DECIDE", "L-COMMITTEE", "L-REVIEW"] },
  async ({ page }) => {
    const p1 = await seeded("P1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(p1));
    await expect(page.getByRole("heading", { name: "Decision sent to Pallavi" })).toBeVisible();
    await expect(
      page.getByText(new RegExp(`^Today, ${TIME}\\. Pallavi has it now\\.$`)).first(),
    ).toBeVisible();
    await expect(page.getByText("Your reason, as Pallavi reads it").first()).toBeVisible();
    await expect(page.getByText(REASON).first()).toBeVisible();
    await expect(page.getByText("Open, 30 days left").first()).toBeVisible();
    const until = await capture(
      page.getByText(/^Open until /).first(),
      new RegExp(
        `^Open until (${DAY_Y})\\. The committee can extend it, up to 3 months in all, to ${DAY_Y}\\. If they reverse it, Pallavi gets their note and you see it here\\. When the window closes, the decision stands\\.$`,
      ),
    );

    // L-REVIEW.queue: the decided idea and its window, on the desk.
    await page.goto("/desk");
    await page.getByRole("tab", { name: /^Decided this week/ }).click();
    const row = rowFor(page, p1.title);
    await expect(row).toContainText(/Picked, \d{1,2} [A-Z][a-z]+/);
    await expect(row).toContainText(`Ones Committee can review it until ${until}`);
  },
);

step(
  "J-REVIEW/6e",
  "S-06",
  "Pallavi's email: the decision comes at once with the idea's title and a link, never the reason, and the link opens it",
  { needs: ["S-06", "L-NOTIFY", "L-DECIDE"], after: ["J-REVIEW/6"] },
  async ({ page }) => {
    const p1 = await seeded("P1");
    // L-NOTIFY/1, /3 (DEC-131 (1), BLD-G007): a decision always goes outside the app, at once, whatever
    // Pallavi's settings, and says what happened with a link; the words are HR's (inbox/decision.md).
    const mail = await mailTo(page, CLUB_EMAIL.pallavi, "A decision on your idea", p1.title);
    expectClubMail(mail, CLUB_EMAIL.pallavi);
    expect(mail.text).toContain("Hi Pallavi,");
    // DEC-111: the review desk as one, as on S-06, never the reviewer's name.
    expect(mail.text).toContain(`The review desk picked your idea: ${p1.title}.`);
    expect(mail.text).not.toContain("Lavanya");
    expect(mail.text).toContain("Read the decision and the reason in the app.");
    // The reason is read in the app, never in an email (L-NOTIFY/3, BLD-E004).
    expect(mail.text).not.toContain(REASON);
    expect(mail.html).not.toContain(REASON);
    const link = mailLink(mail, "Read the decision");
    expect(link.pathname).toBe(ideaUrl(p1));
    await signInAs(page, "pallavi");
    await page.goto(link.pathname);
    await expect(page.getByText("Picked. A team is being chosen to build it.").first()).toBeVisible();
    await expect(page.getByText(REASON).first()).toBeVisible();
  },
);

// --- J-REVIEW.ask: ask first (K1 for A1–A3; Z1 for the clock; B1 for answers, then 6s) ---------------

step(
  "J-REVIEW/A1",
  "S-R2",
  "Ask about this on How often opens Ask Kiran first with that part's suggestion queued",
  { needs: ["S-R2", "L-QUESTIONS", "L-REVIEW"], changes: ["K1"] },
  async ({ page }) => {
    // K1's first open: Lavanya is its reviewer from now on and Kiran's edit window closes (L-REVIEW.open/1).
    const k1 = await seeded("K1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(k1));
    await expect(page.getByRole("heading", { level: 1, name: k1.title })).toBeVisible();
    const askFirst = page.getByRole("button", { name: /^Ask Kiran first/ });
    const saved = queueSaved(page);
    await askAbout(page, "How often").click();
    await expect(askFirst).toHaveAttribute("aria-expanded", "true");
    await expect(askAbout(page, "How often")).toHaveAttribute("aria-pressed", "true");
    await expect(
      page.getByText(
        "Only if something is unclear. Ask in your own words; each question is pinned to its part of the idea, so Kiran answers it right there.",
      ),
    ).toBeVisible();
    // How often's first suggestion is queued (L-QUESTIONS.ask/3); the header counts what is listed.
    await expect(
      page.getByRole("button", {
        name: "Remove: How often does this happen: a few times a day, a week or a month?",
      }),
    ).toBeVisible();
    const n = await page.getByRole("button", { name: /^Remove: / }).count();
    await expect(askFirst).toContainText(new RegExp(`${n} questions? ready`));
    await expect(page.getByRole("button", { name: "Decide without asking" })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Send \d+ questions? to Kiran$/ })).toBeVisible();
    // BLD-B272: the queue is saved once the changes pause, so the next visit finds it (A1b).
    expect((await saved).status(), "the queue is saved").toBe(200);
  },
);

async function openAsk(page: Page): Promise<Locator> {
  const askFirst = page.getByRole("button", { name: /^Ask Kiran first/ });
  if ((await askFirst.getAttribute("aria-expanded")) !== "true") await askFirst.click();
  await expect(askFirst).toHaveAttribute("aria-expanded", "true");
  return askFirst;
}

function questionBox(page: Page): Locator {
  return page.getByRole("textbox", {
    name: /^(What would you like to ask Kiran\?|Your question for Kiran)$/,
  });
}

/** Types a question in the reviewer's own words and adds it ("Add this question", S-R2.panel.ask). */
async function addQuestion(page: Page, text: string): Promise<void> {
  await questionBox(page).fill(text);
  await page.getByRole("button", { name: "Add this question" }).click();
  await expect(page.getByRole("button", { name: `Remove: ${text}` })).toBeVisible();
}

/** A made-up PAN (synthetic, non-negotiable 11) in a question the reviewer types: the stored copy is masked (L-HIDE). */
const QUESTION_WITH_PAN = "Is this the investor with PAN AAAPZ7777Q who called the branch twice?";

/** The reviewer's queue, saved once the changes pause (PUT …/question-sets/queued, BLD-B272). */
function queueSaved(page: Page) {
  return page.waitForResponse(
    (res) =>
      res.request().method() === "PUT" && new URL(res.url()).pathname.endsWith("/question-sets/queued"),
  );
}

step(
  "J-REVIEW/A1b",
  "S-R2",
  "Back later: the questions queued are still there, folded and ready to send; one with a customer detail is kept masked",
  { needs: ["S-R2", "L-QUESTIONS", "L-HIDE"], changes: ["K1"], after: ["J-REVIEW/A1"] },
  async ({ page }) => {
    const k1 = await seeded("K1");
    const howOften = "Remove: How often does this happen: a few times a day, a week or a month?";
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(k1));
    await expect(page.getByRole("heading", { level: 1, name: k1.title })).toBeVisible();
    // L-QUESTIONS/4 (BLD-B272): A1's queue was kept; a new visit opens with it folded, ready to send.
    const askFirst = page.getByRole("button", { name: /^Ask Kiran first/ });
    await expect(askFirst).toHaveAttribute("aria-expanded", "false");
    await expect(askFirst).toContainText(/\d+ questions? ready/);
    await expect(page.getByRole("button", { name: /^Send \d+ questions? to Kiran$/ })).toBeVisible();
    await openAsk(page);
    await expect(page.getByRole("button", { name: howOften })).toBeVisible();
    const removes = page.getByRole("button", { name: /^Remove: / });
    const before = await removes.count();

    // L-HIDE, DEC-103: the question is hidden before it is stored, so the next visit reads only the masked copy.
    let saved = queueSaved(page);
    await addQuestion(page, QUESTION_WITH_PAN);
    expect((await saved).status(), "the queue is saved").toBe(200);
    await page.reload();
    await openAsk(page);
    await expect(removes).toHaveCount(before + 1);
    const masked = page.getByRole("button", { name: /^Remove: Is this the investor with PAN .*••••/ });
    await expect(masked).toBeVisible();
    await expect(page.getByText("AAAPZ7777Q")).toHaveCount(0);
    await expectNoSeriousAxeIssues(page);

    // Removing it is kept too, so A2 starts from A1's queue.
    saved = queueSaved(page);
    await masked.click();
    expect((await saved).status(), "the queue is saved").toBe(200);
    await expect(removes).toHaveCount(before);
  },
);

step(
  "J-REVIEW/A2",
  "S-R2",
  "Questions in the reviewer's own words, a suggestion added, the time to answer and its deadline before sending",
  { needs: ["S-R2", "L-QUESTIONS"], changes: ["K1"] },
  async ({ page }) => {
    const k1 = await seeded("K1");
    const typed = "Which AMCs do investors most often bring to the wrong branch?";
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(k1));
    const askFirst = await openAsk(page);
    await addQuestion(page, typed);
    const removes = page.getByRole("button", { name: /^Remove: / });
    const before = await removes.count();
    await page
      .getByRole("button", { name: /^Add: / })
      .first()
      .click();
    await expect(removes).toHaveCount(before + 1);
    const n = before + 1;
    await expect(askFirst).toContainText(`${n} questions ready`);

    // L-QUESTIONS.ask/4: 3 days by default; the deadline follows the choice and shows before sending.
    await expect(page.getByRole("radio", { name: "3 days" })).toBeChecked();
    const deadline = page.getByText(/^Kiran has until /).first();
    const threeDays = await capture(deadline, new RegExp(`^Kiran has until (${DAY}, ${TIME})\\.`));
    await page.getByRole("radio", { name: "1 week" }).click();
    await expect(deadline).not.toContainText(threeDays);
    await page.getByRole("radio", { name: "3 days" }).click();
    await expect(deadline).toContainText(threeDays);
    await expect(page.getByRole("button", { name: `Send ${n} questions to Kiran` })).toBeVisible();
  },
);

step(
  "J-REVIEW/A3",
  "S-R2",
  "Send the questions: Waiting on Kiran, the desk row moves, and Kiran's Inbox has the same deadline",
  {
    needs: ["S-R2", "S-R1", "L-QUESTIONS", "S-H5", "C-INBOX-READER", "C-QCARD", "L-INBOX"],
    changes: ["K1"],
  },
  async ({ page, browser }, info) => {
    const k1 = await seeded("K1");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(k1));
    await openAsk(page);
    const asked = "Roughly how many investors are sent on to another branch each week?";
    await addQuestion(page, asked);
    await page.getByRole("radio", { name: "3 days" }).click();
    const deadline = await capture(
      page.getByText(/^Kiran has until /).first(),
      new RegExp(`^Kiran has until (${DAY}, ${TIME})\\.`),
    );
    const send = page.getByRole("button", { name: /^Send \d+ questions? to Kiran$/ });
    const n = Number((await send.innerText()).match(/\d+/)?.[0]);
    await send.click();

    await expect(page.getByRole("heading", { name: "Waiting on Kiran" })).toBeVisible();
    await expect(page.getByText(new RegExp(`^${COUNTDOWN} to answer$`)).first()).toBeVisible();
    await expect(page.getByText(new RegExp(`^Sent today, ${TIME}\\.`)).first()).toBeVisible();

    await page.goto("/desk");
    await page.getByRole("tab", { name: /^Waiting on the sharer/ }).click();
    const row = rowFor(page, k1.title);
    await expect(row).toContainText("Kiran Bhatia, Investor service, Chennai");
    await expect(row).toContainText(new RegExp(`Not seen yet|0 of ${n} answered`));
    await expect(row).toContainText(new RegExp(`${COUNTDOWN} to answer`));

    // L-QUESTIONS.ask/5: the sharer is told; the deadline is the one the reviewer saw before sending.
    await asOther(browser, info, "kiran", { ref: "J-REVIEW/A3", screen: "S-H5" }, async (sharer) => {
      await sharer.goto("/inbox");
      await sharer.getByRole("tab", { name: /^Needs you/ }).click();
      await sharer
        .getByRole("button", {
          name: new RegExp(`^The review desk asked you ${n} questions?, ${esc(k1.title)}`),
        })
        .click();
      await expect(sharer.getByText(`Answer by ${deadline}.`).first()).toBeVisible();
      await expect(action(sharer, "Answer the questions").first()).toBeVisible();
      // C-INBOX-READER reads the set after the item opens (a second request): the question as the desk wrote it.
      await expect(sharer.getByText(asked).first()).toBeVisible();
    });
  },
);

step(
  "J-REVIEW/A4",
  "S-R1",
  "The clock: overdue on the desk and on the idea; Remind Zoya, then Give 2 more days",
  { needs: ["S-R1", "S-R2", "L-QUESTIONS", "L-REVIEW"], changes: ["Z1"] },
  async ({ page }) => {
    const z1 = await seeded("Z1");
    await openDesk(page, "harish", /^Waiting on the sharer/);
    const row = rowFor(page, z1.title);
    await expect(row).toContainText("Zoya Mirza, Sales, Mumbai");
    await expect(row).toContainText("Not seen yet");
    const overdue = await capture(
      row.getByText(/^Overdue by /).first(),
      /^Overdue by \d+ (?:minutes?|hours?|days?)$/,
    );
    await action(row, `Remind Zoya: ${z1.title}`).click();
    await expect(row).toContainText("Reminded, just now");

    // The idea's panel runs the same clock (L-QUESTIONS.clock/1, /3).
    await page.goto(deskUrl(z1));
    await expect(page.getByRole("heading", { name: "Waiting on Zoya" })).toBeVisible();
    await expect(page.getByText(overdue).first()).toBeVisible();
    await expect(page.getByText("Not answered yet").first()).toBeVisible();
    await page.getByRole("button", { name: "Give 2 more days" }).click();
    await expect(page.getByText(new RegExp(`^${COUNTDOWN} to answer$`)).first()).toBeVisible();
    // The desk's reminder was sent above; the panel offers it again or says it went (S-R1.rules/3, NOT DRAWN).
    await expect(page.getByRole("button", { name: /^(Send a reminder|Reminded, just now)$/ })).toBeVisible();
  },
);

step(
  "J-REVIEW/A5",
  "S-R2",
  "Answers back: Read answers opens each answer under its part; Decide on this idea and Back return here",
  { needs: ["S-R1", "S-R2", "L-QUESTIONS", "L-REVIEW"] },
  async ({ page }) => {
    const b1 = await seeded("B1");
    await openDesk(page, "lavanya", /^Answered, back to you/);
    const row = rowFor(page, b1.title);
    await expect(row).toContainText("Bhavesh Patel, Operations, Jaipur");
    await expect(row).toContainText(/Both answered/);
    await action(row, `Read answers: ${b1.title}`).click();
    await page.waitForURL(new RegExp(`${esc(deskUrl(b1))}$`));

    // L-QUESTIONS.answer/5: each answer under its part, with who and when.
    await expect(page.getByText("Around 60 a week.").first()).toBeVisible();
    await expect(page.getByText("Yes, one scan and a search box.").first()).toBeVisible();
    await expect(page.getByText(/^Bhavesh answered, /)).toHaveCount(2);
    const answered = page.getByRole("heading", { name: /^(All 2|Both) answered$/ });
    await expect(answered).toBeVisible();
    await expect(page.getByText(new RegExp(`^Decide by ${DAY}\\.$`)).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Ask a follow-up" })).toBeVisible();
    await page.getByRole("button", { name: "Decide on this idea" }).click();
    await expect(page.getByRole("heading", { name: "Decide on this idea" })).toBeVisible();
    await page.getByRole("button", { name: "Back", exact: true }).click();
    await expect(answered).toBeVisible();
  },
);

// --- Files still being checked (DEC-144 (2); B1's conversation, before 6s decides it; BLD-G013) --------------

/** Bhavesh's message to the review desk with his two files (F1); F2 reads what became of them. */
const HELD_NOTE = "The courier returns register for October, and the scan sheet the counter would use.";

type HeldFiles = { register: string; failing: string };

/** A file's row on a message in the conversation (S-08), as whoever is signed in reads it. */
function messageFile(page: Page, name: string): Locator {
  return page
    .getByRole("list", { name: /^Files in / })
    .getByRole("listitem")
    .filter({ hasText: name });
}

/** Each file's row on the message reads `words`, with nothing to open: no View, no link (non-negotiable 8). */
async function expectHeld(page: Page, names: readonly string[], words: string): Promise<void> {
  for (const name of names) {
    await expect(messageFile(page, name).getByText(words, { exact: true })).toBeVisible();
    await expectNothingToOpen(messageFile(page, name));
  }
}

step(
  "J-REVIEW/F1",
  "S-08",
  "Bhavesh's message goes while both its files are still being checked; Lavanya reads each file as Being checked, with nothing to open",
  { needs: ["S-08", "C-FILE", "L-CONVO", "BLD-F114", "BLD-B286"], changes: ["B1"] },
  async ({ page, browser }, info) => {
    // Two admin visits, two uploads and two sign-ins: past the default 60 s, and the switch must go back on.
    info.setTimeout(150_000);
    const b1 = await seeded("B1");
    const carried = carriedFor<HeldFiles>("J-REVIEW");
    // File names are masked like any words (L-HIDE), so the run's tag is short letters and digits.
    const tag = runSeconds().toString(36);
    const register = `courier-returns-october-${tag}.pdf`;
    const failing = `counter-scan-sheet-${tag}.md`;
    carried.register = register;
    carried.failing = failing;

    await whileChecksWait(browser, async () => {
      await signInAs(page, "bhavesh");
      await page.goto(ideaUrl(b1, "/conversation"));
      const box = page.getByRole("textbox", { name: "Message the review desk" });
      await box.fill(HELD_NOTE);
      await addFile(page, register, "Courier returns logged in October: 212, and 9 of them never found.");
      await addFailingFile(page, failing);
      // Both stored, each check waiting: the box says so on each row (BLD-C237), and Send does not wait for them.
      for (const name of [register, failing]) {
        await expect(
          page.getByRole("list", { name: "Your files" }).getByRole("listitem").filter({ hasText: name }),
        ).toContainText(CHECK_WAITS, { timeout: 30_000 });
      }
      await page.getByRole("button", { name: "Send", exact: true }).click();
      await expect(page.getByText(HELD_NOTE).last()).toBeVisible();
      await expect(box).toHaveValue("");
      await expectHeld(page, [register, failing], BEING_CHECKED); // the sender's own rows (BLD-F114)

      // DEC-144 (2): the review desk reads the message at once, and each file as a grey row it can't open.
      const context = await browser.newContext();
      const desk = await context.newPage();
      try {
        await signInAs(desk, "lavanya");
        await desk.goto(ideaUrl(b1, "/conversation"));
        await expect(desk.getByText(HELD_NOTE).last()).toBeVisible();
        await expectHeld(desk, [register, failing], BEING_CHECKED);
        await expectNoSeriousAxeIssues(desk);
      } finally {
        await snap(desk, info, "J-REVIEW/F1", "S-08", "lavanya");
        await context.close();
      }
    });
  },
);

step(
  "J-REVIEW/F2",
  "S-08",
  "Both checks run once switched back on: Lavanya opens the register, now Checked for personal details; the scan sheet didn't pass and opens for nobody",
  {
    needs: ["S-08", "C-FILE", "L-CONVO", "BLD-F114", "BLD-B286"],
    changes: ["B1"], // reading the conversation may mark it read by the desk
    after: ["J-REVIEW/F1"],
  },
  async ({ page, browser }, info) => {
    info.setTimeout(CHECKS_RUN_WITHIN + 60_000);
    const b1 = await seeded("B1");
    const { register = "", failing = "" } = carriedFor<HeldFiles>("J-REVIEW");
    expect(register && failing, "row F1 names its two files").toBeTruthy();

    // The switch went back on at the end of F1: the ticker's watch makes both checks due (BLD-C226).
    await signInAs(page, "lavanya");
    await expect(async () => {
      await page.goto(ideaUrl(b1, "/conversation"));
      await expect(messageFile(page, register).getByText(CHECKED_FOR_DETAILS, { exact: true })).toBeVisible({
        timeout: 2_000,
      });
      await expect(messageFile(page, failing).getByText(DIDNT_PASS, { exact: true })).toBeVisible({
        timeout: 2_000,
      });
    }).toPass({ timeout: CHECKS_RUN_WITHIN, intervals: [5_000] });
    const view = messageFile(page, register).getByRole("link", { name: `View ${register}` });
    const href = (await view.getAttribute("href")) ?? "";
    expect(href, "View names the file").toMatch(/^\/api\/files\/ATT-\d{4}-\d{6}\/view$/);
    expect((await page.request.get(href)).status(), "the desk opens a checked file").toBe(200);
    await expectHeld(page, [failing], DIDNT_PASS);
    await expectNoSeriousAxeIssues(page);

    // Bhavesh reads his own message (BLD-F114): the register "Checked", as his file tiles say it, with View;
    // "Checked for personal details" stays the desk's and the committee's words.
    const context = await browser.newContext();
    const sharer = await context.newPage();
    try {
      await signInAs(sharer, "bhavesh");
      await sharer.goto(ideaUrl(b1, "/conversation"));
      await expect(messageFile(sharer, register).getByText("Checked", { exact: true })).toBeVisible();
      await expect(
        messageFile(sharer, register).getByRole("link", { name: `View ${register}` }),
      ).toBeVisible();
      await expectHeld(sharer, [failing], DIDNT_PASS);
    } finally {
      await snap(sharer, info, "J-REVIEW/F2", "S-08", "bhavesh");
      await context.close();
    }
  },
);

// --- Row 6 with email switched off (B1, after A5's answers; BLD-G010) --------------------------------------

step(
  "J-REVIEW/6s",
  "S-R2",
  "With email switched off, Lavanya picks B1: Bhavesh's Inbox has it at once and no email goes; switched back on, the email comes within a minute and opens it",
  {
    needs: ["S-R2", "L-DECIDE", "S-H5", "L-INBOX", "L-NOTIFY", "S-06"],
    changes: ["B1"],
    after: ["J-REVIEW/A5"],
  },
  async ({ page, browser }, info) => {
    // Two admin visits, the worker's 10 s switch cache, 30 s with no email and up to 60 s for it: past the
    // default 60 s, and a step that times out must still reach its `finally` and put email back on.
    info.setTimeout(180_000);
    const b1 = await seeded("B1");
    const subject = "A decision on your idea";

    // DEC-133: while `comms.email` is off, email waits in the queue and the Inbox carries on. Switched on the
    // admin page, as an admin would, and always put back.
    await withSwitchLock("comms.email", async () => {
      // DEC-088: every switch starts on, so "on" is the state to put back if setSwitch fails half-way.
      let before: SwitchState = "on";
      try {
        before = await setSwitch(browser, "comms.email", "off");
        // The worker reads switches through a 10 s cache (core/killswitch.py): after it, no send sees "on".
        await new Promise((resolve) => setTimeout(resolve, 11_000));

        await signInAs(page, "lavanya");
        await page.goto(deskUrl(b1));
        await decideButton(page).click();
        await page.getByRole("radio", { name: /^Pick/ }).click();
        await page.getByRole("textbox", { name: "Why are you picking it?" }).fill(REASON_B1);
        await page.getByRole("button", { name: "Send decision to Bhavesh" }).click();
        await expect(page.getByRole("heading", { name: "Decision sent to Bhavesh" })).toBeVisible();

        // L-NOTIFY/1: the Inbox always gets it, whatever happens to email.
        await asOther(browser, info, "bhavesh", { ref: "J-REVIEW/6s", screen: "S-H5" }, async (sharer) => {
          await sharer.goto("/inbox");
          await expect(
            sharer.getByRole("button", {
              name: new RegExp(`^The review desk picked your idea, ${esc(b1.title)}, `),
            }),
          ).toBeVisible();
        });
        // comms/send.py reads the switch before every email and sends nothing while it is off.
        await expectNoMail(page, CLUB_EMAIL.bhavesh, subject, b1.title, 30_000);
      } finally {
        await restoreSwitches(browser, [["comms.email", before]]);
      }
    });

    // Back on, the waiting email goes with the worker's next send: the title and a link, never the reason or
    // Lavanya's name (L-NOTIFY/3, DEC-111), and the link opens the decision.
    const mail = await mailTo(page, CLUB_EMAIL.bhavesh, subject, b1.title);
    expectClubMail(mail, CLUB_EMAIL.bhavesh);
    expect(mail.text).toContain("Hi Bhavesh,");
    expect(mail.text).toContain(`The review desk picked your idea: ${b1.title}.`);
    expect(mail.text).not.toContain("Lavanya");
    expect(mail.text).not.toContain(REASON_B1);
    expect(mail.html).not.toContain(REASON_B1);
    const link = mailLink(mail, "Read the decision");
    expect(link.pathname).toBe(ideaUrl(b1));
    // Bhavesh in a context of his own: Lavanya is signed in on `page`, and /sign-in sends her straight on.
    await asOther(browser, info, "bhavesh", { ref: "J-REVIEW/6s", screen: "S-06" }, async (sharer) => {
      await sharer.goto(link.pathname);
      await expect(sharer.getByText("Picked. A team is being chosen to build it.").first()).toBeVisible();
      await expect(sharer.getByText(REASON_B1).first()).toBeVisible();
    });
  },
);

// --- J-REVIEW.merge: preview and merge (T6's page lists Z1; read only). The merge itself waits on the seed ------------

async function previewZ1(
  page: Page,
): Promise<{ preview: Locator; t6: string; z1Ref: string; z1Title: string }> {
  const t6 = await seeded("T6");
  const z1 = await seeded("Z1");
  await signInAs(page, "harish");
  await page.goto(deskUrl(t6));
  await page.getByRole("button", { name: `Preview ${z1.title}` }).click();
  const preview = page.getByRole("dialog");
  await expect(preview).toContainText(z1.title);
  return { preview, t6: t6.ref ?? "", z1Ref: z1.ref ?? "", z1Title: z1.title };
}

step(
  "J-REVIEW/M1",
  "S-R2",
  "Preview a similar idea next to the one under review, with Merge as its one button",
  { needs: ["S-R2", "C-PREVIEW"] },
  async ({ page }) => {
    const { preview, z1Ref } = await previewZ1(page);
    await expect(preview).toContainText(z1Ref);
    await expect(preview).toContainText("Related: distributors waiting on us");
    await expect(preview).toContainText("The problem, in their words");
    // The reviewer's view compares with the idea under review: T6's How often sits next to Z1's.
    await expect(preview).toContainText("Next to Tanvi’s");
    await expect(preview).toContainText("About 30 folios a week");
    await expect(preview).toContainText(/Zoya Mirza leads it, \d+ on its crew/);
    await expect(preview.getByRole("button", { name: "Merge", exact: true })).toBeVisible();
    await expect(preview.getByRole("button", { name: "Team up", exact: true })).toHaveCount(0);
  },
);

step(
  "J-REVIEW/M2",
  "S-R2",
  "Merge opens the sheet for the same idea: the earlier one leads, Team them up ticked, a note to both",
  { needs: ["S-R2", "C-PREVIEW", "C-SHEET-MERGE", "L-MERGE"] },
  async ({ page }) => {
    const { preview, t6, z1Ref } = await previewZ1(page);
    await preview.getByRole("button", { name: "Merge", exact: true }).click();
    // Z1 was shared before T6, so Zoya's leads by default (L-MERGE.desk/2).
    const sheet = page.getByRole("dialog", { name: `Merge with ${z1Ref}?` });
    await expect(sheet).toBeVisible();
    await expect(sheet).toContainText(
      "Tanvi’s idea joins Zoya’s. Both stay credited, and from now on the review desk decides on one idea.",
    );
    await expect(
      sheet.getByRole("radio", { name: new RegExp(`^Zoya’s leads, ${esc(z1Ref)}`) }),
    ).toBeChecked();
    await expect(
      sheet.getByRole("radio", { name: new RegExp(`^Tanvi’s leads, ${esc(t6)}`) }),
    ).not.toBeChecked();
    await expect(sheet.getByRole("checkbox", { name: /Team them up/ })).toBeChecked();
    await expect(sheet).toContainText("Tanvi joins Zoya’s crew without a request. Both are told why.");
    await expect(sheet).toContainText(
      "Both get it in their Inbox. The Ones Committee sees the merge for 30 days and can reverse it.",
    );
    await expect(sheet.getByRole("button", { name: "Merge and tell both" })).toBeEnabled();
    await sheet.getByRole("button", { name: "Close without merging" }).click();
    await expect(sheet).toBeHidden();
  },
);

step(
  "J-REVIEW/M3",
  "S-R2",
  "Merge and tell both: one idea survives, the banner says so, and the merged sharer's page points to it",
  {
    needs: ["S-R2", "C-SHEET-MERGE", "L-MERGE", "L-COMMITTEE", "S-06", "C-LISTEN"],
    changes: ["F2", "J2"],
  },
  async ({ page, browser }, info) => {
    // From J2's page; the lead is F2 by default (shared first), and Team them up is on: Jatin joins Faisal's crew.
    const f2 = await seeded("F2");
    const j2 = await seeded("J2");
    const f2Ref = esc(f2.ref ?? "");
    await signInAs(page, "lavanya");
    await page.goto(deskUrl(j2));
    await expect(page.getByRole("heading", { level: 1, name: j2.title })).toBeVisible();
    await page
      .getByRole("button", { name: /^Merge with / })
      .first()
      .click();
    const sheet = page.getByRole("dialog", { name: new RegExp(`^Merge with ${REF}\\?$`) });
    await sheet
      .getByRole("textbox")
      .fill("You both see bank changes held up by a cheque in the post. One team, one fix.");
    await sheet.getByRole("button", { name: "Merge and tell both" }).click();
    await expect(
      page
        .getByText(
          new RegExp(
            `^Merged: Jatin’s idea is now part of ${f2Ref}, and both are credited\\. Jatin is on Faisal’s crew\\. Both were told in their Inbox\\. The Ones Committee can reverse it within 30 days\\.$`,
          ),
        )
        .first(),
    ).toBeVisible();
    // The lead's row under Similar ideas reads Merged, and still does after a reload, though J2 joined F2 rather
    // than F2 joining J2 (C-SHEET-MERGE.after, L-MERGE.desk; BLD-B266).
    const leadRow = page
      .locator(".ri-sim-row")
      .filter({ has: page.getByRole("button", { name: f2.title, exact: true }) });
    await expect(leadRow.getByText("Merged", { exact: true })).toBeVisible();
    await page.reload();
    await expect(leadRow.getByText("Merged", { exact: true })).toBeVisible();
    // C-LISTEN on the merged idea's own S-R2 (DeskIdea.md state=Merged keeps the strip; BLD-B271): its heading and
    // Play, "Play the whole idea" until ready, then "…, {length}". With no device voice (CI's headless browser) the
    // strip may show "Couldn’t prepare the audio. Try again." after 3 seconds; a runner with a voice won't, so
    // neither that line nor Play's disabled state is pinned.
    const listen = page.getByRole("region", { name: "Listen to the whole idea", exact: true });
    await expect(
      listen.getByRole("heading", { name: "Listen to the whole idea", exact: true }),
    ).toBeVisible();
    await expect(listen.getByRole("button", { name: /^Play the whole idea/ })).toBeVisible();
    await asOther(browser, info, "jatin", { ref: "J-REVIEW/M3", screen: "S-06" }, async (sharer) => {
      await sharer.goto(ideaUrl(j2));
      await expect(
        sharer.getByText(new RegExp(`^Merged into ${f2Ref} by the review desk`)).first(),
      ).toBeVisible();
      await expectDeskCard(sharer);
    });
  },
);
