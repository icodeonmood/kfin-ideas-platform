/**
 * S-H2.phone, C-PHONE-TABS.nav, BLD-F113: on a phone, Find your crew's compact bar runs edge to edge like every other
 * child screen's. shell.css's phone `.pnav` margin cancels main's padding; /crew's page adds its own 8px top and 16px
 * sides, so crew.css's `.crew-page > .pnav` must cancel those too, or the bar sits 16px in from each edge and its
 * title loses 32px to centre in (lane D's T36 phone QA, 27 Nov). The two sheets are read as written, so a change to
 * either padding or the shell's margin shows here. The browser pins (at 360 left 0 and right the inner width, sticky
 * on scroll; at 320 the title centred within 1px) are in e2e/find-your-crew.spec.ts.
 */
import { describe, expect, it } from "vitest";

import { cssRules, holdsAt, type CssRule } from "./helpers/css-rules";

const crew = cssRules("app/crew/crew.css");
const shell = cssRules("app/shell.css");

/** The rule that sets `prop` for exactly this selector at `width`: the last one that holds, as the cascade reads
 * same-specificity rules. Fails the test if none does. */
function winner(rules: CssRule[], selector: string, prop: string, width: number): CssRule {
  const found = rules.filter(
    (r) => r.selectors.includes(selector) && r.decls.has(prop) && holdsAt(r.at, width),
  );
  expect(found.length, `a rule sets ${prop} on ${selector} at ${width}px`).toBeGreaterThan(0);
  return found[found.length - 1]!;
}

/** "8px 16px 32px" → top 8, sides 16 (the shorthand's first two values). */
function topAndSides(padding: string): { top: number; sides: number } {
  const [top, sides] = padding.split(/\s+/).map((v) => parseFloat(v));
  return { top: top!, sides: sides ?? top! };
}

describe("BLD-F113, S-H2.phone: Find your crew's phone bar runs edge to edge", () => {
  it("BLD-F113: the shell's phone bar cancels main's padding (the base crew.css adds to)", () => {
    const pnav = winner(shell, ".pnav", "margin", 360);
    expect(pnav.at).toContain("max-width: 640px");
    expect(pnav.decls.get("margin")).toBe("calc(-1 * var(--space-6)) calc(-1 * var(--gutter)) var(--sp-16)");
  });

  it("BLD-F113: crew.css adds the page's own top and side padding to that margin, at 320, 360 and 640", () => {
    for (const width of [320, 360, 640]) {
      const page = winner(crew, ".crew-page", "padding", width);
      const { top, sides } = topAndSides(page.decls.get("padding")!);
      expect({ top, sides }).toEqual({ top: 8, sides: 16 });
      const bar = winner(crew, ".crew-page > .pnav", "margin", width);
      expect(bar.at).toBe(page.at);
      expect(bar.decls.get("margin")).toBe(
        `calc(-1 * var(--space-6) - ${top}px) calc(-1 * var(--gutter) - ${sides}px) var(--sp-16)`,
      );
    }
  });

  it("BLD-F113: above 640px the rule does not apply (the bar is a phone's)", () => {
    const wide = crew.filter((r) => r.selectors.includes(".crew-page > .pnav") && holdsAt(r.at, 641));
    expect(wide).toEqual([]);
  });

  it("BLD-F113: only the margin changes; the bar keeps the shell's sticky top, padding and background", () => {
    const rules = crew.filter((r) => r.selectors.includes(".crew-page > .pnav"));
    expect(rules).toHaveLength(1);
    expect([...rules[0]!.decls.keys()]).toEqual(["margin"]);
  });
});
