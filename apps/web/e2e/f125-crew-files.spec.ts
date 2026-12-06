/**
 * BLD-F125 in the browser, for lane D's look at S-09 and S-06. The crew see the idea's own checked files under
 * "Attached", drawn with S-06's C-FILE tile, and a file with details hidden says what was hidden ("Checked · Folio
 * hidden", C-FILE.row) on both screens. A file with a customer detail found and a link never reach the crew (DEC-107,
 * P18), and a colleague off the crew sees no "Attached" (S-09.rules/1). On a desk "Attached" sits under "About this
 * idea" in the left column, never beside the crew card; above it is the section's own space, 48 px on a desk and
 * 32 px on a phone. At 360 and 320 px a long name wraps inside its tile, the page never scrolls sideways (WCAG
 * 1.4.10) and each View is at least 44 px tall. axe at each width. Lane D's pictures on a branch's CI run only. The
 * idea and its files are written straight into this run's database, as b286-desk-file-rows.spec.ts writes them; the
 * sharer adds the link through the API. Synthetic people and files only.
 */
import { expect, test, type Browser, type Locator, type Page, type TestInfo } from "@playwright/test";

import { expectNoSeriousAxeIssues, expectNoSidewaysScroll, resizeTo, settleMotion, signIn } from "./helpers";
import { uniqueWord } from "./unique-word";
import { sql } from "./variants-lib";

const DESK = { width: 1280, height: 720 };
const PHONES = [
  { width: 360, height: 740 },
  { width: 320, height: 740 },
];
const LONG = "Synthetic-branch-refund-register-November-2026-final-copy-for-the-ops-team.pdf";
const HIDDEN = "rejection-codes-week-forty-six.pdf";
const FOUND = "counter-register-scan.pdf";

test.skip(({ viewport }) => viewport?.width !== 1280, "the test sets its own widths");

/** A new synthetic person, signed in on `page`, with a contributor code: the code. */
async function person(page: Page, name: string): Promise<string> {
  const id = `SYN-F125${Math.random().toString(36).slice(2, 8).toUpperCase()}`;
  const email = `${id.toLowerCase()}@kfintech.example`;
  await signIn(page, id, { employeeId: id, email, name });
  const [me] = await sql<{ id: string }>("SELECT id FROM users WHERE lower(email) = lower($1)", [email]);
  expect(me, "the person exists once signed in").toBeTruthy();
  await sql(
    "INSERT INTO contributor_map (contributor_code, user_id) VALUES ('CTR-' || substr(md5(random()::text), 1, 6), $1) " +
      "ON CONFLICT (user_id) DO NOTHING",
    [me!.id],
  );
  const [m] = await sql<{ contributor_code: string }>(
    "SELECT contributor_code FROM contributor_map WHERE user_id = $1",
    [me!.id],
  );
  return m!.contributor_code;
}

/** A shared idea on the desk, its sharer its lead, with a checked file (the long name), one checked with a folio
 * hidden and one holding a customer detail, a second apart in that order. Returns its reference and row id. */
async function ideaWithFiles(code: string, title: string): Promise<{ ref: string; uuid: string }> {
  const [idea] = await sql<{ idea_id: string; id: string }>(
    "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
      "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, " +
      "'Investors call the branch because the rejection SMS gives a code, not a reason.', " +
      "'About forty calls a day at one branch.', ARRAY['Investors'], 'Investor service', 'Hyderabad', 'problem', " +
      "now(), now() + interval '5 days', now() + interval '3 days') RETURNING idea_id, id",
    [code, title],
  );
  await sql(
    "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES ($1, $2, 'lead', 'shared')",
    [idea!.id, code],
  );
  const files: [string, string, string | null][] = [
    [LONG, "checked", null],
    [HIDDEN, "hidden_checked", "Folio hidden"],
    [FOUND, "personal_data_found", null],
  ];
  for (const [n, [name, state, note]] of files.entries()) {
    await sql(
      "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, name, mime, bytes, store_key, kind, file_state, " +
        "checks, hidden_note, created_at) SELECT x.id, $1, $2, $3, 'application/pdf', 225280, 'clean/' || x.id, " +
        "'file', $4, CASE WHEN $4 = 'personal_data_found' THEN '{\"found\": [\"phone\"]}'::jsonb ELSE '{}'::jsonb END, " +
        "$5, now() + ($6::int * interval '1 second') " +
        "FROM (SELECT 'ATT-' || y || '-' || lpad(next_number('ATT', y)::text, 6, '0') AS id " +
        "FROM (SELECT to_char(now() AT TIME ZONE 'Asia/Kolkata', 'YYYY') AS y) t) x",
      [idea!.id, code, name, state, note, n],
    );
  }
  return { ref: idea!.idea_id, uuid: idea!.id };
}

async function asAnother<T>(browser: Browser, go: (page: Page) => Promise<T>): Promise<T> {
  const ctx = await browser.newContext();
  try {
    return await go(await ctx.newPage());
  } finally {
    await ctx.close();
  }
}

async function box(l: Locator) {
  const b = await l.boundingBox();
  expect(b, "drawn").not.toBeNull();
  return b!;
}

/** Lane D's pictures, on a branch's CI run only: Playwright keeps them in apps/web/test-results, which CI uploads as
 * the run's `e2e-failed-tries` artifact (as BLD-B298's are). The section alone, with the phone's bars hidden for the
 * picture, and the whole page as it is. */
async function picture(page: Page, section: Locator, testInfo: TestInfo, label: string) {
  if (!process.env.CI || process.env.GITHUB_REF === "refs/heads/main") return;
  await settleMotion(page);
  await section.screenshot({
    path: testInfo.outputPath(`f125-${label}.png`),
    style: ".ptabs, .ptop { visibility: hidden; }",
  });
  await page.screenshot({ path: testInfo.outputPath(`f125-${label}-page.png`), fullPage: true });
}

