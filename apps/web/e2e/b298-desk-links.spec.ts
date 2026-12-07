/**
 * BLD-B298 on S-R2's Attachments card (S-R2.left/2): a link the sharer added is a row on the review desk's page, with
 * its masked address as plain text and nothing to open, and the page never asks the link's host for anything
 * (non-negotiable 8). The file rows' labels stay inside their tile and never run under "Open", on a desk and at 360
 * and 320 px, and the page never scrolls sideways (lane D's row, WCAG 1.4.10). The idea and its files are written
 * straight into this run's database, as b286-desk-file-rows.spec.ts does; the sharer adds the link through the API.
 * Synthetic data only.
 */
import { expect, test, type Browser, type Locator, type TestInfo } from "@playwright/test";
import { Client } from "pg";

import { expectNoSeriousAxeIssues, PERSONAS, resizeTo, signIn } from "./helpers";

const DATABASE_URL =
  process.env.E2E_DATABASE_URL || "postgres://ideas:ideas@localhost:5432/ideas?sslmode=disable";
const HOST = "dashboards.example.org";
const PAN = "ABCPK1234F"; // synthetic; the rules mask it in the address

async function db<T>(fn: (c: Client) => Promise<T>): Promise<T> {
  const c = new Client({ connectionString: DATABASE_URL });
  await c.connect();
  try {
    return await fn(c);
  } finally {
    await c.end();
  }
}

/** The seeded sharer's contributor code (one is made if they have none yet), as b286-desk-file-rows.spec.ts finds it. */
async function sharerCode(browser: Browser): Promise<string> {
  const ctx = await browser.newContext();
  try {
    const page = await ctx.newPage();
    await signIn(page, PERSONAS.contributor);
    const me = (await (await page.request.get("/api/me")).json()) as { email: string };
    return await db(async (c) => {
      const u = await c.query<{ id: string }>("SELECT id FROM users WHERE email = $1", [me.email]);
      await c.query(
        "INSERT INTO contributor_map (contributor_code, user_id) VALUES ('CTR-' || substr(md5(random()::text), 1, 6), $1) " +
          "ON CONFLICT (user_id) DO NOTHING",
        [u.rows[0]!.id],
      );
      const m = await c.query<{ contributor_code: string }>(
        "SELECT contributor_code FROM contributor_map WHERE user_id = $1",
        [u.rows[0]!.id],
      );
      return m.rows[0]!.contributor_code;
    });
  } finally {
    await ctx.close();
  }
}

/** A shared idea on the desk from the seeded sharer with a checked file and one holding a customer detail, the row
 * with the most labels. Returns its reference. */
async function ideaWithFiles(code: string, title: string): Promise<string> {
  return db(async (c) => {
    const r = await c.query<{ idea_id: string; id: string }>(
      "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
        "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, " +
        "'Branch staff look up refunds in two places.', 'Every day at one branch.', ARRAY['KFin teams'], " +
        "'Operations', 'Hyderabad', 'problem', now(), now() + interval '5 days', now() + interval '3 days') " +
        "RETURNING idea_id, id",
      [code, title],
    );
    const idea = r.rows[0]!;
    for (const [name, state] of [
      ["branch-returns.pdf", "checked"],
      ["refund-slip-scan.pdf", "personal_data_found"],
    ]) {
      await c.query(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, name, mime, bytes, store_key, kind, file_state, " +
          "checks) SELECT x.id, $1, $2, $3, 'application/pdf', 225280, 'clean/' || x.id, 'file', $4, '{}'::jsonb " +
          "FROM (SELECT 'ATT-' || y || '-' || lpad(next_number('ATT', y)::text, 6, '0') AS id " +
          "FROM (SELECT to_char(now() AT TIME ZONE 'Asia/Kolkata', 'YYYY') AS y) t) x",
        [idea.id, code, name, state],
      );
    }
    return idea.idea_id;
  });
}

/** Lane D's pictures of the Attachments card, on a branch's CI run only: Playwright keeps them in
 * apps/web/test-results, which CI uploads as the run's `e2e-failed-tries` artifact. On main that artifact stays for
 * failed tries alone (BLD-A263). On a phone the sticky panel and the tab bar would cover the card: they are hidden
 * for the picture only. */
async function picture(card: Locator, testInfo: TestInfo, label: string) {
  if (!process.env.CI || process.env.GITHUB_REF === "refs/heads/main") return;
  const path = testInfo.outputPath(`b298-attachments-${label}.png`);
  await card.screenshot({ path, style: ".ri-panel, .ptabs { visibility: hidden; }" });
}

