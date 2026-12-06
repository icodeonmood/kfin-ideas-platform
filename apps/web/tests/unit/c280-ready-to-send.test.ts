// @vitest-environment jsdom
/**
 * S-05 part 7 on a phone (BLD-C280): "Ready to send?" stands on the same page as what it lists, so its rows and the
 * button's words follow each saved change without a reload. Found by lane D at 360 px: the row still read "Not
 * confirmed yet" after "Yes, that's right", and the button still read "Submit" with a fix added.
 *
 * The stand-in server words the list from what is saved when the question arrives (as `submit/ready.py` does) and can
 * hold a reply back, so a test sets the order the replies land in and nothing else. Synthetic words only.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SendViewResponse } from "@/lib/contracts";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: unknown }) =>
    createElement("a", { href, ...rest }, children as never),
}));

// C-SHEET-TEAMUP is lane F's and posts by itself; the page hears that a request was sent or taken back.
type TeamUp = import("@/components/teamup/teamup-sheet").TeamUpSheetOptions;
type TeamUpSent = import("@/components/teamup/teamup-sheet").TeamUpSent;
const sheet = vi.hoisted(() => ({ options: null as unknown }));
vi.mock("@/components/teamup/teamup-sheet", async (actual) => ({
  ...(await actual<typeof import("@/components/teamup/teamup-sheet")>()),
  useTeamUpSheet: (options: unknown) => {
    sheet.options = options;
    return { open: vi.fn(), close: vi.fn(), isOpen: false, sheet: null };
  },
}));

const { CheckIt } = await import("@/app/share/[id]/check/check-it");

const DRAFT = "5d0c9a1e-7b2f-4c3d-8e9f-a1b2c3d4e5f6";
const TITLE = "Kamal Verma waits a week for his bank mandate";
const HIDDEN_TITLE = "K••••• waits a week for his bank mandate";
const HOW = "Show the new mandate on the same day.";
const ME = { id: "u-1", name: "Kavya Menon", first_name: "Kavya", initials: "KM" };
const AT = "2026-12-05T05:00:00.000Z";

interface Saved {
  title: string;
  confirmed: boolean;
  fix: string | null;
  helpers: string[];
  files: { id: string; state: string }[];
  merge: boolean;
  shown: boolean;
}

let saved: Saved;
/** How often the list was asked for, and the replies held back, each with what it took when its question arrived. */
let asks: number;
let hold: boolean;
let held: (() => void)[];
/** The answer instead of the list: a status the server or the network gives while this is set. */
let fails: number | null;
let online: boolean;
let isPhone: boolean;
let widthChanged: () => void;

function list(): SendViewResponse {
  const row = (key: string, label: string, value: string, ok: boolean, n: number) => ({
    key,
    label,
    value,
    ok,
    step: `check:${n}`,
  });
  const files = saved.files.filter((f) => f.state !== "infected").length;
  return {
    id: DRAFT,
    rows: [
      row("title", "Title", saved.title, true, 1),
      row(
        "sorting",
        "Sorting",
        saved.confirmed ? "A problem to fix, Operations" : "Not confirmed yet",
        saved.confirmed,
        2,
      ),
      row(
        "similar",
        "Similar ideas",
        saved.merge ? "Waiting on Ravi to merge" : "Nobody has raised this yet",
        !saved.merge,
        3,
      ),
      row("proof", "Proof", files ? `${files} file${files === 1 ? "" : "s"}` : "None added", true, 4),
      row("fix", "Your fix", saved.fix ?? "None added", true, 5),
      row("helpers", "Who would help", saved.helpers.join(", ") || "Not said", true, 6),
    ],
    declaration: { version: "2026-11-17", text: "By submitting, you confirm it’s your own work." },
    button: saved.fix ? "Submit with my fix" : "Submit",
    ready: saved.confirmed,
    problems: [],
  } as unknown as SendViewResponse;
}

const detail = () => ({
  id: "h-1",
  kind: "name",
  masked: "Name K•••••",
  value: "Kamal Verma",
  state: saved.shown ? "shown" : "hidden",
  ...(saved.shown ? { reason: "made_up_example" } : {}),
});

const file = (f: Saved["files"][number]) => ({
  id: f.id,
  kind: "file",
  name: `${f.id}.pdf`,
  type: "application/pdf",
  size: 2048,
  state: f.state,
  added_by: ME,
  added_at: AT,
});

