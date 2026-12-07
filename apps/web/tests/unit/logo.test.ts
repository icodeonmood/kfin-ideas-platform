/**
 * C-LOGO, the Balance Mark "1 % CLUB" (DEC-172; lane D's BLD-D058, lane G's BLD-G023; 1pc-logo-handoff DELTA.md,
 * sections 5, 9 and 10). One component draws the supplied files as they are, sized by height with the width following,
 * and is decorative unless it carries the name. The files in public/brand are the supplied artwork byte for byte
 * (check 2), each file's viewBox gives the ratio the component uses (check 4), the tab and home-screen icons are the
 * supplied ones, and nothing of the Spark mark is left in the app or in the worker's email (check 1, section 10). The
 * places the pack did not list (W-663): the system avatar, the old office screen's lock-up, and a One's spark without
 * the old zeros. Synthetic data only.
 */
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined, push: () => undefined }),
}));

const { Logo, LOGO_MIN_HEIGHT, LOGO_RATIO } = await import("@/components/logo");
const { OneSpark } = await import("@/components/one-spark");
const { Avatar } = await import("@/components/ui/avatar");
const { Sky } = await import("@/app/constellation/sky");
type LogoLockup = import("@/components/logo").LogoLockup;

const WEB = resolve(__dirname, "../..");
const REPO = resolve(WEB, "../..");
const BRAND = join(WEB, "public/brand");
const LOCKUPS: LogoLockup[] = ["horizontal", "stacked", "symbol"];
const TONES = ["on-light", "on-dark", "on-orange", "mono-black", "mono-white"] as const;

/** React 19's server renderer puts a preload hint for an eager <img> before it (the logo is above the fold, so the
 * hint is wanted). Each render here must name the image's own file in the hint; the markup is checked without it. */
const PRELOAD = /^<link rel="preload" as="image" href="([^"]+)"\/>/;
function withoutPreload(html: string): string {
  const hint = PRELOAD.exec(html)?.[1];
  expect(hint, "React's preload hint names the same file").toBe(/<img [^>]*src="([^"]+)"/.exec(html)?.[1]);
  return html.replace(PRELOAD, "");
}
const logo = (props: Parameters<typeof Logo>[0]) =>
  withoutPreload(renderToStaticMarkup(createElement(Logo, props)));
const sha256 = (file: string) => createHash("sha256").update(readFileSync(file)).digest("hex");

describe("C-LOGO: the Logo component (DEC-172)", () => {
  it("draws the supplied file for its lock-up and tone, sized by height, the width from the file's ratio", () => {
    expect(logo({ height: 24 })).toBe(
      '<img class="logo" src="/brand/logo-horizontal-on-light.svg" alt="" width="82" height="24" decoding="async"/>',
    );
    expect(logo({ lockup: "symbol", height: 28, className: "sb-logo-mark" })).toBe(
      '<img class="logo sb-logo-mark" src="/brand/logo-symbol-on-light.svg" alt="" width="17" height="28" decoding="async"/>',
    );
    expect(logo({ lockup: "stacked", tone: "on-dark", height: 260 })).toContain(
      'src="/brand/logo-stacked-on-dark.svg" alt="" width="219" height="260"',
    );
  });

  it("is decorative unless it carries the name, and is never recoloured (DELTA section 5)", () => {
    expect(logo({ height: 24, label: "1% Club" })).toContain('alt="1% Club"');
    for (const lockup of LOCKUPS) {
      for (const tone of TONES)
        expect(logo({ lockup, tone, height: 40 })).not.toMatch(/style=|fill|filter|opacity/);
    }
  });

  it("DELTA section 9, check 4: each ratio is its files' own viewBox, the same for every tone", () => {
    for (const lockup of LOCKUPS) {
      for (const tone of TONES) {
        const file = `logo-${lockup}-${tone}.svg`;
        const box = /viewBox="([^"]+)"/.exec(readFileSync(join(BRAND, file), "utf8"))?.[1] ?? "";
        const [, , width, height] = box
          .trim()
          .split(/[\s,]+/)
          .map(Number);
        expect(LOGO_RATIO[lockup], file).toBeCloseTo(width! / height!, 6);
      }
    }
    expect([LOGO_RATIO.horizontal, LOGO_RATIO.stacked, LOGO_RATIO.symbol].map((r) => r.toFixed(2))).toEqual([
      "3.40",
      "0.84",
      "0.61",
    ]);
    expect(LOGO_MIN_HEIGHT).toEqual({ horizontal: 20, stacked: 40, symbol: 16 });
  });
});

