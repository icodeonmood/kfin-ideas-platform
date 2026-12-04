/** BLD-D050 measurement (throwaway, never lands): the contrast of every line of text as it is drawn, read from pictures,
 * on every screen. Synthetic people and words only. */
import { expect, test, type Browser, type Page } from "@playwright/test";

import { CLUB, seededIdea, type IdeaKey } from "./club";
import { resizeTo, signIn } from "./helpers";

const DIR = `${process.env.TEST_RESULTS || "/tmp"}/shots`;
const SIZES = [
  { width: 360, height: 800 },
  { width: 1024, height: 768 },
  { width: 1280, height: 740 },
];
const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.describe.configure({ mode: "parallel", timeout: 900_000 });

async function scan(page: Page, name: string) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const size of SIZES) {
    await resizeTo(page, size);
    await page.waitForTimeout(400);
    const target = page.locator("main textarea").first();
    const focused = (await target.count()) > 0 && (await target.isVisible());
    if (focused) await target.focus();
    const found = new Map<string, { contrast: number; line: string; y: number }>();
    let checked = 0;
    const max = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
    const stops: number[] = [];
    for (let y = 0; y < max + size.height / 2 && stops.length < 16; y += size.height / 2) stops.push(Math.min(max, Math.round(y)));
    for (const y of [...new Set(stops)]) {
      await page.evaluate((to) => window.scrollTo(0, to), y);
      await page.waitForTimeout(120);
      const shot = await page.screenshot();
      const out = await page.evaluate(async (png) => {
        const bytes = Uint8Array.from(atob(png), (c) => c.charCodeAt(0));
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
        type Box = { left: number; top: number; right: number; bottom: number };
        const cut = (r: Box, el: Element): Box => {
          let b = { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
          for (let p: Element | null = el; p && p !== document.body; p = p.parentElement) {
            const s = getComputedStyle(p);
            if (s.overflowX === "visible" && s.overflowY === "visible") continue;
            const c = p.getBoundingClientRect();
            b = {
              left: Math.max(b.left, c.left),
              top: Math.max(b.top, c.top),
              right: Math.min(b.right, c.right),
              bottom: Math.min(b.bottom, c.bottom),
            };
          }
          return b;
        };
        const rows: { key: string; contrast: number; line: string }[] = [];
        let checked = 0;
        const read = (el: Element, text: string, colourOf: CSSStyleDeclaration, rects: Box[], kind: string) => {
          let opacity = 1;
          for (let p: Element | null = el; p; p = p.parentElement) opacity *= Number(getComputedStyle(p).opacity);
          const parts = colourOf.color.match(/[\d.]+/g)!.map(Number);
          const colour = colourOf.color.startsWith("color(") ? parts.slice(0, 3).map((v) => v * 255) : parts.slice(0, 3);
          const alpha = (parts[3] ?? 1) * opacity;
          if (alpha < 0.05) return;
          const size = parseFloat(colourOf.fontSize);
          const large = size >= 24 || (size >= 18.66 && Number(colourOf.fontWeight) >= 700);
          let worst = { contrast: 99, ground: [0, 0, 0], x: 0, y: 0 };
          let low = 0;
          let all = 0;
          for (const whole of rects) {
            const r = cut(whole, el);
            if (r.right - r.left < 6 || r.bottom - r.top < 6) continue;
            if (r.top < 0 || r.bottom > height || r.left < 0 || r.right > width) continue;
            for (let x = Math.ceil(r.left); x + 10 <= r.right; x += 10) {
              const top = document.elementFromPoint(x + 5, (r.top + r.bottom) / 2);
              if (!top || !(el.contains(top) || top.contains(el))) continue;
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
              all++;
              if (contrast < (large ? 3 : 4.5)) low++;
              if (contrast < worst.contrast) worst = { contrast, ground, x, y: Math.round(r.top) };
            }
          }
          if (worst.contrast === 99) return;
          checked++;
          if (worst.contrast >= (large ? 3 : 4.5)) return;
          const cls = [el, el.parentElement, el.parentElement?.parentElement]
            .map((e) => (e ? `${e.tagName.toLowerCase()}.${String(e.className).split(" ").slice(0, 2).join(".")}` : ""))
            .join(" < ");
          rows.push({
            key: `${kind}|${cls}`,
            contrast: worst.contrast,
            line: `${worst.contrast.toFixed(2)} ${low}/${all} ${kind} [${cls}] "${text.slice(0, 60)}" ${size}px/${colourOf.fontWeight} ink=${colour.map(Math.round)}${alpha < 1 ? "@" + alpha.toFixed(2) : ""} ground=${worst.ground} at=${worst.x},${worst.y}${el.closest("[aria-hidden=true]") ? " aria-hidden" : ""}`,
          });
        };
        const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = walk.nextNode(); n; n = walk.nextNode()) {
          const el = n.parentElement;
          const text = n.textContent?.trim();
          if (!el || !text || el.closest("script, style, noscript, [disabled], [aria-disabled=true], textarea, option")) continue;
          const style = getComputedStyle(el);
          if (style.visibility !== "visible") continue;
          const range = document.createRange();
          range.selectNodeContents(n);
          read(el, text, style, Array.from(range.getClientRects()), "text");
        }
        for (const el of document.querySelectorAll<HTMLTextAreaElement>("textarea[placeholder], input[placeholder]")) {
          if (el.value || el.disabled || !el.placeholder.trim()) continue;
          const s = getComputedStyle(el);
          const b = el.getBoundingClientRect();
          const line = parseFloat(s.lineHeight) || parseFloat(s.fontSize) * 1.4;
          const box = { left: b.left + parseFloat(s.paddingLeft), top: b.top + parseFloat(s.paddingTop), right: b.right - parseFloat(s.paddingRight), bottom: 0 };
          box.bottom = Math.min(box.top + line, b.bottom);
          if (b.width > 20) read(el, el.placeholder, getComputedStyle(el, "::placeholder"), [box], "placeholder");
        }
        return { rows, checked };
      }, shot.toString("base64"));
      checked += out.checked;
      let fresh = false;
      for (const r of out.rows)
        if (r.contrast < (found.get(r.key)?.contrast ?? 99) - 0.005) {
          found.set(r.key, { ...r, y });
          fresh = true;
        }
      if (fresh) await page.screenshot({ path: `${DIR}/${name}-${size.width}-y${y}.png` });
    }
    console.log(`SCAN ${name} ${size.width} checked=${checked} box=${focused} low=${found.size}`);
    for (const r of [...found.values()].sort((a, b) => a.contrast - b.contrast))
      console.log(`LOW ${name} ${size.width} y=${r.y} ${r.line}`);
  }
  await resizeTo(page, { width: 1280, height: 740 });
}