const draft = () => ({
  id: DRAFT,
  owner_id: ME.id,
  channel: "web",
  messages: [],
  parts: {
    title: { state: "filled", value: saved.title },
    summary: { state: "filled", value: "A new mandate takes a week to show." },
    often: { state: "filled", value: "About 20 times a week" },
    who: { state: "filled", value: [] },
    value: { state: "filled", value: [] },
    area: { state: "filled", value: "Operations" },
    similar: { state: "filled", value: [] },
  },
  hidden: [detail()],
  sorting: {},
  files: saved.files.map(file),
  fix: saved.fix ? { how: saved.fix, included: true, ready_count: 1 } : null,
  helpers: { picks: saved.helpers },
  step: "check:1",
  saved_at: AT,
  saved_on: { device: "phone", this_device: true },
  ready: true,
  min_chars: 30,
  char_count: 80,
});

const sorting = () => {
  const of = (value: unknown) => ({
    value,
    source: saved.confirmed ? "person" : "suggested",
    why: null,
    why_line: null,
  });
  return {
    affects: of(["Investors"]),
    kind: of("problem"),
    area: of("Operations"),
    brings: of(["saves_time"]),
    confirmed: saved.confirmed,
    complete: true,
    confirmed_at: saved.confirmed ? AT : null,
    rail: saved.confirmed ? "Confirmed by you" : "Suggested, not confirmed yet",
    summary: saved.confirmed ? "A problem to fix, Operations" : "Not confirmed yet",
    note: null,
    problem: null,
  };
};

const fixReply = () => ({
  fix: { how: saved.fix, included: true, ready_count: 1 },
  part: { rail: "Added", line: "Included, 1 of 5 ready", fix_line: saved.fix, size_line: null },
  readiness: { count: 1 },
});

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  saved = {
    title: TITLE,
    confirmed: false,
    fix: null,
    helpers: [],
    files: [],
    merge: false,
    shown: true,
  };
  asks = 0;
  hold = false;
  held = [];
  fails = null;
  online = true;
  isPhone = true;
  widthChanged = () => undefined;
  const mem = new Map<string, string>();
  const store = {
    getItem: (k: string) => mem.get(k) ?? null,
    setItem: (k: string, val: string) => void mem.set(k, String(val)),
    removeItem: (k: string) => void mem.delete(k),
    clear: () => mem.clear(),
  };
  vi.stubGlobal("localStorage", store);
  Object.defineProperty(window, "localStorage", { value: store, configurable: true });
  Object.defineProperty(navigator, "onLine", { get: () => online, configurable: true });
  const media = vi.fn((query: string) => ({
    get matches() {
      return isPhone && query.includes("max-width");
    },
    addEventListener: (_: string, cb: () => void) => {
      if (query.includes("720px")) widthChanged = cb;
    },
    removeEventListener: vi.fn(),
  }));
  vi.stubGlobal("matchMedia", media);
  Object.defineProperty(window, "matchMedia", { value: media, configurable: true });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const url = String(input);
      const method = init.method ?? "GET";
      const body = typeof init.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : {};
      const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status });
      const at = (path: string) => url === `/api/drafts/${DRAFT}${path}`;
      if (at("/send")) asks += 1;
      if (!online) throw new TypeError("no connection");
      if (at("/send")) {
        const asItWas = JSON.stringify(list());
        const status = fails;
        if (hold) await new Promise<void>((go) => held.push(go));
        if (status === 0) throw new TypeError("no answer");
        if (status) return json({ error: { code: "unavailable", message: "" } }, status);
        return new Response(asItWas, { status: 200 });
      }
      if (at("")) return json(draft());
      if (at("/sorting")) {
        if (method === "PATCH") saved.confirmed = Boolean(body.confirm);
        return json(sorting());
      }
      if (at("/fix")) {
        if (method === "DELETE") {
          saved.fix = null;
          return json({ removed: true });
        }
        saved.fix = String(body.how);
        return json(fixReply());
      }
      if (at("/helpers")) {
        saved.helpers = [...((body.picks as string[]) ?? []), ...(body.text ? [String(body.text)] : [])];
        return json({ picks: saved.helpers });
      }
      if (at("/parts/title")) {
        saved.title = String(body.value);
        return json({ run_id: null, draft: draft() });
      }
      if (at("/hidden/h-1/hide")) {
        saved.shown = false;
        saved.title = HIDDEN_TITLE; // the value goes from the title too (BLD-C264)
        return json(detail());
      }
      if (at("/merge-request")) return json({ state: "none", after: null });
      if (url === `/api/ideas/${DRAFT}/similar`) return json([]);
      const asked = saved.files.find((f) => url === `/api/files/${f.id}`);
      if (asked && method === "GET") return json(file(asked));
      if (asked && method === "DELETE") {
        saved.files = saved.files.filter((f) => f !== asked);
        return json({ removed: true });
      }
      return json({ error: { code: "not_found", message: "Not here." } }, 404);
    }),
  );
});