describe("DELTA section 9, check 2: the files are the supplied artwork", () => {
  it("every file on the pack's list is in public/brand, byte for byte", () => {
    const list = readFileSync(join(REPO, "1pc-logo-handoff/checks/brand.sha256"), "utf8").trim().split("\n");
    expect(list).toHaveLength(30);
    for (const line of list) {
      const [, sum, name] = /^([0-9a-f]{64})\s+\*?(\S+)$/.exec(line.trim()) ?? [];
      expect(name, line).toBeTruthy();
      expect(existsSync(join(BRAND, name!)), name).toBe(true);
      expect(sha256(join(BRAND, name!)), name).toBe(sum);
    }
  });

  it("L7 and L8: the tab and home-screen icons Next serves are the supplied ones", () => {
    for (const [served, supplied] of [
      ["src/app/icon.svg", "favicon.svg"],
      ["src/app/favicon.ico", "favicon.ico"],
      ["src/app/apple-icon.png", "apple-touch-icon.png"],
    ] as const) {
      expect(sha256(join(WEB, served)), served).toBe(sha256(join(BRAND, supplied)));
    }
  });
});

describe("DELTA section 9, check 1, and section 10: nothing of the Spark mark is left", () => {
  /** Every text file under a folder, skipping what is built or installed. */
  function filesUnder(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      if (["node_modules", ".next", "test-results", "playwright-report", "__pycache__"].includes(name))
        return [];
      const path = join(dir, name);
      if (statSync(path).isDirectory()) return filesUnder(path);
      return /\.(?:tsx?|css|py|html|json|svg)$/.test(name) ? [path] : [];
    });
  }
  const SOURCES = [
    join(WEB, "src"),
    join(WEB, "public"),
    join(REPO, "services/worker/comms"),
    join(REPO, "services/worker/tests/snapshots/email"),
  ].flatMap(filesUnder);
  const hits = (pattern: RegExp) =>
    SOURCES.filter((file) => pattern.test(readFileSync(file, "utf8"))).map((file) => relative(REPO, file));

  it("the sources were read", () => expect(SOURCES.length).toBeGreaterThan(200));

  it("no ring of the old mark drawn anywhere, and no old description of the landing figure", () => {
    expect(hits(/cx=["'{]52["'}] cy=["'{]58["'}]/)).toEqual([]);
    expect(hits(/two circles joined by a (?:spark)/)).toEqual([]); // spelt so the pack's finder does not find it here
    expect(hits(/mark-zero|mark-ember|entry-spark/)).toEqual([]);
  });

  it("no old logo file referenced, and none left on disk", () => {
    expect(hits(/spark-mark|SparkMark|email-mark-(?:ink|white)/)).toEqual([]);
    expect(readdirSync(BRAND).filter((name) => /^(?:spark-mark|email-mark)/.test(name))).toEqual([]);
  });

  it("the slash it shared stays only in the spark icon and on the Launch screen (DELTA section 6)", () => {
    expect(hits(/34,236 146\.9,27\.2 169\.1,40\.8/).sort()).toEqual([
      "apps/web/src/app/display/launch/stage.tsx",
      "apps/web/src/app/home/crew-card.tsx",
      "apps/web/src/app/launch/stage.tsx",
    ]);
  });
});

describe("W-663: the places the pack did not list", () => {
  it("C-AVATAR.crew/3: the system avatar draws the logo's symbol on dark, never under its smallest size", () => {
    for (const size of [44, 36, 32, 28] as const) {
      const html = withoutPreload(
        renderToStaticMarkup(createElement(Avatar, { initials: "", size, system: true, name: "1% Club" })),
      );
      expect(html, `${size}`).toMatch(
        /^<span class="av av-\d+ av-sys" role="img" aria-label="1% Club"><img /,
      );
      expect(html, `${size}`).toContain(
        `src="/brand/logo-symbol-on-dark.svg" alt="" width="${Math.round(Math.max(16, Math.round(size / 2)) * LOGO_RATIO.symbol)}" height="${Math.max(16, Math.round(size / 2))}"`,
      );
    }
    expect(renderToStaticMarkup(createElement(Avatar, { initials: "RN", size: 36 }))).not.toContain("<img");
  });

  it("the old office screen's lock-up: the logo on dark carries the name, with the line and nothing typed beside it", () => {
    const data = {
      paused: false,
      mode: "static",
      sparks: [{ induction_no: 17, tier_colour: "#E8A33D", active: true }],
      cards: [],
    } as unknown as Parameters<typeof Sky>[0]["data"];
    const html = renderToStaticMarkup(createElement(Sky, { data }));
    const lockup = /<p class="sky-lockup">([\s\S]*?)<\/p>/.exec(html)?.[1] ?? "";
    expect(lockup).toBe(
      '<img class="logo" src="/brand/logo-horizontal-on-dark.svg" alt="1% Club" width="95" height="28" decoding="async"/>' +
        '<span class="lead-dark">1% spark. 99% sweat.</span>',
    );
  });

  it("a One's spark is the spark alone, in their tier colour: no zeros around it (DEC-172)", () => {
    for (const inductionNo of [1, 17, 404]) {
      const html = renderToStaticMarkup(
        createElement(OneSpark, { inductionNo, colour: "#E8A33D", size: 120 }),
      );
      expect(html.match(/<circle/g), `${inductionNo}`).toHaveLength(1); // the ember
      expect(html).toContain('r="3.5" fill="#E8A33D"');
      expect(html).toMatch(/<polygon points="[^"]+" fill="#E8A33D"/);
      expect(html).not.toContain('r="13"');
    }
  });
});
