// @vitest-environment jsdom
/**
 * BLD-C285, the lead's ask of Sun 6 Dec 2026 (look items (k) and (l)): on S-04 the "Continue that draft" card comes
 * below the box, in the box's own column. In the DOM it follows the box and the box's lines (`.hpnote`, the phone's
 * `.ccount`) and goes before the phone's `.cpriv`. In CSS it takes the box's width, max-width and auto side margins,
 * with the assistant on and with it off (Capture first, DEC-125). Before this, `.cz .ban { margin: 0 }` had the same
 * specificity as `.cz .stage2 > *` and came later, so the card sat 120px to the left in Capture first's 960px column.
 * (k): "This draft is open on your …" no longer touches the panel; it keeps 20px below it, from the spacing tokens.
 *
 * The sheets are read as the browser reads them: each rule's specificity first, then the later rule, so a rule
 * added later with the same weight (C280's `.cz .ban:not(:has(.ic))` included) cannot win again unseen. The browser
 * pins (edges within 1px at desk, 360 and 320, pictures) are in e2e/c285-earlier-draft.spec.ts. Synthetic words only.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Draft } from "@/lib/contracts";

import { cssRules, holdsAt, matches, type CssRule } from "./helpers/css-rules";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push, refresh: vi.fn() }),
  usePathname: () => "/share",
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: unknown }) =>
    createElement("a", { href, ...rest }, children as never),
}));
vi.mock("@/lib/use-voice-capture", () => ({
  useVoiceCapture: () => ({
    state: { status: "idle", notice: null },
    start: vi.fn(),
    stop: vi.fn(),
    reset: () => undefined,
    noticeShown: () => undefined,
  }),
}));

const { Compose } = await import("@/app/share/compose");

const DRAFT = "6f1c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5b";
const WORDS =
  "Investors who change their bank mandate at the branch wait a week before the new mandate shows. It happens about 25 times a week.";
const LABELS = {
  sidebar: "Friday, on your phone",
  resume: "Last saved on your phone, Friday 8:42 pm.",
  prompt_day: "Friday",
  prompt_line: "Last saved on your phone, 8:42 pm.",
  status: "Saved at 8:42 pm",
  my_ideas: "Saved 8:42 pm Friday, on your phone",
};
const EARLIER = {
  id: DRAFT,
  title: "Distributors can’t see why an SIP registration is stuck",
  saved_at: "2026-11-13T15:12:00.000Z",
  saved_on: { device: "phone", this_device: false },
  saved_labels: LABELS,
  step: "tell",
  char_count: 120,
  channel: "web",
  archived: false,
};

function draft(): Draft {
  return {
    id: DRAFT,
    owner_id: "u-1",
    channel: "web",
    messages: [
      {
        id: "m-1",
        text: WORDS,
        at: "2026-11-13T15:12:00.000Z",
        at_label: "Friday, 8:42 pm, on your phone",
        device: "phone",
        via: "typed",
        files: [],
        spans: [],
      },
    ],
    parts: {
      title: { state: "filled", value: "Bank mandate changes take a week to show" },
      summary: { state: "filled", value: "A new mandate takes a week to show." },
      often: { state: "filled", value: "About 25 times a week at one branch" },
      who: { state: "filled", value: ["Investors"] },
      value: { state: "filled", value: ["saves_time"] },
      area: { state: "filled", value: "Investor service" },
      similar: { state: "filled", value: [] },
    },
    hidden: [],
    sorting: {} as Draft["sorting"],
    files: [],
    step: "tell",
    saved_at: "2026-11-13T15:12:00.000Z",
    saved_on: { device: "phone", this_device: false },
    saved_labels: LABELS,
    ready: true,
    min_chars: 30,
    char_count: WORDS.length,
    receipt: ["Your draft is ready. Add a detail, or check it."],
    suggestions: [],
    run: { id: "r-0", state: "done" },
  };
}

type Sent = { method: string; url: string };
let sent: Sent[];
let route: (s: Sent) => { status: number; body: unknown };
let phone: boolean;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  sent = [];
  phone = false;
  push.mockClear();
  const mem = new Map<string, string>();
  const store = {
    getItem: (k: string) => mem.get(k) ?? null,
    setItem: (k: string, v: string) => void mem.set(k, String(v)),
    removeItem: (k: string) => void mem.delete(k),
    clear: () => mem.clear(),
  };
  vi.stubGlobal("localStorage", store);
  Object.defineProperty(window, "localStorage", { value: store, configurable: true });
  Object.defineProperty(navigator, "onLine", { get: () => true, configurable: true });
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: phone && query.includes("max-width: 640px"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
    })),
  );
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener() {}
      close() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const s: Sent = { method: init.method ?? "GET", url: String(input) };
      sent.push(s);
      const r = route(s);
      return new Response(JSON.stringify(r.body), { status: r.status });
    }),
  );
  // The person has an earlier draft (J-RESUME/4); S-04B's draft opens; anything else is empty.
  route = (s) => {
    if (s.url === "/api/drafts?recent=1") return { status: 200, body: { items: [EARLIER], total: 1 } };
    if (s.url.startsWith(`/api/drafts/${DRAFT}`) && s.method === "GET") return { status: 200, body: draft() };
    return { status: 200, body: { items: [], total: 0 } };
  };
});

let host: HTMLDivElement;
let root: Root;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function mount(props: { draftId: string | null; captureFirst?: boolean }) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(createElement(Compose, { firstName: "Kavya", ...props }));
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

const button = (name: string) =>
  [...host.querySelectorAll("button, a")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim() === name,
  ) as HTMLButtonElement | undefined;

// ── The cascade as a browser reads it: the sheets the page loads, in order (layout.tsx, then the page's own) ──────
const SHEETS: CssRule[] = [
  "app/tokens.css",
  "app/foundation.css",
  "app/globals.css",
  "app/offer.css",
  "app/shell.css",
  "app/components.css",
  "app/motion.css",
  "app/ds-app.css",
  "app/share/compose.css",
].flatMap((path) => cssRules(path));

type Weight = [number, number, number];
const heavier = (a: Weight, b: Weight) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2];

/** Splits on commas (or spaces) that are not inside brackets. */
function splitTop(list: string, by: RegExp): string[] {
  const out: string[] = [];
  let depth = 0;
  let part = "";
  for (const ch of list) {
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (depth === 0 && by.test(ch)) {
      if (part.trim()) out.push(part.trim());
      part = "";
    } else part += ch;
  }
  if (part.trim()) out.push(part.trim());
  return out;
}

