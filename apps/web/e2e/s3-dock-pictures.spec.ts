import { writeFileSync } from "node:fs";

import { expect, test, type Locator, type Page, type TestInfo } from "@playwright/test";

import { resizeTo, signIn } from "./helpers";
import { personWithFlag, removeFlagRows } from "./variants-lib";

/**
 * Lane D's throwaway, CI only, never lands (lane E's ask of 7 Dec 05:56): pictures of BLD-C286's review fixes 1, 2
 * and 5, which no landing spec draws. The S3 "Voice first" dock on a phone's S-04 while listening and while the note
 * is typed up, at 360 and 320 (fix 1: Stop's one label; fix 2: the typing line centred in the dock), and the box's
 * own row while typing up on Home (fix 5: the line where Stop sat). Each `…/voice/end` is held so "Typing it up in
 * English…" stays on screen for its picture. The numbers go to a JSON file beside the pictures. Chromium's fake
 * microphone; synthetic people only.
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

const onPhone = (info: TestInfo) => info.project.name === "phone-360";

type Box = { x: number; y: number; w: number; h: number };

async function rect(loc: Locator): Promise<Box> {
  return loc.first().evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.x, y: r.y, w: r.width, h: r.height };
  });
}

async function focused(page: Page): Promise<string> {
  return page.evaluate(() => {
    const a = document.activeElement;
    if (!a) return "none";
    const name = a.getAttribute("aria-label") || a.getAttribute("placeholder") || "";
    return `${a.tagName.toLowerCase()}.${a.className} ${name}`.trim();
  });
}

/** Holds every `…/voice/end` until the returned function is called. */
async function holdEnd(page: Page): Promise<() => void> {
  let release: () => void = () => undefined;
  const gate = new Promise<void>((r) => {
    release = r;
  });
  await page.route(/\/voice\/end(\?|$)/, async (route) => {
    await gate;
    try {
      await route.continue();
    } catch {
      // the page closed first
    }
  });
  return () => release();
}

async function settle(page: Page) {
  await page.waitForTimeout(400);
}

test("lane D throwaway: the S3 dock listening and typing up, at 360 and 320 (C286 fixes 1 and 2)", async ({
  page,
}, info) => {
  test.skip(!onPhone(info), "S3 is the phone's");
  const notes: Record<string, unknown> = {};
  let userId: string | null = null;
  let release: () => void = () => undefined;
  try {
    userId = await personWithFlag(page, "s3", info);
    release = await holdEnd(page);
    await page.goto("/share?new=1");
    await expect(page.getByRole("button", { name: "Type instead" })).toBeVisible({ timeout: 15_000 });
    const dock = page.locator(".dock .vdock").first();
    const stop = dock.locator(".stopb");
    await expect(stop).toHaveText(/^Stop, \d+:\d\d$/, { timeout: 15_000 });
    notes.label360 = await stop.evaluate((el) => (el as HTMLElement).innerText);
    notes.dock360 = await rect(dock);
    notes.stop360 = await rect(stop);
    await settle(page);
    await page.screenshot({ path: info.outputPath("s3-dock-listening-360.png") });
    await resizeTo(page, { width: 320, height: 640 });
    await settle(page);
    notes.label320 = await stop.evaluate((el) => (el as HTMLElement).innerText);
    notes.dock320 = await rect(dock);
    notes.stop320 = await rect(stop);
    await page.screenshot({ path: info.outputPath("s3-dock-listening-320.png") });

    await stop.click();
    const typing = page.locator(".dock .vdock.typing .vtyping");
    await expect(typing).toHaveText("Typing it up in English…", { timeout: 10_000 });
    await settle(page);
    notes.focusAfterStop = await focused(page);
    notes.typingDock320 = await rect(page.locator(".dock .vdock.typing"));
    notes.typingLine320 = await rect(typing);
    await page.screenshot({ path: info.outputPath("s3-dock-typing-320.png") });
    await resizeTo(page, { width: 360, height: 740 });
    await settle(page);
    notes.typingDock360 = await rect(page.locator(".dock .vdock.typing"));
    notes.typingLine360 = await rect(typing);
    await page.screenshot({ path: info.outputPath("s3-dock-typing-360.png") });
  } finally {
    release();
    writeFileSync(info.outputPath("s3-dock-numbers.json"), JSON.stringify(notes, null, 1));
    await removeFlagRows(userId);
  }
});

test("lane D throwaway: the box's row typing up on Home (C286 fix 5)", async ({ page }, info) => {
  const notes: Record<string, unknown> = {};
  let release: () => void = () => undefined;
  const where = onPhone(info) ? "360" : "desk";
  try {
    const id = `SYN-ED57${Date.now().toString(36).toUpperCase()}`;
    await signIn(page, id, {
      employeeId: id,
      email: `${id.toLowerCase()}@kfintech.example`,
      name: "Synthetic Voicer",
    });
    release = await holdEnd(page);
    await page.goto("/");
    const tap = page.getByRole("button", { name: "Tap to start speaking", exact: true });
    await expect(tap).toBeVisible({ timeout: 15_000 });
    await tap.click();
    const foot = page.locator(".prompt .cfoot").first();
    const stop = foot.locator(".vstop");
    await expect(stop).toHaveText(/^Stop, \d+:\d\d$/, { timeout: 15_000 });
    notes.footRecording = await rect(foot);
    notes.stop = await rect(stop);
    notes.footClassRecording = await foot.getAttribute("class");
    await stop.click();
    const typing = foot.locator(".vtyping");
    await expect(typing).toContainText("Typing it up in English…", { timeout: 10_000 });
    await foot.evaluate((el) => el.scrollIntoView({ block: "center" }));
    await settle(page);
    notes.focusAfterStop = await focused(page);
    notes.footClassTyping = await foot.getAttribute("class");
    notes.footTyping = await rect(foot);
    notes.typing = await rect(typing);
    await page.screenshot({ path: info.outputPath(`box-typing-${where}.png`) });
    if (onPhone(info)) {
      await resizeTo(page, { width: 320, height: 640 });
      await foot.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await settle(page);
      notes.footTyping320 = await rect(foot);
      notes.typing320 = await rect(typing);
      await page.screenshot({ path: info.outputPath("box-typing-320.png") });
    }
  } finally {
    release();
    writeFileSync(info.outputPath(`box-numbers-${where}.json`), JSON.stringify(notes, null, 1));
  }
});
