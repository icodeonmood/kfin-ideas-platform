// @vitest-environment jsdom
/**
 * S-R3, C-PROMPT.anatomy/1, BLD-B290 (week-of-30-Nov (2)): the answer box grows with its text. `growToFit` sets the
 * box's height to its text's height, first letting it shrink (so deleted lines give their room back); the CSS cap
 * (`max-height`) stops it and the box scrolls from there. jsdom has no layout, so `scrollHeight` is set by hand.
 */
import { describe, expect, it } from "vitest";

import { growToFit } from "@/lib/desk/answer-box";

function box(scrollHeights: number[]): { el: HTMLTextAreaElement; seen: string[] } {
  const el = document.createElement("textarea");
  const seen: string[] = [];
  const style = el.style;
  let h = "";
  Object.defineProperty(style, "height", {
    get: () => h,
    set: (v: string) => {
      h = v;
      seen.push(v);
    },
  });
  let i = 0;
  Object.defineProperty(el, "scrollHeight", {
    get: () => scrollHeights[Math.min(i++, scrollHeights.length - 1)],
  });
  return { el, seen };
}

describe("S-R3 BLD-B290 growToFit", () => {
  it("sets the box to its text's height, after letting it shrink to auto", () => {
    const { el, seen } = box([264]);
    growToFit(el);
    expect(seen).toEqual(["auto", "264px"]);
    expect(el.style.height).toBe("264px");
  });

  it("shrinks again when lines are deleted", () => {
    const { el, seen } = box([300, 140]);
    growToFit(el);
    growToFit(el);
    expect(seen).toEqual(["auto", "300px", "auto", "140px"]);
  });

  it("leaves the height to the CSS when the box has no layout yet (hidden or not painted)", () => {
    const { el } = box([0]);
    growToFit(el);
    expect(el.style.height).toBe("");
  });

  it("does nothing without a box", () => {
    expect(() => growToFit(null)).not.toThrow();
  });
});
