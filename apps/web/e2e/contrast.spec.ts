/**
 * BLD-D050, F-COLOR.contrast/1: text is 4.5:1 or more "measured on the surface it sits on, including glass over ambient
 * light". axe sees neither the page's blurred light, nor the message box's glow, nor a see-through card over a dark one,
 * so these tests read the ground of each line from a picture of the page, taken with its words hidden. They cover the
 * screens with strong light (F-COLOR.glass/1) and the dark card on a sharer's idea. Synthetic words and people only.
 */
import { expect, test, type Page } from "@playwright/test";

import { CLUB, clubLoaded, NO_SEED, seededIdea } from "./club";
import { resizeTo, settleMotion, signIn } from "./helpers";

const SIZES = [
  { width: 360, height: 800 },
  { width: 1024, height: 768 },
  { width: 1280, height: 740 },
];
const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";
/** The seed's One No. 11, with a dashboard, a tier and a profile. */
const ONE = "SYN-10010";

test.skip(({ viewport }) => viewport?.width !== 1280, "the tests set their own widths");
test.beforeEach(async ({ page }) => {
  test.setTimeout(120_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
});

/** A picture of the window with nothing in `hidden` drawn but its boxes: the ground the words stand on. */
async function ground(page: Page, css: string): Promise<string> {
  const style = await page.addStyleTag({ content: css });
  const png = await page.screenshot();
  await style.evaluate((el) => (el as Element).remove());
  return png.toString("base64");
}

const NO_WORDS = `#main, #main *, #main *::before, #main *::after {
  color: transparent !important; -webkit-text-fill-color: transparent !important;
  text-decoration-color: transparent !important; text-shadow: none !important; transition: none !important; }`;
const ONLY_LIGHT = ".shell > :not(.amb) { opacity: 0 !important; transition: none !important; }";

/** In the page: the picture's pixels, and WCAG's contrast between two colours. */
const TOOLS = `(() => {
  const light = (rgb) => {
    const [r, g, b] = [0, 1, 2].map((i) => {
      const c = rgb[i] / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const pen = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true });
  window.contrastTools = {
    contrast: (a, b) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05),
    rgba: (colour) => {
      pen.clearRect(0, 0, 1, 1);
      pen.fillStyle = colour;
      pen.fillRect(0, 0, 1, 1);
      return Array.from(pen.getImageData(0, 0, 1, 1).data);
    },
    pixels: async (png) => {
      const bytes = Uint8Array.from(atob(png), (c) => c.charCodeAt(0));
      const picture = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
      const canvas = new OffscreenCanvas(picture.width, picture.height).getContext("2d");
      canvas.drawImage(picture, 0, 0);
      return canvas.getImageData(0, 0, picture.width, picture.height);
    },
    /** The middle colour, by its light, of a part of the picture. */
    middle: (picture, left, top, right, bottom) => {
      const seen = [];
      for (let y = top; y < bottom; y++)
        for (let x = left; x < right; x++) {
          const i = (y * picture.width + x) * 4;
          seen.push([light(picture.data.subarray(i, i + 3)), i]);
        }
      const at = seen.sort((m, n) => m[0] - n[0])[Math.floor(seen.length / 2)][1];
      return Array.from(picture.data.subarray(at, at + 3));
    },
  };
})()`;

type Rgb = number[];
type Tools = {
  contrast(a: Rgb, b: Rgb): number;
  rgba(colour: string): number[];
  pixels(png: string): Promise<ImageData>;
  middle(picture: ImageData, left: number, top: number, right: number, bottom: number): Rgb;
};
type Line = {
  key: string;
  ink: Rgb;
  alpha: number;
  least: number;
  words: Range;
  was: DOMRect;
  parts: number[][];
};
type Global = typeof globalThis & { contrastTools: Tools; linesRead: Line[] };

/** The lines of text in the window under 4.5:1 (3:1 for large ones), each with its worst figure. A line counts where
 * all of it is in sight, and where the page has not moved it between the two looks. */
async function faintNow(page: Page): Promise<Map<string, string>> {
  await page.evaluate(() => {
    const lines: Line[] = [];
    const walk = document.createTreeWalker(document.querySelector("#main")!, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      const el = node.parentElement!;
      const text = node.textContent!.trim();
      const exempt = "script, style, textarea, option, :disabled, [aria-disabled=true], .is-inactive";
      if (!text || el.closest(exempt)) continue;
      const style = getComputedStyle(el);
      if (style.visibility !== "visible") continue;
      const [r, g, b, a] = (globalThis as Global).contrastTools.rgba(style.color);
      let alpha = a! / 255;
      let clip = { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
      for (let p: Element | null = el; p && p !== document.body; p = p.parentElement) {
        const s = getComputedStyle(p);
        alpha *= Number(s.opacity);
        if (s.overflowX === "visible" && s.overflowY === "visible") continue;
        const c = p.getBoundingClientRect();
        clip = {
          left: Math.max(clip.left, c.left),
          top: Math.max(clip.top, c.top),
          right: Math.min(clip.right, c.right),
          bottom: Math.min(clip.bottom, c.bottom),
        };
      }
      if (alpha < 0.05) continue;
      const words = document.createRange();
      words.selectNodeContents(node);
      const parts: number[][] = [];
      for (const row of words.getClientRects()) {
        if (row.height < 6 || row.top < clip.top - 1 || row.bottom > clip.bottom + 1) continue;
        const right = Math.min(row.right, clip.right);
        for (let x = Math.ceil(Math.max(row.left, clip.left)); x + 12 <= right; x += 12) {
          // in sight: not under a bar, a sheet or the box
          const mine = [row.top + 2, (row.top + row.bottom) / 2, row.bottom - 2].every((y) => {
            const top = document.elementFromPoint(x + 6, y);
            return top && (el.contains(top) || top.contains(el));
          });
          if (mine) parts.push([x, Math.ceil(row.top), x + 12, Math.floor(row.bottom)]);
        }
      }
      if (!parts.length) continue;
      const size = parseFloat(style.fontSize);
      const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
      const name = `${el.tagName.toLowerCase()}.${el.className || el.parentElement?.className}`;
      lines.push({
        key: `"${text.slice(0, 60)}" (${name})`,
        ink: [r!, g!, b!],
        alpha,
        least: large ? 3 : 4.5,
        words,
        was: words.getBoundingClientRect(),
        parts,
      });
    }
    (globalThis as Global).linesRead = lines;
  });
  const png = await ground(page, NO_WORDS);
  const faint = await page.evaluate(async (shot) => {
    const { contrast, middle, pixels } = (globalThis as Global).contrastTools;
    const picture = await pixels(shot);
    const out: [string, string][] = [];
    for (const line of (globalThis as Global).linesRead) {
      const now = line.words.getBoundingClientRect();
      if (Math.abs(now.top - line.was.top) > 1 || Math.abs(now.left - line.was.left) > 1) continue;
      let worst = 21;
      for (const [left, top, right, bottom] of line.parts) {
        const under = middle(picture, left!, top!, right!, bottom!);
        const ink = line.ink.map((v, i) => v * line.alpha + under[i]! * (1 - line.alpha));
        worst = Math.min(worst, contrast(ink, under));
      }
      if (worst < line.least + 0.9) out.push([line.key, worst.toFixed(2)]);
    }
    return out;
  }, png);
  return new Map(faint);
}

/** Reads the whole page at each size, with the cursor in the message box if there is one. */
async function expectReadable(page: Page, name: string) {
  await page.evaluate(TOOLS);
  for (const size of SIZES) {
    await resizeTo(page, size);
    await settleMotion(page);
    await page.evaluate(() => document.fonts.ready.then(() => undefined));
    const box = page.locator("#main textarea:visible").first();
    if (await box.count()) await box.focus();
    const last = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
    const faint = new Map<string, string>();
    for (let y = 0; ; y = Math.min(last, y + size.height - 220)) {
      await page.evaluate((to) => window.scrollTo(0, to), y);
      const first = await faintNow(page);
      // what is just being drawn is not a fault: a line counts when a second look says so too
      if (first.size) {
        await settleMotion(page);
        const again = await faintNow(page);
        for (const [line, figure] of first) if (again.has(line)) faint.set(line, figure);
      }
      if (y >= last) break;
    }
    const list = [...faint].map(([line, figure]) => `${figure} ${line}`);
    expect.soft(list, `${name} at ${size.width} px: lines that are too faint`).toEqual([]);
  }
}

test("Tell it: the first step, then the conversation", async ({ page }) => {
  const id = `SYN-CT${Math.random().toString(36).slice(2, 8).toUpperCase()}${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, id, {
    employeeId: id,
    email: `${id.toLowerCase()}@kfintech.example`,
    name: "Synthetic Contrast",
  });
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await expect(box).toBeVisible();
  await expectReadable(page, "Tell it");
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await expectReadable(page, "Tell it, with words in the box");
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  await expect(page.getByText("Your draft is ready. Add a detail, or check it.")).toBeAttached({
    timeout: 40_000,
  });
  await expectReadable(page, "Tell it, the conversation");
});

test.describe("the seed's people", () => {
  test.beforeEach(async () => {
    test.skip(!(await clubLoaded()), NO_SEED);
  });

  for (const [name, path] of [
    ["Home", "/home"],
    ["Find your crew", "/crew"],
    ["Wall", "/wall"],
  ] as const)
    test(name, async ({ page }) => {
      await signIn(page, CLUB.tanvi);
      await page.goto(path);
      await expect(page.locator("#main h1").first()).toBeVisible();
      await expectReadable(page, name);
    });

  test("One dashboard and Profile", async ({ page }) => {
    await signIn(page, ONE);
    for (const [name, path] of [
      ["One dashboard", "/one"],
      ["Profile", "/profile"],
    ] as const) {
      await page.goto(path);
      await expect(page.locator("#main h1").first()).toBeVisible();
      await expectReadable(page, name);
    }
  });

  test("a sharer's idea: the dark card, with its last line and with the review desk's questions", async ({
    page,
  }) => {
    await signIn(page, CLUB.tanvi);
    for (const key of ["T8", "T6"] as const) {
      await page.goto(`/ideas/${(await seededIdea(key)).ref}`);
      await expect(page.locator(".ip-card")).toBeVisible();
      await expectReadable(page, `idea ${key}`);
    }
  });

  test("the light itself: the small grey and the blue of words can be read on its darkest part", async ({
    page,
  }) => {
    await signIn(page, CLUB.tanvi);
    await page.goto("/wall");
    await expect(page.locator(".amb[data-light=full]")).toBeAttached();
    await page.evaluate(TOOLS);
    for (const size of SIZES) {
      await resizeTo(page, size);
      await settleMotion(page);
      const last = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
      for (let y = 0; ; y = Math.min(last, y + size.height)) {
        await page.evaluate((to) => window.scrollTo(0, to), y);
        const png = await ground(page, ONLY_LIGHT);
        const worst = await page.evaluate(async (shot) => {
          const { contrast, middle, pixels, rgba } = (globalThis as Global).contrastTools;
          const picture = await pixels(shot);
          const style = getComputedStyle(document.querySelector("#main")!);
          const grounds: Rgb[] = [];
          for (let top = 0; top + 12 <= picture.height; top += 12)
            for (let left = 0; left + 12 <= picture.width; left += 12)
              grounds.push(middle(picture, left, top, left + 12, top + 12));
          return ["--mute", "--mute2", "--blueT"].map((name) => {
            const ink = rgba(style.getPropertyValue(name).trim());
            return { name, figure: Math.min(...grounds.map((under) => contrast(ink, under))) };
          });
        }, png);
        console.log(`LIGHT ${size.width} y=${y} ${worst.map((w) => `${w.name}=${w.figure.toFixed(2)}`).join(' ')}`);
        for (const { name, figure } of worst)
          expect.soft(figure, `${name} at ${size.width} px, scrolled to ${y}`).toBeGreaterThanOrEqual(4.5);
        if (y >= last) break;
      }
    }
  });
});
