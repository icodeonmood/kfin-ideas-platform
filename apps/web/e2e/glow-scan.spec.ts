/** BLD-D050 measurement (throwaway, never lands): the contrast of every line of text as it is drawn, read from pictures,
 * on the screens with a message box, with the cursor in the box. Synthetic people and words only. */
import { expect, test, type Page } from "@playwright/test";

import { CLUB, seededIdea } from "./club";
import { PERSONAS, resizeTo, signIn } from "./helpers";

const DIR = `${process.env.TEST_RESULTS || "/tmp"}/shots`;
const SIZES = [
  { width: 360, height: 800 },
  { width: 1024, height: 768 },
  { width: 1280, height: 740 },
];
const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.describe.configure({ timeout: 600_000 });

async function scan(page: Page, name: string, box?: string) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const size of SIZES) {
    await resizeTo(page, size);
    await page.waitForTimeout(500);
    const target = page.locator(box ?? "main textarea").first();
    const focused = (await target.count()) > 0 && (await target.isVisible());
    if (focused) await target.focus();
    const found = new Map<string, { contrast: number; line: string }>();
    let checked = 0;
    const start = await page.evaluate(() => window.scrollY);
    const max = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
    const stops = [...new Set([start, 0, 1, 2, 3].map((s, i) => (i === 0 ? start : Math.min(max, s * size.height * 0.8))))];
    for (const y of stops) {
      await page.evaluate((to) => window.scrollTo(0, to), Math.max(0, y));
      await page.waitForTimeout(150);
      const png = (await page.screenshot()).toString("base64");
      if (y === start) await page.screenshot({ path: `${DIR}/${name}-${size.width}.png` });
      const out = await page.evaluate(async (shot) => {
        const bytes = Uint8Array.from(atob(shot), (c) => c.charCodeAt(0));
        const picture = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
        const canvas = new OffscreenCanvas(picture.width, picture.height).getContext("2d")!;
        canvas.drawImage(picture, 0, 0);
        const { data, width, height } = canvas.getImageData(0, 0, picture.width, picture.height);
        const light = (rgb: ArrayLike<number>) => {
          const [r, g, b] = [rgb[0]!, rgb[1]!, rgb[2]!].map((v) => {
            const c = v / 255;
            return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
          });
          return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
        };
        const boxes = Array.from(document.querySelectorAll("main textarea, main [role=textbox]"), (t) =>
          (t.closest(".prompt, .cv-box, form, .qbox") ?? t).getBoundingClientRect(),
        ).filter((r) => r.width > 0);
        const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const rows: { key: string; contrast: number; line: string }[] = [];
        let checked = 0;
        for (let n = walk.nextNode(); n; n = walk.nextNode()) {
          const el = n.parentElement;
          const text = n.textContent?.trim();
          if (!el || !text || el.closest("script, style, [disabled], [aria-disabled=true], textarea")) continue;
          const style = getComputedStyle(el);
          if (style.visibility !== "visible") continue;
          let opacity = 1;
          for (let p: Element | null = el; p; p = p.parentElement) opacity *= Number(getComputedStyle(p).opacity);
          const parts = style.color.match(/[\d.]+/g)!.map(Number);
          const colour = style.color.startsWith("color(") ? parts.slice(0, 3).map((v) => v * 255) : parts.slice(0, 3);
          const alpha = (parts[3] ?? 1) * opacity;
          if (alpha < 0.05) continue;
          const range = document.createRange();
          range.selectNodeContents(n);
          const size = parseFloat(style.fontSize);
          const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
          let worst = { contrast: 99, ground: [0, 0, 0], x: 0, y: 0 };
          for (const r of range.getClientRects()) {
            if (r.width < 4 || r.height < 4 || r.top < 0 || r.bottom > height || r.left < 0 || r.right > width) continue;
            const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            if (!top || !(el.contains(top) || top.contains(el))) continue;
            const covered = top !== el && !el.contains(top) && !top.contains(el);
            if (covered) continue;
            for (let x = Math.ceil(r.left); x + 10 <= r.right; x += 10) {
              const seen: [number, number][] = [];
              for (let y = Math.ceil(r.top); y < Math.floor(r.bottom); y++)
                for (let i = (y * width + x) * 4; i < (y * width + x + 10) * 4; i += 4)
                  seen.push([light(data.subarray(i, i + 3)), i]);
              seen.sort((a, b) => a[0] - b[0]);
              const [, at] = seen[Math.floor(seen.length / 2)]!;
              const ground = [data[at]!, data[at + 1]!, data[at + 2]!];
              const ink = colour.map((v, i) => v * alpha + ground[i]! * (1 - alpha));
              const [m, k] = [light(ground), light(ink)];
              const contrast = (Math.max(m, k) + 0.05) / (Math.min(m, k) + 0.05);
              if (contrast < worst.contrast) worst = { contrast, ground, x, y: Math.round(r.top) };
            }
          }
          if (worst.contrast === 99) continue;
          checked++;
          if (worst.contrast >= (large ? 3 : 4.5)) continue;
          const at = boxes.map((b) => Math.max(b.left - worst.x, worst.x - b.right, b.top - worst.y, worst.y - b.bottom));
          const near = boxes.length ? Math.round(Math.min(...at)) : -1;
          const cls = `${el.tagName.toLowerCase()}.${String(el.className).split(" ").slice(0, 2).join(".")} < ${String(el.parentElement?.className ?? "").split(" ").slice(0, 2).join(".")}`;
          rows.push({
            key: `${cls}|${text.slice(0, 40)}`,
            contrast: worst.contrast,
            line: `${worst.contrast.toFixed(2)} [${cls}] "${text.slice(0, 70)}" ${size}px ink=${colour.map(Math.round)}${alpha < 1 ? "@" + alpha.toFixed(2) : ""} ground=${worst.ground} at=${worst.x},${worst.y} fromBox=${near}`,
          });
        }
        return { rows, checked };
      }, png);
      checked += out.checked;
      for (const r of out.rows) if (r.contrast < (found.get(r.key)?.contrast ?? 99)) found.set(r.key, r);
    }
    console.log(`SCAN ${name} ${size.width} checked=${checked} box=${focused} low=${found.size}`);
    for (const r of [...found.values()].sort((a, b) => a.contrast - b.contrast)) console.log(`LOW ${name} ${size.width} ${r.line}`);
  }
  await resizeTo(page, { width: 1280, height: 740 });
}

