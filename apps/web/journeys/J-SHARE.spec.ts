/**
 * J-SHARE: share a problem for the first time (1pc-handoff/03-journeys/J-SHARE.md). Hand-offs only; the detail of
 * each screen is in V-ACC.share.
 * Copy: reference/copy/Landing.md (S-01), SignIn.md (S-02), Compose.md (S-04), ComposeResume.md (S-04B), Review.md
 * (S-05), Status.md (S-06 "Just shared"), Home.md (S-03 prompt). Teams is off (DEC-105): a line that names Teams or
 * email is checked up to the sentence before.
 * Cast: Kavya (sharer) is a new synthetic employee per run (SYN-18000 to SYN-19999, outside the seed), so nothing
 * seeded changes. Rows 1 to 3 are one person, who signs in and types; S-04 saves those words as they are typed, so
 * the same person back on S-04 would get "You have a draft from…" and "Continue that draft", which opens S-04B
 * (J-RESUME/4). Row 4 is therefore a second new person with an empty box, who types the same words and sends the
 * first message; their draft and idea carry from row 4 to row 12. Each variation has its own person too.
 * Sign-in is single sign-on only (BLD-E002): the email route is row 2b alone, waiting on `L-AUTH.email-code`.
 * Voice is on at launch (DEC-108); the "By voice" variation is still left out on S-04, as are the S1 and S2
 * experiments and the phone layouts (V-ACC), apart from v6's one look at the phone's dock and v7's at Home's hint.
 * v7 is Home's mic (WF-02, BLD-C220): a tone for a microphone, which CI's fake speech route hears as its sample.
 * Since DEC-169 (BLD-C286) nothing shows in the box while recording and there is no send: after Stop the note is
 * typed up in English into the box, to change; Continue takes it on from Home, and v7d adds it with "Add to your
 * draft" on Tell it. Sending while recording (BLD-C284, once v7c) is gone.
 * Walk items of 20 Nov: v4 and v5 are the "+" in the prompt box (DEC-124, WF-01) on Home, Share a problem and the
 * draft page; v6 is the Capture first draft page (DEC-125, WF-04), which switches `ai.all` off on the admin page and
 * always back on. Since DEC-166 (BLD-C283) Move to Review is never on the first telling, and on the draft page it is
 * in the bar at the screen's foot with "Clear"; v6 also checks the earlier draft's card under the box (BLD-C285), and
 * v9 clears a draft. v8 is a file while the assistant is off (BLD-C225 to BLD-C227): it waits for the personal details
 * check, says so, and is checked once `ai.all` is back on. Each has its own new person, so the main path's draft is
 * not touched.
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, type Locator, type Page } from "@playwright/test";

import { signIn } from "../e2e/helpers";
import {
  addFile,
  carriedFor,
  expectNoSeriousAxeIssues,
  expectWithDesk,
  openPicker,
  PLUS,
  runSeconds,
  signInAs,
  step,
  SWITCH_CACHE_WAIT,
  withSwitchOff,
} from "./lib";

// --- Run-time patterns ----------------------------------------------------------------------------------------------

// A day as the app writes it: "Friday 20 November"; in another year "Friday 1 January 2027" (BLD-G021).
const DAY = String.raw`[A-Z][a-z]+day \d{1,2} [A-Z][a-z]+(?: \d{4})?`;
const REF = String.raw`IDEA-\d{4}-\d{6}`;
const WEB_HOST = new URL(process.env.E2E_BASE_URL || "http://localhost:3000").host;
const OIDC_AUTHORIZE = `${(process.env.OIDC_ISSUER || "http://localhost:8090/default").replace(/\/$/, "")}/authorize`;
const MAILPIT = (process.env.MAILPIT_URL || "http://localhost:8025").replace(/\/$/, "");

function esc(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// --- People: new synthetic employees, one per path, fixed for the run ------------------------------------------------

type Fresh = { emp: string; first: string; name: string; email: string };

function fresh(offset: number, last: string): Fresh {
  const n = 18000 + ((runSeconds() + offset) % 2000);
  return {
    emp: `SYN-${n}`,
    first: "Journey",
    name: `Journey ${last}`,
    email: `journey.${n}.1pc@kfintech.example`,
  };
}

const SHARER = fresh(0, "Sharer");
/** Row 4 on: S-04 with nothing saved yet, so "Start my draft" sends the first message (not J-RESUME's prompt). */
const SENDER = fresh(200, "Sender");
const FROM_HOME = fresh(700, "Homeprompt");
const SIGNED_IN = fresh(1400, "Signedin");
const AREA_WAITS = fresh(500, "Areawait");
const HOME_FILES = fresh(600, "Homefiles");
const BOX_FILES = fresh(800, "Boxfiles");
const CAPTURE = fresh(1600, "Capturefirst");
const HOME_VOICE = fresh(1800, "Homevoice");
const FILE_WAIT = fresh(1900, "Filewait");
const HOME_HINT = fresh(1500, "Homehint");
/** v7d: speaks a detail on Tell it, then adds it to their draft (BLD-C286). */
const VOICE_ADD = fresh(1200, "Voiceadd");
/** v9: clears a draft from Tell it's bar (BLD-C283). */
const CLEARER = fresh(400, "Cleardraft");

async function signInAsFresh(page: Page, who: Fresh): Promise<void> {
  await signIn(page, who.emp, { email: who.email, name: who.name });
}

/** The mock identity provider's form, from S-02's "Use single sign-on" to back in the app (as e2e/helpers.signIn). */
async function singleSignOn(page: Page, who: Fresh): Promise<void> {
  await page.getByRole("button", { name: /^Use single sign-on/ }).click();
  await page.waitForURL((url) => url.href.startsWith(OIDC_AUTHORIZE));
  await page.locator('input[name="username"]').fill(who.emp);
  await page.locator('textarea[name="claims"]').fill(JSON.stringify({ email: who.email, name: who.name }));
  await page.locator('input[type="submit"]').click();
  await page.waitForURL((url) => url.host === WEB_HOST && !url.pathname.startsWith("/auth/"));
  if (new URL(page.url()).pathname === "/privacy-notice") {
    await page.getByRole("button", { name: /I have read this/ }).click();
    await page.waitForURL((url) => url.pathname !== "/privacy-notice");
  }
}

/** Landing → "Share a problem", signed out. Lands on S-02, or straight on S-04 when silent sign-on worked. */
async function shareFromLanding(page: Page): Promise<void> {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { level: 1, name: "Every fix starts with someone who noticed." }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Share a problem" }).first().click();
  await page.waitForURL(/\/(sign-in|share)(\?|$)/);
}

/** S-04's box: "Describe the problem" on the board, its placeholder the example (Compose.md Controls). */
function composeBox(page: Page) {
  return page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
}

// --- What the main path carries from row to row ------------------------------------------------------------------------

/** The sharer's own words, with a made-up PAN that S-04 hides (L-HIDE). Synthetic (non-negotiable 11). */
const WORDS =
  "Investors who change their bank mandate at the branch wait a week before the new mandate shows. " +
  "One investor with PAN AAAPZ8888Z called four times last week. It happens about 25 times a week at our branch.";
const PAN_MASKED = "PAN ••••8Z";
const DETAIL = "We raise a ticket for each one and wait two days for an answer.";

const carried = carriedFor<{ draft: string; title: string; idea: string }>("J-SHARE");

function need<K extends keyof typeof carried>(key: K, from: string): string {
  const v = carried[key];
  if (!v) throw new Error(`${from} did not leave ${key}; run the journey from the start`);
  return v;
}

/** Opens a part of Check it by its step button ("2 Sorting Suggested, not confirmed yet" on the board). */
async function openPart(page: Page, part: string): Promise<void> {
  await signInAsFresh(page, SENDER);
  await page.goto(`${need("draft", "J-SHARE/4")}/check`);
  await page.getByRole("button", { name: new RegExp(`^(?:\\d )?${part}\\b`) }).click();
}

// --- J-SHARE.steps ---------------------------------------------------------------------------------------------------

