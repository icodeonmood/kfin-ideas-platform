// @vitest-environment jsdom
/**
 * BLD-C283, DEC-166 (the lead's ask, Sun 6 Dec 2026): "Move to Review" is never on the first telling (S-04), at any
 * width or in any mode; there, "Start my draft" lands on Tell it (S-04B) as before. On S-04B the one "Move to Review"
 * sits in a bar fixed to the screen's foot (the Dock with `fixed`), with "Clear" on its left, a text button with no
 * fill. Clear asks in place ("Clear this draft? You won’t be able to open it again.", "Keep it" and "Clear"); Clear
 * archives the draft (DELETE /api/drafts/{id}, L-DRAFT.autosave/8) and goes to Home. Against a mocked A-API;
 * synthetic words only.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Draft } from "@/lib/contracts";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace, refresh: vi.fn() }),
  usePathname: () => "/share",
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: unknown }) =>
    createElement("a", { href, ...rest }, children as never),
}));

const { Compose } = await import("@/app/share/compose");
const { READINESS } = await import("@/components/compose/draft-panel");
const { Dock } = await import("@/components/shell/phone");

const DRAFT = "283c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5b";
const CHECK = `/share/${DRAFT}/check`;
const WORDS = "Visitors wait at reception because no meeting room shows as free.";
const SHORT = "Rooms show busy.";
const MORE = "It happens every morning.";
const ASK = "Clear this draft? You won’t be able to open it again.";
/** The server's own words for a refusal (server/drafts.ts DRAFT_MESSAGES). */
const FAILED = "We couldn't find that draft.";

function draft(over: Partial<Draft> = {}): Draft {
  const text = over.char_count !== undefined && over.char_count < 30 ? SHORT : WORDS;
  return {
    id: DRAFT,
    owner_id: "u-1",
    channel: "web",
    messages: [
      {
        id: "m-1",
        text,
        at: "2026-12-06T06:00:00.000Z",
        at_label: "Today, 11:30 am",
        device: "laptop",
        via: "typed",
        files: [],
        spans: [],
      },
    ],
    parts: {
      title: { state: "filled", value: "Visitors wait at reception because no meeting room shows as free" },
      summary: { state: "filled", value: WORDS },
      often: { state: "filled", value: "Every morning" },
      who: { state: "filled", value: ["KFin teams"] },
      value: { state: "filled", value: ["saves_time"] },
      area: { state: "filled", value: "Operations" },
      similar: { state: "filled", value: [] },
    },
    hidden: [],
    sorting: {} as Draft["sorting"],
    files: [],
    step: "tell",
    saved_at: "2026-12-06T06:00:00.000Z",
    saved_on: { device: "laptop", this_device: true },
    saved_labels: null,
    ready: true,
    min_chars: 30,
    char_count: WORDS.length,
    receipt: [],
    suggestions: [],
    run: { id: "r-1", state: "done" },
    ...over,
  };
}

type Sent = { method: string; url: string };
let sent: Sent[];
let phone: boolean;
const widthWatchers = new Set<() => void>();
let current: Draft;
/** What DELETE /api/drafts/{id} answers: a status (204 archived) with an error body, or no network at all. */
let archiveAnswer: { status: number; body?: unknown } | "offline";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  push.mockClear();
  replace.mockClear();
  sent = [];
  phone = false;
  widthWatchers.clear();
  current = draft();
  archiveAnswer = { status: 204 };
  const mem = new Map<string, string>();
  const store = {
    getItem: (k: string) => mem.get(k) ?? null,
    setItem: (k: string, v: string) => void mem.set(k, String(v)),
    removeItem: (k: string) => void mem.delete(k),
    clear: () => mem.clear(),
    get length() {
      return mem.size;
    },
    key: (i: number) => [...mem.keys()][i] ?? null,
  };
  vi.stubGlobal("localStorage", store);
  Object.defineProperty(window, "localStorage", { value: store, configurable: true });
  Object.defineProperty(navigator, "onLine", { get: () => true, configurable: true });
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      media: query,
      get matches() {
        return query.includes("max-width") ? phone : false;
      },
      addEventListener: (_: string, fn: () => void) => widthWatchers.add(fn),
      removeEventListener: (_: string, fn: () => void) => widthWatchers.delete(fn),
    })),
  );
  vi.stubGlobal(
    "EventSource",
    class {
      readyState = 1;
      addEventListener() {}
      close() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      const url = String(input);
      sent.push({ method, url });
      if (method === "DELETE" && url === `/api/drafts/${DRAFT}`) {
        if (archiveAnswer === "offline") throw new TypeError("Failed to fetch");
        const { status, body } = archiveAnswer;
        return status === 204
          ? new Response(null, { status })
          : new Response(JSON.stringify(body ?? {}), { status });
      }
      if (method === "GET" && url.startsWith(`/api/drafts/${DRAFT}`))
        return new Response(JSON.stringify(current), { status: 200 });
      if (method === "POST" && url === "/api/drafts")
        return new Response(JSON.stringify({ draft: current, run_id: null }), { status: 201 });
      return new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 });
    }),
  );
});

