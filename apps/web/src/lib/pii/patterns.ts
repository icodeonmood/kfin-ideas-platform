/**
 * Level-1 personal-data check (ARCHITECTURE §4.2 step 2), TypeScript side. Same data as the Python engine:
 * `patterns.json` is generated from services/worker/pii/patterns.yaml (BLD-005). Runs in browser and server.
 * Results carry positions and labels, never the matched value.
 */
import rules from "./patterns.json";

export type Action = "block" | "warn";

export interface PatternMatch {
  patternId: string;
  label: string;
  dataType: string;
  start: number;
  end: number;
  action: Action;
}

interface RawPattern {
  id: string;
  label: string;
  data_type: string;
  regex: string;
  flags?: string;
  action: Action;
  checksum?: "verhoeff" | "luhn";
  context?: string[];
  warn_if_domain_in_env?: string;
  block_if_also?: string[];
  log_ok?: boolean;
}

interface CompiledPattern {
  raw: RawPattern;
  regex: RegExp;
  context: RegExp | null;
}

const D = [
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
const P = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
  [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
  [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
  [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
  [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
  [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
  [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
];

export function verhoeffValid(digits: string): boolean {
  let c = 0;
  const reversed = [...digits].reverse();
  reversed.forEach((ch, i) => {
    c = D[c]![P[i % 8]![Number(ch)]!]!;
  });
  return c === 0;
}

export function luhnValid(digits: string): boolean {
  let total = 0;
  [...digits].reverse().forEach((ch, i) => {
    let n = Number(ch);
    if (i % 2 === 1) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    total += n;
  });
  return total % 10 === 0;
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

const isAscii = (s: string) => [...s].every((ch) => ch.charCodeAt(0) < 128);

/**
 * Words in an Indian script as regex alternatives: with their accents as one character or as two, and with any joiner
 * a keyboard puts between two letters, which shows as nothing (BLD-F119).
 */
function scriptWords(words: string[]): string {
  const forms = new Set(words.flatMap((w) => [w, w.normalize("NFC"), w.normalize("NFD")]));
  return [...forms].map((form) => [...form].map(escapeRe).join("[\\u200C\\u200D]*")).join("|");
}

/**
 * The context words as one regex: a plain ASCII word whole; a word in an Indian script at the start of a word, which may
 * go on ("खाता" in "खाताधारक", not in "दिखाता"), unless the rules say that word is another one (BLD-F119). One and not
 * one each: a text full of numbers asks for every number.
 */
function contextRegex(words: string[]): RegExp {
  const ascii = words.filter(isAscii).map(escapeRe);
  const script = words.filter((w) => !isAscii(w));
  const parts: string[] = [];
  if (ascii.length) parts.push(`(?<![A-Za-z0-9])(?:${ascii.join("|")})(?![A-Za-z0-9])`);
  if (script.length) {
    const not = scriptWords(rules.script_words_not);
    parts.push(`(?<![${rules.script_word_chars}])(?!${not})(?:${scriptWords(script)})`);
  }
  return new RegExp(parts.join("|"), "i");
}

const compiled: CompiledPattern[] = (rules.patterns as RawPattern[]).map((raw) => ({
  raw,
  regex: new RegExp(raw.regex, "g" + (raw.flags?.includes("i") ? "i" : "")),
  context: raw.context?.length ? contextRegex(raw.context) : null,
}));

// Each digit of an Indian script -> its 0-9. Every one is a single UTF-16 unit, so places stay the same.
const digits = new Map(
  rules.digit_zeros.flatMap((zero) =>
    Array.from({ length: 10 }, (_, i) => [String.fromCharCode(zero.charCodeAt(0) + i), String(i)] as const),
  ),
);
const scriptDigit = new RegExp(`[${[...digits.keys()].join("")}]`, "g");

/** `text` with each digit of an Indian script as its 0-9 ("९८७६" as "9876"), place for place (BLD-F119). */
export const foldDigits = (text: string): string => text.replace(scriptDigit, (ch) => digits.get(ch) ?? ch);

export const patternVersion: string = rules.version;
export const logRules = rules.log_rules;

function hasContext(text: string, start: number, end: number, context: RegExp): boolean {
  const w = rules.context_window_chars;
  const around = text.slice(Math.max(0, start - w), start) + " " + text.slice(end, end + w);
  return context.test(around);
}

/**
 * Finds that run into each other, none covering the rest, hide as one: the longest, then the first, takes the whole run.
 * Otherwise whoever reads them keeps one of two that overlap, and a piece of the other shows (BLD-F119).
 */
function join(finds: PatternMatch[]): void {
  const order = finds
    .map((find, at) => ({ find, at, length: find.end - find.start }))
    .sort((a, b) => a.find.start - b.find.start || a.find.end - b.find.end);
  for (let i = 0, next = 0; i < order.length; i = next) {
    const start = order[i]!.find.start;
    let longest = order[i]!;
    let end = longest.find.end;
    for (next = i + 1; next < order.length && order[next]!.find.start < end; next += 1) {
      const one = order[next]!;
      end = Math.max(end, one.find.end);
      if (one.length > longest.length || (one.length === longest.length && one.at < longest.at))
        longest = one;
    }
    longest.find.start = start;
    longest.find.end = end;
  }
}

/**
 * Every match, with positions in `text` as typed. With digits of an Indian script in it, its copy in 0-9 is read, then
 * the text as typed: a number only the second finds is kept, a piece of one the first found is not (BLD-F119).
 */
export function scan(text: string, kfinDomains: string[] = []): PatternMatch[] {
  const domains = kfinDomains.map((d) => d.toLowerCase());
  const found: PatternMatch[] = [];
  const reads = [...new Set([foldDigits(text), text])];
  for (const p of compiled) {
    let whole: [number, number][] = []; // what the read before found, in order
    for (const read of reads) {
      const spans: [number, number][] = [];
      let at = 0;
      p.regex.lastIndex = 0;
      for (const m of read.matchAll(p.regex)) {
        if (m.length > 1 && m[1] === undefined) continue; // only the part that steps over a run quickly (the email pattern)
        const value = m[0];
        const start = m.index ?? 0;
        const end = start + value.length;
        const number = value.replace(/[^0-9]/g, "");
        if (p.raw.checksum === "verhoeff" && !verhoeffValid(number)) continue;
        if (p.raw.checksum === "luhn" && !(number.length >= 13 && number.length <= 19 && luhnValid(number)))
          continue;
        if (p.context && !hasContext(read, start, end, p.context)) continue;
        while (at < whole.length && whole[at]![1] < end) at += 1;
        if (at < whole.length && whole[at]![0] <= start) continue;
        spans.push([start, end]);
        let action: Action = p.raw.action;
        if (p.raw.warn_if_domain_in_env && domains.includes((value.split("@").pop() ?? "").toLowerCase())) {
          action = "warn";
        }
        found.push({
          patternId: p.raw.id,
          label: p.raw.label,
          dataType: p.raw.data_type,
          start,
          end,
          action,
        });
      }
      whole = spans;
    }
  }
  const ids = new Set(found.map((f) => f.patternId));
  const own = found.filter((f) => f.action === "block" && f.patternId !== "dob");
  for (const f of found) {
    const raw = compiled.find((c) => c.raw.id === f.patternId)!.raw;
    if ((raw.block_if_also ?? []).some((other) => ids.has(other))) f.action = "block";
  }
  // Joined among the kinds every mask hides, then among all that block, then among all: each reader takes one of these.
  join(own);
  join(found.filter((f) => f.action === "block"));
  join(found);
  return found;
}

/** Pattern IDs in a value that may not appear in a log line (business identifiers marked log_ok are allowed). */
const safeValue = new RegExp(rules.log_rules.safe_value_regex);

export function logValuePatterns(value: string): string[] {
  if (safeValue.test(value)) return [];
  const ok = new Set((rules.patterns as RawPattern[]).filter((p) => p.log_ok).map((p) => p.id));
  return [...new Set(scan(value).map((m) => m.patternId))].filter((id) => !ok.has(id)).sort();
}
