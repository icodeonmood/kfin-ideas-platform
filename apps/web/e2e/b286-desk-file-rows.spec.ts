/**
 * DEC-144 (2), BLD-B286 on S-R2's Attachments card (S-R2.left/2): a file still being checked is a grey "Being
 * checked" row and one that failed reads "Didn’t pass the checks", neither with "Open" (non-negotiables 4 and 8); a
 * checked file keeps its green badge and its "Open". The idea and its files are written straight into this run's
 * database (the upload and its checks are lane C's), as review-desk.spec.ts writes its ideas. Synthetic data only.
 */
import { expect, test, type Browser } from "@playwright/test";
import { Client } from "pg";

import { expectNoSeriousAxeIssues, PERSONAS, signIn } from "./helpers";

const DATABASE_URL =
  process.env.E2E_DATABASE_URL || "postgres://ideas:ideas@localhost:5432/ideas?sslmode=disable";

async function db<T>(fn: (c: Client) => Promise<T>): Promise<T> {
  const c = new Client({ connectionString: DATABASE_URL });
  await c.connect();
  try {
    return await fn(c);
  } finally {
    await c.end();
  }
}

/** The seeded sharer's contributor code (one is made if they have none yet), as review-desk.spec.ts finds it. */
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

/** A shared idea on the desk from the seeded sharer, with one of its own files in each state: its id and each file's
 * id by name. */
async function ideaWithFiles(
  code: string,
  title: string,
  files: [string, string][],
): Promise<{ ideaId: string; ids: Record<string, string> }> {
  return db(async (c) => {
    const r = await c.query<{ idea_id: string; id: string }>(
      "INSERT INTO ideas (idea_id, contributor_code, status, title, summary, often, affects, area, city, kind, " +
        "shared_at, decide_by, edit_closes_at) VALUES (next_idea_ref(), $1, 'with_review_desk', $2, " +
        "'Branch staff key the same call log twice a week.', 'Twice a week at one branch.', ARRAY['KFin teams'], " +
        "'Operations', 'Hyderabad', 'problem', now(), now() + interval '5 days', now() + interval '3 days') " +
        "RETURNING idea_id, id",
      [code, title],
    );
    const idea = r.rows[0]!;
    const ids: Record<string, string> = {};
    for (const [name, state] of files) {
      const a = await c.query<{ id: string }>(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, name, mime, bytes, store_key, kind, file_state, " +
          "checks) SELECT x.id, $1, $2, $3, 'application/pdf', 225280, 'quarantine/' || x.id, 'file', $4, " +
          "CASE WHEN $4 = 'checking' THEN '{\"waiting_for\": \"gatekeeper\"}'::jsonb ELSE '{}'::jsonb END " +
          "FROM (SELECT 'ATT-' || y || '-' || lpad(next_number('ATT', y)::text, 6, '0') AS id " +
          "FROM (SELECT to_char(now() AT TIME ZONE 'Asia/Kolkata', 'YYYY') AS y) t) x RETURNING id",
        [idea.id, code, name, state],
      );
      ids[name] = a.rows[0]!.id;
    }
    return { ideaId: idea.idea_id, ids };
  });
}

test("DEC-144 (2) BLD-B286 S-R2.left/2: Being checked and Didn’t pass the checks never open; checked keeps Open", async ({
  browser,
  page,
}, testInfo) => {
  test.skip(
    testInfo.project.name !== "desktop",
    "one layout is enough for the rows; the unit tests pin the rest",
  );
  const word = Date.now().toString(36);
  const code = await sharerCode(browser);
  const { ideaId, ids } = await ideaWithFiles(
    code,
    `Call logs keyed twice at the branch (${testInfo.project.name} ${word})`,
    [
      ["branch-returns.pdf", "checked"],
      ["call-log-week-47.pdf", "checking"],
      ["slip-scan.pdf", "infected"],
    ],
  );
  await signIn(page, PERSONAS.reviewer);
  await page.goto(`/desk/ideas/${ideaId}`);
  const card = page.locator('section[aria-labelledby="arts-t"]');
  const row = (name: string) => card.locator("li.ri-art", { hasText: name });

  await expect(row("branch-returns.pdf")).toContainText("Checked for personal details");
  await expect(
    row("branch-returns.pdf").getByRole("link", { name: "Open branch-returns.pdf" }),
  ).toBeVisible();

  await expect(row("call-log-week-47.pdf")).toContainText("Being checked");
  await expect(row("call-log-week-47.pdf").getByRole("link")).toHaveCount(0);

  await expect(row("slip-scan.pdf")).toContainText("Didn’t pass the checks");
  await expect(row("slip-scan.pdf").getByRole("link")).toHaveCount(0);

  // Non-negotiable 8 at the route too (lane C's files route, unchanged): neither opens for the desk
  for (const name of ["call-log-week-47.pdf", "slip-scan.pdf"]) {
    const res = await page.request.get(`/api/files/${ids[name]}/view`);
    expect([403, 404], name).toContain(res.status());
  }

  await expectNoSeriousAxeIssues(page);
});
