import { expect, test, type Page, type TestInfo } from "@playwright/test";

import { expectNoSeriousAxeIssues, expectNoSidewaysScroll, resizeTo, signIn } from "./helpers";

/**
 * BLD-C284 in the browser (the lead's ask, Sun 6 Dec 2026), as BLD-C286 (DEC-169) changes it: while recording, the
 * box's tool row is the recording bar only: "Stop" (with its clock) on the left, then the listening line, on one
 * line, Stop's target at least 44px; no send button, no mic icon and no "+". On Home at the project's width and at
 * 320, and on S-04 at a desk. The pictures are for lane D's look review. A finished note needs a fake note from the
 * speech service, which no e2e helper gives yet; the unit tests (c284-voice-row, c286-voice-english, s03-home) and
 * lane G's journey cover what follows Stop. Chromium's fake microphone, granted for this file's own browser (as
 * home-voice.spec.ts); a new synthetic person per run. Synthetic words only.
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

/** The recording bar only (BLD-C286): Stop on the left with the listening line beside it; no send, no mic, no "+". */
async function expectRecordingBar(page: Page, send: string, where: string) {
  const foot = page.locator(".prompt .cfoot").first();
  const stop = foot.getByRole("button", { name: "Stop", exact: true });
  const line = foot.locator(".cnt");
  await expect(stop, `${where}: Stop`).toBeVisible({ timeout: 15_000 });
  // The clock first (BLD-C288): when it draws, Stop widens, the line beside it can wrap and the row grows, so what is
  // measured before it moves after it (lane D's read of run 47706577108; main's run 47711314041, W-555).
  await expect(stop, `${where}: Stop's clock`).toHaveText(/^Stop, \d+:\d\d$/, { timeout: 15_000 });
  // As shown, not only as written: no gap may land between the word and the comma (lane D's walk 7).
  expect(
    await stop.evaluate((el) => (el as HTMLElement).innerText.trim()),
    `${where}: Stop's words as shown`,
  ).toMatch(/^Stop, \d+:\d\d$/);
  await expect(line, `${where}: the listening line`).toHaveText("Listening. Up to 3 minutes.");
  await expect(
    page.getByRole("button", { name: send, exact: true }),
    `${where}: no ${send} while recording`,
  ).toHaveCount(0);
  await expect(
    page.getByRole("link", { name: send, exact: true }),
    `${where}: no ${send} while recording`,
  ).toHaveCount(0);
  await expect(foot.locator(".sendw"), `${where}: no send while recording`).toHaveCount(0);
  await expect(foot.locator(".mic2:not(.hid)"), `${where}: no mic icon while recording`).toHaveCount(0);
  await expect(foot.locator(".attach-btn"), `${where}: no '+' while recording`).toHaveCount(0);
  // The three boxes from one layout, so nothing can move between the reads (BLD-C288): Stop is the foot's `.vstop`
  // and the line its `.cnt`, both found by name above.
  const [f, s, l] = await foot.evaluate((el) => {
    const box = (e: Element) => {
      const r = e.getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    };
    return [box(el), box(el.querySelector(".vstop")!), box(el.querySelector(".cnt")!)];
  });
  expect(s.x - f.x, `${where}: Stop on the left`).toBeLessThanOrEqual(32);
  expect(s.x + s.width, `${where}: the line after Stop`).toBeLessThanOrEqual(l.x);
  expect(Math.abs(s.y + s.height / 2 - (l.y + l.height / 2)), `${where}: on one line`).toBeLessThanOrEqual(4);
  expect(s.height, `${where}: Stop's target`).toBeGreaterThanOrEqual(44);
  expect(s.width, `${where}: Stop's target`).toBeGreaterThanOrEqual(44);
}

/** The row mid-screen, clear of the phone's tab bar, and the page settled before a picture (lane D's look review). */
async function rowInView(page: Page) {
  await page
    .locator(".prompt .cfoot")
    .first()
    .evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expect
    .poll(async () => {
      const before = await page.evaluate(() => window.scrollY);
      await page.waitForTimeout(150);
      return (await page.evaluate(() => window.scrollY)) === before;
    })
    .toBe(true);
}

test("BLD-C284 BLD-C286 Home: while recording, the recording bar only, and no Continue; at 320 too; axe", async ({
  page,
}, info) => {
  await signInFresh(page, "C284H");
  await page.goto("/");
  const tap = page.getByRole("button", { name: "Tap to start speaking", exact: true });
  await expect(tap).toBeVisible({ timeout: 15_000 });
  const home = page.url(); // Home's own address ("/" leads to /home)
  await tap.click();
  const name = isPhone(info) ? "home-360" : "home-desk";
  await expectRecordingBar(page, "Continue to Share a problem", name);
  // The picture before axe: its sideways-scroll check resizes the page and back.
  if (isPhone(info)) await rowInView(page);
  await page.screenshot({ path: info.outputPath(`c286-recording-${name}.png`) });
  await expectNoSeriousAxeIssues(page);
  if (isPhone(info)) {
    await resizeTo(page, { width: 320, height: 640 });
    await expectRecordingBar(page, "Continue to Share a problem", "home-320");
    await rowInView(page);
    await page.screenshot({ path: info.outputPath("c286-recording-home-320.png") });
    await expectNoSidewaysScroll(page);
  }
  await page.locator(".prompt .cfoot").first().getByRole("button", { name: "Stop", exact: true }).click();
  await expect(page.locator(".prompt .cfoot .vstop")).toHaveCount(0, { timeout: 15_000 });
  await page.waitForTimeout(500);
  expect(page.url(), "Stop sends nothing: Home stays").toBe(home);
});

test("BLD-C284 BLD-C286 S-04 at a desk: while recording, the recording bar only, and no Start my draft", async ({
  page,
}, info) => {
  test.skip(isPhone(info), "a phone's S-04 may listen in the dock (S3); Home covers the phone's row");
  await signInFresh(page, "C284S");
  await page.goto("/share?new=1");
  await page.getByRole("button", { name: "Tap to start speaking", exact: true }).click();
  await expectRecordingBar(page, "Start my draft", "s04-desk");
  await page.screenshot({ path: info.outputPath("c286-recording-s04-desk.png") });
  await expectNoSeriousAxeIssues(page);
});
