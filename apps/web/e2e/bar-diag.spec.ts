/** BLD-D047 side measurement (throwaway, never lands): which pages scroll sideways between 641 and 1024 px, and what
 * sticks out. Class names and numbers only. Synthetic words only. */
import { expect, test, type Page } from "@playwright/test";

import { PERSONAS, signIn } from "./helpers";

const WIDTHS = [600, 641, 680, 720, 768, 800, 840, 860, 880, 900, 960, 1024, 1280];
const WORDS = "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");

async function measure(page: Page, name: string) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 740 });
    await page.waitForFunction((w) => window.innerWidth === w, width);
    await page.waitForTimeout(350);
    const r = await page.evaluate(() => {
      const root = document.documentElement;
      const over = root.scrollWidth - root.clientWidth;
      if (over <= 0) return { over, out: [] as string[] };
      const out = Array.from(document.querySelectorAll<HTMLElement>("body *"))
        .filter((el) => el.getBoundingClientRect().right > root.clientWidth + 1 && el.offsetWidth > 1)
        .slice(0, 8)
        .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).split(" ")[0]}@${Math.round(el.getBoundingClientRect().right)}`);
      return { over, out };
    });
    console.log(`BAR ${name} ${width} over=${r.over} ${r.out.join(" ")}`);
  }
  await page.setViewportSize({ width: 1280, height: 740 });
}

test("which pages scroll sideways", async ({ page }) => {
  test.setTimeout(400_000);
  const id = `SYN-BD${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, id, { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Synthetic Bar" });
  for (const path of ["/home", "/share?new=1", "/wall", "/my-ideas", "/inbox", "/crew", "/journey", "/profile", "/how-it-works"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle").catch(() => undefined);
    await measure(page, path);
  }
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  const draft = new URL(page.url()).pathname.split("/").pop()!;
  await page.waitForTimeout(8_000);
  await measure(page, "/share/:id");
  await page.goto(`/share/${draft}/check`);
  await page.getByRole("button", { name: "Change the title", exact: true }).waitFor();
  await measure(page, "/share/:id/check");
  const sorted = await page.request.patch(`/api/drafts/${draft}/sorting`, {
    data: { affects: ["Investors"], kind: "problem", area: "Investor service", brings: ["saves_time"], confirm: true },
  });
  console.log("BAR sorted", sorted.status());
  await page.reload();
  await page.getByRole("button", { name: /^(?:\d )?Send it\b/ }).click();
  await page.getByRole("button", { name: "Submit" }).click();
  await page.waitForURL(/\/ideas\/IDEA-/);
  const idea = new URL(page.url()).pathname;
  await page.waitForTimeout(2_000);
  await measure(page, "/ideas/:id");
  await page.goto(`${idea}/edit`);
  await page.waitForTimeout(2_000);
  await measure(page, "/ideas/:id/edit");
  await page.goto(`${idea}/conversation`);
  await page.waitForTimeout(2_000);
  await measure(page, "/ideas/:id/conversation");
});

test("the desk", async ({ page }) => {
  test.setTimeout(200_000);
  await signIn(page, PERSONAS.reviewer);
  await page.goto("/review");
  await page.waitForTimeout(2_000);
  await measure(page, "/review");
});
