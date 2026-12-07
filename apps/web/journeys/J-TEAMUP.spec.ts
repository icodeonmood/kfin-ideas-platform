/**
 * J-TEAMUP: find your crew and team up (1pc-handoff/03-journeys/J-TEAMUP.md). Hand-offs only; the detail of each screen
 * is in V-ACC.teamup.
 * Copy: reference/copy/Crew.md (S-H2, C-CREW-DECK and the sheet), Idea.md (S-09 "Team up on this idea"),
 * CrewRequest.md (S-H2B), Inbox.md (S-H5), MyIdeas.md (S-07 Teamed up), Messages.md (S-08 after teaming up).
 * BLD-E008: a board's she/her for a run-time person reads as their first name, or they/their where the name would
 * repeat; those lines accept either.
 * Cast: Kavya (the one who teams up) is Tanvi on the crew deck (row 1) and Bhavesh for the request (rows 2 to 6);
 * Ravi (lead) is Rekha.
 * Seed: J-TEAMUP may change Tanvi's crew-deck passes (row 1 passes one card) and answer the team-up request waiting on
 * Rekha: Bhavesh's on R1, sent with no idea brought. Row 2 withdraws it so the sheet can be written again, row 3 sends
 * the new note, Rekha approves it (row 4), and the two talk in R1's conversation (row 6). Row 3b (DEC-126) finds that
 * request on Bhavesh's crew deck as "Requested", withdraws it there and sends the same note again, so row 4 reads the
 * newest request; its passes on the way are put back with "See them again" (he has no seeded passes). Row 3c does the
 * same on Bhavesh's Home crew card (DEC-126 (6), BLD-C219), where Next passes nothing. R1 is shared with
 * J-SIMILAR (lib SEED): both only add requests, crew and messages, and nobody decides it, so no row here depends on
 * whether R1 is picked. Row 1 ends with the sheet open from a card, which is where row 2 starts. Rows 6b and 6c
 * (DEC-124, walk item WF-01): Rekha sends a file and a link with the "+" in R1's conversation, the crew reads it, and
 * the review desk finds the file there but not among S-R2's attachments (BLD-B274); files are made here (lib pdfWith).
 * Row 6d (DEC-144 (2), BLD-F114): Rekha's message goes while its file is still being checked; Bhavesh sees nothing of
 * the file until both checks pass, then opens it.
 * Rows 7 to 7c (BLD-F125, DEC-170), with new synthetic people and no seed record: a sharer sends a new idea with two
 * files on Check it's Proof, one that passes its checks and one in which the check finds a phone number (row 7); a
 * colleague sees no files on S-09, asks to team up, and the sharer approves (7b); on the crew, S-09 has "Attached"
 * under "About this idea" with the checked file only, which opens, while a colleague off the crew sees neither (7c).
 */
import { expect, type Locator, type Page } from "@playwright/test";

import { signIn } from "../e2e/helpers";
import {
  addFile,
  BEING_CHECKED,
  carriedFor,
  CHECK_WAITS,
  CHECKS_RUN_WITHIN,
  expectNoSeriousAxeIssues,
  expectNothingToOpen,
  ideaUrl,
  openPicker,
  pdfWith,
  PLUS,
  runSeconds,
  seeded,
  signInAs,
  snap,
  step,
  whileChecksWait,
} from "./lib";

// A day as the app writes it: "Friday 20 November"; in another year "Friday 1 January 2027" (BLD-G021).
const DAY = String.raw`[A-Z][a-z]+day \d{1,2} [A-Z][a-z]+(?: \d{4})?`;

/** Bhavesh's note to Rekha (row 3), which Rekha reads word for word (row 4). Synthetic. */
const NOTE =
  "I run the courier desk and see the returned SIP letters every week. I can bring the monthly count and examples.";
/** What Bhavesh says once he is on the crew (row 6). */
const HELLO =
  "Hello Rekha, thanks for having me. I will add last month's returned SIP letters here by Friday.";