/** Selectors Level 4 specificity: ids, then classes, attributes and pseudo-classes, then types. :is(), :not() and
 * :has() weigh as their heaviest argument; :where() weighs nothing. */
function specificity(selector: string): Weight {
  const w: Weight = [0, 0, 0];
  const name = (from: number) => {
    let i = from;
    while (i < selector.length && /[\w-]/.test(selector[i]!)) i++;
    return i;
  };
  const shut = (open: number) => {
    let depth = 0;
    for (let i = open; i < selector.length; i++) {
      if (selector[i] === "(") depth++;
      else if (selector[i] === ")" && --depth === 0) return i;
    }
    return selector.length;
  };
  let i = 0;
  while (i < selector.length) {
    const ch = selector[i]!;
    if (ch === "#") {
      w[0]++;
      i = name(i + 1);
    } else if (ch === ".") {
      w[1]++;
      i = name(i + 1);
    } else if (ch === "[") {
      w[1]++;
      i = selector.indexOf("]", i) + 1 || selector.length;
    } else if (ch === ":") {
      if (selector[i + 1] === ":") {
        w[2]++;
        i = name(i + 2);
        if (selector[i] === "(") i = shut(i) + 1;
        continue;
      }
      const end = name(i + 1);
      const pseudo = selector.slice(i + 1, end);
      i = end;
      if (selector[i] === "(") {
        const close = shut(i);
        const args = selector.slice(i + 1, close);
        i = close + 1;
        if (pseudo === "where") continue;
        if (["is", "not", "has", "matches"].includes(pseudo)) {
          const most = splitTop(args, /,/).map(specificity).sort(heavier).at(-1) ?? [0, 0, 0];
          w[0] += most[0];
          w[1] += most[1];
          w[2] += most[2];
          continue;
        }
      }
      w[1]++;
    } else if (/[a-zA-Z]/.test(ch)) {
      w[2]++;
      i = name(i);
    } else i++;
  }
  return w;
}