let host: HTMLDivElement;
let root: Root;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  document.documentElement.removeAttribute("data-dock");
  document.documentElement.style.removeProperty("--dock-h");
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

/** The window crosses the phone's width, as a resize does. */
async function crossTo(isPhone: boolean) {
  phone = isPhone;
  await act(async () => {
    for (const fn of [...widthWatchers]) fn();
    await vi.advanceTimersByTimeAsync(0);
  });
}

const named = (name: string, within: ParentNode = host) =>
  [...within.querySelectorAll<HTMLElement>("button, a")].filter(
    (b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim() === name,
  );
const moves = () => named("Move to Review");
const bar = () => host.querySelector<HTMLElement>(".dock.cbar");
const box = () => host.querySelector("textarea") as HTMLTextAreaElement;
const ask = () => host.querySelector<HTMLElement>(".cbar-ask");

function type(el: HTMLTextAreaElement, value: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

function modEnter(el: HTMLElement) {
  act(() => {
    el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true }));
  });
}

/** "Clear" in the bar before it asks: the text button with no fill. */
function clearButton(): HTMLButtonElement {
  const found = named("Clear", bar()!);
  expect(found).toHaveLength(1);
  return found[0] as HTMLButtonElement;
}

async function press(el: HTMLElement) {
  await act(async () => {
    el.click();
    await vi.advanceTimersByTimeAsync(0);
  });
}

// ── S-04: the first telling has no Move to Review ─────────────────────────────────────────────────────────────

describe("V-ACC S-04, DEC-166 (BLD-C283): the first telling has no Move to Review", () => {
  it("desktop, the empty box: no Move to Review anywhere, no bar, and Start my draft is the way on", async () => {
    await mount({ draftId: null });
    expect(moves()).toHaveLength(0);
    expect(bar()).toBeNull();
    expect(host.querySelector(".canvas .cvf")).toBeNull(); // the panel beside the box has no footer button
    type(box(), WORDS);
    expect(named("Start my draft")).toHaveLength(1);
  });

  it("desktop, the draft made on the pause and ready: still none, and Ctrl+Enter stays on S-04", async () => {
    await mount({ draftId: null });
    type(box(), WORDS);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(sent.filter((s) => s.method === "POST" && s.url === "/api/drafts")).toHaveLength(1);
    expect(moves()).toHaveLength(0);
    modEnter(box());
    expect(push).not.toHaveBeenCalledWith(CHECK);
    expect(replace).not.toHaveBeenCalledWith(CHECK);
  });

  it("desktop, Capture first: the tool row has the “+” and no Move to Review", async () => {
    await mount({ draftId: null, captureFirst: true });
    expect(host.querySelector(".cmove")).toBeNull();
    expect(moves()).toHaveLength(0);
  });

  it("phone: no Move to Review and no dock at all", async () => {
    phone = true;
    await mount({ draftId: null });
    expect(moves()).toHaveLength(0);
    expect(host.querySelector(".dock")).toBeNull();
  });
});

// ── S-04B: the bar at the foot ───────────────────────────────────────────────────────────────────────────────