step(
  "J-SHARE/1",
  "S-01",
  "Share a problem on Landing keeps the intent and asks for sign-in only if single sign-on cannot happen silently",
  { needs: ["S-01", "S-02", "L-AUTH"] },
  async ({ page }) => {
    await shareFromLanding(page);
    if (new URL(page.url()).pathname === "/share") {
      // Silent single sign-on worked (L-AUTH.rules/1): straight into the box.
      await expect(composeBox(page)).toBeFocused();
      return;
    }
    // Single sign-on only (BLD-E002): the work email box and "Send code" are the email route (row 2b).
    await expect(page.getByRole("heading", { level: 1, name: "Sign in to 1% Club" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Use single sign-on", exact: true })).toBeEnabled();
  },
);

step(
  "J-SHARE/2",
  "S-02",
  "Single sign-on returns the person to the composer with the cursor in the box",
  { needs: ["S-01", "S-02", "L-AUTH", "S-04"] },
  async ({ page }) => {
    await shareFromLanding(page);
    if (new URL(page.url()).pathname !== "/share") await singleSignOn(page, SHARER);
    // L-AUTH.rules/4: the intent survived the trip to the identity provider.
    await expect(page).toHaveURL(/\/share$/);
    await expect(
      page.getByRole("heading", { level: 1, name: `What keeps getting in your way, ${SHARER.first}?` }),
    ).toBeVisible();
    await expect(composeBox(page)).toBeFocused();
  },
);

step(
  "J-SHARE/2b",
  "S-02",
  "Or by email code: the code arrives, Sign in, and the composer opens the same way",
  { needs: ["S-01", "S-02", "L-AUTH", "L-AUTH.email-code", "S-04"] },
  async ({ page }) => {
    const who = fresh(1000, "Emailcode");
    await shareFromLanding(page);
    await page.getByRole("textbox", { name: /Work email|name@/ }).fill(who.email);
    await page.getByRole("button", { name: "Send code" }).click();
    await expect(page.getByText("Check your email", { exact: true })).toBeVisible();
    await expect(
      page.getByText(
        new RegExp(`^We sent a 6-digit code to ${esc(who.email)}\\. It works for 10 minutes\\.`),
      ),
    ).toBeVisible();
    // The code, as the person reads it in their email (Mailpit in dev).
    const list = await (await page.request.get(`${MAILPIT}/api/v1/search?query=to:${who.email}`)).json();
    const id = String(list.messages?.[0]?.ID ?? "");
    const mail = await (await page.request.get(`${MAILPIT}/api/v1/message/${id}`)).json();
    const code = String(mail.Text ?? "").match(/\b\d{6}\b/)?.[0] ?? "";
    await page.getByRole("textbox", { name: "6-digit code" }).fill(code);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.waitForURL(/\/share$/);
    await expect(composeBox(page)).toBeFocused();
  },
);

step(
  "J-SHARE/3",
  "S-04",
  "Types the problem in their own words: it saves, the draft starts forming, and Enter starts the draft",
  { needs: ["S-04", "C-DRAFT-PANEL", "L-DRAFT", "L-HIDE"] },
  async ({ page }) => {
    await signInAsFresh(page, SHARER);
    await page.goto("/share");
    await expect(composeBox(page)).toBeFocused();
    await expect(page.getByRole("heading", { level: 2, name: "Your draft" })).toBeVisible();
    await composeBox(page).fill(WORDS);
    await expect(page.getByText(/^(Saving…|Saved at \d{1,2}:\d{2} (am|pm))$/).first()).toBeVisible();
    await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
    // From about 25 characters the parts start forming (L-DRAFT.parts).
    await expect(page.getByText("From your first sentence.").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Start my draft" })).toBeEnabled();
  },
);

step(
  "J-SHARE/4",
  "S-04B",
  "Sends the first message: the screen becomes the conversation, the words are the first message, details hidden",
  { needs: ["S-04", "S-04B", "C-DRAFT-LOADER", "C-DRAFT-PANEL", "L-DRAFT", "L-HIDE"] },
  async ({ page }) => {
    // A person with nothing saved: the empty box of row 3, with the words row 3 typed (see the Cast note above).
    await signInAsFresh(page, SENDER);
    await page.goto("/share");
    // An ID an earlier run used may hold a draft; "Start a new one" gives the empty box (J-RESUME/4).
    const startNew = page.getByRole("button", { name: "Start a new one" });
    await expect(startNew.or(composeBox(page)).first()).toBeVisible();
    if (await startNew.isVisible()) await startNew.click();
    await expect(composeBox(page)).toHaveValue("");
    await composeBox(page).fill(WORDS);
    await page.getByRole("button", { name: "Start my draft" }).click();

    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    carried.draft = new URL(page.url()).pathname;
    for (const label of ["Tell it", "Check it", "Send it"]) {
      await expect(page.getByText(label, { exact: true }).first()).toBeVisible();
    }
    // The first message is the person's own words, unmasked for them alone (DEC-103).
    await expect(page.getByText(WORDS).first()).toBeVisible();
    await expect(
      page
        .getByText(
          new RegExp(`^Hid \\d+ personal details? from everyone but you: .*${esc(PAN_MASKED)}.*\\.$`),
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "Your draft" })).toBeVisible();
  },
);

step(
  "J-SHARE/5",
  "S-04B",
  "Adds a detail: it goes into the conversation and the draft updates",
  { needs: ["S-04B", "C-DRAFT-PANEL", "L-DRAFT"], after: ["J-SHARE/4"] },
  async ({ page }) => {
    await signInAsFresh(page, SENDER);
    await page.goto(need("draft", "J-SHARE/4"));
    await page
      .getByRole("textbox", { name: "Add a detail, like how often it happens or what you tried" })
      .fill(DETAIL);
    await page.getByRole("button", { name: "Add to your draft" }).click();
    await expect(page.getByText(DETAIL, { exact: true }).first()).toBeVisible();
    await expect(page.getByText(WORDS).first()).toBeVisible();
    await expect(page.getByText(/^(Updating|Up to date)$/).first()).toBeVisible();
    await expect(page.getByText("Add a detail any time. It goes straight into the draft.")).toBeVisible();
  },
);

step(
  "J-SHARE/6",
  "S-04B",
  "Move to Review once the six parts are in: it slides on to Check it, part 1",
  { needs: ["S-04B", "S-05", "C-DRAFT-PANEL", "L-DRAFT"], after: ["J-SHARE/4"] },
  async ({ page }) => {
    await signInAsFresh(page, SENDER);
    const draft = need("draft", "J-SHARE/4");
    await page.goto(draft);
    await expect(page.getByText("Looks right? Check the sorting and send it.").first()).toBeVisible();
    const move = page
      .getByRole("link", { name: "Move to Review" })
      .or(page.getByRole("button", { name: "Move to Review" }));
    await expect(move).toBeEnabled();
    await move.click();
    await page.waitForURL(new RegExp(`${esc(draft)}/check$`));
    await expect(page.getByText("Check it, part 1 of 6")).toBeVisible();
  },
);

step(
  "J-SHARE/7",
  "S-05",
  "Part 1, Is this how you'd put it?: the title and parts from their words, the hidden detail, Looks right",
  { needs: ["S-05", "C-HIDDEN", "L-DRAFT", "L-HIDE"], after: ["J-SHARE/4"] },
  async ({ page }) => {
    await openPart(page, "Your words");
    await expect(page.getByRole("heading", { level: 1, name: "Is this how you’d put it?" })).toBeVisible();
    await expect(
      page.getByText(
        "This is what the review desk reads first. We wrote it only from your words, so change anything that isn’t right.",
      ),
    ).toBeVisible();
    const title = (await page.getByRole("heading", { level: 3 }).first().innerText()).trim();
    expect(title.length).toBeGreaterThan(0);
    carried.title = title;
    await expect(page.getByText("Hidden from everyone").first()).toBeVisible();
    await expect(page.getByText(PAN_MASKED).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Back to your words" })).toHaveAttribute(
      "href",
      new RegExp(`${esc(need("draft", "J-SHARE/4"))}$`),
    );
    await page.getByRole("button", { name: "Looks right" }).click();
    await expect(page.getByText("Check it, part 2 of 6")).toBeVisible();
  },
);

step(
  "J-SHARE/8",
  "S-05",
  "Part 2, Is it sorted right?: suggestions until confirmed; Confirm sorting records it",
  { needs: ["S-05", "L-SORT"], after: ["J-SHARE/4"] },
  async ({ page }) => {
    await openPart(page, "Sorting");
    await expect(page.getByRole("heading", { level: 1, name: "Is it sorted right?" })).toBeVisible();
    await expect(
      page.getByText(
        "Sorting decides who reviews it. We suggested these from your words. Confirm them, or change any of them.",
      ),
    ).toBeVisible();
    await expect(
      page.getByText("These are suggestions from your words. Not confirmed yet.").first(),
    ).toBeVisible();
    await expect(page.getByRole("radio", { name: "A problem to fix" })).toBeChecked();
    await page.getByRole("button", { name: "Confirm sorting" }).click();
    await expect(page.getByText("Check it, part 3 of 6")).toBeVisible();
    // L-SORT.rules/2: confirmed, so the step no longer reads as a suggestion.
    await expect(page.getByRole("button", { name: /Sorting Suggested, not confirmed yet/ })).toHaveCount(0);
  },
);

step(
  "J-SHARE/9",
  "S-05",
  "Part 3, Has someone raised this already?: similar ideas or none, and Next keeps theirs separate",
  { needs: ["S-05", "C-SIMGRID", "L-SIMILAR"], after: ["J-SHARE/4"] },
  async ({ page }) => {
    await openPart(page, "Similar ideas");
    await expect(
      page.getByRole("heading", { level: 1, name: "Has someone raised this already?" }),
    ).toBeVisible();
    await expect(
      page
        .getByText("Yours, not sent yet")
        .or(page.getByText(/^None of these the same\?/))
        .first(),
    ).toBeVisible();
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByText("Check it, part 4 of 6")).toBeVisible();
  },
);

step(
  "J-SHARE/10",
  "S-05",
  "Parts 4 to 6 are optional: Skip for now through proof, fix and who would help, to Send it",
  { needs: ["S-05", "L-HIDE"], after: ["J-SHARE/4"] },
  async ({ page }) => {
    await openPart(page, "Proof");
    await expect(page.getByRole("heading", { level: 1, name: "Anything that shows it?" })).toBeVisible();
    await expect(
      page.getByText(/We check each one for personal details before anyone else sees it\.$/).first(),
    ).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Got an idea how to solve it?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Who would help?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Ready to send?" })).toBeVisible();
  },
);

step(
  "J-SHARE/11",
  "S-05",
  "Part 7, Ready to send?: the title from part 1, the declaration, Submit creates the idea",
  { needs: ["S-05", "L-SUBMIT", "S-06"], after: ["J-SHARE/4", "J-SHARE/7"] },
  async ({ page }) => {
    await openPart(page, "Send it");
    await expect(page.getByRole("heading", { level: 1, name: "Ready to send?" })).toBeVisible();
    await expect(
      page.getByText("One last look. You can still change it until the review desk opens it."),
    ).toBeVisible();
    await expect(page.getByText(need("title", "J-SHARE/7"), { exact: true }).first()).toBeVisible();
    await expect(
      page.getByText(
        "By submitting, you confirm there’s no customer personal data in it or its files, and it’s your own work or you’ve credited others.",
      ),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Submit" })
      .or(page.getByRole("link", { name: "Submit" }))
      .click();
    await page.waitForURL(new RegExp(`/ideas/${REF}(?:\\?from=share)?$`));
    carried.idea = new URL(page.url()).pathname;
    // S-06 opens as the first arrival (from=share, S-06.rules/6, S-06.states "Just shared"; BLD-C084): the way back
    // is Home, and the shared date carries how long it took (ideapage/sharer.py: always in seconds).
    await expect(
      page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Home", exact: true }),
    ).toBeVisible();
    await expect(page.getByText(/^Done in \d+ seconds$/)).toBeVisible();
  },
);

step(
  "J-SHARE/12",
  "S-06",
  "Just shared: the reference, the title, when the desk looks, and the edit window",
  { needs: ["S-06", "C-TRACK", "L-SUBMIT"], after: ["J-SHARE/7", "J-SHARE/11"] },
  async ({ page }) => {
    await signInAsFresh(page, SENDER);
    const idea = need("idea", "J-SHARE/11");
    await page.goto(idea);
    await expect(page.getByRole("heading", { level: 1, name: need("title", "J-SHARE/7") })).toBeVisible();
    await expect(page.getByText(idea.split("/").pop() ?? "", { exact: true }).first()).toBeVisible();
    await expectWithDesk(page);
    await expect(
      page.getByText(new RegExp(`^The review desk will look at it by ${DAY}\\.`)).first(),
    ).toBeVisible();
    await expect(
      page
        .getByText(
          new RegExp(
            `^Open to changes until ${DAY}\\. Edit or withdraw it any time before the review desk opens it\\.`,
          ),
        )
        .first(),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: "Edit it" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Withdraw" })).toBeVisible();
  },
);

// --- J-SHARE.variants ------------------------------------------------------------------------------------------------

/** v10 (BLD-B298): a link the row-4 sender adds to their idea on Edit it, as the review desk reads it. The address
 * is made up (non-negotiable 11), and nothing asks its host for anything (non-negotiable 8). */
const LINK_HOST = "dashboards.example.org";
const LINK = `https://${LINK_HOST}/sip/failed-debits?view=branch`;

step(
  "J-SHARE/v10",
  "S-R2",
  "A link added on Edit it is a row on the review desk: its address as plain text, who added it, nothing to open",
  { needs: ["S-06B", "S-R2", "BLD-B298"], after: ["J-SHARE/11", "J-SHARE/12"] },
  async ({ browser, page }) => {
    const idea = need("idea", "J-SHARE/11");
    const ref = idea.split("/").pop() ?? "";
    const asked: string[] = [];
    const ask = (r: { url(): string }) => asked.push(new URL(r.url()).hostname);

    // S-06B while the edit window is open: the desk opening the idea closes it (J-REVIEW/1), so the link goes in first.
    await signInAsFresh(page, SENDER);
    page.on("request", ask);
    await page.goto(`${idea}/edit`);
    const linkBox = page.getByRole("textbox", { name: "Or paste a link to a report, dashboard or ticket" });
    await linkBox.fill(LINK);
    await page
      .locator(".ck-linkrow", { has: linkBox })
      .getByRole("button", { name: "Add link", exact: true })
      .click();
    await expect(linkBox, "the link went in").toHaveValue("", { timeout: 30_000 });
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Saved. The review desk will see the latest version.")).toBeVisible({
      timeout: 30_000,
    });
    await expectNoSeriousAxeIssues(page);

    // S-R2.left/2 and left/3: the review desk reads the link's row on Attachments and its name in the Attached part.
    const desk = await browser.newContext();
    try {
      const d = await desk.newPage();
      d.on("request", ask);
      await signInAs(d, "lavanya");
      await d.goto(`/desk/ideas/${ref}`);
      const row = d.locator('section[aria-labelledby="arts-t"] li.ri-art', { hasText: LINK_HOST });
      await expect(row).toHaveCount(1);
      await expect(row.locator(".ri-art-ic")).toHaveText("Link");
      await expect(row.locator("strong")).toContainText(`${LINK_HOST}/sip/failed-debits`);
      await expect(row.locator("strong")).toContainText("view=branch");
      await expect(row.locator(".meta")).toHaveText(`Attached by ${SENDER.first}. External link.`);
      await expect(row.getByRole("link")).toHaveCount(0);
      await expect(row.getByRole("button")).toHaveCount(0);
      await expect(row.locator(".pill")).toHaveCount(0);
      await expect(
        d.locator(".ri-part", { hasText: `One link: ${LINK_HOST}/sip/failed-debits.` }),
      ).toHaveCount(1);
      await expectNoSeriousAxeIssues(d);
    } finally {
      await desk.close();
    }
    expect(
      asked.filter((h) => h === LINK_HOST),
      "a link is never fetched",
    ).toEqual([]);
  },
);

step(
  "J-SHARE/v1",
  "S-04B",
  "From Home's prompt: the words typed on Home arrive on Tell it as the first message",
  { needs: ["S-03", "C-PROMPT", "S-04B", "C-DRAFT-PANEL", "L-DRAFT"] },
  async ({ page }) => {
    const words =
      "Branch staff retype the same nominee details into two screens for every new folio. It takes ten minutes each time.";
    await signInAsFresh(page, FROM_HOME);
    await page.goto("/home");
    await expect(
      page.getByRole("heading", { level: 1, name: `What keeps getting in your way, ${FROM_HOME.first}?` }),
    ).toBeVisible();
    await page.getByRole("textbox", { name: "Say it in your own words" }).fill(words);
    await page.getByRole("link", { name: "Continue to Share a problem" }).click();
    // P-ROUTES.graph: S-04B with the words as the first message, never back to the empty S-04.
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    await expect(page.getByText(words).first()).toBeVisible();
    await expect(page.getByText("Tell it", { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "Your draft" })).toBeVisible();
  },
);

step(
  "J-SHARE/v2",
  "S-04",
  "Already signed in: Share a problem goes straight to the box, with no sign-in",
  { needs: ["S-03", "C-SIDEBAR", "S-04"] },
  async ({ page }) => {
    await signInAsFresh(page, SIGNED_IN);
    await page.goto("/home");
    await page
      .getByRole("link", { name: /^Share a problem/ })
      .first()
      .click();
    await page.waitForURL(/\/share$/);
    await expect(
      page.getByRole("heading", { level: 1, name: `What keeps getting in your way, ${SIGNED_IN.first}?` }),
    ).toBeVisible();
    await expect(composeBox(page)).toBeFocused();
    await expect(page.getByRole("heading", { level: 1, name: "Sign in to 1% Club" })).toHaveCount(0);
  },
);

/** Words the fake draft run (LLM_MODE=fake, BLD-C197) turns into a title and a summary but no area. Synthetic. */
const NO_AREA_WORDS = "Visitors wait at reception because no meeting room shows as free.";

/** A part's value in a list of parts (S-04B's draft panel, S-06's What you shared): the <dd> after its <dt>, the
 * visible one (the phone layout's sheet may hold a second, hidden copy). */
function partValue(page: Page, label: string) {
  return page
    .locator("dt", { hasText: new RegExp(`^${esc(label)}$`) })
    .locator("xpath=following-sibling::dd[1]")
    .filter({ visible: true })
    .first();
}

step(
  "J-SHARE/v3",
  "S-05",
  "The draft can't tell the area: Move to Review is on anyway, the sorting asks for the area, and it sends",
  { needs: ["S-04B", "C-DRAFT-PANEL", "L-DRAFT", "S-05", "L-SORT", "V-FIELDS", "L-SUBMIT", "S-06"] },
  async ({ page }) => {
    await signInAsFresh(page, AREA_WAITS);
    await page.goto("/share");
    const startNew = page.getByRole("button", { name: "Start a new one" });
    await expect(startNew.or(composeBox(page)).first()).toBeVisible();
    if (await startNew.isVisible()) await startNew.click();
    await composeBox(page).fill(NO_AREA_WORDS);
    await page.getByRole("button", { name: "Start my draft" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    const draft = new URL(page.url()).pathname;

    // DEC-118: once the run is done, Move to Review is on while the area still waits for words.
    await expect(page.getByText("Up to date", { exact: true }).first()).toBeVisible({ timeout: 30_000 });
    await expect(partValue(page, "Area")).toContainText("Waiting for your words");
    const move = page.getByRole("link", { name: "Move to Review" });
    await expect(move).toBeVisible();
    await expect(page.getByText("Looks right? Check the sorting and send it.")).toBeVisible();
    await expectNoSeriousAxeIssues(page);
    await move.click();
    await page.waitForURL(new RegExp(`${esc(draft)}/check$`));
    await expect(page.getByText("Check it, part 1 of 6")).toBeVisible();
    const title = (await page.getByRole("heading", { level: 3 }).first().innerText()).trim();
    expect(title.length).toBeGreaterThan(0);
    expect(title).not.toBe("Not given.");
    await page.getByRole("button", { name: "Looks right" }).click();

    // Part 2: the words name no area and no one it affects, so neither is suggested, and Confirm sorting keeps
    // part 2 until both are picked (V-FIELDS.sorting: Send needs every field; submit/sorting.py apply()).
    await expect(page.getByText("Check it, part 2 of 6")).toBeVisible();
    const areas = page.getByRole("radiogroup", { name: "Area" });
    const affects = page.getByRole("group", { name: "Who it affects" });
    await expect(areas.getByRole("radio")).not.toHaveCount(0);
    await expect(areas.getByRole("radio", { checked: true })).toHaveCount(0);
    await expect(affects.locator('button[aria-pressed="true"]')).toHaveCount(0);
    await expectNoSeriousAxeIssues(page);
    await page.getByRole("button", { name: "Confirm sorting" }).click();
    await expect(
      page.getByText("Confirm these, or change any of them, before you send.").first(),
    ).toBeVisible();
    await expect(page.getByText("Check it, part 2 of 6")).toBeVisible();
    const operations = areas.getByRole("radio", { name: "Operations" });
    await operations.click();
    await expect(operations).toBeChecked();
    const teams = affects.getByRole("button", { name: "KFin teams" });
    await teams.click();
    await expect(teams).toHaveAttribute("aria-pressed", "true");
    await page.getByRole("button", { name: "Confirm sorting" }).click();
    await expect(page.getByText("Check it, part 3 of 6")).toBeVisible();

    // Parts 3 to 6 as in J-SHARE/9 and /10, then Send it with the title from part 1.
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Anything that shows it?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Got an idea how to solve it?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Who would help?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Ready to send?" })).toBeVisible();
    await expect(page.getByText(title, { exact: true }).first()).toBeVisible();
    await page
      .getByRole("button", { name: "Submit" })
      .or(page.getByRole("link", { name: "Submit" }))
      .click();
    await page.waitForURL(new RegExp(`/ideas/${REF}(?:\\?from=share)?$`));

    // S-06: the idea is with the review desk, under the area picked in the sorting.
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expectWithDesk(page);
    await expect(partValue(page, "Area")).toContainText("Operations");
  },
);

// --- Walk items WF-01 and WF-04: the "+" in every prompt box (DEC-124) and the Capture first draft page (DEC-125) ---

const LINK_LINE =
  "SharePoint, Teams and 1% Club links are marked internal. Anything else is marked external.";
/** DEC-107's second sentence, as J-RECOVER/8 reads it on Check it. */
const FOUND_LINE =
  /^Found a phone number(?: on page \d+)?\. Only you, the review desk and the Ones Committee can open it\.$/;

/** The box's tool row (C-PROMPT.anatomy/2) and its controls from the left. */
function toolRow(page: Page): Locator {
  return page.locator(".cfoot", { has: page.getByRole("button", { name: PLUS }) });
}
function tools(page: Page): Locator {
  return toolRow(page).locator("button, a");
}

/** A file's row in the box (C-FILE.row): the list "Your files and links", one item per file. */
function boxRow(page: Page, name: string): Locator {
  return page
    .getByRole("list", { name: "Your files and links" })
    .getByRole("listitem")
    .filter({ hasText: name });
}

/** S-04 for a new person: the empty box ("Start a new one" if an earlier run left this ID a draft, as row 4). */
async function emptyShare(page: Page): Promise<void> {
  await page.goto("/share");
  const startNew = page.getByRole("button", { name: "Start a new one" });
  await expect(startNew.or(composeBox(page)).first()).toBeVisible();
  if (await startNew.isVisible()) await startNew.click();
  await expect(composeBox(page)).toHaveValue("");
}

/**
 * S-04 for a person with an earlier draft (BLD-C285): the card with "Continue that draft" ("Continue it" on a phone)
 * sits under the prompt box, its left and right edges on the box's within 1px.
 */
async function expectEarlierDraftUnderBox(page: Page, width: 390 | 1440): Promise<void> {
  const card = page.getByRole("region", { name: "Your earlier draft" });
  await expect(card).toBeVisible();
  const name = width === 390 ? "Continue it" : "Continue that draft";
  await expect(card.getByRole("button", { name, exact: true })).toBeVisible();
  const at = await page.evaluate(() => {
    const r = (sel: string) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const b = el.getBoundingClientRect();
      return { top: b.top, bottom: b.bottom, left: b.left, right: b.right };
    };
    return {
      card: r('.cz .stage2 > .ban[aria-label="Your earlier draft"]'),
      prompt: r(".cz .stage2 > .prompt"),
    };
  });
  if (!at.card || !at.prompt) throw new Error(`BLD-C285 at ${width}px: S-04 has the card and the box`);
  expect(at.card.top, `${width}px: the card is under the box`).toBeGreaterThanOrEqual(at.prompt.bottom);
  expect(
    Math.abs(at.card.left - at.prompt.left),
    `${width}px: the card's left edge is the box's`,
  ).toBeLessThanOrEqual(1);
  expect(
    Math.abs(at.card.right - at.prompt.right),
    `${width}px: the card's right edge is the box's`,
  ).toBeLessThanOrEqual(1);
}

step(
  "J-SHARE/v4",
  "S-03",
  'Home\'s "+": the picker, a file that makes the draft, then the same file on the draft page and under Proof',
  { needs: ["S-03", "C-PROMPT.attach", "C-FILE", "S-04B", "S-05"] },
  async ({ page }, info) => {
    info.setTimeout(120_000); // the file's checks can take up to 30 s of it
    const words =
      "Walk-in investors fill the same change form twice because the branch copy and the scanned copy never match.";
    const name = "branch-change-form.pdf";
    await signInAsFresh(page, HOME_FILES);
    await page.goto("/home");
    await expect(
      page.getByRole("heading", { level: 1, name: `What keeps getting in your way, ${HOME_FILES.first}?` }),
    ).toBeVisible();
    // DEC-124: the "+" comes first in the box's tool row.
    await expect(tools(page).first()).toHaveAttribute("aria-label", PLUS);
    await expect(page.getByRole("button", { name: PLUS })).toHaveAttribute("title", PLUS);

    // The picker the Home board draws (`attachments=Picker open`).
    const picker = await openPicker(page);
    await expect(picker.getByText(/^Drop files or a folder here, or/)).toBeVisible();
    for (const label of ["browse", "Choose a folder", "Add link"]) {
      await expect(picker.getByRole("button", { name: label, exact: true })).toBeVisible();
    }
    const link = picker.getByRole("textbox", { name: "Or paste a link to a page, file or idea" });
    await expect(link).toBeVisible();
    await expect(picker.getByText(LINK_LINE)).toBeVisible();
    await expectNoSeriousAxeIssues(page);
    // Escape closes it and focus goes back to the "+".
    await link.focus();
    await expect(link).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(picker).toHaveCount(0);
    await expect(page.getByRole("button", { name: PLUS })).toBeFocused();

    // The first file makes the draft; its row is in the box and the checks pass (DEC-107: scan, then the check).
    await addFile(page, name, "Change form, branch copy and scanned copy, week 47.");
    await expect(boxRow(page, name)).toBeVisible();
    await expect(boxRow(page, name).getByText("Checked", { exact: true })).toBeVisible({ timeout: 30_000 });
    await expect(boxRow(page, name).getByRole("button", { name: `Remove ${name}` })).toBeVisible();

    // Continue: the words go into THAT draft as its first message, and the file travels with it.
    await page.getByRole("textbox", { name: "Say it in your own words" }).fill(words);
    await page.getByRole("link", { name: "Continue to Share a problem" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    const draft = new URL(page.url()).pathname;
    await expect(page.getByText(words).first()).toBeVisible();
    await expect(boxRow(page, name).getByText("Checked", { exact: true })).toBeVisible();
    await expect(tools(page).first()).toHaveAttribute("aria-label", PLUS);

    // Check it, part 4: Proof lists the same file.
    await page.goto(`${draft}/check`);
    await page.getByRole("button", { name: /^(?:\d )?Proof\b/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Anything that shows it?" })).toBeVisible();
    await expect(page.getByText(name).first()).toBeVisible();
    await expectNoSeriousAxeIssues(page);
  },
);

step(
  "J-SHARE/v5",
  "S-04B",
  'Share a problem\'s "+": a file with a customer detail opens only for you, the review desk and the Ones Committee, and stays with the draft until Remove',
  { needs: ["S-04", "S-04B", "C-PROMPT.attach", "C-FILE", "L-HIDE"] },
  async ({ page }, info) => {
    info.setTimeout(120_000); // the file's checks can take up to 30 s of it
    const words =
      "Couriers call the branch to confirm investor addresses because the dispatch list has no landmark field.";
    const name = "courier-callback-notes.pdf";
    await signInAsFresh(page, BOX_FILES);
    await emptyShare(page);
    // DEC-124: the "+" comes first in the tool row on the empty box too, before the mic and the round button.
    await expect(tools(page).first()).toHaveAttribute("aria-label", PLUS);

    // A file before any words makes the draft (C-PROMPT.attach). Synthetic number, as J-RECOVER/8.
    await addFile(page, name, "Investor called back on 9800000012 about the courier.");
    await expect(boxRow(page, name).getByText(FOUND_LINE)).toBeVisible({ timeout: 30_000 });
    await expectNoSeriousAxeIssues(page);

    // The first message: the same draft, and the row is still in the box on the draft page.
    await composeBox(page).fill(words);
    await page.getByRole("button", { name: "Start my draft" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    await expect(page.getByText(words).first()).toBeVisible();
    await expect(tools(page).first()).toHaveAttribute("aria-label", PLUS);
    await expect(boxRow(page, name).getByText(FOUND_LINE)).toBeVisible();

    // Remove takes it out of the box and off the draft.
    await boxRow(page, name)
      .getByRole("button", { name: `Remove ${name}` })
      .click();
    await expect(boxRow(page, name)).toHaveCount(0);
    await page.reload();
    await expect(page.getByText(words).first()).toBeVisible();
    await expect(page.getByText(name)).toHaveCount(0);
  },
);

step(
  "J-SHARE/v6",
  "S-04B",
  'Capture first (the assistant off): no draft panel, the conversation and the box at most 960px wide and centred; no Move to Review on the first telling, and on Tell it the one Move to Review in the bar at the foot with its line and "Clear" on its left; the earlier draft\'s card under the box on its edges; the phone keeps its dock, and Full mode brings the panel back',
  {
    needs: [
      "S-04",
      "S-04B",
      "C-PROMPT.attach",
      "C-DRAFT-PANEL",
      "L-DRAFT",
      "BLD-D032",
      "BLD-C283",
      "BLD-C285",
    ],
  },
  async ({ page, browser }, info) => {
    // Two admin visits, three waits of up to 30 s, the 11 s below and two more loads of the first telling
    // (BLD-C285): the default 60 s is too short, and a step that times out must still reach its `finally` and put
    // the switch back.
    info.setTimeout(180_000);
    const words =
      "Every month-end the branch prints the same SIP report three times because the export drops the last page.";
    let draft = "";
    const root = page.locator(".cz");
    const moveButton = page.getByRole("button", { name: "Move to Review" });
    const moveLink = page.getByRole("link", { name: "Move to Review" });

    // DEC-125 (1): Capture first is `ai.all` off. Switched on the admin page, as an admin would, and always put back.
    await withSwitchOff(
      browser,
      "ai.all",
      async () => {
        await signInAsFresh(page, CAPTURE);
        // The web reads switches through a 10-second cache, which a change clears (server/killswitch.ts).
        await expect(async () => {
          await emptyShare(page);
          await expect(root).toHaveClass(/\bcapture\b/, { timeout: 2_000 });
        }).toPass({ timeout: 30_000 });

        // DEC-166 (BLD-C283) on the first telling: the box's row starts with the "+", and there is no Move to
        // Review anywhere; "Start my draft" is the way on.
        await expect(tools(page).first()).toHaveAttribute("aria-label", PLUS);
        await expect(moveLink.or(moveButton)).toHaveCount(0);
        await expect(page.getByRole("heading", { level: 2, name: "Your draft" })).toHaveCount(0);
        await expectNoSeriousAxeIssues(page);

        await composeBox(page).fill(words);
        // Nor does Ctrl or Cmd and Enter go on to Check it from here: the words stay in the box on /share.
        await composeBox(page).press("ControlOrMeta+Enter");
        await expect(composeBox(page)).toHaveValue(words);
        expect(new URL(page.url()).pathname, "Ctrl or Cmd and Enter stays on the first telling").toBe(
          "/share",
        );
        await expect(moveLink.or(moveButton)).toHaveCount(0);
        await page.getByRole("button", { name: "Start my draft" }).click();
        await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
        draft = new URL(page.url()).pathname;
        await expect(page.getByText(words).first()).toBeVisible();
        await expect(root).toHaveClass(/\bcapture\b/);

        // DEC-130 (BLD-D032): at 1440 the conversation and the prompt box are at most 960px wide, centred in
        // the column the draft panel left (it amends DEC-125 (2), "the full width").
        const middle = async (sel: string) => {
          const box = await page.locator(sel).first().boundingBox();
          if (!box) throw new Error(`DEC-130: ${sel} has no box`);
          return { width: box.width, centre: box.x + box.width / 2 };
        };
        const column = await middle(".cz .cmain");
        for (const sel of [".cz .convo", ".cz .cdock .prompt"]) {
          const part = await middle(sel);
          const off = Math.abs(part.centre - column.centre);
          expect(part.width, `${sel} is at most 960px wide`).toBeLessThanOrEqual(960);
          expect(off, `${sel} is centred in the column`).toBeLessThanOrEqual(2);
        }

        // (2): no draft panel and nothing that forms.
        await expect(page.getByRole("heading", { level: 2, name: "Your draft" })).toHaveCount(0);
        await expect(page.getByText("Forms as you write")).toHaveCount(0);
        await expect(page.getByText(/^Couldn.t work this out\. Add it yourself\.$/)).toHaveCount(0);
        // (3), as DEC-166 (BLD-C283) has it: the box's row starts with the "+" and holds no Move to Review. The
        // one Move to Review is on the right of the bar fixed to the screen's foot, "Clear" on its left; DEC-118:
        // on once the words are saved and nothing is building, with its readiness line tied to it for screen
        // readers. Exactly one on the page.
        const bar = page.locator(".dock.cbar");
        await expect(tools(page).first()).toHaveAttribute("aria-label", PLUS);
        await expect(
          toolRow(page)
            .getByRole("link", { name: "Move to Review" })
            .or(toolRow(page).getByRole("button", { name: "Move to Review" })),
        ).toHaveCount(0);
        await expect(bar.getByRole("link", { name: "Move to Review" })).toHaveAttribute(
          "href",
          new RegExp(`${esc(draft)}/check$`),
          { timeout: 30_000 },
        );
        await expect(moveLink).toHaveAccessibleDescription("Looks right? Check the sorting and send it.");
        await expect(moveLink.or(moveButton)).toHaveCount(1);
        const clear = bar.getByRole("button", { name: "Clear", exact: true });
        await expect(clear).toBeVisible();
        const onBar = await page.evaluate(() => {
          // Plain numbers: a DOMRect's sides are getters, which do not come back out of the page.
          const r = (el: Element | null) => {
            if (!el) return null;
            const b = el.getBoundingClientRect();
            return { bottom: b.bottom, left: b.left, right: b.right };
          };
          const dock = r(document.querySelector(".dock.cbar"));
          const clearAt = r(document.querySelector(".dock.cbar .cbar-clear"));
          // Move to Review once it is on: the bar's one link, on to Check it (as the href check above).
          const move = r(document.querySelector('.dock.cbar a[href$="/check"]'));
          return { dock, clear: clearAt, move, height: window.innerHeight };
        });
        if (!onBar.dock || !onBar.clear || !onBar.move)
          throw new Error("DEC-166: the bar has Clear and Move to Review");
        expect(
          Math.abs(onBar.dock.bottom - onBar.height),
          "the bar is on the screen's foot",
        ).toBeLessThanOrEqual(1);
        expect(onBar.clear.right, '"Clear" is on the left of Move to Review').toBeLessThan(onBar.move.left);
        // (4): the rule-based hint chips stay.
        await expect(page.locator(".nexts .chip").first()).toBeVisible({ timeout: 30_000 });
        await expectNoSeriousAxeIssues(page);

        await moveLink.click();
        await page.waitForURL(new RegExp(`${esc(draft)}/check$`));
        await expect(page.getByText(/^Check it, part \d+ of \d+$/)).toBeVisible();

        // BLD-C285: back on the first telling, the person now has an earlier draft, and its card sits under the
        // box in the 960px column, on its edges (it once sat 120px to the left of the box here).
        await page.goto("/share");
        await expect(root).toHaveClass(/\bcapture\b/);
        await expectEarlierDraftUnderBox(page, 1440);
        await expectNoSeriousAxeIssues(page);

        // (5): the phone is unchanged: no Capture first layout, and Move to Review stays in its dock.
        await page.setViewportSize({ width: 390, height: 844 });
        await page.goto(draft);
        await expect(page.getByText(words).first()).toBeVisible();
        await expect(root).not.toHaveClass(/\bcapture\b/);
        await expect(moveLink.or(moveButton).filter({ visible: true }).first()).toBeVisible();
        // BLD-C285 on a phone: the card under the box too, after its count and before the privacy line.
        await page.goto("/share");
        await expectEarlierDraftUnderBox(page, 390);
        await page.setViewportSize({ width: 1440, height: 900 });
      },
      // The worker's own 10-second switch cache, waited out pass or fail, so the steps after this meet it on.
      SWITCH_CACHE_WAIT,
    );

    // (6): Full mode brings today's design back.
    await page.goto(draft);
    await expect(root).not.toHaveClass(/\bcapture\b/);
    await expect(page.getByRole("heading", { level: 2, name: "Your draft" })).toBeVisible();
  },
);

// --- Walk item WF-02: the mic in Home's box (BLD-C220) ----------------------------------------------------------------

/** What CI's fake speech route hears for every 5 seconds of audio (services/worker/gateway/speech.py FAKE_SAMPLE). */
const HEARD =
  "Branch staff type every change of bank form twice because the scanned copy is hard to read, and it adds a day to each request.";

/** CI's browser has no microphone; this one plays a steady tone, which the fake route hears as HEARD. Synthetic. */
async function toneMicrophone(page: Page): Promise<void> {
  await page.addInitScript(() => {
    if (!navigator.mediaDevices) return;
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext();
      const tone = ctx.createOscillator();
      const out = ctx.createMediaStreamDestination();
      tone.connect(out);
      tone.start();
      return out.stream;
    };
  });
}

/** Since DEC-169 nothing shows in the box while recording, so the fake route has heard HEARD once Stop's clock
 * ("Stop, 0:07"; the time is shown, not read) is past its 5 seconds, with room for audio still on its way. */
async function heardEnough(stop: Locator): Promise<void> {
  await expect(stop).toHaveText(/^Stop, 0:(?:0[7-9]|[1-5]\d)$/, { timeout: 30_000 });
}

/** What the row's status line says from now on (C-PROMPT.voice, DEC-169), kept as it changes: the fake route types a
 * note up in moments, so "Typing it up in English…" can be gone before a look at the screen would find it. */
async function statusSaid(page: Page): Promise<() => Promise<string[]>> {
  await page.evaluate(() => {
    const w = window as Window & { journeySaid?: string[] };
    const said: string[] = [];
    w.journeySaid = said;
    const read = () => {
      for (const el of Array.from(document.querySelectorAll('[role="status"]'))) {
        const text = (el.textContent ?? "").trim();
        if (text && !said.includes(text)) said.push(text);
      }
    };
    read();
    new MutationObserver(read).observe(document.body, {
      subtree: true,
      childList: true,
      characterData: true,
    });
  });
  return () => page.evaluate(() => (window as Window & { journeySaid?: string[] }).journeySaid ?? []);
}

/** axe without the reflow check's 320 px resize, for a state a resize would end: Home's box crosses its phone layout
 * at 640 px (compose.tsx `useIsPhone`) and would remount mid-recording. The same tags and bar as e2e/helpers. */
async function axeInPlace(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const blocking = results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  expect(blocking, `axe on ${page.url()}`).toEqual([]);
}

type Rect = { x: number; y: number; width: number; height: number };

function overlaps(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/** The hint sits over the round button: wholly above it, across its middle. */
function over(hint: Rect, round: Rect): boolean {
  const middle = round.x + round.width / 2;
  return hint.y + hint.height <= round.y && hint.x <= middle && middle <= hint.x + hint.width;
}

/**
 * After a resize, waits for the page to settle: two frames, as lib.ts's axe check waits for a remount after a
 * media query change, then until Home's box reads the same on two frames in a row (at most 30 more). Read any
 * sooner, the box can still be mid-change in a narrower column, where its hint clears more than it does once
 * settled (v7's flake of 22 Nov, BLD-G009).
 */
async function settled(page: Page): Promise<void> {
  await page.evaluate(async () => {
    const frame = () => new Promise((done) => requestAnimationFrame(done));
    const read = () => {
      const box = document.querySelector(".hm-prompt");
      const hint = box?.querySelector(".vhint");
      return JSON.stringify([box?.getBoundingClientRect(), hint?.getBoundingClientRect()]);
    };
    await frame();
    await frame();
    let last = read();
    for (let i = 0; i < 30; i += 1) {
      await frame();
      const now = read();
      if (now === last) return;
      last = now;
    }
  });
}

/** Home's box as laid out now: its hint, its "+" and its round button. */
async function homeBox(page: Page): Promise<{ hint: Rect; plus: Rect; round: Rect }> {
  const at = await page.evaluate(
    ({ plusName, roundName }) => {
      const prompt = document.querySelector(".hm-prompt");
      const rect = (el: Element | null | undefined) => {
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      };
      return {
        hint: rect(prompt?.querySelector(".vhint")),
        plus: rect(prompt?.querySelector(`button[aria-label="${plusName}"]`)),
        round: rect(prompt?.querySelector(`button[aria-label="${roundName}"]`)),
      };
    },
    { plusName: PLUS, roundName: "Tap to start speaking" },
  );
  if (!at.hint || !at.plus || !at.round) {
    throw new Error('Home\'s box has its hint, its "+" and its round button');
  }
  return { hint: at.hint, plus: at.plus, round: at.round };
}

step(
  "J-SHARE/v7",
  "S-04B",
  'Home\'s mic: the round button in the empty box, its hint over it on arrival and clear of the "+" on a phone; a tap makes the draft once; while recording only Stop and its clock, the box empty; after Stop the note is typed up in English into the box to change, and Continue takes it to Share a problem',
  { needs: ["S-03", "C-PROMPT.voice", "L-DRAFT.voice", "S-04B", "BLD-C220", "BLD-C284", "BLD-C286"] },
  async ({ page }, info) => {
    info.setTimeout(120_000); // about 5 seconds of tone for the fake route to hear, then the note is finished
    await toneMicrophone(page);
    // Reduced motion keeps the hint still (no slide in), so its place reads the same on every frame. It
    // still goes at 5.9 s (BLD-C240, which v7b times); the checks of its place below come in the first
    // seconds.
    await page.emulateMedia({ reducedMotion: "reduce" });
    const made: string[] = [];
    page.on("request", (r) => {
      if (r.method() === "POST" && new URL(r.url()).pathname === "/api/drafts") made.push(r.url());
    });
    await signInAsFresh(page, HOME_VOICE);
    await page.goto("/home");
    const box = page.getByRole("textbox", { name: "Say it in your own words" });
    const round = page.getByRole("button", { name: "Tap to start speaking", exact: true });
    const hint = page.locator(".hm-prompt .vhint");
    await expect(box).toHaveValue("");
    await expect(round).toBeVisible();
    await expect(hint).toContainText("Tap to start speaking");
    await expect(hint).toContainText("Not recording until you do");
    // DEC-128: Home lets its own origin use the microphone (where the browser can say).
    const allowed = await page.evaluate(() => {
      const d = document as Document & { featurePolicy?: { allowsFeature(feature: string): boolean } };
      return d.featurePolicy ? d.featurePolicy.allowsFeature("microphone") : null;
    });
    expect(allowed, "DEC-128: the microphone is allowed on Home").not.toBe(false);
    // On arrival the hint sits over the round button (C-PROMPT.voice, both Home boards).
    await settled(page);
    const desk = await homeBox(page);
    expect(over(desk.hint, desk.round), "on arrival the hint sits over the round button").toBe(true);

    // Lane D's QA: on a phone the hint (about 200 px, two lines) sits over the round button and clear of the
    // "+". While it shows it may cover the box's first line, as the PhoneHome drawing does (lane D, 22 Nov,
    // BLD-G009); when it goes, and that it goes while the box has focus, is BLD-C240, which v7b pins.
    await page.setViewportSize({ width: 360, height: 780 });
    await settled(page);
    await expect(round).toBeVisible();
    await expect(hint).toBeVisible();
    const phone = await homeBox(page);
    expect(over(phone.hint, phone.round), "on a phone the hint sits over the round button").toBe(true);
    expect(overlaps(phone.hint, phone.plus), 'the hint covers the "+"').toBe(false);
    await page.setViewportSize({ width: 1440, height: 900 });
    await expectNoSeriousAxeIssues(page);

    // A tap makes Home's draft, before any audio, and records (C-PROMPT.voice). While recording (BLD-C284, DEC-169)
    // the row is the recording bar only: "Stop" with its running time, not read, and "Listening. Up to 3 minutes.";
    // no mic, no "+" and no send, and the box stays empty and can't be typed in.
    const said = await statusSaid(page);
    await round.click();
    const stop = page.getByRole("button", { name: "Stop", exact: true });
    await expect(stop).toBeVisible();
    await expect(stop).not.toHaveAttribute("aria-pressed");
    await expect(page.getByRole("button", { name: "Speak instead" })).toHaveCount(0);
    await expect(page.getByText("Listening. Up to 3 minutes.").first()).toBeVisible();
    const send = page
      .getByRole("button", { name: "Continue to Share a problem" })
      .or(page.getByRole("link", { name: "Continue to Share a problem" }));
    await expect(send).toHaveCount(0);
    await expect(page.locator(".hm-prompt").getByRole("button", { name: PLUS })).toHaveCount(0);
    await expect(box).toHaveValue("");
    await expect(box).not.toBeEditable();
    await axeInPlace(page);
    // About 5 seconds of tone is heard as HEARD; nothing of it shows until Stop.
    await heardEnough(stop);
    await expect(box).toHaveValue("");
    await stop.click();

    // DEC-169: "Typing it up in English…", then the note lands in Home's box in English, editable, with the small mic
    // back; Home stays (BLD-C284).
    await expect(box).toHaveValue(new RegExp(esc(HEARD)), { timeout: 30_000 });
    expect(await said(), "the row said it was typing the note up").toContain("Typing it up in English…");
    await expect(page.getByRole("button", { name: "Speak instead" })).toBeVisible({ timeout: 30_000 });
    await expect(stop).toHaveCount(0);
    await expect(box).toBeEditable();
    expect(new URL(page.url()).pathname, "Stop leaves the note on Home").toBe("/home");
    await axeInPlace(page);

    // Continue takes the note on to Share a problem, as the draft's message, from the one draft the tap made.
    await page.getByRole("link", { name: "Continue to Share a problem" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/, { timeout: 30_000 });
    await expect(page.getByText(HEARD).first()).toBeVisible();
    expect(made, "Home makes one draft").toHaveLength(1);
    await expectNoSeriousAxeIssues(page);
  },
);

/**
 * How Home's hint went (BLD-C240): when it could no longer be seen, in ms on the page's animation
 * timeline since it was drawn; whether it faded or moved on the way; and how many way-out clocks it had
 * (one, unless it was drawn again).
 */
type HintRun = { goneAt: number; faded: boolean; moved: boolean; clocks: number };

/**
 * Reads Home's hint in the page, frame by frame, until its way out (compose.css: czHintOut, or czHintGone
 * under reduced motion) has run to its end and nothing of it can be seen: hidden, or at an opacity under
 * 0.01. The opacity ends the wait so that a hint left "visible" at no opacity fails on the step's
 * toBeHidden, not on a timeout: Chromium ends the 0.01 ms reduced-motion way out (F-MOTION.reduced) a
 * hair short of its last frame (CI 45128423160), so czHintGone is hidden at both ends. The time is read
 * on the frame that finds it gone, not from the animation's own clock, which stops at its end.
 */
async function hintRun(page: Page): Promise<HintRun> {
  return page.evaluate(async () => {
    const hint = document.querySelector(".hm-prompt .vhint");
    if (!hint) throw new Error("Home's hint is on screen");
    const waysOut = ["czHintOut", "czHintGone"];
    const isOut = (a: Animation): a is CSSAnimation =>
      a instanceof CSSAnimation && waysOut.includes(a.animationName);
    const out = hint.getAnimations().find(isOut);
    if (!out) throw new Error(`the hint has its way out (${waysOut.join(" or ")})`);
    const delay = Number(out.effect?.getTiming().delay ?? 0);
    const frame = () => new Promise((done) => requestAnimationFrame(done));
    const until = performance.now() + 15_000;
    let faded = false;
    let moved = false;
    const clocks = new Set<Animation>([out]);
    while (performance.now() < until) {
      if (!hint.isConnected) throw new Error("the hint was drawn again, which starts its clock again");
      for (const a of hint.getAnimations()) {
        if (isOut(a)) clocks.add(a);
      }
      const style = getComputedStyle(hint);
      const opacity = Number(style.opacity);
      if (out.playState === "finished" && (style.visibility === "hidden" || opacity < 0.01)) {
        const goneAt = Number(document.timeline.currentTime) - Number(out.startTime);
        return { goneAt, faded, moved, clocks: clocks.size };
      }
      if (style.transform !== "none") moved = true;
      // A fade is an opacity part way, once the way out has begun (the way in fades too, before 1.25 s).
      if (Number(out.currentTime) >= delay && opacity > 0.01 && opacity < 0.99) faded = true;
      await frame();
    }
    // What the browser holds for the hint when it has not gone: its way-out clock and the styles in force.
    const style = getComputedStyle(hint);
    const timing = out.effect?.getComputedTiming();
    const seen = {
      clocks: clocks.size,
      live: hint.getAnimations().includes(out),
      state: out.playState,
      at: out.currentTime,
      started: out.startTime,
      timeline: document.timeline.currentTime,
      timing: out.effect?.getTiming(),
      progress: timing?.progress,
      end: timing?.endTime,
      css: [
        style.visibility,
        style.opacity,
        style.animationName,
        style.animationDelay,
        style.animationDuration,
        style.animationFillMode,
      ],
    };
    throw new Error(`the hint was still there after 15 s: ${JSON.stringify(seen)}`);
  });
}

step(
  "J-SHARE/v7b",
  "S-03",
  "Home's hint goes on its own by about 6.4 s, goes while a phone's box has focus, stays away once anything is typed, and under reduced motion goes at once without moving",
  { needs: ["S-03", "C-PROMPT.voice", "BLD-C220", "BLD-C240"] },
  async ({ page }, info) => {
    info.setTimeout(90_000); // three loads of Home and two waits of about 6.4 s for the hint to go
    await signInAsFresh(page, HOME_HINT);
    await page.goto("/home");
    const box = page.getByRole("textbox", { name: "Say it in your own words" });
    const round = page.getByRole("button", { name: "Tap to start speaking", exact: true });
    const hint = page.locator(".hm-prompt .vhint");

    // On arrival the hint shows. On the desk the box's focus leaves it there: the focus rule is a phone's.
    await expect(hint).toBeVisible();
    await box.focus();
    await expect(box).toBeFocused();
    await expect(hint).toBeVisible();
    // From 5.9 s it fades for 0.45 s, and then it is gone.
    const desk = await hintRun(page);
    expect(desk.goneAt, "the hint stays until 5.9 s and fades for 0.45 s").toBeGreaterThanOrEqual(6_349);
    expect(desk.goneAt, "gone by about 6.4 s").toBeLessThan(6_650);
    expect(desk.faded, "it fades on the way out").toBe(true);
    expect(desk.clocks, "its clock started once, on arrival").toBe(1);
    await expect(hint, "gone means hidden, so a screen reader does not read it either").toBeHidden();

    // On a phone (PhoneHome) it goes while the words box has focus, and shows again once the focus leaves.
    await page.setViewportSize({ width: 360, height: 780 });
    await page.reload();
    await expect(hint).toBeVisible();
    await box.focus();
    await expect(hint).toBeHidden();
    await box.blur();
    await expect(hint).toBeVisible();

    // Once anything is typed it stays away, even after the box is cleared (the board's `!draft && !typed`),
    // and the round button is the microphone again, at either width.
    await box.fill("Forms");
    await expect(hint).toHaveCount(0);
    await box.fill("");
    await box.blur();
    await expect(round).toBeVisible();
    await expect(hint).toHaveCount(0);
    await page.setViewportSize({ width: 1440, height: 900 });
    await expect(round).toBeVisible();
    await expect(hint).toHaveCount(0);

    // Reduced motion (F-MOTION.reduced) takes the movement, not the hint: it shows, still, for the same 5.9 s
    // and then goes at once, with no fade.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload();
    await expect(hint).toBeVisible();
    const still = await hintRun(page);
    expect(still.moved, "it never moves").toBe(false);
    expect(still.faded, "it goes at once, with no fade").toBe(false);
    expect(still.goneAt, "it stays until 5.9 s").toBeGreaterThanOrEqual(5_900);
    expect(still.goneAt, "gone by about 6.4 s").toBeLessThan(6_400);
    expect(still.clocks, "its clock started once, on arrival").toBe(1);
    await expect(hint, "hidden, not only see-through (BLD-C240 follow-up, czHintGone)").toBeHidden();
    await expectNoSeriousAxeIssues(page);
  },
);

step(
  "J-SHARE/v7d",
  "S-04B",
  'Tell it\'s mic: no "Add to your draft" while recording; after Stop the note is typed up in English into the box, to change, and "Add to your draft" adds it to the draft as one message',
  { needs: ["S-04B", "C-PROMPT.voice", "L-DRAFT.voice", "BLD-C284", "BLD-C286"] },
  async ({ page }, info) => {
    info.setTimeout(120_000); // the first run of the draft, then about 7 seconds of tone and the note
    await toneMicrophone(page);
    const words =
      "Investors call the branch twice about a failed SIP debit because the message gives only a code.";
    await signInAsFresh(page, VOICE_ADD);
    await emptyShare(page);
    await composeBox(page).fill(words);
    await page.getByRole("button", { name: "Start my draft" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    const draft = new URL(page.url()).pathname;
    await expect(page.getByText(words).first()).toBeVisible();
    await expect(page.getByText("Up to date", { exact: true }).first()).toBeVisible({ timeout: 30_000 });
    const added: string[] = [];
    page.on("request", (r) => {
      if (
        r.method() === "POST" &&
        new URL(r.url()).pathname === `/api${draft.replace(/^\/share/, "/drafts")}/messages`
      ) {
        added.push(r.url());
      }
    });

    // The small mic records (DEC-169): the recording bar only, no "Add to your draft", the box empty and read-only.
    const box = page.getByRole("textbox", {
      name: "Add a detail, like how often it happens or what you tried",
    });
    const said = await statusSaid(page);
    await page.getByRole("button", { name: "Speak instead" }).click();
    const stop = page.getByRole("button", { name: "Stop", exact: true });
    await expect(stop).toBeVisible();
    const add = page.getByRole("button", { name: "Add to your draft" });
    await expect(add).toHaveCount(0);
    await expect(box).toHaveValue("");
    await expect(box).not.toBeEditable();
    await heardEnough(stop);
    await stop.click();

    // "Typing it up in English…", then the note in the box, editable, and nothing sent until the person sends it.
    await expect(box).toHaveValue(new RegExp(esc(HEARD)), { timeout: 30_000 });
    expect(await said(), "the row said it was typing the note up").toContain("Typing it up in English…");
    await expect(box).toBeEditable();
    expect(added, "nothing is added before the person sends it").toHaveLength(0);
    await expect(add).toBeVisible();
    await add.click();

    // One message with the heard words, the box empty, still Tell it.
    await expect(box).toHaveValue("", { timeout: 30_000 });
    await expect(page.getByText(HEARD).first()).toBeVisible();
    expect(added, "one message added to the draft").toHaveLength(1);
    expect(new URL(page.url()).pathname, "it stays on Tell it").toBe(draft);
    // Saved: a reload brings the message back.
    await page.reload();
    await expect(page.getByText(HEARD).first()).toBeVisible();
    await expect(page.getByText(words).first()).toBeVisible();
    await expectNoSeriousAxeIssues(page);
  },
);

// --- A2: a file while the assistant is off (BLD-C225 to BLD-C227) -----------------------------------------------------

/** BLD-C227: a checking file's line while its personal details check waits for the assistant (check/model.ts
 * `rowView`, from the FileItem's `problem` while `checks.waiting_for` is "gatekeeper"), in the box and on Proof. */
const WAIT_LINE = "Waiting for the personal details check. It runs when the assistant is back.";

step(
  "J-SHARE/v8",
  "S-04B",
  "Capture first: a file waits for the personal details check, says so on the draft page and in Proof, never fails, and is checked once the assistant is back",
  { needs: ["S-04", "S-04B", "S-05", "C-PROMPT.attach", "C-FILE", "L-HIDE", "BLD-C225"] },
  async ({ page, browser }, info) => {
    // Two admin visits, the waits while off, the 11 s below and up to 80 s for the switch-on re-queue (the watch's
    // 60 s gate on a 20 s poll, BLD-C226), then the check itself. A step that times out must still put the switch back.
    info.setTimeout(300_000);
    const words =
      "Branch staff scan the same change of bank form twice because the first scan is too faint to read at the desk.";
    const name = `bank-form-scan-notes-${runSeconds().toString(36)}.pdf`;
    const waiting = boxRow(page, name).getByText(WAIT_LINE, { exact: true });
    const checked = boxRow(page, name).getByText("Checked", { exact: true });
    let draft = "";

    // DEC-125 (1): Capture first is `ai.all` off, switched on the admin page and always put back (BLD-G004).
    await withSwitchOff(
      browser,
      "ai.all",
      async () => {
        await signInAsFresh(page, FILE_WAIT);
        // The web reads switches through a 10-second cache, which a change clears (server/killswitch.ts).
        await expect(async () => {
          await emptyShare(page);
          await expect(page.locator(".cz")).toHaveClass(/\bcapture\b/, { timeout: 2_000 });
        }).toPass({ timeout: 30_000 });

        // A file with no customer detail (synthetic words only). Its check waits for the gatekeeper without using
        // a try (BLD-C225; non-negotiable 4 keeps it closed to everyone else), and the row says why (BLD-C227).
        await addFile(page, name, "Scan settings for the branch copier: grey scale, one page per form.");
        await expect(waiting).toBeVisible({ timeout: 45_000 });
        await expect(checked).toHaveCount(0);
        await expectNoSeriousAxeIssues(page);

        // The draft page reads the same line from the server: the reason is kept with the file's checks.
        await composeBox(page).fill(words);
        await page.getByRole("button", { name: "Start my draft" }).click();
        await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
        draft = new URL(page.url()).pathname;
        await expect(page.getByText(words).first()).toBeVisible();
        await expect(waiting).toBeVisible();
        await expect(page.getByText(/^Didn.t upload\./)).toHaveCount(0);

        // Check it, part 4: Proof shows the file with the same line.
        await page.goto(`${draft}/check`);
        await page.getByRole("button", { name: /^(?:\d )?Proof\b/ }).click();
        await expect(page.getByRole("heading", { level: 1, name: "Anything that shows it?" })).toBeVisible();
        await expect(page.getByText(name).first()).toBeVisible();
        await expect(page.getByText(WAIT_LINE, { exact: true }).first()).toBeVisible();
        await expect(page.getByText(/^Didn.t upload\./)).toHaveCount(0);
        await expectNoSeriousAxeIssues(page);
      },
      // The worker's own 10-second switch cache, waited out pass or fail, so the steps after this meet it on.
      SWITCH_CACHE_WAIT,
    );

    // Back on: the watch queues the waiting check again (BLD-C226) and the file is checked. The draft page is
    // loaded again while it waits, so the row is read from the server each time.
    expect(draft, "the draft page was reached while the assistant was off").toBeTruthy();
    await expect(async () => {
      await page.goto(draft);
      await expect(checked).toBeVisible({ timeout: 5_000 });
    }).toPass({ timeout: 150_000, intervals: [10_000] });
    await expect(waiting).toHaveCount(0);
    await expect(page.getByText(/^Didn.t upload\./)).toHaveCount(0);
  },
);

// --- DEC-166: "Clear" on Tell it's bar (BLD-C283) --------------------------------------------------------------------

/** The question "Clear" asks in place (lane E's words, To confirm later). */
const CLEAR_ASK = "Clear this draft? You won’t be able to open it again.";

step(
  "J-SHARE/v9",
  "S-04B",
  "Clear on Tell it's bar: it asks in place, and Keep it keeps the draft; Clear puts it away and goes Home, and Share a problem no longer offers it",
  { needs: ["S-03", "S-04", "S-04B", "L-DRAFT", "BLD-C283", "BLD-C285"] },
  async ({ page }) => {
    const words =
      "Walk-in investors wait at the branch while staff print the same NAV report again, because the old one is never filed.";
    await signInAsFresh(page, CLEARER);
    await emptyShare(page);
    await composeBox(page).fill(words);
    await page.getByRole("button", { name: "Start my draft" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    const draft = new URL(page.url()).pathname;
    await expect(page.getByText(words).first()).toBeVisible();

    // Before: the first telling offers this draft, and its button opens it again.
    await page.goto("/share");
    const card = page.getByRole("region", { name: "Your earlier draft" });
    await expect(card).toBeVisible();
    await card.getByRole("button", { name: "Continue that draft", exact: true }).click();
    await page.waitForURL(new RegExp(`${esc(draft)}$`));
    await expect(page.getByText(words).first()).toBeVisible();

    // Clear asks in place first: the question, with "Keep it" focused; "Keep it" leaves the draft as it was.
    const bar = page.locator(".dock.cbar");
    const clear = bar.getByRole("button", { name: "Clear", exact: true });
    const ask = bar.getByRole("group", { name: CLEAR_ASK });
    await clear.click();
    await expect(ask).toBeVisible();
    await expect(ask.getByRole("button", { name: "Keep it", exact: true })).toBeFocused();
    await expectNoSeriousAxeIssues(page);
    await ask.getByRole("button", { name: "Keep it", exact: true }).click();
    await expect(ask).toHaveCount(0);
    await page.reload();
    await expect(page.getByText(words).first()).toBeVisible();

    // Clear, then Clear: the draft is put away and Home opens.
    await clear.click();
    await ask.getByRole("button", { name: "Clear", exact: true }).click();
    await page.waitForURL((url) => url.pathname === "/" || url.pathname === "/home");

    // After: the first telling starts empty and offers no earlier draft, once everything it asked for is in.
    await page.goto("/share");
    await expect(composeBox(page)).toHaveValue("");
    await page.waitForLoadState("networkidle");
    await expect(card).toHaveCount(0);
    await expect(page.getByText(words)).toHaveCount(0);
    await expectNoSeriousAxeIssues(page);
  },
);
