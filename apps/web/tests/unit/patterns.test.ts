import { describe, expect, it } from "vitest";

import { luhnValid, scan, verhoeffValid } from "@/lib/pii/patterns";

// Synthetic values built at run time (never literals that look like real identifiers).
const rnd = (n: number, first = "0123456789") =>
  first[Math.floor(Math.random() * first.length)] +
  Array.from({ length: n - 1 }, () => String(Math.floor(Math.random() * 10))).join("");

function verhoeffCheck(digits: string): string {
  const d = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
  ];
  const p = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
  ];
  const inv = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9];
  let c = 0;
  [...digits].reverse().forEach((ch, i) => (c = d[c]![p[(i + 1) % 8]![Number(ch)]!]!));
  return String(inv[c]);
}

describe("a long run of years or amounts is read at once (BLD-F119)", () => {
  // 2000 is a year and a round hundred: checked as both, each more of them doubled the time the browser took.
  it.each(["2000", "1900", "5000", "2024"])("%s, with spaces, hyphens and nothing between", (group) => {
    const hindi = (s: string) => s.replace(/[0-9]/g, (d) => String.fromCharCode(0x0966 + Number(d)));
    for (const word of ["account ", "folio ", "The SIP is ", "no "]) {
      for (const gap of [" ", "-", ""]) {
        for (const groups of [28, 2_000]) {
          const text = word + (group + gap).repeat(groups) + "1";
          const start = performance.now();
          scan(text);
          scan(hindi(text));
          expect(performance.now() - start).toBeLessThan(1_000);
        }
      }
    }
  });
});

describe("pattern engine (TypeScript side)", () => {
  it("blocks a checksum-valid Aadhaar and allows the masked form", () => {
    for (let i = 0; i < 20; i++) {
      const body = rnd(11, "23456789");
      const aadhaar = body + verhoeffCheck(body);
      expect(verhoeffValid(aadhaar)).toBe(true);
      expect(scan(`Aadhaar ${aadhaar} in remarks`).map((m) => m.patternId)).toContain("aadhaar");
    }
    expect(scan("Aadhaar XXXX XXXX 1234 is masked").filter((m) => m.action === "block")).toEqual([]);
  });

  it("warns, not blocks, on a KFin email", () => {
    const hits = scan("write to someone@kfintech.com", ["kfintech.com"]);
    expect(hits.map((m) => m.action)).toEqual(["warn"]);
    expect(scan("write to someone@example.com", ["kfintech.com"]).map((m) => m.action)).toEqual(["block"]);
  });

  it("knows Luhn", () => {
    // Test-range prefix plus random digits, check digit computed here: no card-shaped literal in the repo.
    const body = "400000" + rnd(9);
    let total = 0;
    [...body].reverse().forEach((ch, i) => {
      let n = Number(ch);
      if (i % 2 === 0) n = n * 2 > 9 ? n * 2 - 9 : n * 2;
      total += n;
    });
    const card = body + String((10 - (total % 10)) % 10);
    const wrong = body + String((Number(card.at(-1)) + 1) % 10);
    expect(luhnValid(card)).toBe(true);
    expect(luhnValid(wrong)).toBe(false);
  });
});

describe("mobile numbers written as 91 plus ten digits", () => {
  it("blocks the twelve-digit form with no separator", () => {
    const ten = rnd(10, "6789");
    expect(scan(`call 91${ten} today`).map((m) => m.patternId)).toContain("mobile");
    expect(scan(`call +91${ten} today`).map((m) => m.patternId)).toContain("mobile");
  });
});