describe.each([
  ["a desktop", false, false],
  ["a desktop in Capture first", false, true],
  ["a phone", true, false],
])("V-ACC S-04B on %s, DEC-166 (BLD-C283): Clear | Move to Review in the bar", (_where, isPhone, capture) => {
  beforeEach(() => {
    phone = isPhone;
  });

  it("one Move to Review in the DOM, in the bar, after Clear; ready, it is the link on to Check it", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    expect(bar()).not.toBeNull();
    expect(moves()).toHaveLength(1);
    const move = moves()[0]!;
    expect(bar()!.contains(move)).toBe(true);
    expect(move.tagName).toBe("A");
    expect(move.getAttribute("href")).toBe(CHECK);
    const clear = clearButton();
    expect(clear.tagName).toBe("BUTTON");
    expect(clear.getAttribute("type")).toBe("button");
    expect(clear.classList.contains("tb")).toBe(true); // a text button: no fill, no colour
    expect(clear.compareDocumentPosition(move) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // Neither the panel's footer nor Capture first's tool row holds one any more.
    expect(host.querySelector(".cvf")).toBeNull();
    expect(host.querySelector(".cmove")).toBeNull();
  });

  it("the readiness line sits beside it on a desktop, tied to it; the phone's bar has the button alone", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    const move = moves()[0]!;
    const line = bar()!.querySelector<HTMLElement>(".cbar-l");
    if (isPhone) {
      expect(line).toBeNull();
      return;
    }
    expect(line?.textContent).toBe(READINESS.ready);
    expect(move.getAttribute("aria-describedby")).toBe(line!.id);
    // One "Looks right? …" line on the whole page.
    expect(host.textContent!.split(READINESS.ready)).toHaveLength(2);
  });

  it("not ready yet: Move to Review is off in the bar, and pressing it puts the cursor in the box", async () => {
    current = draft({ char_count: SHORT.length });
    await mount({ draftId: DRAFT, captureFirst: capture });
    const move = moves()[0]!;
    expect(move.tagName).toBe("BUTTON");
    expect(move.getAttribute("aria-disabled")).toBe("true");
    await press(move);
    expect(document.activeElement).toBe(box());
  });

  it("Ctrl+Enter in the box still goes on to Check it once ready", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    modEnter(box());
    expect([...push.mock.calls, ...replace.mock.calls].map((c) => c[0])).toContain(CHECK);
  });

  it("Clear asks first, in place: the question, Keep it with the focus, Clear; nothing is sent yet", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    await press(clearButton());
    const group = ask();
    expect(group).not.toBeNull();
    expect(bar()!.contains(group)).toBe(true);
    expect(group!.getAttribute("role")).toBe("group");
    const question = group!.querySelector<HTMLElement>(".cbar-q");
    expect(question?.textContent).toBe(ASK);
    expect(group!.getAttribute("aria-labelledby")).toBe(question!.id);
    const keep = named("Keep it", group!);
    expect(keep).toHaveLength(1);
    expect(document.activeElement).toBe(keep[0]);
    expect(keep[0]!.getAttribute("aria-describedby")).toBe(question!.id);
    expect(named("Clear", group!)).toHaveLength(1);
    expect(moves()).toHaveLength(0); // one decision at a time
    expect(sent.filter((s) => s.method === "DELETE")).toHaveLength(0);
  });

  it("Keep it puts the bar back, with the focus on Clear, and keeps the draft", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    await press(clearButton());
    await press(named("Keep it", ask()!)[0]!);
    expect(ask()).toBeNull();
    expect(document.activeElement).toBe(clearButton());
    expect(moves()).toHaveLength(1);
    expect(sent.filter((s) => s.method === "DELETE")).toHaveLength(0);
  });

  it("Escape keeps the draft too, with the focus back on Clear", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    await press(clearButton());
    act(() => {
      document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(ask()).toBeNull();
    expect(document.activeElement).toBe(clearButton());
    expect(sent.filter((s) => s.method === "DELETE")).toHaveLength(0);
  });

  it("Clear archives the draft once (DELETE /api/drafts/{id}), forgets what waits on this device, and goes Home", async () => {
    await mount({ draftId: DRAFT, captureFirst: capture });
    // A message kept on this device for the draft, from an earlier visit offline (L-DRAFT.autosave/7).
    localStorage.setItem(
      `1pc.outbox.${DRAFT}`,
      JSON.stringify([{ clientId: "c-1", text: MORE, via: "typed", at: "2026-12-06T06:01:00.000Z" }]),
    );
    await press(clearButton());
    await press(named("Clear", ask()!)[0]!);
    const deletes = sent.filter((s) => s.method === "DELETE");
    expect(deletes).toEqual([{ method: "DELETE", url: `/api/drafts/${DRAFT}` }]);
    expect(replace).toHaveBeenCalledWith("/");
    expect(push).not.toHaveBeenCalledWith(CHECK);
    const left = [...Array(localStorage.length)].map((_, i) => localStorage.key(i) ?? "");
    expect(left.filter((k) => k.includes(DRAFT))).toEqual([]);
  });

  it("the server refuses: the question stays with the server's words as an alert, and the page stays", async () => {
    archiveAnswer = { status: 404, body: { error: { code: "not_found", message: FAILED } } };
    await mount({ draftId: DRAFT, captureFirst: capture });
    await press(clearButton());
    await press(named("Clear", ask()!)[0]!);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000); // past any retry
    });
    expect(ask()).not.toBeNull();
    const alert = ask()!.querySelector('[role="alert"]');
    expect(alert?.textContent).toBe(FAILED);
    expect(replace).not.toHaveBeenCalledWith("/");
    expect(push).not.toHaveBeenCalledWith("/");
    expect(named("Clear", ask()!)[0]!.getAttribute("aria-busy")).not.toBe("true");
  });

  it("offline: nothing is archived, the task bar says so, and the page stays", async () => {
    archiveAnswer = "offline";
    await mount({ draftId: DRAFT, captureFirst: capture });
    await press(clearButton());
    await press(named("Clear", ask()!)[0]!);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(host.textContent).toContain("Unsaved, you’re offline");
    expect(replace).not.toHaveBeenCalledWith("/");
    expect(ask()).not.toBeNull();
  });
});

