/**
 * BLD-A258: the word e2e titles carry in place of `Date.now()` (e2e/unique-word.ts) can never read as personal data,
 * and it is unique in a run. Lane B's asks for review-desk.spec.ts: no card number at any length, not Luhn odds, and
 * one title per test. The word holds no digit, so the shared patterns (L-HIDE, patterns.yaml) are run over the two
 * titles with the most context words around it; the old 13-digit time in the same title is the control.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { luhnValid, scan } from "@/lib/pii/patterns";

import { uniqueWord } from "../../e2e/unique-word";

/** review-desk.spec.ts's title with "account" and "folio" near the word, and a252's with "Folio" and an index. */
const titles = (w: string) => [
  `Accounts slips ask for the folio twice (desktop ${w})`,
  `Folio statement shows a code, not a reason (phone-360 ${w}-0)`,
];

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
});

describe("BLD-A258 uniqueWord, the e2e title word", () => {
  it("is one word of 12 letters a to z: no digit, no capital, no space", () => {
    for (let i = 0; i < 5000; i += 1) {
      const w = uniqueWord();
      expect(w).toMatch(/^[a-z]{12}$/);
      // DEC-142 (BLD-C251) reads a lowercase name only as a given name then a surname with a space between: one word
      // can never be read so.
      expect(w.split(/\s+/)).toHaveLength(1);
    }
  });

  it("gives the shared patterns nothing to match in the desk specs' titles", () => {
    for (let i = 0; i < 2000; i += 1) {
      for (const title of titles(uniqueWord())) expect(scan(title), title).toEqual([]);
    }
  });

  it("control: the old 13-digit time in the same title can read as a card number", () => {
    // a252's shape on desktop: the time, a hyphen, then repeat index 0, one 14-digit run. (On phone-360 the "360"
    // joins the run too, as in lane D's 16-digit case.)
    let t = Date.now();
    while (!luhnValid(`${t}0`)) t += 1;
    const old = `Folio statement shows a code, not a reason (desktop ${t}-0)`;
    expect(scan(old).map((m) => m.patternId)).toContain("card");
  });

  it("never repeats inside one millisecond, and a later time sorts later, as the digits did", () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(1_764_543_600_000);
    const same = Array.from({ length: 600 }, () => uniqueWord());
    expect(new Set(same).size).toBe(600);
    now.mockReturnValue(1_764_543_600_001);
    const later = uniqueWord();
    expect(same.every((w) => w < later)).toBe(true);
  });

  it("differs between two workers in the same millisecond, each with its own fresh count", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_764_543_600_000);
    const firstWord = async (index: string): Promise<string> => {
      vi.resetModules(); // a new worker process: its counter starts again at 0
      vi.stubEnv("TEST_PARALLEL_INDEX", index);
      const fresh = await import("../../e2e/unique-word");
      return fresh.uniqueWord();
    };
    const [first, second] = [await firstWord("0"), await firstWord("1")];
    expect(first).not.toBe(second);
    expect(first.slice(0, 9)).toBe(second.slice(0, 9)); // the same time
    // Each starts its own count at 0 ("aa"), so only the worker's letter tells them apart: a, then b
    expect([first.slice(9), second.slice(9)]).toEqual(["aaa", "baa"]);
  });
});
