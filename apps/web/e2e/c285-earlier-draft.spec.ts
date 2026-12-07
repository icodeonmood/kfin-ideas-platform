/**
 * BLD-C285 in the browser (the lead's ask, Sun 6 Dec 2026; look items (k) and (l)). On S-04 the "Continue that draft"
 * card sits under the box, its left and right edges on the box's own within 1px, at a desk, at 360 and at 320, with
 * the assistant on and in Capture first's layout. The banner about another device keeps 20px from the panel. The
 * pictures it saves are for lane D's look review; with the assistant really off, lane G measures the same in
 * J-SHARE/v6 (BLD-G018). A real stack; synthetic words only.
 */
import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { expectNoSeriousAxeIssues, expectNoSidewaysScroll, PERSONAS, resizeTo, signIn } from "./helpers";

const isPhone = (info: TestInfo) => info.project.name === "phone-360";

/** The person's earlier draft, so S-04 offers it (J-RESUME/4). */
async function earlierDraft(page: Page): Promise<string> {
  const made = await page.request.post("/api/drafts", {
    data: {
      channel: "web",
      via: "typed",
      text: "Synthetic: the canteen token machine runs out of paper rolls before lunch most days.",
    },
    headers: {
      "Idempotency-Key": `e2e-c285-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    },
  });
  expect(made.status(), "make the person's earlier draft").toBeLessThan(300);
  return ((await made.json()) as { draft: { id: string } }).draft.id;
}

/** Where the card and the box are, and which comes first in the DOM. */
function measure(page: Page) {
  return page.evaluate(() => {
    const card = document.querySelector('.cz .stage2 > .ban[aria-label="Your earlier draft"]');
    const box = document.querySelector(".cz .stage2 > .prompt");
    if (!card || !box) return null;
    const c = card.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    return {
      card: { top: c.top, left: c.left, right: c.right },
      box: { bottom: b.bottom, left: b.left, right: b.right },
      after: Boolean(box.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING),
    };
  });
}

async function expectUnderTheBox(page: Page, where: string) {
  await expect.poll(() => measure(page), { message: `${where}: the card and the box` }).not.toBeNull();
  const m = (await measure(page))!;
  expect(m.after, `${where}: after the box in the DOM too`).toBe(true);
  expect(m.card.top, `${where}: under the box`).toBeGreaterThanOrEqual(m.box.bottom);
  expect(Math.abs(m.card.left - m.box.left), `${where}: the left edge on the box's`).toBeLessThanOrEqual(1);
  expect(Math.abs(m.card.right - m.box.right), `${where}: the right edge on the box's`).toBeLessThanOrEqual(
    1,
  );
}

test.describe("BLD-C285 S-04 J-RESUME/4: the earlier draft's card under the box, in its column", () => {
  test("at the project's width, then 320; the card's buttons work from under the box; axe", async ({
    page,
  }, info) => {
    await signIn(page, PERSONAS.contributor);
    await earlierDraft(page);
    await page.goto("/share");
    const card = page.getByRole("region", { name: "Your earlier draft" });
    await expect(card).toBeVisible({ timeout: 15_000 });
    const name = isPhone(info) ? "phone-360" : "desk-1280";
    await expectUnderTheBox(page, name);
    await page.screenshot({ path: info.outputPath(`c285-card-${name}.png`) }); // before axe's resizes (lane D)
    await expectNoSeriousAxeIssues(page);
    if (isPhone(info)) {
      await resizeTo(page, { width: 320, height: 640 });
      await expectUnderTheBox(page, "320");
      await expectNoSidewaysScroll(page);
      await page.screenshot({ path: info.outputPath("c285-card-phone-320.png") });
    }
    await expect(
      card.getByRole("button", { name: isPhone(info) ? "Continue it" : "Continue that draft" }),
    ).toBeVisible();
    await card.getByRole("button", { name: "Start a new one" }).click();
    await expect(card).toHaveCount(0);
    await expect(page.getByRole("textbox", { name: "Describe the problem" })).toBeFocused();
  });

  test("a desk at 1440 and 1100, with the assistant on and in Capture first's 960px column", async ({
    page,
  }, info) => {
    test.skip(isPhone(info), "the desk's columns");
    await signIn(page, PERSONAS.contributor);
    await earlierDraft(page);
    await page.goto("/share");
    await expect(page.getByRole("region", { name: "Your earlier draft" })).toBeVisible({ timeout: 15_000 });
    for (const width of [1440, 1100]) {
      await resizeTo(page, { width, height: 900 });
      await expectUnderTheBox(page, `${width}, the assistant on`);
      await page.screenshot({ path: info.outputPath(`c285-card-desk-${width}.png`) });
    }
    // With the assistant off (Capture first, DEC-125) the column is up to 960px wide. `ai.all` is one switch for
    // every test that runs now, so the page takes only the layout here, as width-change.spec.ts does; J-SHARE/v6
    // measures it with the switch really off (lane G, BLD-G018).
    await page.locator(".cz").evaluate((el) => el.classList.add("capture"));
    for (const width of [1440, 1100]) {
      await resizeTo(page, { width, height: 900 });
      await expectUnderTheBox(page, `${width}, Capture first's layout`);
      await expectNoSidewaysScroll(page);
      await page.screenshot({ path: info.outputPath(`c285-card-desk-${width}-capture.png`) });
    }
  });
});

test("BLD-C285 (k) L-DRAFT.autosave/5: the banner about another device keeps 20px from the panel", async ({
  page,
}, info) => {
  await signIn(page, PERSONAS.contributor);
  const id = await earlierDraft(page);
  await page.goto(`/share/${id}`);
  const box = page.getByRole("textbox", {
    name: "Add a detail, like how often it happens or what you tried",
  });
  await expect(box).toBeVisible({ timeout: 30_000 });
  // The server says another device has the draft now (as check-it.spec.ts's BLD-C280 test does).
  await page.route(`**/api/drafts/${id}/messages**`, (route) =>
    route.request().method() === "POST"
      ? route.fulfill({
          status: 409,
          json: {
            error: { code: "open_elsewhere", message: "This draft is open on your laptop. Carry on here?" },
          },
        })
      : route.continue(),
  );
  await box.fill("Synthetic: it is worst on the first working day of the month.");
  await box.press("Enter");
  const banner = page
    .locator(".cz > .ban")
    .filter({ hasText: "This draft is open on your laptop. Carry on here?" });
  await expect(banner).toBeVisible();
  const sizes = isPhone(info)
    ? [
        ["phone-360", { width: 360, height: 740 }],
        ["phone-320", { width: 320, height: 640 }],
      ]
    : [
        ["desk-1280", { width: 1280, height: 720 }],
        ["desk-768", { width: 768, height: 900 }],
      ];
  for (const [name, size] of sizes as Array<[string, { width: number; height: number }]>) {
    await resizeTo(page, size);
    const gap = await banner.evaluate((el) => {
      const next = el.nextElementSibling!;
      return next.getBoundingClientRect().top - el.getBoundingClientRect().bottom;
    });
    expect(gap, `${name}: 20px between the banner and the panel's row`).toBeGreaterThanOrEqual(19.5);
    expect(gap, name).toBeLessThanOrEqual(20.5);
    await page.screenshot({ path: info.outputPath(`c285-elsewhere-${name}.png`) });
  }
  await expectNoSeriousAxeIssues(page);
});
