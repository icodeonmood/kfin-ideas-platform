/** BLD-D048 pictures and the last pages to measure (throwaway, never lands). Synthetic people and words only. */
import { expect, test, type Page } from "@playwright/test";

import { PERSONAS, resizeTo, signIn } from "./helpers";

const DIR = `${process.env.TEST_RESULTS || "/tmp"}/shots`;
const WIDTHS = [641, 720, 768, 844, 880, 900, 1280];
const WORDS = "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.describe.configure({ timeout: 300_000 });

async function shots(page: Page, name: string, height = 500) {
  for (const width of WIDTHS) {
    await resizeTo(page, { width, height });
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${DIR}/${name}-${width}.png` });
    const box = await page.locator(".tbar-in").boundingBox().catch(() => null);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    console.log(`SHOT ${name} ${width} bar=${box ? Math.round(box.height) : "none"} over=${over}`);
  }
  await resizeTo(page, { width: 1280, height: 740 });
}

test("pictures: Tell it, Check it, Edit, Admin", async ({ page, browser }) => {
  const id = `SYN-BS${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, id, { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Synthetic Shots" });
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  const draft = new URL(page.url()).pathname.split("/").pop()!;
  await page.waitForTimeout(8_000);
  await shots(page, "tell");
  const sorted = await page.request.patch(`/api/drafts/${draft}/sorting`, {
    data: { affects: ["Investors"], kind: "problem", area: "Investor service", brings: ["saves_time"], confirm: true },
  });
  console.log("SHOT sorted", sorted.status());
  await page.goto(`/share/${draft}/check`);
  await page.getByRole("button", { name: "Change the title", exact: true }).waitFor();
  await shots(page, "check");
  await page.getByRole("button", { name: /^(?:\d )?Send it\b/ }).click();
  await page.getByRole("button", { name: "Submit" }).click();
  await page.waitForURL(/\/ideas\/IDEA-/);
  await page.goto(`${new URL(page.url()).pathname}/edit`);
  await page.waitForTimeout(2_000);
  await shots(page, "edit");
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 740 } });
  const admin = await ctx.newPage();
  await signIn(admin, PERSONAS.admin);
  await admin.goto("/admin");
  await admin.getByRole("heading", { level: 2, name: "Kill switches" }).scrollIntoViewIfNeeded();
  await admin.waitForTimeout(500);
  for (const width of [720, 880, 1280]) {
    await resizeTo(admin, { width, height: 900 });
    await admin.getByRole("heading", { level: 2, name: "Kill switches" }).evaluate((h) => h.scrollIntoView());
    await admin.waitForTimeout(400);
    await admin.screenshot({ path: `${DIR}/admin-${width}.png` });
  }
  await ctx.close();
});

test("links to one delivery, a One's pages and an Ember issue", async ({ browser }) => {
  const seen = new Map<string, string>();
  for (const who of ["SYN-10006", "SYN-10001", "SYN-10013", "SYN-10012", "SYN-10008", "SYN-10004"]) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 740 } });
    const page = await ctx.newPage();
    await signIn(page, who);
    for (const path of ["/home", "/one", "/delivery", "/ember", "/constellation", "/committee", "/inbox", "/wall", "/admin"]) {
      await page.goto(path);
      await page.waitForTimeout(1_000);
      const hrefs = await page.evaluate(() =>
        Array.from(document.querySelectorAll("a[href]"), (a) => a.getAttribute("href")!).filter((h) =>
          /^\/(delivery\/.|ones\/(showcase|write)\/.|ember\/(?!compose).)/.test(h),
        ),
      );
      for (const h of hrefs) {
        const kind = h.split("/").slice(1, h.startsWith("/ones/") ? 3 : 2).join("/");
        if (seen.has(kind)) continue;
        seen.set(kind, who);
        await page.goto(h);
        await page.waitForTimeout(1_500);
        const out: string[] = [];
        for (const width of [641, 720, 768, 844, 880]) {
          await resizeTo(page, { width, height: 740 });
          const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
          out.push(`${width}:${Math.max(0, over)}`);
        }
        console.log(`LINK ${kind} by ${who} from ${path}: ${out.join(" ")}`);
        await resizeTo(page, { width: 1280, height: 740 });
        await page.goto(path);
      }
    }
    await ctx.close();
  }
  console.log(`LINK found: ${[...seen.keys()].join(", ") || "none"}`);
});