let host: HTMLDivElement;
let root: Root;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function settle(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

async function mount() {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(createElement(CheckIt, { draftId: DRAFT, config: null }));
  });
  await settle();
}

const named = (name: string) =>
  [...document.querySelectorAll("button")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim() === name,
  );
async function press(name: string) {
  const b = named(name);
  expect(b, `the button "${name}"`).toBeTruthy();
  await act(async () => {
    b!.focus();
    b!.click();
  });
  await settle();
}
/** The row as the person reads it, and whether it has its tick. */
function row(label: string): string | undefined {
  const dt = [...document.querySelectorAll(".ck-row dt")].find((d) => d.textContent!.endsWith(label));
  return dt?.parentElement?.querySelector("dd p")?.textContent ?? undefined;
}
const ticked = (label: string) =>
  [...document.querySelectorAll(".ck-row dt")]
    .find((d) => d.textContent!.endsWith(label))
    ?.querySelector(".ck-mark")
    ?.classList.contains("ok");
/** Submit's words as they are read: "Sending…" waits hidden in the same button (C-BUTTON.states/5). */
function submitWords(): string {
  const b = document.querySelector(".ck-send .ck-foot button:last-child")!.cloneNode(true) as HTMLElement;
  for (const hidden of b.querySelectorAll('[aria-hidden="true"]')) hidden.remove();
  return b.textContent!.trim();
}
const rows = () => document.querySelectorAll(".ck-row").length;
function type(box: HTMLInputElement | HTMLTextAreaElement, words: string) {
  const proto = box instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
  act(() => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value")!.set!.call(box, words);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function addFix() {
  await press("Add your fix");
  type(document.querySelector('[role="dialog"] textarea') as HTMLTextAreaElement, HOW);
  await press("Add my fix");
}
async function release(which: number) {
  await act(async () => held.splice(which, 1)[0]!());
  await settle();
}

describe("BLD-C280 S-05 part 7 on a phone: the last look follows each saved change", () => {
  it("reads the list once when the page opens", async () => {
    await mount();
    expect(row("Sorting")).toBe("Not confirmed yet");
    expect(submitWords()).toBe("Submit");
    await settle(60_000);
    expect(asks).toBe(1);
  });

  it("after the sorting is confirmed, its row has the tick and the server's words", async () => {
    await mount();
    expect(ticked("Sorting")).toBe(false);
    await press("Yes, that’s right");
    expect(row("Sorting")).toBe("A problem to fix, Operations");
    expect(ticked("Sorting")).toBe(true);
  });

  it("after a fix is added and removed, its row and the button's words are right", async () => {
    await mount();
    await addFix();
    expect(row("Your fix")).toBe(HOW);
    expect(submitWords()).toBe("Submit with my fix");
    await press("Remove your fix");
    expect(row("Your fix")).toBe("None added");
    expect(submitWords()).toBe("Submit");
  });

  it("after “Hide it”, the title row no longer reads the name", async () => {
    await mount();
    expect(row("Title")).toBe(TITLE);
    await press("Hide it");
    expect(row("Title")).toBe(HIDDEN_TITLE);
  });

  it("after a merge request is sent, and taken back, in the sheet that posts by itself", async () => {
    await mount();
    saved.merge = true;
    await act(async () => (sheet.options as TeamUp).onSent?.({ kind: "merge" } as unknown as TeamUpSent));
    await settle();
    expect(row("Similar ideas")).toBe("Waiting on Ravi to merge");
    saved.merge = false;
    await act(async () => (sheet.options as TeamUp).onWithdrawn?.(undefined as never));
    await settle();
    expect(row("Similar ideas")).toBe("Nobody has raised this yet");
  });

  it("after a file is removed, and after a file's check ends on the server", async () => {
    saved.files = [
      { id: "f-1", state: "checked" },
      { id: "f-2", state: "checking" },
    ];
    await mount();
    expect(row("Proof")).toBe("2 files");
    saved.files[1]!.state = "infected"; // no longer counted: nothing on the page was pressed
    await settle(2_000);
    await settle();
    expect(row("Proof")).toBe("1 file");
    await press("Remove f-1.pdf");
    expect(row("Proof")).toBe("None added");
  });

  it("an older reply that lands late never replaces a newer one", async () => {
    await mount();
    hold = true;
    await press("Yes, that’s right"); // its list is out, taken before the fix
    await addFix();
    expect(held.length).toBe(2);
    await release(1);
    expect(row("Your fix")).toBe(HOW);
    await release(0);
    expect(row("Your fix")).toBe(HOW);
    expect(submitWords()).toBe("Submit with my fix");
    expect(row("Sorting")).toBe("A problem to fix, Operations");
  });

  it("a first reply that lands after a change is followed by the right one", async () => {
    hold = true;
    await mount();
    expect(rows()).toBe(0);
    await press("Yes, that’s right");
    await release(0);
    await release(0);
    expect(row("Sorting")).toBe("A problem to fix, Operations");
  });

  it("keeps the old list, what is being typed and the cursor while it reads again", async () => {
    await mount();
    await press("Change title");
    const box = document.querySelector<HTMLInputElement>(".ck-ph input.fld, .ck-ph textarea.fld")!;
    type(box, "A new title, half typ");
    hold = true;
    await press("Yes, that’s right");
    act(() => box.focus());
    expect(rows()).toBe(6);
    expect(row("Sorting")).toBe("Not confirmed yet");
    await release(0);
    expect(row("Sorting")).toBe("A problem to fix, Operations");
    expect(box.isConnected).toBe(true);
    expect(box.value).toBe("A new title, half typ");
    expect(document.activeElement).toBe(box);
  });

  it("a read that fails keeps the list and asks again, a few times at most", async () => {
    await mount();
    fails = 503;
    await press("Yes, that’s right");
    expect(rows()).toBe(6);
    expect(row("Sorting")).toBe("Not confirmed yet");
    fails = null;
    await settle(5_000);
    expect(row("Sorting")).toBe("A problem to fix, Operations");
    const before = asks;
    fails = 0;
    await addFix();
    await settle(10 * 60_000);
    expect(asks - before).toBe(5);
    expect(rows()).toBe(6);
  });

  it("a refusal is not asked again", async () => {
    await mount();
    fails = 409; // the idea was sent from another device
    await press("Yes, that’s right");
    await settle(10 * 60_000);
    expect(asks).toBe(2);
    expect(rows()).toBe(6);
  });

  it("asks when the connection is back, if a change was saved and its list never came", async () => {
    await mount();
    hold = true;
    fails = 0;
    await press("Yes, that’s right");
    online = false;
    await act(async () => void window.dispatchEvent(new Event("offline")));
    hold = false;
    await release(0);
    const before = asks;
    await settle(10 * 60_000);
    expect(asks).toBe(before);
    fails = null;
    online = true;
    await act(async () => void window.dispatchEvent(new Event("online")));
    await settle();
    expect(row("Sorting")).toBe("A problem to fix, Operations");
  });

  it("on a desk nothing is asked before the last part opens; made narrow, the page has the right list", async () => {
    isPhone = false;
    await mount();
    const openPart = async (n: number) => {
      await act(async () => document.querySelectorAll<HTMLButtonElement>(".ck-rb")[n - 1]!.click());
      await settle();
    };
    await openPart(2);
    await press("Confirm sorting");
    expect(asks).toBe(0);
    await openPart(7);
    expect(asks).toBe(1);
    await openPart(5);
    await addFix();
    expect(asks).toBe(1);
    isPhone = true;
    await act(async () => widthChanged());
    await settle();
    expect(asks).toBe(2);
    expect(row("Your fix")).toBe(HOW);
  });
});
