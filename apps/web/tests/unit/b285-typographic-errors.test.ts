// @vitest-environment jsdom
/**
 * BLD-B285: delivery's and the Showcase brief's ERRORS maps sit beside SAVES_ONCE_BACK (DEC-143 (f), BLD-B282),
 * which uses the typographic ’. Every word the maps write themselves now does too, so one refusal never mixes the
 * two. The paused codes take their words from the shared BANNERS and BECAUSE lists, which this does not change.
 */
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn(), replace: vi.fn() }),
}));

const { ERRORS: DELIVERY } = await import("@/app/delivery/actions");
const { ERRORS: SHOWCASE } = await import("@/app/one/showcase-sheet");

const SHARED = new Set(["ember_paused", "ones_paused", "learning_paused", "publishing_paused"]);

function straight(map: Record<string, string>): string[] {
  return Object.entries(map)
    .filter(([code, words]) => !SHARED.has(code) && words.includes("'"))
    .map(([code]) => code);
}

describe("BLD-B285: the ERRORS maps beside SAVES_ONCE_BACK use the typographic ’", () => {
  it("delivery's map has no straight apostrophe in its own words", () => {
    expect(straight(DELIVERY)).toEqual([]);
    expect(DELIVERY.checks_unavailable).toBe(
      "We can’t check text just now. Please try again in a few minutes.",
    );
  });

  it("the Showcase brief's map has none either", () => {
    expect(straight(SHOWCASE)).toEqual([]);
    expect(SHOWCASE.text_needs_review).toBe(
      "Please reword this: it reads as off-topic or unkind, so we can’t save it as it is.",
    );
  });
});