/** A declaration as its longhands (left to right as written, LTR). */
function longhands(prop: string, value: string): Record<string, string> {
  const v = splitTop(value, /\s/);
  if (prop === "margin") {
    const [t, r = t, b = t, l = r] = v;
    return { "margin-top": t!, "margin-right": r!, "margin-bottom": b!, "margin-left": l! };
  }
  if (prop === "margin-inline") return { "margin-left": v[0]!, "margin-right": v[1] ?? v[0]! };
  if (prop === "margin-block") return { "margin-top": v[0]!, "margin-bottom": v[1] ?? v[0]! };
  const alias: Record<string, string> = {
    "margin-inline-start": "margin-left",
    "margin-inline-end": "margin-right",
    "margin-block-start": "margin-top",
    "margin-block-end": "margin-bottom",
    "inline-size": "width",
    "max-inline-size": "max-width",
  };
  return { [alias[prop] ?? prop]: value };
}

/** What each property cascades to on `el` at a viewport `width` px wide, from every sheet the page loads. */
function cascade(el: Element, width: number): Map<string, string> {
  const won = new Map<string, { value: string; weight: Weight; order: number }>();
  SHEETS.forEach((rule, n) => {
    if (rule.at.startsWith("@keyframes") || !holdsAt(rule.at, width)) return;
    const hits = rule.selectors.filter((s) => matches(el, s));
    if (hits.length === 0) return;
    const weight = hits.map(specificity).sort(heavier).at(-1)!;
    let d = 0;
    for (const [prop, raw] of rule.decls) {
      const order = n * 1000 + d++;
      const important = /!important$/.test(raw);
      const value = raw.replace(/\s*!important$/, "");
      for (const [p, v] of Object.entries(longhands(prop, value))) {
        const before = won.get(p);
        const w: Weight = important ? [1000, weight[1], weight[2]] : weight;
        const cmp = before ? heavier(w, before.weight) : 1;
        if (cmp > 0 || (cmp === 0 && order > before!.order)) won.set(p, { value: v, weight: w, order });
      }
    }
  });
  return new Map([...won].map(([p, { value }]) => [p, value]));
}

const LAYOUT = ["width", "max-width", "box-sizing", "margin-left", "margin-right"] as const;
const layoutOf = (el: Element, width: number) =>
  Object.fromEntries(LAYOUT.map((p) => [p, cascade(el, width).get(p)]));

// ── S-04: the card under the box ───────────────────────────────────────────────────────────────────────────────────
const MODES = [
  { name: "desk", phone: false, captureFirst: false, widths: [1440, 1100, 768] },
  {
    name: "desk, the assistant off (Capture first)",
    phone: false,
    captureFirst: true,
    widths: [1440, 1100, 768],
  },
  { name: "phone", phone: true, captureFirst: false, widths: [360, 320] },
  { name: "phone, the assistant off", phone: true, captureFirst: true, widths: [360, 320] },
];