/** Every label inside its tile, and neither the line nor a label under "Open". */
async function laidOut(row: Locator, label: string) {
  const tile = (await row.boundingBox())!;
  const open = row.getByRole("link");
  const go = (await open.count()) ? await open.boundingBox() : null;
  const pills = await row.locator(".pill").all();
  expect(pills.length, label).toBeGreaterThan(0);
  for (const pill of pills) {
    const b = (await pill.boundingBox())!;
    expect(b.x, label).toBeGreaterThanOrEqual(tile.x - 0.5);
    expect(b.x + b.width, label).toBeLessThanOrEqual(tile.x + tile.width + 0.5);
    if (go) expect(b.x + b.width <= go.x + 0.5 || b.y >= go.y + go.height - 0.5, label).toBe(true);
  }
  if (go) {
    const meta = (await row.locator(".ri-art-b .meta").boundingBox())!;
    expect(meta.x + meta.width, label).toBeLessThanOrEqual(go.x + 0.5);
  }
}

test("BLD-B298 S-R2.left/2: a link is a row with its masked address and nothing to open; labels stay in their tile", async ({
  browser,
  page,
}, testInfo) => {
  const word = Date.now().toString(36);
  const code = await sharerCode(browser);
  const ideaId = await ideaWithFiles(code, `Refunds looked up twice (${testInfo.project.name} ${word})`);
  const typed = `https://${HOST}/refunds/today?pan=${PAN}&view=branch`;
  const sharer = await browser.newContext();
  try {
    const p = await sharer.newPage();
    await signIn(p, PERSONAS.contributor);
    const added = await p.request.post("/api/links", { data: { url: typed, idea_id: ideaId } });
    expect(added.ok(), await added.text()).toBe(true);
  } finally {
    await sharer.close();
  }

  const hosts: string[] = [];
  page.on("request", (r) => hosts.push(new URL(r.url()).hostname));
  await signIn(page, PERSONAS.reviewer);
  await page.goto(`/desk/ideas/${ideaId}`);
  const card = page.locator('section[aria-labelledby="arts-t"]');
  const link = card.locator("li.ri-art", { hasText: HOST });
  await expect(link.locator(".ri-art-ic")).toHaveText("Link");
  await expect(link).toContainText("Attached by");
  await expect(link).toContainText("External link.");
  await expect(link.locator("strong")).toContainText("view=branch");
  await expect(link).not.toContainText(PAN);
  await expect(link.getByRole("link")).toHaveCount(0);
  await expect(link.getByRole("button")).toHaveCount(0);
  await expect(link.locator(".pill")).toHaveCount(0);
  // The Attached part counts it by its name (S-R2.left/3)
  await expect(page.locator(".ri-part", { hasText: `One link: ${HOST}/refunds/today.` })).toHaveCount(1);

  const row = (name: string) => card.locator("li.ri-art", { hasText: name });
  const widths = testInfo.project.name === "phone-360" ? [360, 320] : [page.viewportSize()!.width];
  for (const width of widths) {
    if (width !== page.viewportSize()!.width) await resizeTo(page, { width, height: 740 });
    await laidOut(row("branch-returns.pdf"), `checked at ${width}`);
    await laidOut(row("refund-slip-scan.pdf"), `customer detail at ${width}`);
    await picture(card, testInfo, `${width}px`);
    await expectNoSeriousAxeIssues(page);
  }
  if (testInfo.project.name === "phone-360") {
    // Lane D: the two-row look at its tightest, the list just over the container query's 360 px
    await resizeTo(page, { width: 360, height: 740 });
    const list = (await card.locator(".ri-arts-list").first().boundingBox())!;
    const width = 360 + (360 - Math.floor(list.width)) + 2;
    await resizeTo(page, { width, height: 740 });
    for (const name of ["branch-returns.pdf", "refund-slip-scan.pdf"]) {
      await laidOut(row(name), `${name}, two rows at ${width}`);
      const badge = (await row(name).locator(".ri-art-ic").boundingBox())!;
      const labels = (await row(name).locator(".ri-art-l").boundingBox())!;
      expect(labels.x, `${name}: labels beside the badge at ${width}`).toBeGreaterThan(badge.x + badge.width);
    }
    await picture(card, testInfo, `two-rows-${width}px`);
  }
  expect(hosts).not.toContain(HOST);
});