/** Lane D's checks 2 to 5 at one width, on S-09 as the crew see it. Measured once the page has arrived: its blocks
 * rise in from 0.985 of their size (motion.css `moIn`), so a View measured mid-arrival reads 43.95 px. */
async function laidOut(page: Page, width: number) {
  const at = `at ${width} px`;
  await settleMotion(page);
  const attached = page.locator("section.ip-attached");
  const a = await box(attached);
  const about = await box(page.locator("section.ip-about"));
  // 2: under About this idea, in its column
  expect(Math.abs(a.x - about.x), `Attached starts where About does ${at}`).toBeLessThanOrEqual(1);
  expect(a.y, `Attached is under About ${at}`).toBeGreaterThanOrEqual(about.y + about.height - 1);
  if (width > 1100) {
    const team = await box(page.locator("section.ip-team"));
    expect(a.x + a.width, `Attached stays left of the crew card ${at}`).toBeLessThanOrEqual(team.x + 1);
  }
  // 3: the section's own space above it
  const gap = a.y - (about.y + about.height);
  expect(
    Math.abs(gap - (width <= 640 ? 32 : 48)),
    `space above Attached ${at} was ${gap}`,
  ).toBeLessThanOrEqual(1);
  // 4: the long name inside its tile, View beside it and at least 44 px tall, nothing sideways
  const tile = attached.locator("li.ip-file", { hasText: LONG });
  const t = await box(tile);
  const name = await box(tile.locator(".ip-file-n"));
  const view = await box(tile.locator("a.ip-file-v"));
  expect(t.x + t.width, `the tile fits the screen ${at}`).toBeLessThanOrEqual(width + 0.5);
  expect(name.x, `the name starts inside its tile ${at}`).toBeGreaterThanOrEqual(t.x - 0.5);
  expect(name.x + name.width, `the name stops before View ${at}`).toBeLessThanOrEqual(view.x + 0.5);
  expect(view.x + view.width, `View stays inside its tile ${at}`).toBeLessThanOrEqual(t.x + t.width + 0.5);
  for (const v of await attached.locator("a.ip-file-v").all())
    expect((await box(v)).height, `View is at least 44 px tall ${at}`).toBeGreaterThanOrEqual(44);
  await expectNoSidewaysScroll(page);
}

test("BLD-F125 S-09: the crew see the idea's own checked files under Attached; C-FILE.row says Folio hidden on S-06 and S-09", async ({
  browser,
  page,
}, testInfo) => {
  test.setTimeout(150_000);
  const lead = await person(page, "Synthetic Sharer");
  const { ref, uuid } = await ideaWithFiles(lead, `Rejection codes the SMS never explains ${uniqueWord()}`);
  const linkWord = uniqueWord();
  const added = await page.request.post("/api/links", {
    data: { url: `https://intranet.kfintech.com/ops/${linkWord}`, idea_id: ref },
  });
  expect(added.ok(), await added.text()).toBe(true);

  // S-06, the sharer's own page: the same tile says what was hidden
  await page.goto(`/ideas/${ref}`);
  const shared = page.locator('section[aria-labelledby="ip-shared-h"]');
  await expect(shared.locator("li.ip-file", { hasText: HIDDEN }).locator(".ip-file-m")).toHaveText(
    "225 KB · Checked · Folio hidden",
  );
  await expect(shared.locator("li.ip-file", { hasText: LONG }).locator(".ip-file-m")).toHaveText(
    "225 KB · Checked",
  );
  for (const size of [DESK, ...PHONES]) {
    await resizeTo(page, size);
    await picture(page, shared, testInfo, `s06-${size.width}`);
  }

  await asAnother(browser, async (crew) => {
    const code = await person(crew, "Synthetic Crew");
    await sql(
      "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES ($1, $2, 'crew', 'teamup')",
      [uuid, code],
    );
    await resizeTo(crew, DESK);
    await crew.goto(`/ideas/${ref}`);
    // 1: exactly the two checked files, the hidden one saying what was hidden; never the found file or the link
    const attached = crew.locator("section.ip-attached");
    await expect(attached.getByRole("heading", { level: 2, name: "Attached" })).toBeVisible();
    await expect(attached.locator("li.ip-file")).toHaveCount(2);
    await expect(attached.locator("li.ip-file").first()).toContainText(LONG);
    await expect(attached.locator("li.ip-file", { hasText: HIDDEN }).locator(".ip-file-m")).toHaveText(
      "225 KB · Checked · Folio hidden",
    );
    const html = await crew.content();
    for (const never of [FOUND, linkWord]) expect(html, `the crew never get ${never}`).not.toContain(never);

    for (const size of [DESK, ...PHONES]) {
      await resizeTo(crew, size);
      await laidOut(crew, size.width);
      await picture(crew, attached, testInfo, `s09-${size.width}`);
      // 5
      await expectNoSeriousAxeIssues(crew);
    }
  });

  // S-09.rules/1: a colleague off the crew sees no Attached and none of the files
  await asAnother(browser, async (colleague) => {
    await person(colleague, "Synthetic Colleague");
    await colleague.goto(`/ideas/${ref}`);
    await expect(colleague.getByRole("heading", { level: 2, name: "About this idea" })).toBeVisible();
    await expect(colleague.getByRole("heading", { name: "Attached" })).toHaveCount(0);
    const html = await colleague.content();
    for (const never of [LONG, HIDDEN, FOUND, linkWord])
      expect(html, `a colleague never gets ${never}`).not.toContain(never);
  });
});