describe.each(MODES)("BLD-C285 S-04 J-RESUME/4, $name: the earlier draft's card under the box", (mode) => {
  async function showS04() {
    phone = mode.phone;
    await mount({ draftId: null, captureFirst: mode.captureFirst });
    const stage = host.querySelector(".cz .stage2")!;
    expect(stage, "S-04's column").toBeTruthy();
    const card = stage.querySelector(':scope > .ban[aria-label="Your earlier draft"]')!;
    expect(card, "the earlier draft is offered").toBeTruthy();
    const box = stage.querySelector(":scope > .prompt")!;
    expect(box, "the box is the column's own child").toBeTruthy();
    return { stage, card, box };
  }

  it("BLD-C285 in the DOM: after the box, its help line and its count, before the privacy line", async () => {
    const { stage, card, box } = await showS04();
    const kids = [...stage.children];
    const at = (el: Element | null) => (el ? kids.indexOf(el) : -1);
    const hpnote = stage.querySelector(":scope > .hpnote");
    const ccount = stage.querySelector(":scope > .ccount");
    const cpriv = stage.querySelector(":scope > .cpriv");
    expect(at(card), "after the box").toBeGreaterThan(at(box));
    expect(at(card), "after the box's help line").toBeGreaterThan(at(hpnote));
    expect(at(card), "after the count (a phone's)").toBeGreaterThan(at(ccount));
    expect(at(card), "before the privacy line (a phone's)").toBeLessThan(at(cpriv));
    expect(stage.querySelectorAll(":scope > .ban"), "one card").toHaveLength(1);
    // The keyboard meets the box first, then the card's buttons (WCAG 2.4.3).
    const textarea = box.querySelector("textarea")!;
    const go = button(mode.phone ? "Continue it" : "Continue that draft")!;
    expect(go).toBeTruthy();
    expect(card.contains(go)).toBe(true);
    expect(textarea.compareDocumentPosition(go) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(card.contains(button("Start a new one")!)).toBe(true);
  });

  it("BLD-C285 (l) in CSS: the card takes the box's width, max-width and auto side margins at each width", async () => {
    const { card, box } = await showS04();
    expect(host.querySelector(".cz")!.classList.contains("capture")).toBe(mode.captureFirst && !mode.phone);
    for (const width of mode.widths) {
      const theCard = layoutOf(card, width);
      expect(theCard, `${width}px: the card's column is the box's`).toEqual(layoutOf(box, width));
      expect(theCard["margin-left"], `${width}px: centred like the box`).toBe("auto");
      expect(theCard["margin-right"], `${width}px`).toBe("auto");
    }
  });
});

// ── S-04B: "This draft is open on your …" keeps its distance from the panel ─────────────────────────────────────
describe("BLD-C285 (k) L-DRAFT.autosave/5: the banner about another device keeps 20px below it", () => {
  async function showElsewhere(onPhone: boolean) {
    phone = onPhone;
    route = (s) => {
      if (s.method === "POST")
        return {
          status: 409,
          body: {
            error: { code: "open_elsewhere", message: "This draft is open on your phone. Carry on here?" },
          },
        };
      return { status: 200, body: draft() };
    };
    await mount({ draftId: DRAFT });
    const box = host.querySelector("textarea") as HTMLTextAreaElement;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(
        box,
        "We raise a ticket for each one and wait two days.",
      );
      box.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => {
      button("Add to your draft")!.click();
      await vi.advanceTimersByTimeAsync(0);
    });
    const banner = host.querySelector('.cz > .ban[role="alert"]')!;
    expect(banner, "the banner shows").toBeTruthy();
    expect(banner.textContent).toContain("This draft is open on your phone. Carry on here?");
    return banner;
  }

  it.each([
    [false, 1440],
    [false, 768],
    [true, 360],
    [true, 320],
  ])("BLD-C285 (k) phone=%s at %ipx: 20px below it, from the spacing tokens", async (onPhone, width) => {
    const banner = await showElsewhere(onPhone);
    expect(banner.nextElementSibling?.classList.contains("cmain"), "the panel's row follows it").toBe(true);
    expect(banner.matches(".cz .ban:not(:has(.ic))"), "C280's rule is read here too").toBe(true);
    const own = cascade(banner, width);
    expect(own.get("margin-bottom")).toBe("var(--sp-20)");
    expect(own.get("margin-top"), "nothing else moves").toBe("0");
    expect(own.get("margin-left")).toBe("0");
    expect(own.get("margin-right")).toBe("0");
  });

  it("BLD-C285 (k) the token is 20px (F-SPACE)", () => {
    const root = SHEETS.filter((r) => r.selectors.includes(":root") && r.decls.has("--sp-20"));
    expect(root.at(-1)?.decls.get("--sp-20")).toBe("20px");
  });
});

describe("BLD-C285 the cascade reader itself", () => {
  it("weighs selectors as the browser does", () => {
    expect(specificity(".cz .ban")).toEqual([0, 2, 0]);
    expect(specificity(".cz .stage2 > *")).toEqual([0, 2, 0]);
    expect(specificity(".cz .stage2 > .ban")).toEqual([0, 3, 0]);
    expect(specificity(".cz .ban:not(:has(.ic))")).toEqual([0, 3, 0]);
    expect(specificity("main#main > .dock-root")).toEqual([1, 1, 1]);
    expect(specificity(":where(.a, .b) p::before")).toEqual([0, 0, 2]);
  });

  it("before BLD-C285 the card lost its auto margins to `.cz .ban { margin: 0 }` (the bug, read the same way)", () => {
    const stage = document.createElement("div");
    stage.className = "cz";
    stage.innerHTML = '<div class="stage2"><div class="ban"></div></div>';
    document.body.appendChild(stage);
    try {
      const card = stage.querySelector(".ban")!;
      const without = SHEETS.filter((r) => !r.selectors.some((s) => /\.stage2 > \.ban/.test(s)));
      const saved = SHEETS.splice(0, SHEETS.length, ...without);
      try {
        expect(cascade(card, 1440).get("margin-left")).toBe("0");
      } finally {
        SHEETS.splice(0, SHEETS.length, ...saved);
      }
      expect(cascade(card, 1440).get("margin-left")).toBe("auto");
    } finally {
      stage.remove();
    }
  });
});
