import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { expectNoSeriousAxeIssues, expectNoSidewaysScroll, resizeTo, signIn } from "./helpers";

/**
 * BLD-C284 in the browser (the lead's ask, Sun 6 Dec 2026): while recording, the box's tool row reads "Stop" (with
 * its time) on the left and the screen's own send button on the right, on one line, each target at least 44px, with
 * no mic icon. On Home at the project's width and at 320, and on S-04 at a desk. The pictures are for lane D's look
 * review. A finished note needs a fake note from the speech service, which no e2e helper gives yet; the unit tests
 * (c284-voice-row, s03-home) and lane G's journey cover what follows Stop. Chromium's fake microphone, granted for
 * this file's own browser (as home-voice.spec.ts); a new synthetic person per run. Synthetic words only.
 */
test.use({
  permissions: ["microphone"],
  reducedMotion: "reduce",
  launchOptions: {
    args: [
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      "--autoplay-policy=no-user-gesture-required",
    ],
  },
});

const isPhone = (info: TestInfo) => info.project.name === "phone-360";

async function signInFresh(page: Page, tag: string) {
  const id = `SYN-E${tag}${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, id, {
    employeeId: id,
    email: `${id.toLowerCase()}@kfintech.example`,
    name: "Synthetic Voicer",
  });
}

/** Stop on the left and the send button on the right of the same row, both at least 44px. */
async function expectOneRow(page: Page, send: string, where: string) {
  const foot = page.locator(".prompt .cfoot").first();
  const stop = foot.getByRole("button", { name: "Stop", exact: true });
  const go = foot.getByRole("button", { name: send, exact: true });
  await expect(stop, `${where}: Stop`).toBeVisible({ timeout: 15_000 });
  // The clock first: when it draws, Stop widens, the line beside it can wrap and the row grows, so both buttons move
  // down together (lane D's read of run 47706577108, where Stop was measured before the clock and the send after it).
  await expect(stop, `${where}: Stop's clock`).toHaveText(/^Stop, \d+:\d\d$/, { timeout: 15_000 });
  // As shown, not only as written: no gap may land between the word and the comma (lane D's walk 7).
  expect(
    await stop.evaluate((el) => (el as HTMLElement).innerText.trim()),
    `${where}: Stop's words as shown`,
  ).toMatch(/^Stop, \d+:\d\d$/);
  await expect(go, `${where}: ${send}`).toBeVisible();
  await expect(go).not.toHaveAttribute("aria-disabled", "true");
  await expect(foot.locator(".mic2"), `${where}: no mic icon while recording`).toHaveCount(0);
  // Both boxes from one layout, so nothing can move between the two reads.
  const [s, g] = await page.evaluate(
    (els) =>
      els.map((el) => {
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height };
      }),
    [(await stop.elementHandle())!, (await go.elementHandle())!],
  );
  expect(s.x + s.width, `${where}: Stop left of ${send}`).toBeLessThan(g.x);
  expect(Math.abs(s.y + s.height / 2 - (g.y + g.height / 2)), `${where}: on one line`).toBeLessThanOrEqual(4);
  expect(s.height, `${where}: Stop's target`).toBeGreaterThanOrEqual(44);
  expect(s.width, `${where}: Stop's target`).toBeGreaterThanOrEqual(44);
  expect(g.height, `${where}: the send target`).toBeGreaterThanOrEqual(44);
}

test("BLD-C284 Home: while recording, Stop on the left and Continue to Share a problem on the right; at 320 too; axe", async ({
  page,
}, info) => {
  await signInFresh(page, "C284H");
  await page.goto("/");
  const tap = page.getByRole("button", { name: "Tap to start speaking", exact: true });
  await expect(tap).toBeVisible({ timeout: 15_000 });
  const home = page.url(); // Home's own address ("/" leads to /home)
  await tap.click();
  const name = isPhone(info) ? "home-360" : "home-desk";
  await expectOneRow(page, "Continue to Share a problem", name);
  await expect(page.getByText("Listening. Up to 3 minutes.").first()).toBeVisible();
  await expectNoSeriousAxeIssues(page);
  await page.screenshot({ path: info.outputPath(`c284-recording-${name}.png`) });
  if (isPhone(info)) {
    await resizeTo(page, { width: 320, height: 640 });
    await expectOneRow(page, "Continue to Share a problem", "home-320");
    await expectNoSidewaysScroll(page);
    await page.screenshot({ path: info.outputPath("c284-recording-home-320.png") });
  }
  await page.locator(".prompt .cfoot").first().getByRole("button", { name: "Stop", exact: true }).click();
  await expect(page.locator(".prompt .cfoot .vstop")).toHaveCount(0, { timeout: 15_000 });
  await page.waitForTimeout(500);
  expect(page.url(), "Stop sends nothing: Home stays").toBe(home);
});

test("BLD-C284 S-04 at a desk: while recording, Stop on the left and Start my draft on the right", async ({
  page,
}, info) => {
  test.skip(isPhone(info), "a phone's S-04 may listen in the dock (S3); Home covers the phone's row");
  await signInFresh(page, "C284S");
  await page.goto("/share?new=1");
  await page.getByRole("button", { name: "Tap to start speaking", exact: true }).click();
  await expectOneRow(page, "Start my draft", "s04-desk");
  await expectNoSeriousAxeIssues(page);
  await page.screenshot({ path: info.outputPath("c284-recording-s04-desk.png") });
});