function esc(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** R1's page for Bhavesh (S-09), at its "Team up on this idea" section. */
async function r1ForBhavesh(page: Page): Promise<{ title: string; ref: string; url: string }> {
  const r1 = await seeded("R1");
  await signInAs(page, "bhavesh");
  await page.goto(ideaUrl(r1));
  await expect(page.getByRole("heading", { level: 1, name: r1.title })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Team up on this idea" })).toBeVisible();
  return { title: r1.title, ref: r1.ref ?? "", url: ideaUrl(r1) };
}

/** A crew card's reason for being shown (L-CREW/2; deck.py builds every one of these shapes). */
const CREW_REASON =
  /(?: as your idea from .+|, like your idea from .+|^Close to your idea from .+|^They need someone in .+|^Your area, .+|^Same office as you, .+)$/;

step(
  "J-TEAMUP/1",
  "S-H2",
  "Find your crew: ideas close to hers, each with why it is shown; Next passes, Team up is the way on",
  { needs: ["S-H2", "C-CREW-DECK", "L-CREW"] },
  async ({ page }) => {
    await signInAs(page, "tanvi");
    await page.goto("/crew");
    await expect(page.getByRole("heading", { level: 1, name: "Find your crew" })).toBeVisible();
    await expect(page.getByText("Ideas close to yours. Team up, or pass.")).toBeVisible();
    await expect(page.getByText(/^\d+ ideas? close to yours$/)).toBeVisible();
    await expect(page.getByText("The problem, in their words").first()).toBeVisible();
    // Row 1's "why it is shown": each card's reason line, in one of L-CREW's shapes (services/worker/crew/deck.py:
    // close_reason, touches_reason, area_reason, office_reason; Crew.md "Same office as you, Hyderabad").
    await expect(page.getByText(CREW_REASON).first()).toBeVisible();
    // No "They're looking for" check here: the line is the sharer's own "Who would help" answer, else their picks, and
    // it is hidden when neither was given (BLD-F031; AI drafting is off at launch, DEC-105). Lane F's tests own it.
    const total = (await page.getByText(/^Idea 1 of \d+$/).innerText()).replace(/^Idea 1 of /, "");
    await expect(
      page.getByRole("button", { name: /^Team up on .+: send [A-Z][a-z]+ a note$/ }).first(),
    ).toBeVisible();
    // L-CREW: Next on a card is a pass (C-CREW-DECK.behaviour/4).
    await page.getByRole("button", { name: "Next idea" }).click();
    await expect(page.getByText(`Idea 2 of ${total}`)).toBeVisible();
    await expect(page.getByText(/^\d+ passed$/).first()).toBeVisible();

    // The hand-off to row 2: Team up on the card in front opens the sheet (Crew.md "view=Request"). Nothing is sent.
    await page
      .getByRole("button", { name: /^Team up on .+: send [A-Z][a-z]+ a note$/ })
      .first()
      .click();
    const sheet = page.getByRole("dialog", { name: /^Team up with [A-Z][a-z]+$/ });
    await expect(sheet).toBeVisible();
    await expect(sheet).toContainText(/[A-Z][a-z]+ leads “.+” and decides who joins\./);
    await expect(sheet.getByRole("button", { name: /^Send to [A-Z][a-z]+$/ })).toBeVisible();
  },
);

step(
  "J-TEAMUP/2",
  "S-09",
  "The sheet: Team up with Rekha, the drafted note, Bring your ideas along with none picked, Send to Rekha",
  { needs: ["S-09", "C-SHEET-TEAMUP", "L-TEAMUP"], changes: ["R1"] }, // withdraws the seeded request on R1
  async ({ page }) => {
    const r1 = await r1ForBhavesh(page);
    // The seeded request waits on Rekha; withdrawn, the card is back to Team up (C-SHEET-TEAMUP.after).
    await expect(page.getByText("Waiting for Rekha", { exact: true }).first()).toBeVisible();
    await page.getByRole("button", { name: "Withdraw", exact: true }).click();
    await page.getByRole("button", { name: "Team up", exact: true }).click();

    const sheet = page.getByRole("dialog", { name: "Team up with Rekha" });
    await expect(sheet).toContainText(
      `Rekha leads “${r1.title}” and decides who joins. Tell Rekha what you bring.`,
    );
    await expect(sheet).toContainText("Your note to Rekha");
    await expect(sheet).toContainText("We drafted this from your idea. Change anything you like.");
    await expect(sheet.getByRole("textbox")).not.toHaveValue("");
    await expect(sheet.getByRole("button", { name: "Bring your ideas along: None picked" })).toBeVisible();
    await expect(sheet).toContainText("Rekha sees your name, your note.");
    await expect(sheet.getByRole("button", { name: "Send to Rekha" })).toBeEnabled();
  },
);

step(
  "J-TEAMUP/3",
  "S-09",
  "Send to Rekha: Sent to Rekha with the note shown back; the card reads Waiting for Rekha, with Withdraw",
  { needs: ["S-09", "C-SHEET-TEAMUP", "L-TEAMUP"], changes: ["R1"] }, // a new request on R1
  async ({ page }) => {
    await r1ForBhavesh(page);
    await page.getByRole("button", { name: "Team up", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "Team up with Rekha" });
    await sheet.getByRole("textbox").fill(NOTE);
    await expect(sheet).toContainText("Looks good.");
    await sheet.getByRole("button", { name: "Send to Rekha" }).click();

    await expect(sheet).toContainText("Sent to Rekha");
    await expect(sheet).toContainText(
      "Rekha reads your note, then approves or declines. You’ll hear in your Inbox.",
    );
    await expect(sheet).toContainText(NOTE);
    await expect(sheet.getByRole("button", { name: "Withdraw request" })).toBeVisible();
    await sheet.getByRole("button", { name: "Done" }).click();
    await expect(page.getByText("Waiting for Rekha", { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Withdraw", exact: true })).toBeVisible();
  },
);

step(
  "J-TEAMUP/3b",
  "S-H2",
  "Find your crew after the request: R1 is last as Requested, still last after a reload; Withdraw brings Team up back in its place, and the note goes again",
  { needs: ["S-H2", "C-CREW-DECK", "L-CREW", "C-SHEET-TEAMUP", "L-TEAMUP"], changes: ["R1"] }, // withdraws row 3's request and sends it again
  async ({ page }, info) => {
    info.setTimeout(120_000); // a pass per card on the way to R1, each with its 620 ms flight
    const r1 = await seeded("R1");
    const requested = page.getByRole("button", { name: `Requested: you asked to team up on ${r1.title}` });
    const withdraw = page.getByRole("button", { name: `Withdraw your request to team up on ${r1.title}` });
    const teamUp = page.getByRole("button", {
      name: new RegExp(`^Team up on ${esc(r1.title)}: send Rekha a note$`),
    });
    const position = page.getByText(/^Idea \d+ of \d+$/);
    await signInAs(page, "bhavesh");
    await page.goto("/crew");
    await expect(page.getByRole("heading", { level: 1, name: "Find your crew" })).toBeVisible();

    // DEC-126 (2): the idea asked about comes after every other card, and stays last after a reload (L-CREW/3).
    const total = Number((await position.innerText()).replace(/^Idea \d+ of /, ""));
    await expect(page.locator(".dcard").last()).toContainText(r1.title);
    await page.reload();
    await expect(position).toHaveText(`Idea 1 of ${total}`);
    await expect(page.locator(".dcard").last()).toContainText(r1.title);

    // Next is a pass (L-CREW/6): Bhavesh passes the cards in front of R1; "See them again" puts them back below.
    for (let n = 2; n <= total; n++) {
      await page.getByRole("button", { name: "Next idea" }).click();
      await expect(position).toHaveText(`Idea ${n} of ${total}`);
    }
    // (1) "Requested", greyed and inactive but still read out as its state; (3) "Withdraw" under it.
    await expect(requested).toBeVisible();
    await expect(requested).toHaveAttribute("aria-disabled", "true");
    await expect(withdraw).toBeVisible();
    await expectNoSeriousAxeIssues(page);

    // (4) Withdraw: "Team up" again in the same place, with focus on it, and the card does not move.
    await withdraw.click();
    await expect(teamUp).toBeVisible();
    await expect(teamUp).toBeFocused();
    await expect(requested).toHaveCount(0);
    await expect(position).toHaveText(`Idea ${total} of ${total}`);
    await expectNoSeriousAxeIssues(page);

    // The same note again from the card's sheet (it opens on a drafted note), so row 4 reads NOTE word for word.
    await teamUp.click();
    const sheet = page.getByRole("dialog", { name: "Team up with Rekha" });
    await sheet.getByRole("textbox").fill(NOTE);
    await sheet.getByRole("button", { name: "Send to Rekha" }).click();
    await expect(sheet).toContainText("Sent to Rekha");
    await sheet.getByRole("button", { name: "Keep looking" }).click();
    // R1 was the last card, so the deck ends; "See them again" puts back every pass made above.
    await expect(page.getByRole("heading", { level: 2, name: "That's everyone for now" })).toBeVisible();
    await page.getByRole("button", { name: "See them again" }).click();
    await expect(position).toHaveText(`Idea 1 of ${total}`);
    await expect(page.getByText("None passed")).toBeVisible();
    await expect(page.locator(".dcard").last()).toContainText(r1.title);
    await expect(page.locator(".dcard").last()).toContainText("Requested");
  },
);

step(
  "J-TEAMUP/3c",
  "S-03",
  "Home's crew card after the request: R1 is last as Requested, still last after a reload; Withdraw brings Team up back in its place, and the note again hands focus back to Requested",
  {
    needs: ["S-03", "C-CREW-DECK", "L-CREW", "C-SHEET-TEAMUP", "L-TEAMUP", "BLD-C219"],
    changes: ["R1"], // withdraws row 3b's request and sends it again
    after: ["J-TEAMUP/3b"],
  },
  async ({ page }) => {
    const r1 = await seeded("R1");
    // Home's "Find your crew" (S-03.sections/3): its deck's cards are `.dcard`; only the front one is read out.
    const crew = page.locator("#hm-crew");
    const position = crew.getByText(/^Idea \d+ of \d+$/);
    const requested = crew.getByRole("button", { name: `Requested: you asked to team up on ${r1.title}` });
    const withdraw = crew.getByRole("button", { name: `Withdraw your request to team up on ${r1.title}` });
    const teamUp = crew.getByRole("button", {
      name: new RegExp(`^Team up on ${esc(r1.title)}, with Rekha\\b`),
    });
    await signInAs(page, "bhavesh");
    await page.goto("/home");

    // DEC-126 (2), (6), BLD-F094 (4): Home's short read ends with the idea asked about, after a reload too.
    await expect(position).toHaveText(/^Idea 1 of \d+$/);
    const total = Number((await position.innerText()).replace(/^Idea 1 of /, ""));
    await expect(crew.locator(".dcard").last()).toContainText(r1.title);
    await page.reload();
    await expect(position).toHaveText(`Idea 1 of ${total}`);
    await expect(crew.locator(".dcard").last()).toContainText(r1.title);

    // Next on Home only moves the deck; nothing is passed (BLD-C219's tests: no call).
    for (let n = 2; n <= total; n++) {
      await crew.getByRole("button", { name: "Next idea" }).click();
      await expect(position).toHaveText(`Idea ${n} of ${total}`);
    }
    // (1), (3): "Requested" in Team up's place, greyed and inactive but still read out, with "Withdraw" under it.
    await expect(requested).toBeVisible();
    await expect(requested).toHaveAttribute("aria-disabled", "true");
    await expect(withdraw).toBeVisible();
    await expect(teamUp).toHaveCount(0);
    await expectNoSeriousAxeIssues(page);

    // (4) Withdraw: Team up again where the card stands, with focus on it; the card does not move.
    await withdraw.click();
    await expect(teamUp).toBeVisible();
    await expect(teamUp).toBeFocused();
    await expect(requested).toHaveCount(0);
    await expect(position).toHaveText(`Idea ${total} of ${total}`);
    await expectNoSeriousAxeIssues(page);

    // The same note again from Home's sheet, so row 4 reads NOTE. Done hands focus back to "Requested" (WCAG 2.4.3),
    // on the card in front, which is still the last.
    await teamUp.click();
    const sheet = page.getByRole("dialog", { name: "Team up with Rekha" });
    await sheet.getByRole("textbox").fill(NOTE);
    await sheet.getByRole("button", { name: "Send to Rekha" }).click();
    await expect(sheet).toContainText("Sent to Rekha");
    await sheet.getByRole("button", { name: "Done" }).click();
    await expect(sheet).toHaveCount(0);
    await expect(requested).toBeFocused();
    await expect(position).toHaveText(`Idea ${total} of ${total}`);
    await expect(crew.locator(".dcard").last()).toContainText(r1.title);
    await expectNoSeriousAxeIssues(page);
  },
);

step(
  "J-TEAMUP/4",
  "S-H2B",
  "Rekha reads Bhavesh's note word for word in her Inbox and approves",
  { needs: ["S-H2B", "S-H5", "L-INBOX", "L-TEAMUP"], changes: ["R1"] }, // Bhavesh joins R1's crew
  async ({ page }) => {
    const r1 = await seeded("R1");
    await signInAs(page, "rekha");
    await page.goto("/inbox");
    // The requests withdrawn in rows 2, 3b and 3c may still be listed; newest first (L-INBOX.rules/4), so the one row
    // 3c sent is the first.
    await page
      .getByRole("button", {
        name: new RegExp(`^Bhavesh Patel asks to team up(?: [^,]+)?, ${esc(r1.title)}, `),
      })
      .first()
      .click();
    await expect(page.getByText(NOTE, { exact: true })).toBeVisible();
    // L-TEAMUP.rules/6: no idea brought, so Approve (team up only) or Decline.
    await expect(page.getByRole("button", { name: "Decline", exact: true })).toBeEnabled();
    await expect(page.getByRole("button", { name: "Merge it", exact: true })).toHaveCount(0);
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await expect(page.getByText(/^Teamed up\. Bhavesh is on your crew\./).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Say hello to Bhavesh" })).toHaveAttribute(
      "href",
      // BLD-F069: "Say hello" may end in #say-hello, which puts the cursor in the message box on S-08.
      new RegExp(`${esc(ideaUrl(r1, "/conversation"))}(?:#say-hello)?$`),
    );
  },
);

step(
  "J-TEAMUP/5",
  "S-H5",
  "Bhavesh's Inbox says Rekha approved; R1 is under My ideas, Teamed up; Say hello opens the conversation",
  { needs: ["S-H5", "C-INBOX-READER", "L-INBOX", "L-TEAMUP", "S-07"] },
  async ({ page }) => {
    const r1 = await seeded("R1");
    await signInAs(page, "bhavesh");
    await page.goto("/inbox");
    await page
      .getByRole("button", {
        name: new RegExp(`^Rekha Saxena approved your team-up request, ${esc(r1.title)}, `),
      })
      .click();
    await expect(page.getByRole("link", { name: "Say hello" })).toHaveAttribute(
      "href",
      // BLD-F069: "Say hello" may end in #say-hello, which puts the cursor in the message box on S-08.
      new RegExp(`${esc(ideaUrl(r1, "/conversation"))}(?:#say-hello)?$`),
    );

    await page.goto("/my-ideas");
    await page.getByRole("tab", { name: /^Teamed up/ }).click();
    await expect(
      page.getByText(new RegExp(`^Rekha Saxena’s idea, you teamed up ${DAY}, ${esc(r1.ref ?? "")}$`)),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: new RegExp(esc(r1.title)) }).first()).toBeVisible();
  },
);

step(
  "J-TEAMUP/6",
  "S-08",
  "Both in the idea's conversation: what Bhavesh writes is what Rekha reads",
  { needs: ["S-08", "L-CONVO", "L-TEAMUP"], changes: ["R1"] }, // a message in R1's conversation
  async ({ page, browser }, info) => {
    const r1 = await seeded("R1");
    await signInAs(page, "bhavesh");
    await page.goto(ideaUrl(r1, "/conversation"));
    await expect(page.getByText(/^Rekha Saxena approved your team-up request\./).first()).toBeVisible();
    await expect(page.getByText("The crew and the review desk see this conversation.")).toBeVisible();
    await page.getByRole("textbox", { name: "Message the crew" }).fill(HELLO);
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await expect(page.getByText(HELLO, { exact: true })).toBeVisible();

    const context = await browser.newContext();
    const lead = await context.newPage();
    try {
      await signInAs(lead, "rekha");
      await lead.goto(ideaUrl(r1, "/conversation"));
      await expect(lead.getByText(HELLO, { exact: true })).toBeVisible();
      await expect(lead.getByText("Bhavesh Patel", { exact: true }).first()).toBeVisible();
    } finally {
      await snap(lead, info, "J-TEAMUP/6", "S-08", "rekha");
      await context.close();
    }
  },
);

// --- Walk item WF-01 in the conversation: S-08's "+" (DEC-124, BLD-F095) ------------------------------------------

/** Rekha's message with her file and a link (row 6b). Synthetic words and a synthetic SharePoint address. */
const WITH_FILE = "Here are the branch notes on failed SIP debits, and the reasons page we keep.";
const REASONS_LINK = "https://synthetic.sharepoint.com/sites/branch-ops/sip-debit-reasons";
/** S-08's line on a file with a customer detail found: it can't go in the conversation (DEC-107, BLD-F095). */
const HAS_DETAIL =
  "This file has a customer detail in it, so it can’t be sent in the conversation. Remove it to send your message.";
/**
 * DEC-129 (the product lead, 22 Nov): the crew opens the idea's checked conversation files, as P-PRODUCT.privacy says
 * (BLD-F062 lifted). A file with a customer detail found never reaches the crew (DEC-127), and the crew has no "+".
 */
const CREW_SEES_FILES = true;

/** A file's row in S-08's box (C-FILE.row): the list "Your files" (a link goes into the words, so no link rows). */
function convoRow(page: Page, name: string) {
  return page.getByRole("list", { name: "Your files" }).getByRole("listitem").filter({ hasText: name });
}

/** The picker's link field (C-PROMPT.attach). */
const LINK_FIELD = "Or paste a link to a page, file or idea";

/** True once S-08 is laid out for a phone: the "+" before the words, as wider it comes after (BLD-F078). */
async function plusFirst(page: Page): Promise<boolean> {
  return page.getByRole("textbox", { name: "Message the crew" }).evaluate((words) => {
    const plus = document.querySelector(".cv-attach");
    if (!plus) return false;
    return (words.compareDocumentPosition(plus) & Node.DOCUMENT_POSITION_PRECEDING) !== 0;
  });
}

/**
 * Crosses 640px to a phone (390) or the desk (1440) and waits until S-08 has drawn the other copy of the
 * "+", so a focus check reads the new page, not the old one still on screen (BLD-F098).
 */
async function crossTo(page: Page, width: 390 | 1440): Promise<void> {
  const phone = width === 390;
  await page.setViewportSize(phone ? { width: 390, height: 844 } : { width: 1440, height: 900 });
  await expect.poll(() => plusFirst(page), { message: `S-08 is laid out for ${width}px` }).toBe(phone);
}

step(
  "J-TEAMUP/6b",
  "S-08",
  'Rekha\'s "+" in the conversation: the picker and the "+" keep focus across 640px, a checked file and a link go with her message, a file with a customer detail stays out, and the crew reads the message and opens the checked file',
  {
    needs: ["S-08", "C-PROMPT.attach", "C-FILE", "L-CONVO", "BLD-F095", "BLD-F098", "BLD-F102"],
    changes: ["R1"],
    after: ["J-TEAMUP/6"],
  },
  async ({ page, browser }, info) => {
    info.setTimeout(150_000); // two files through their checks (up to 30 s each) and three axe runs
    const r1 = await seeded("R1");
    const carried = carriedFor<{ file: string }>("J-TEAMUP");
    const name = `branch-sip-debit-notes-${runSeconds()}.pdf`;
    const found = `courier-callback-${runSeconds()}.pdf`;
    carried.file = name;
    const box = page.getByRole("textbox", { name: "Message the crew" });

    await signInAs(page, "rekha");
    await page.goto(ideaUrl(r1, "/conversation"));
    await expect(page.getByText(HELLO, { exact: true })).toBeVisible();
    // DEC-124: the "+" comes first in the box's tool row (BLD-F095: `.cv-row.cfoot`), for the sharer (BLD-F063).
    await expect(page.locator(".cfoot").getByRole("button").first()).toHaveAccessibleName(PLUS);
    await expect(page.getByRole("button", { name: PLUS })).toHaveAttribute("title", PLUS);

    // The picker, with Home's words; a link goes into the words, so it has no internal or external line.
    await box.fill(WITH_FILE);
    const picker = await openPicker(page);
    await expect(picker.getByText(/^Drop files or a folder here, or/)).toBeVisible();
    for (const label of ["browse", "Choose a folder", "Add link"]) {
      await expect(picker.getByRole("button", { name: label, exact: true })).toBeVisible();
    }
    await expectNoSeriousAxeIssues(page);
    const link = picker.getByRole("textbox", { name: LINK_FIELD });
    const plus = page.getByRole("button", { name: PLUS });
    // BLD-F102: a link being typed stays across 640px both ways, the picker open and its link field focused.
    await link.fill(REASONS_LINK);
    await expect(link).toBeFocused();
    for (const width of [390, 1440] as const) {
      await crossTo(page, width);
      await expect(picker).toBeVisible();
      await expect(link).toBeFocused();
      await expect(link).toHaveValue(REASONS_LINK);
    }
    // Escape closes it and focus goes to the "+", which keeps it with its ring across 640px (BLD-F098).
    await page.keyboard.press("Escape");
    await expect(picker).toHaveCount(0);
    await expect(plus).toBeFocused();
    for (const width of [390, 1440] as const) {
      await crossTo(page, width);
      await expect(plus).toBeFocused();
      const ring = await plus.evaluate((el) => el.matches(":focus-visible"));
      expect(ring, 'the "+" shows its focus ring').toBe(true);
    }

    // A link goes into the words as typed, never a row and never fetched (non-negotiable 8). Escape dropped
    // the one typed above (BLD-F102), so the field opens empty.
    const again = await openPicker(page);
    const field = again.getByRole("textbox", { name: LINK_FIELD });
    await expect(field, "Escape dropped the link typed before").toHaveValue("");
    await field.fill(REASONS_LINK);
    await again.getByRole("button", { name: "Add link", exact: true }).click();
    await expect(box).toHaveValue(new RegExp(`^${esc(WITH_FILE)} ${esc(REASONS_LINK)}\\s*$`));

    // A checked file is a row in the box; one with a customer detail (a synthetic number, as J-RECOVER/8) can't go.
    await addFile(page, name, "Failed SIP debits by reason, branch notes, week 47.");
    await expect(convoRow(page, name).getByText("Checked", { exact: true })).toBeVisible({ timeout: 30_000 });
    await addFile(page, found, "Investor called back on 9800000012 about the failed debit.");
    await expect(convoRow(page, found).getByText(HAS_DETAIL, { exact: true })).toBeVisible({
      timeout: 30_000,
    });
    await convoRow(page, found)
      .getByRole("button", { name: `Remove ${found}` })
      .click();
    await expect(convoRow(page, found)).toHaveCount(0);

    // Send: the words with the link, and the file on the message with View (L-CONVO/7); the box is empty again.
    await page.getByRole("button", { name: "Send", exact: true }).click();
    const onMessage = page.getByRole("list", { name: "Files in your message" }).last();
    await expect(onMessage.getByRole("link", { name: `View ${name}` })).toHaveAttribute(
      "href",
      /^\/api\/files\/ATT-\d{4}-\d{6}\/view$/,
    );
    await expect(page.getByText(REASONS_LINK).last()).toBeVisible();
    await expect(page.getByRole("list", { name: "Your files" })).toHaveCount(0);
    await expect(box).toHaveValue("");
    await expect(page.getByText(found)).toHaveCount(0);
    await expectNoSeriousAxeIssues(page);

    // The crew: the message, no "+" (BLD-F063), and the checked file (DEC-129).
    const context = await browser.newContext();
    const crew = await context.newPage();
    try {
      await signInAs(crew, "bhavesh");
      await crew.goto(ideaUrl(r1, "/conversation"));
      await expect(crew.getByText(WITH_FILE).last()).toBeVisible();
      await expect(crew.getByRole("button", { name: PLUS })).toHaveCount(0);
      if (CREW_SEES_FILES) {
        const view = crew.getByRole("link", { name: `View ${name}` });
        await expect(view).toBeVisible();
        const href = (await view.getAttribute("href")) ?? "";
        expect(href, "the crew's View names the file").toMatch(/^\/api\/files\/ATT-\d{4}-\d{6}\/view$/);
        expect((await crew.request.get(href)).status(), "the crew opens a checked file").toBe(200);
        // DEC-127: the file with a customer detail never reaches the crew (it can't be sent, BLD-F095).
        await expect(crew.getByText(found)).toHaveCount(0);
      } else {
        await expect(crew.getByText(name)).toHaveCount(0);
      }
      await expectNoSeriousAxeIssues(crew);
    } finally {
      await snap(crew, info, "J-TEAMUP/6b", "S-08", "bhavesh");
      await context.close();
    }
  },
);

step(
  "J-TEAMUP/6c",
  "S-R2",
  "The review desk has the \"+\" in the conversation and reads Rekha's file there; S-R2's attachments leave it out",
  {
    needs: ["S-08", "L-CONVO", "BLD-F095", "S-R2", "BLD-B274"],
    changes: ["R1"], // opening S-R2 may mark R1 as read by the desk
    after: ["J-TEAMUP/6b"],
  },
  async ({ page }) => {
    const r1 = await seeded("R1");
    const name = carriedFor<{ file: string }>("J-TEAMUP").file;
    expect(name, "row 6b names the file it sent").toBeTruthy();

    await signInAs(page, "lavanya");
    await page.goto(ideaUrl(r1, "/conversation"));
    // BLD-F063, BLD-B270: the review desk may attach, and reads the files on a message.
    await expect(page.getByRole("button", { name: PLUS })).toBeVisible();
    await expect(page.getByRole("link", { name: `View ${name ?? ""}` })).toBeVisible();

    // BLD-B274: a conversation file is not one of the idea's attachments on S-R2.
    await page.goto(`/desk/ideas/${r1.ref ?? r1.uuid}`);
    await expect(page.getByRole("heading", { name: "Attachments and artefacts" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Attached", exact: true })).toBeVisible();
    await expect(page.getByText(name ?? "")).toHaveCount(0);
  },
);

// --- A file still being checked goes with the message (DEC-144 (2), BLD-F114; BLD-G013) -------------------------------

/** Rekha's message in R1's conversation with a file still being checked (6d). */
const HELD_NOTE = "Last month's returned SIP letters, by branch, as promised.";

step(
  "J-TEAMUP/6d",
  "S-08",
  "Rekha's message goes while its file is still being checked: Bhavesh reads her words with no sign of the file, and opens it once both checks pass",
  { needs: ["S-08", "C-FILE", "L-CONVO", "BLD-F114"], changes: ["R1"], after: ["J-TEAMUP/4"] },
  async ({ page, browser }, info) => {
    // Two admin visits, an upload, two sign-ins and up to CHECKS_RUN_WITHIN for the checks once switched back on.
    info.setTimeout(CHECKS_RUN_WITHIN + 90_000);
    const r1 = await seeded("R1");
    const name = `returned-sip-letters-${runSeconds().toString(36)}.pdf`;
    const context = await browser.newContext();
    const crew = await context.newPage();
    try {
      await signInAs(crew, "bhavesh");
      await whileChecksWait(browser, async () => {
        await signInAs(page, "rekha");
        await page.goto(ideaUrl(r1, "/conversation"));
        const box = page.getByRole("textbox", { name: "Message the crew" });
        await box.fill(HELD_NOTE);
        await addFile(page, name, "Returned SIP letters in November, by branch: 31 in all.");
        await expect(convoRow(page, name)).toContainText(CHECK_WAITS, { timeout: 30_000 });
        await page.getByRole("button", { name: "Send", exact: true }).click();
        // L-CONVO/7 as DEC-144 (2) amends it: the message goes at once, its file a row she can't open yet.
        await expect(page.getByText(HELD_NOTE).last()).toBeVisible();
        await expect(box).toHaveValue("");
        const mine = page.getByRole("list", { name: "Files in your message" }).last();
        await expect(mine.getByRole("listitem").filter({ hasText: name })).toContainText(BEING_CHECKED);
        await expectNothingToOpen(mine);

        // The crew: her words at once, and nothing of the file while it is checked, on the page or in what the
        // page reads: no row, no name, no link (non-negotiables 4 and 8; DEC-129 starts after both checks).
        await crew.goto(ideaUrl(r1, "/conversation"));
        await expect(crew.getByText(HELD_NOTE).last()).toBeVisible();
        expect(await crew.content(), "the crew's page names no file still being checked").not.toContain(name);
        const read = await crew.request.get(`/api${ideaUrl(r1, "/conversation")}`);
        expect(read.status(), "the crew reads the conversation").toBe(200);
        expect(await read.text(), "the crew's read names no file still being checked").not.toContain(name);
        await expectNoSeriousAxeIssues(crew);
      });

      // Switched back on: the watch runs the checks (BLD-C226), and the crew's next read shows the file and opens it.
      const view = crew.getByRole("link", { name: `View ${name}` });
      await expect(async () => {
        await crew.goto(ideaUrl(r1, "/conversation"));
        await expect(view).toBeVisible({ timeout: 2_000 });
      }).toPass({ timeout: CHECKS_RUN_WITHIN, intervals: [5_000] });
      const href = (await view.getAttribute("href")) ?? "";
      expect(href, "the crew's View names the file").toMatch(/^\/api\/files\/ATT-\d{4}-\d{6}\/view$/);
      expect((await crew.request.get(href)).status(), "the crew opens it once checked").toBe(200);
    } finally {
      await snap(crew, info, "J-TEAMUP/6d", "S-08", "bhavesh");
      await context.close();
    }
  },
);

// --- BLD-F125, DEC-170: the crew see the idea's own checked files on S-09, under "Attached" --------------------------

/** New synthetic people, fixed for the run (as J-SHARE's): the sharer of row 7's idea and the colleague who joins. */
type Fresh = { emp: string; name: string; email: string };

function fresh(offset: number, last: string): Fresh {
  const n = 18000 + ((runSeconds() + offset) % 2000);
  return { emp: `SYN-${n}`, name: `Journey ${last}`, email: `journey.${n}.1pc@kfintech.example` };
}

// Offsets no other journey takes (J-SHARE, J-RECOVER and J-BUSINESS hold 0 to 1900 in hundreds).
const FILER = fresh(100, "Filer");
const MATE = fresh(1950, "Crewmate");

async function signInAsFresh(page: Page, who: Fresh): Promise<void> {
  await signIn(page, who.emp, { email: who.email, name: who.name });
}

/** Row 7's words: J-SHARE's bank-mandate cues, so the draft finds its area and how often (gateway/fakes.py). */
const FILER_WORDS =
  "Investors who change their bank mandate at the branch still get returned SIP letters for two weeks. " +
  "It happens about 20 times a week at our branch.";
/** The file that passes its checks, and the one in which the check finds a phone number (synthetic, as J-RECOVER/8). */
const CHECKED_FILE = "returned-sip-letters-by-branch.pdf";
const FOUND_FILE = "courier-callbacks-with-numbers.pdf";
const FOUND_LINE =
  /^Found a phone number(?: on page \d+)?\. Only you, the review desk and the Ones Committee can open it\.$/;
/** The colleague's note to the sharer (row 7b). */
const MATE_NOTE =
  "I sort the returned SIP letters at the courier desk and can bring the weekly count by branch.";

const filed = carriedFor<{ idea: string; title: string }>("J-TEAMUP");

function filedIdea(from: string): { idea: string; title: string } {
  if (!filed.idea || !filed.title) {
    throw new Error(`${from}: J-TEAMUP/7 did not leave its idea; run the journey from the start`);
  }
  return { idea: filed.idea, title: filed.title };
}

/**
 * Check it's Proof: "Attach files" (C-FILE.uploader) opens the drop area, then its "browse" opens the picker. The button
 * toggles the area and the area stays open once a file is in, so a second file is added from the open area.
 */
async function attachOnProof(page: Page, name: string, text: string): Promise<void> {
  const attach = page.getByRole("button", { name: "Attach files" });
  if ((await attach.getAttribute("aria-expanded")) !== "true") await attach.click();
  await expect(attach).toHaveAttribute("aria-expanded", "true");
  const picker = page.waitForEvent("filechooser");
  await page
    .getByRole("button", { name: /\bbrowse\b/i })
    .or(page.getByText(/^browse$/i))
    .first()
    .click();
  await (await picker).setFiles({ name, mimeType: "application/pdf", buffer: pdfWith(text) });
}

/** S-09's "Attached" section (BLD-F125): its heading, and the list under it. */
function attached(page: Page): { heading: Locator; files: Locator } {
  const heading = page.getByRole("heading", { level: 2, name: "Attached", exact: true });
  return { heading, files: page.locator("section", { has: heading }).getByRole("listitem") };
}

/** What the page and its read hold for this person: neither may name a file kept from them. */
async function expectNoFileNamed(page: Page, idea: string, name: string, who: string): Promise<void> {
  expect(await page.content(), `${who}'s page names no ${name}`).not.toContain(name);
  const read = await page.request.get(`/api${idea}`);
  expect(read.status(), `${who} reads the idea`).toBe(200);
  expect(await read.text(), `${who}'s read names no ${name}`).not.toContain(name);
}

step(
  "J-TEAMUP/7",
  "S-05",
  "A new idea with two files on Proof: one passes its checks, in one the check finds a phone number; it sends with both",
  { needs: ["S-04", "S-04B", "S-05", "C-FILE", "L-HIDE", "L-SUBMIT", "S-06"] },
  async ({ page }, info) => {
    info.setTimeout(150_000); // the draft's run, then two files' checks of up to 30 s each
    await signInAsFresh(page, FILER);
    await page.goto("/share");
    const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
    const startNew = page.getByRole("button", { name: "Start a new one" });
    await expect(startNew.or(box).first()).toBeVisible();
    if (await startNew.isVisible()) await startNew.click();
    await box.fill(FILER_WORDS);
    await page.getByRole("button", { name: "Start my draft" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    const draft = new URL(page.url()).pathname;

    const move = page
      .getByRole("link", { name: "Move to Review" })
      .or(page.getByRole("button", { name: "Move to Review" }));
    await expect(page.getByText("Looks right? Check the sorting and send it.").first()).toBeVisible({
      timeout: 30_000,
    });
    await move.click();
    await page.waitForURL(new RegExp(`${esc(draft)}/check$`));
    await expect(page.getByText("Check it, part 1 of 6")).toBeVisible();
    const title = (await page.getByRole("heading", { level: 3 }).first().innerText()).trim();
    expect(title.length, "part 1 has the title from their words").toBeGreaterThan(0);
    await page.getByRole("button", { name: "Looks right" }).click();
    await expect(page.getByText("Check it, part 2 of 6")).toBeVisible();
    await page.getByRole("button", { name: "Confirm sorting" }).click();
    await expect(page.getByText("Check it, part 3 of 6")).toBeVisible();
    await page.getByRole("button", { name: "Next", exact: true }).click();

    // Part 4, Proof: the two files, each with its check's result (DEC-107: scan, then the personal-details check).
    await expect(page.getByRole("heading", { level: 1, name: "Anything that shows it?" })).toBeVisible();
    await attachOnProof(
      page,
      CHECKED_FILE,
      "Returned SIP letters after a mandate change, by branch, week 48.",
    );
    // The file's own row: the one with its Remove (C-FILE.row).
    const checkedRow = page
      .getByRole("listitem")
      .filter({ has: page.getByRole("button", { name: `Remove ${CHECKED_FILE}` }) });
    await expect(checkedRow.getByText("Checked", { exact: true })).toBeVisible({ timeout: 30_000 });
    await attachOnProof(page, FOUND_FILE, "Investor called back on 9800000012 about the returned letter.");
    await expect(page.getByText(FOUND_LINE)).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: "Next", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Got an idea how to solve it?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Who would help?" })).toBeVisible();
    await page.getByRole("button", { name: "Skip for now" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Ready to send?" })).toBeVisible();
    await page
      .getByRole("button", { name: "Submit" })
      .or(page.getByRole("link", { name: "Submit" }))
      .click();
    await page.waitForURL(/\/ideas\/IDEA-\d{4}-\d{6}(?:\?from=share)?$/);
    filed.idea = new URL(page.url()).pathname;
    filed.title = title;
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  },
);

step(
  "J-TEAMUP/7b",
  "S-09",
  "A colleague sees no files before teaming up; asks to team up, and the sharer approves in the Inbox",
  {
    needs: ["S-09", "C-SHEET-TEAMUP", "L-TEAMUP", "S-H2B", "S-H5", "L-INBOX"],
    after: ["J-TEAMUP/7"],
  },
  async ({ page, browser }) => {
    const { idea, title } = filedIdea("J-TEAMUP/7b");
    await signInAsFresh(page, MATE);
    await page.goto(idea);
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "Team up on this idea" })).toBeVisible();
    // S-09.rules/1: not on the crew, so no files at all (DEC-170).
    await expect(attached(page).heading).toHaveCount(0);
    await expectNoFileNamed(page, idea, CHECKED_FILE, "a colleague off the crew");

    await page.getByRole("button", { name: "Team up", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "Team up with Journey" });
    await sheet.getByRole("textbox").fill(MATE_NOTE);
    await sheet.getByRole("button", { name: "Send to Journey" }).click();
    await expect(sheet).toContainText("Sent to Journey");
    await sheet.getByRole("button", { name: "Done" }).click();

    const lead = await browser.newContext();
    try {
      const p = await lead.newPage();
      await signInAsFresh(p, FILER);
      await p.goto("/inbox");
      await p
        .getByRole("button", {
          name: new RegExp(`^${esc(MATE.name)} asks to team up(?: [^,]+)?, ${esc(title)}, `),
        })
        .first()
        .click();
      await expect(p.getByText(MATE_NOTE, { exact: true })).toBeVisible();
      await p.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(p.getByText(/^Teamed up\. Journey is on your crew\./).first()).toBeVisible();
    } finally {
      await lead.close();
    }
  },
);

step(
  "J-TEAMUP/7c",
  "S-09",
  "On the crew: Attached under About this idea, the checked file opens; the file with a customer detail is never there, and a colleague off the crew sees no Attached",
  { needs: ["S-09", "C-FILE", "BLD-F125"], after: ["J-TEAMUP/7", "J-TEAMUP/7b"] },
  async ({ page, browser }) => {
    const { idea, title } = filedIdea("J-TEAMUP/7c");
    await signInAsFresh(page, MATE);
    await page.goto(idea);
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    const { heading, files } = attached(page);
    await expect(heading).toBeVisible();
    // Under "About this idea" (DEC-170; lane D's browser test measures where).
    const about = page.getByRole("heading", { level: 2, name: "About this idea", exact: true });
    const order = await about.evaluate(
      (a, h) => (h ? a.compareDocumentPosition(h) & Node.DOCUMENT_POSITION_FOLLOWING : 0),
      await heading.elementHandle(),
    );
    expect(order, '"Attached" comes after "About this idea"').toBeTruthy();

    // The checked file, as S-06 draws it (C-FILE.row): its name, Checked, and View, which opens it.
    await expect(files).toHaveCount(1);
    await expect(files.first()).toContainText(CHECKED_FILE);
    await expect(files.first()).toContainText("Checked");
    const view = files.first().getByRole("link", { name: `View ${CHECKED_FILE}` });
    const href = (await view.getAttribute("href")) ?? "";
    expect(href, "the crew's View names the file").toMatch(/^\/api\/files\/ATT-\d{4}-\d{6}\/view$/);
    expect((await page.request.get(href)).status(), "the crew opens the checked file").toBe(200);
    // DEC-107: the file in which the check found a phone number never reaches the crew, on the page or in its read.
    await expectNoFileNamed(page, idea, FOUND_FILE, "the crew");
    await expectNoSeriousAxeIssues(page);

    // S-09.rules/1 for everyone else: a colleague off the crew sees neither file.
    const other = await browser.newContext();
    try {
      const o = await other.newPage();
      await signInAs(o, "tanvi");
      await o.goto(idea);
      await expect(o.getByRole("heading", { level: 2, name: "Team up on this idea" })).toBeVisible();
      await expect(attached(o).heading).toHaveCount(0);
      await expectNoFileNamed(o, idea, CHECKED_FILE, "a colleague off the crew");
      await expectNoFileNamed(o, idea, FOUND_FILE, "a colleague off the crew");
      await expectNoSeriousAxeIssues(o);
    } finally {
      await other.close();
    }
  },
);