test("glow: Home, Tell it, Check it", async ({ page }) => {
  const id = `SYN-GS${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, id, {
    employeeId: id,
    email: `${id.toLowerCase()}@kfintech.example`,
    name: "Synthetic Glow",
  });
  await page.goto("/home");
  await page.waitForTimeout(2_000);
  await scan(page, "home");
  await page.locator("main textarea").first().fill(WORDS);
  await scan(page, "home-words");
  await page.goto("/share?new=1");
  await page.waitForTimeout(1_500);
  await scan(page, "tell-start");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await scan(page, "tell-words");
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  await page.waitForTimeout(8_000);
  await scan(page, "tell-more");
  await page.locator(".cdock textarea").fill("Synthetic: it happens about thirty times a day.");
  await scan(page, "tell-more-words");
  await page.goto(`${new URL(page.url()).pathname}/check`);
  await page.waitForTimeout(2_000);
  await scan(page, "check");
});

test("glow: the sharer's idea, its conversation, the answers and the Inbox", async ({ page }) => {
  await signIn(page, CLUB.tanvi);
  await page.goto("/inbox?tab=needs_you");
  await page.waitForTimeout(2_000);
  await scan(page, "inbox");
  const t6 = await seededIdea("T6");
  await page.goto(`/ideas/${t6.ref}`);
  await page.waitForTimeout(2_000);
  await scan(page, "idea");
  await page.goto(`/ideas/${t6.ref}/conversation`);
  await page.waitForTimeout(2_000);
  await scan(page, "conversation");
  await page.goto(`/ideas/${t6.ref}/answer`);
  await page.waitForTimeout(2_000);
  await scan(page, "answer");
  await page.goto("/kit/conversation?view=long");
  await page.waitForTimeout(2_000);
  await scan(page, "kit-conversation");
});

test("glow: the review desk's idea", async ({ page }) => {
  await signIn(page, PERSONAS.reviewer);
  const t5 = await seededIdea("T5");
  await page.goto(`/desk/ideas/${t5.ref}`);
  await page.waitForTimeout(2_500);
  await scan(page, "desk");
});