describe("V-ACC S-04B, DEC-166 (BLD-C283): the bar across the phone's width", () => {
  it("words typed in the box stay as the window crosses to a phone and back; the bar holds Clear and Move to Review", async () => {
    await mount({ draftId: DRAFT });
    type(box(), MORE);
    await crossTo(true);
    expect(box().value).toBe(MORE);
    expect(clearButton()).toBeTruthy();
    expect(moves()).toHaveLength(1);
    expect(bar()!.contains(moves()[0]!)).toBe(true);
    await crossTo(false);
    expect(box().value).toBe(MORE);
    expect(moves()).toHaveLength(1);
    expect(bar()!.querySelector(".cbar-l")?.textContent).toBe(READINESS.ready);
  });

  it("the question stays open across the width, and Keep it still works", async () => {
    await mount({ draftId: DRAFT });
    await press(clearButton());
    await crossTo(true);
    expect(ask()?.querySelector(".cbar-q")?.textContent).toBe(ASK);
    await press(named("Keep it", ask()!)[0]!);
    expect(ask()).toBeNull();
    expect(moves()).toHaveLength(1);
  });
});

// ── C-PHONE-TABS.dock with `fixed`: the desk bar is in the shell's slot and measures itself ────────────────────

describe("C-PHONE-TABS.dock `fixed` (BLD-C283, DEC-166, lane D's review)", () => {
  function shellWith(dock: ReturnType<typeof createElement>) {
    host = document.createElement("div");
    host.innerHTML = '<main id="main"><div class="page"></div><div class="dock-root"></div></main>';
    document.body.appendChild(host);
    root = createRoot(host.querySelector(".page")!);
    act(() => root.render(dock));
  }

  it("on a desk with `fixed`: rendered in the shell's slot, last in main, and the page keeps room for it", () => {
    // Through a variable, so the test compiles before Dock has `fixed` and fails on what it does (red first)
    const fixed = { fixed: true, className: "cbar", children: createElement("button", null, "Go") };
    shellWith(createElement(Dock, fixed));
    const slot = host.querySelector("main#main > .dock-root")!;
    expect(slot.querySelector(".dock.cbar")).not.toBeNull();
    expect(host.querySelector(".page .dock")).toBeNull();
    expect(document.documentElement.hasAttribute("data-dock")).toBe(true);
    expect(document.documentElement.style.getPropertyValue("--dock-h")).toMatch(/^\d+px$/);
    act(() => root.unmount());
    expect(document.documentElement.hasAttribute("data-dock")).toBe(false);
    expect(document.documentElement.style.getPropertyValue("--dock-h")).toBe("");
  });

  it("on a desk without `fixed`: in place where the page put it, and no room kept (unchanged)", () => {
    shellWith(createElement(Dock, null, createElement("button", null, "Go")));
    expect(host.querySelector(".page .dock")).not.toBeNull();
    expect(host.querySelector("main#main > .dock-root .dock")).toBeNull();
    expect(document.documentElement.hasAttribute("data-dock")).toBe(false);
  });

  it("on a phone, with or without `fixed`: in the slot and measured, as before", () => {
    phone = true;
    shellWith(createElement(Dock, null, createElement("button", null, "Go")));
    expect(host.querySelector("main#main > .dock-root .dock")).not.toBeNull();
    expect(document.documentElement.hasAttribute("data-dock")).toBe(true);
  });
});