async function visit(page: Page, name: string, path: string) {
  try {
    await page.goto(path);
    await page.waitForTimeout(1_800);
    await scan(page, name);
  } catch (e) {
    console.log(`SKIP ${name} ${String(e).split("\n")[0]}`);
  }
}

async function walk(browser: Browser, who: string, screens: [string, string][], follow: [string, string, string][] = []) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 740 } });
  const page = await ctx.newPage();
  await signIn(page, who);
  for (const [name, path] of screens) await visit(page, name, path);
  for (const [name, from, link] of follow) {
    await page.goto(from);
    await page.waitForTimeout(1_500);
    const href = await page.evaluate((s) => document.querySelector(s)?.getAttribute("href") ?? null, link);
    if (href) await visit(page, name, href);
    else console.log(`SKIP ${name}: no link ${link} on ${from}`);
  }
  await ctx.close();
}

test("a new person: signed out, Home, Tell it, Check it, Send it", async ({ page }) => {
  await visit(page, "landing", "/");
  await visit(page, "sign-in", "/sign-in");
  const id = `SYN-GS${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, id, { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Synthetic Glow" });
  await visit(page, "new-home", "/home");
  await page.locator("main textarea").first().fill(WORDS);
  await scan(page, "new-home-words");
  await visit(page, "tell-start", "/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill("Synthetic: short");
  await scan(page, "tell-short");
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await scan(page, "tell-words");
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  await page.waitForTimeout(8_000);
  await scan(page, "tell-more");
  for (const words of ["Synthetic: it happens about thirty times a day.", "Synthetic: each call takes four minutes."]) {
    await page.locator(".cdock textarea").fill(words);
    await page.locator(".cdock textarea").press("Enter");
    await page.waitForTimeout(3_000);
  }
  await scan(page, "tell-long");
  const draft = new URL(page.url()).pathname;
  await visit(page, "check", `${draft}/check`);
  await page.request.patch(`/api/drafts/${draft.split("/").pop()}/sorting`, {
    data: { affects: ["Investors"], kind: "problem", area: "Investor service", brings: ["saves_time"], confirm: true },
  });
  await visit(page, "check-sorted", `${draft}/check`);
  try {
    await page.getByRole("button", { name: /^(?:\d )?Send it\b/ }).click({ timeout: 10_000 });
    await page.getByRole("button", { name: "Submit" }).click({ timeout: 10_000 });
    await page.waitForURL(/\/ideas\/IDEA-/);
    await page.waitForTimeout(2_500);
    await scan(page, "sent");
    await visit(page, "edit", `${new URL(page.url()).pathname}/edit`);
  } catch (e) {
    console.log(`SKIP sent ${String(e).split("\n")[0]}`);
  }
});

test("the sharer's ideas", async ({ browser }) => {
  const screens: [string, string][] = [];
  for (const key of ["T5", "T6", "T7", "T8", "T9", "T10", "T11", "R2", "A1"] as IdeaKey[])
    screens.push([`idea-${key}`, `/ideas/${(await seededIdea(key)).ref}`]);
  const t6 = await seededIdea("T6");
  screens.push(["conversation-T6", `/ideas/${t6.ref}/conversation`], ["answer-T6", `/ideas/${t6.ref}/answer`]);
  screens.push(["conversation-T7", `/ideas/${(await seededIdea("T7")).ref}/conversation`]);
  await walk(browser, CLUB.tanvi, screens);
});

test("the sharer's other screens", async ({ browser }) => {
  await walk(
    browser,
    CLUB.tanvi,
    [
      ["home", "/home"],
      ["inbox", "/inbox"],
      ["inbox-needs", "/inbox?tab=needs_you"],
      ["my-ideas", "/my-ideas"],
      ["wall", "/wall"],
      ["crew", "/crew"],
      ["how-it-works", "/how-it-works"],
      ["other-ways", "/share/other-ways"],
      ["privacy-notice", "/privacy-notice"],
      ["profile", "/profile"],
      ["journey", "/journey"],
    ],
    [["inbox-item", "/inbox", 'a[href^="/inbox/"]']],
  );
});

test("the kit", async ({ browser }) => {
  await walk(browser, CLUB.tanvi, [
    ["kit", "/kit"],
    ["kit-conversation", "/kit/conversation?view=long"],
    ["kit-crew", "/kit/crew"],
    ["kit-team-up", "/kit/team-up"],
  ]);
});

test("the Ones and the crews", async ({ browser }) => {
  await walk(
    browser,
    "SYN-10010",
    [
      ["one", "/one"],
      ["one-profile", "/profile"],
      ["constellation", "/constellation"],
      ["ember", "/ember"],
    ],
    [
      ["one-showcase", "/one", 'a[href^="/ones/"]'],
      ["ember-issue", "/ember", 'a[href^="/ember/"]'],
    ],
  );
  await walk(browser, CLUB.rekha, [["crew-lead", "/crew"], ["idea-R2-lead", `/ideas/${(await seededIdea("R2")).ref}`]]);
});

test("the desk, the committee, delivery, admin and the screens", async ({ browser }) => {
  await walk(
    browser,
    "SYN-10002",
    [
      ["desk", "/desk?tab=to_review"],
      ["desk-waiting", "/desk?tab=waiting"],
      ["desk-decided", "/desk?tab=decided"],
    ],
    [
      ["desk-idea", "/desk?tab=to_review", "a.rd-title"],
      ["desk-idea-decided", "/desk?tab=decided", "a.rd-title"],
    ],
  );
  await walk(browser, "SYN-10004", [["committee", "/committee"]], [["committee-idea", "/committee", "a.rd-title"]]);
  await walk(browser, "SYN-10008", [["delivery", "/delivery"]], [["delivery-idea", "/delivery", 'a[href^="/delivery/"]']]);
  await walk(browser, "SYN-10006", [
    ["admin", "/admin"],
    ["launch", "/launch"],
    ["ember-compose", "/ember/compose"],
  ]);
  await walk(browser, "SYN-10007", [
    ["display-office", "/display/office"],
    ["display-launch", "/display/launch"],
  ]);
});
