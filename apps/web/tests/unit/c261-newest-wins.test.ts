// @vitest-environment jsdom
/**
 * S-04B, L-DRAFT.parts/10 (BLD-C261, step 2 of the design note `c261-design-note.md` v3): the newest draft always wins
 * on Tell it. Red first: these say what the person must see once every draft reply and every stream event carries the
 * server's number (`as_of`, proved in step 1), and fail on main for the reason the note gives for each case.
 *
 * The stand-in server counts every change it makes, as the worker's number does, and answers with the draft as it was
 * when the request arrived and that count. A test holds a reply back and sends stream events itself, so it sets the
 * order things land in and nothing else. Synthetic words only.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Draft, HiddenDetail } from "@/lib/contracts";
import { freshSent, nextEvents, type LivePartView, type LiveRunView } from "@/lib/draft-stream";
import type { InterviewPlace } from "@/lib/flags";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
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

// C-SHEET-TEAMUP is lane F's; the screen reads the draft again when it says a request was sent.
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

const { Compose } = await import("@/app/share/compose");
const { landedLine } = await import("@/components/compose/draft-panel");
const { fromDraft } = await import("@/lib/compose/live");

const DRAFT = "6f1c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5b";
const WORDS =
  "Investors who change their bank mandate at the branch wait a week before the new mandate shows.";
const ANSWER = "About 20 times a week at one branch";
const MORE = "The branch has to call the bank to check each one.";
const EDITED = "Investors who change their bank mandate at any branch wait a week before it shows.";
const TITLE = "Bank mandate changes take a week to show";
const SUMMARY = "A new mandate takes a week to show.";
const MINE = "Mandates wait a week at the branch";
const SENT = {
  kind: "teamup",
  id: "t-1",
  ideaId: "IDEA-2026-001412",
  note: "",
  brought: [],
} as unknown as TeamUpSent;
const STARTED: InterviewPlace = { started: true, done: {}, ended: null };
const FOLIO: HiddenDetail = { id: "h-1", kind: "folio", masked: "Folio ••••89", state: "hidden" };
const NAME: HiddenDetail = { id: "h-2", kind: "name", masked: "Name ••••ma", state: "hidden" };

type Key = keyof Draft["parts"];
type Kind = "read" | "answer" | "message" | "edit" | "part" | "hide";

function message(id: string, text: string): Draft["messages"][number] {
  return {
    id,
    text,
    at: "2026-12-06T05:00:00.000Z",
    at_label: "Just now",
    device: "laptop",
    via: "typed",
    files: [],
    spans: [],
  };
}

const filled: Draft["parts"] = {
  title: { state: "filled", value: TITLE },
  summary: { state: "filled", value: SUMMARY },
  often: { state: "filled", value: "About 40 times a week" },
  who: { state: "filled", value: ["Investors"] },
  value: { state: "filled", value: ["saves_time"] },
  area: { state: "filled", value: "Investor service" },
  similar: { state: "filled", value: [] },
};

/** The first telling, while its run builds the title and the summary. */
function building(): Draft {
  return {
    id: DRAFT,
    owner_id: "u-1",
    channel: "web",
    messages: [message("m-1", WORDS)],
    parts: { ...filled, title: { state: "updating", value: "" }, summary: { state: "updating", value: "" } },
    hidden: [],
    sorting: {} as Draft["sorting"],
    files: [],
    step: "tell",
    saved_at: new Date().toISOString(),
    saved_on: { device: "laptop", this_device: true },
    saved_labels: null,
    ready: false,
    min_chars: 30,
    char_count: WORDS.length,
    receipt: [],
    suggestions: [],
    run: { id: "r-1", state: "running" },
  };
}

/** The first telling, built. */
function built(extra: Partial<Draft> = {}): Draft {
  return { ...building(), parts: filled, ready: true, run: { id: "r-1", state: "done" }, ...extra };
}

class FakeStream {
  static all: FakeStream[] = [];
  readyState = 1;
  private on = new Map<string, ((e: Event) => void)[]>();
  constructor(readonly url: string) {
    FakeStream.all.push(this);
  }
  addEventListener(type: string, fn: (e: Event) => void) {
    this.on.set(type, [...(this.on.get(type) ?? []), fn]);
  }
  close() {
    this.readyState = 2;
  }
  /** One event, with the server's number on its `id:` line as the browser hands it over (`lastEventId`). */
  emit(type: string, data: unknown, id: number) {
    for (const fn of this.on.get(type) ?? [])
      fn(new MessageEvent(type, { data: JSON.stringify(data), lastEventId: String(id) }) as Event);
  }
}

/** The server: the draft, its number, and what a message or an edit builds. */
let server: { draft: Draft; n: number; place: InterviewPlace; runs: number; plan: Key[] };
let readsFail: boolean;
/** Replies of these kinds wait in `held`, each with the draft and the number it already took. */
let holding: Set<Kind>;
let held: { kind: Kind; go: () => void }[];
/** The next message is kept and its build starts, but its reply never arrives; the client sends it again. */
let loseNextReply: boolean;
/** What "Hide it" or "Show it" changes on the draft besides the detail itself (BLD-C264). */
let onHide: (how: string) => void;
const kept = new Set<string>();

/** Every change the server makes counts once, as a committed transaction does. */
function change(next: Partial<Draft>) {
  server.draft = { ...server.draft, ...next };
  server.n += 1;
}
const now = () => ({ ...server.draft, as_of: server.n });

async function answer(kind: Kind, body: unknown, status = 200) {
  const asItWas = JSON.stringify(body);
  if (holding.has(kind)) await new Promise<void>((go) => held.push({ kind, go }));
  return new Response(asItWas, { status });
}

/** A run starts: the parts in `server.plan` that the person has not pinned are built again. */
function startRun(): string {
  server.runs += 1;
  const id = `r-${server.runs}`;
  const parts = { ...server.draft.parts };
  for (const k of server.plan) {
    if (parts[k].state === "pinned") continue;
    parts[k] = { ...parts[k], state: "updating" } as never;
    if (k === "title" && parts.summary.state !== "pinned")
      parts.summary = { ...parts.summary, state: "updating" };
  }
  change({ parts, ready: false, run: { id, state: "running" } });
  return id;
}

function tell(words: string) {
  const messages = [...server.draft.messages, message(`m-${server.draft.messages.length + 1}`, words)];
  change({ messages, char_count: server.draft.char_count + words.length });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  FakeStream.all = [];
  server = { draft: building(), n: 500, place: STARTED, runs: 1, plan: ["title"] };
  readsFail = false;
  loseNextReply = false;
  kept.clear();
  holding = new Set();
  held = [];
  const mem = new Map<string, string>();
  const store = {
    getItem: (k: string) => mem.get(k) ?? null,
    setItem: (k: string, val: string) => void mem.set(k, String(val)),
    removeItem: (k: string) => void mem.delete(k),
    clear: () => mem.clear(),
  };
  vi.stubGlobal("localStorage", store);
  Object.defineProperty(window, "localStorage", { value: store, configurable: true });
  Object.defineProperty(navigator, "onLine", { get: () => true, configurable: true });
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  );
  vi.stubGlobal("EventSource", FakeStream);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const url = String(input);
      const method = init.method ?? "GET";
      const body = typeof init.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : {};
      const base = `/api/drafts/${DRAFT}`;
      if (method === "GET" && url.startsWith(base) && !url.slice(base.length).startsWith("/")) {
        if (readsFail)
          return new Response(JSON.stringify({ error: { code: "internal", message: "Try again." } }), {
            status: 500,
          });
        return answer("read", now());
      }
      if (method === "POST" && url === `${base}/interview` && body.action === "answer") {
        tell(String(body.text));
        server.place = { started: true, done: { [String(body.question)]: "answered" }, ended: null };
        return answer("answer", { interview: server.place, run_id: null, draft: now() });
      }
      if (method === "POST" && url === `${base}/messages`) {
        const key = String(body.client_id);
        if (kept.has(key))
          return answer("message", { run_id: null, draft: now(), message: server.draft.messages.at(-1) });
        kept.add(key);
        tell(String(body.text));
        const run = startRun();
        if (loseNextReply) {
          loseNextReply = false;
          throw new TypeError("Failed to fetch");
        }
        return answer("message", { run_id: run, draft: now(), message: server.draft.messages.at(-1) });
      }
      const edited = url.match(/\/messages\/([^/]+)$/);
      if (method === "PATCH" && edited) {
        const messages = server.draft.messages.map((m) =>
          m.id === edited[1] ? { ...m, text: String(body.text) } : m,
        );
        change({ messages });
        const run = startRun();
        return answer("edit", {
          run_id: run,
          draft: now(),
          message: messages.find((m) => m.id === edited[1]),
        });
      }
      const part = url.match(/\/parts\/(\w+)$/);
      if (method === "PATCH" && part) {
        const key = part[1] as Key;
        change({
          parts: { ...server.draft.parts, [key]: { state: "pinned", value: body.value } } as Draft["parts"],
        });
        return answer("part", { run_id: null, draft: now() });
      }
      const hid = url.match(/\/hidden\/([^/]+)\/(show|hide)$/);
      if (method === "POST" && hid) {
        const state = hid[2] === "show" ? ("shown" as const) : ("hidden" as const);
        const hidden = server.draft.hidden.map((d) => (d.id === hid[1] ? { ...d, state } : d));
        change({ hidden });
        onHide(hid[2]!);
        return answer("hide", { ...hidden.find((d) => d.id === hid[1])!, as_of: server.n });
      }
      return new Response(JSON.stringify({ error: { code: "not_found", message: "Not here." } }), {
        status: 404,
      });
    }),
  );
  onHide = () => undefined;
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

async function mount(interview = false) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(
      createElement(Compose, {
        firstName: "Kavya",
        draftId: DRAFT,
        flags: interview ? { interview: true, voiceFirst: null } : null,
        interviewPlace: interview ? STARTED : null,
        captureFirst: false,
      }),
    );
  });
  await settle();
}

const hold = (...kinds: Kind[]) => kinds.forEach((k) => holding.add(k));

/** The held replies land now, oldest first. */
async function release() {
  holding.clear();
  await act(async () => {
    for (const h of held.splice(0)) h.go();
  });
  await settle();
}

/** Only the held replies of this kind land now, oldest first; the others stay held. */
async function releaseOnly(kind: Kind) {
  holding.delete(kind);
  const landing = held.filter((h) => h.kind === kind);
  held = held.filter((h) => h.kind !== kind);
  await act(async () => {
    for (const h of landing) h.go();
  });
  await settle();
}

/** The stream this screen follows for `run`, if it opened one. */
const streamOf = (run: string) => FakeStream.all.findLast((s) => s.url.includes(`run=${run}`));

async function emit(run: string, type: string, data: unknown, id = server.n) {
  const s = streamOf(run);
  expect(s, `a stream for ${run}`).toBeTruthy();
  await act(async () => s!.emit(type, data, id));
  await settle();
}

/** The stream's events for a part that has landed on the server: its value now, and the server's number now. */
function partEvent(key: Key) {
  const p = server.draft.parts;
  const value = key === "title" ? { title: p.title.value, summary: p.summary.value } : p[key].value;
  return { key, state: "filled", value, took_ms: 900 };
}

/** The worker lands a part of `run`. */
function land(key: Key, value: unknown) {
  const parts = { ...server.draft.parts, [key]: { state: "filled", value } } as Draft["parts"];
  if (key === "title") {
    const v = value as { title: string; summary: string };
    parts.title = { state: "filled", value: v.title };
    parts.summary = { state: "filled", value: v.summary };
  }
  change({ parts });
}

/** The run ends on the server, and its stream says so. */
async function done(run: string) {
  change({ ready: true, run: { id: run, state: "done" } });
  await emit(run, "receipt", { lines: [], suggestions: [] });
  await emit(run, "done", { ready: true });
}

const text = () => host.textContent ?? "";
const canMove = () =>
  [...host.querySelectorAll("a, button")].some(
    (b) => b.tagName === "A" && (b.textContent ?? "").includes("Move to Review"),
  );
const button = (name: string) =>
  [...host.querySelectorAll("button")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim() === name,
  );
/** One part's row in the panel, by its label. */
const row = (label: string) =>
  [...host.querySelectorAll(".row")].find((r) => r.querySelector("dt")?.textContent === label);
const rowText = (label: string) => row(label)?.querySelector("dd")?.textContent ?? "";
const grey = (label: string) => Boolean(row(label)?.querySelector(".sk"));
const titleText = () => host.querySelector(".tslot")?.textContent ?? "";
const titleGrey = () => Boolean(host.querySelector(".tslot .sk"));

function type(box: HTMLInputElement | HTMLTextAreaElement, words: string) {
  const proto = box instanceof HTMLInputElement ? HTMLInputElement.prototype : HTMLTextAreaElement.prototype;
  act(() => {
    Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(box, words);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

/** A part changed by hand in the panel: its own editor, even while another part's save is still out. */
async function changePart(label: string, value: string) {
  const slot = () => (label === "Title" ? host.querySelector(".tslot") : row(label))!;
  act(() => button(label === "Title" ? "Change the title" : `Change ${label}`)!.click());
  type(slot().querySelector(".ed input") as HTMLInputElement, value);
  const save = [...slot().querySelectorAll("button")].find((b) => (b.textContent ?? "").trim() === "Done");
  await act(async () => save!.click());
  await settle();
}

/** A message of the person's own, which starts a run. The box, not an edit that is still open. */
async function send(words: string) {
  type(host.querySelector("textarea.ta")!, words);
  await act(async () => button("Add to your draft")!.click());
  await settle();
}

/** "Edit" on the first message, then "Done": the edit starts a run. */
async function editFirst(words: string) {
  act(() => (host.querySelector(".mt-edit") as HTMLButtonElement).click());
  type(host.querySelector("#edit-m-1") as HTMLTextAreaElement, words);
  await act(async () => (host.querySelector(".edf .rdone") as HTMLButtonElement).click());
  await settle();
}

describe("S-04B BLD-C261: the newest draft wins, piece by piece (red first)", () => {
  it("case 1 (F3): two replies cross after the build has ended; the older one does not take the newer change off", async () => {
    server.draft = built();
    await mount();
    hold("part");
    await changePart("Area", "Operations"); // its reply leaves first
    holding.clear();
    await changePart("How often", "Every day");
    expect(rowText("How often")).toContain("Every day");
    await release();
    expect(rowText("How often")).toContain("Every day");
    expect(rowText("Area")).toContain("Operations");
    await settle(120_000);
    expect(rowText("How often")).toContain("Every day");
  });

  it("case 2 (F4): a part that has landed on the stream stays when a reply that left before it lands", async () => {
    server.draft = {
      ...building(),
      parts: { ...building().parts, often: { state: "updating", value: null } },
    };
    await mount();
    await emit("r-1", "run", {
      run_id: "r-1",
      parts: [
        { key: "title", mean_ms: 60_000 },
        { key: "often", mean_ms: 60_000 },
      ],
    });
    hold("part");
    await changePart("Area", "Operations"); // its reply leaves with the title still building
    land("title", { title: TITLE, summary: SUMMARY });
    await emit("r-1", "part", partEvent("title"));
    expect(titleText()).toContain(TITLE);
    await release();
    expect(titleText()).toContain(TITLE);
    expect(titleGrey()).toBe(false);
    expect(rowText("Area")).toContain("Operations");
  });

  it("case 3 (F5): after Team up, a build started on another device is followed, and Move to Review comes on when it ends", async () => {
    server.draft = built();
    await mount();
    expect(canMove()).toBe(true);
    tell(MORE); // from the phone
    startRun();
    await act(async () => (sheet.options as TeamUp).onSent!(SENT));
    await settle();
    expect(canMove()).toBe(false);
    expect(streamOf("r-2"), "the screen follows the build it shows").toBeTruthy();
    land("title", { title: TITLE, summary: SUMMARY });
    await emit("r-2", "run", { run_id: "r-2", parts: [{ key: "title", mean_ms: 60_000 }] });
    await emit("r-2", "part", partEvent("title"));
    await done("r-2");
    expect(canMove()).toBe(true);
  });

  it("case 4 (F6): Edit on a sent message and a new message cross; the newer stays and its build is followed", async () => {
    server.draft = built();
    await mount();
    hold("edit");
    await editFirst(EDITED); // starts r-2; its reply leaves before the message
    await send(MORE); // starts r-3
    expect(text()).toContain(MORE);
    await release();
    expect(text()).toContain(MORE);
    expect(text()).toContain(EDITED);
    expect(FakeStream.all.at(-1)!.url).toContain("run=r-3");
  });

  it("case 5: a part change whose reply is held back shows without a second read, even when no read works", async () => {
    server.draft = built({ hidden: [{ ...FOLIO, state: "shown" }] });
    await mount();
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    hold("part");
    await changePart("Area", "Operations"); // its reply leaves with the folio shown
    readsFail = true;
    await act(async () => button("Hide it")!.click());
    await settle();
    await release();
    await settle(120_000);
    expect(rowText("Area")).toContain("Operations");
    expect(button("Show it")).toBeTruthy(); // the folio stays hidden: its own number is newer
    expect(button("Hide it")).toBeUndefined();
    expect(server.draft.parts.area.value).toBe("Operations"); // saved; only the screen lacks it
  });

  it("case 6: a message whose reply was lost is sent again by itself; the build it started is followed", async () => {
    server.draft = built();
    await mount();
    loseNextReply = true;
    await send(MORE);
    await settle(500); // the client sends it again; the server knows it and starts nothing
    expect(server.draft.messages.map((m) => m.text)).toEqual([WORDS, MORE]);
    expect(canMove()).toBe(false);
    expect(streamOf("r-2"), "the screen follows the build it shows").toBeTruthy();
    land("title", { title: TITLE, summary: SUMMARY });
    await emit("r-2", "run", { run_id: "r-2", parts: [{ key: "title", mean_ms: 60_000 }] });
    await done("r-2");
    expect(canMove()).toBe(true);
  });

  it("case 7: two messages close together; a part the older build still builds shows as being built", async () => {
    server.draft = built();
    server.plan = ["title", "often"];
    await mount();
    await send(MORE); // r-2 builds the title and how often
    server.plan = ["title"];
    await send(ANSWER); // r-3 builds the title again; how often is still r-2's on the server
    expect(grey("How often")).toBe(true);
    await emit("r-3", "run", { run_id: "r-3", parts: [{ key: "title", mean_ms: 60_000 }] });
    expect(rowText("How often")).not.toContain("Waiting for your words");
    expect(grey("How often")).toBe(true);
  });

  it("case 8, changed by hand: a part changed while the message that builds it is on its way keeps the person's value", async () => {
    server.draft = built();
    server.plan = ["title", "often"];
    await mount();
    hold("message");
    await send(MORE); // r-2 will build the title and how often; its reply is on its way
    await changePart("How often", "Every day"); // reaches the server after the message
    expect(rowText("How often")).toContain("Every day");
    expect(rowText("How often")).toContain("Your call");
    await release(); // the message's reply, from before the change
    for (const step of ["after the message's reply", "after the stream's run event"]) {
      expect(grey("How often"), step).toBe(false);
      expect(rowText("How often"), step).toContain("Every day");
      expect(rowText("How often"), step).toContain("Your call");
      if (step === "after the message's reply")
        await emit("r-2", "run", {
          run_id: "r-2",
          parts: [
            { key: "title", mean_ms: 60_000 },
            { key: "often", mean_ms: 60_000 },
          ],
        });
    }
  });

  it("case 9: a title the person changed is not greyed by a later build, and keeps Your call when the summary lands", async () => {
    server.draft = built();
    await mount();
    await changePart("Title", MINE);
    expect(titleText()).toContain("Your call");
    await send(MORE); // r-2 builds the summary only: the title is the person's
    await emit("r-2", "run", { run_id: "r-2", parts: [{ key: "title", mean_ms: 60_000 }] });
    expect(titleText()).toContain(MINE);
    land("title", {
      title: MINE,
      summary: "Each mandate change waits a week, and the branch calls the bank.",
    });
    server.draft = {
      ...server.draft,
      parts: { ...server.draft.parts, title: { state: "pinned", value: MINE } },
    };
    await emit("r-2", "part", { ...partEvent("title"), pinned: ["title"] });
    expect(titleText()).toContain(MINE);
    expect(titleText()).toContain("Your call");
    expect(titleText()).not.toContain("From your first sentence.");
  });

  it("case 10: while a message builds, the list of hidden details keeps the details from before it", async () => {
    server.draft = built({ hidden: [FOLIO] });
    await mount();
    await send(MORE);
    change({ hidden: [FOLIO, NAME] });
    await emit("r-2", "run", { run_id: "r-2", parts: [{ key: "title", mean_ms: 60_000 }] });
    await emit("r-2", "hidden", { spans: [], details: [NAME] });
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    const list = host.querySelector(".hidl")?.textContent ?? "";
    expect(list).toContain("Folio ••••89");
    expect(list).toContain("Name ••••ma");
  });

  it("case 12: a part's update that left before Hide it and lands after the read that follows it does not show the value again", async () => {
    const SHOWN = "Refunds for Kiran Rao are late";
    const HIDDEN = "Refunds for Name ••••ao are late";
    server.draft = {
      ...building(),
      parts: { ...building().parts, often: { state: "updating", value: null } },
      hidden: [{ id: "h-1", kind: "name", masked: "Name ••••ao", state: "shown", reason: "made_up_example" }],
    };
    onHide = (how) => {
      if (how !== "hide") return;
      const p = server.draft.parts;
      server.draft = { ...server.draft, parts: { ...p, title: { state: "filled", value: HIDDEN } } };
    };
    await mount();
    await emit("r-1", "run", {
      run_id: "r-1",
      parts: [
        { key: "title", mean_ms: 60_000 },
        { key: "often", mean_ms: 60_000 },
      ],
    });
    land("title", { title: SHOWN, summary: SUMMARY });
    const late = { data: partEvent("title"), id: server.n }; // on its way when the person presses Hide it
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    await act(async () => button("Hide it")!.click());
    await settle();
    await emit("r-1", "part", late.data, late.id);
    expect(titleText()).not.toContain("Kiran Rao");
    expect(titleText()).toContain(HIDDEN);
  });

  it("case 12, before the read: a part's update that left before Hide it and lands before the read that follows it does not show the value", async () => {
    const SHOWN = "Refunds for Kiran Rao are late";
    const HIDDEN = "Refunds for Name ••••ao are late";
    server.draft = {
      ...building(),
      hidden: [{ id: "h-1", kind: "name", masked: "Name ••••ao", state: "shown", reason: "made_up_example" }],
    };
    onHide = (how) => {
      if (how !== "hide") return;
      const p = server.draft.parts;
      server.draft = { ...server.draft, parts: { ...p, title: { state: "filled", value: HIDDEN } } };
    };
    await mount();
    await emit("r-1", "run", { run_id: "r-1", parts: [{ key: "title", mean_ms: 60_000 }] });
    land("title", { title: SHOWN, summary: SUMMARY });
    const late = { data: partEvent("title"), id: server.n }; // on its way when the person presses Hide it
    hold("read");
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    await act(async () => button("Hide it")!.click());
    await settle();
    await emit("r-1", "part", late.data, late.id);
    expect(titleText()).not.toContain("Kiran Rao");
    expect(titleGrey()).toBe(true); // still being built here, not "Waiting for your words"
    await release();
    expect(titleText()).toContain(HIDDEN);
  });

  it("case 12, a reply: a change's reply that left before Hide it and lands before the read that follows it shows nothing older than Hide it", async () => {
    const SHOWN = "Each time Kiran Rao calls";
    const HIDDEN = "Each time Name ••••ao calls";
    server.draft = built({
      hidden: [{ id: "h-1", kind: "name", masked: "Name ••••ao", state: "shown", reason: "made_up_example" }],
    });
    onHide = (how) => {
      if (how !== "hide") return;
      const p = server.draft.parts;
      server.draft = { ...server.draft, parts: { ...p, often: { state: "filled", value: HIDDEN } } };
    };
    await mount();
    change({ parts: { ...server.draft.parts, often: { state: "filled", value: SHOWN } } }); // not read here yet
    hold("part", "read");
    await changePart("Area", "Operations"); // its reply takes How often with the name, and waits
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    await act(async () => button("Hide it")!.click());
    await settle();
    await releaseOnly("part");
    expect(rowText("How often")).not.toContain("Kiran Rao");
    await release();
    expect(rowText("How often")).toContain(HIDDEN);
    expect(rowText("Area")).toContain("Operations");
  });

  it("a part given up while its build goes on stays given up when a draft reply says it is still building", async () => {
    server.draft = {
      ...building(),
      parts: { ...building().parts, often: { state: "updating", value: null } },
    };
    await mount();
    await emit("r-1", "run", {
      run_id: "r-1",
      parts: [
        { key: "title", mean_ms: 60_000 },
        { key: "often", mean_ms: 50 },
      ],
    });
    await settle(2_000); // past ten times its mean: given up here (C-DRAFT-LOADER.failure/1)
    expect(rowText("How often")).toContain("Couldn't work this out. Add it yourself.");
    await changePart("Area", "Operations"); // its reply says the run still builds how often
    expect(rowText("How often")).toContain("Couldn't work this out. Add it yourself.");
    expect(grey("How often")).toBe(false);
  });

  it("a lost stream's reads stop once the screen follows a newer build (lane A's F2)", async () => {
    const base = `/api/drafts/${DRAFT}`;
    const reads = () =>
      vi
        .mocked(fetch)
        .mock.calls.filter(
          ([u, init]) =>
            (init?.method ?? "GET") === "GET" &&
            String(u).startsWith(base) &&
            !String(u).slice(base.length).startsWith("/"),
        ).length;
    server.draft = building();
    await mount();
    await emit("r-1", "run", { run_id: "r-1", parts: [{ key: "title", mean_ms: 60_000 }] });
    hold("read");
    await emit("r-1", "error", { code: "stream_failed" }); // the server's own error: r-1's stream is lost, a read goes out
    await send(MORE); // its reply shows r-2 running: the screen follows r-2, and r-1's stream is done with
    await emit("r-2", "run", { run_id: "r-2", parts: [{ key: "title", mean_ms: 60_000 }] });
    await release(); // r-1's read lands, saying a build is still running
    const after = reads();
    await settle(15_000);
    expect(reads()).toBe(after);
  });
});

describe("C-DRAFT-PANEL.behaviour/2 BLD-C261: what the panel says matches what it shows (lane A's N10)", () => {
  it("a title given up beside a summary the person set keeps its words, so nothing is said about it", () => {
    const d = built({
      parts: {
        ...filled,
        title: { state: "failed", value: TITLE },
        summary: { state: "pinned", value: MINE },
      },
    });
    const live = fromDraft(d);
    const said = landedLine({
      ...live,
      loader: {
        parts: [{ key: "title", mean_ms: 60_000 }],
        startedAt: 0,
        answered: { title: 1 },
        waiting: [],
      },
    });
    expect(said).not.toContain("Couldn't work this out");
    expect(said).toBe("");
  });
});

describe("A-API.draft-stream BLD-C261: a build speaks only for what is still its own (red first)", () => {
  /** r-2 has finished; it started with the title and how often. */
  const finished = (): LiveRunView => ({
    id: "r-2",
    state: "done",
    parts: [
      { key: "title", mean_ms: 1000 },
      { key: "often", mean_ms: 1000 },
    ],
    part_ms: { title: 900 },
    receipt: [],
    suggestions: [],
    ready: true,
    hidden: { spans: [], details: [] },
  });
  const part = (state: string, value: unknown, extra: Record<string, unknown> = {}) =>
    ({ state, value, why: null, source_quote: null, ...extra }) as unknown as LivePartView;
  const sent = (parts: Record<string, LivePartView>) =>
    nextEvents(finished(), parts, freshSent("r-2")).filter((e) => e.event === "part");

  it("case 8, taken over (A2): a finished build does not send a part a newer build has taken", () => {
    const events = sent({
      title: part("filled", { title: TITLE, summary: SUMMARY }, { run_id: "r-2" }),
      often: part("updating", "About 40 times a week", { run_id: "r-3" }),
    });
    expect(events.map((e) => (e.data as unknown as { key: string }).key)).toEqual(["title"]);
  });

  it("case 8, changed by hand (A2): a finished build does not send a part the person has changed", () => {
    const events = sent({
      title: part("filled", { title: TITLE, summary: SUMMARY }, { run_id: "r-2" }),
      often: part("pinned", "Every day", { run_id: null }),
    });
    expect(events.map((e) => (e.data as unknown as { key: string }).key)).toEqual(["title"]);
  });

  it("case 9 (stream rule 2): the title's event says which of the title and the summary are the person's", () => {
    const events = sent({
      // The worker keeps the halves the person set in the title row's value (`parts.pinned_fields`).
      title: part("filled", { title: MINE, summary: SUMMARY, pinned: ["title"] }, { run_id: "r-2" }),
      often: part("filled", "About 40 times a week", { run_id: "r-2" }),
    });
    const title = events.find((e) => (e.data as unknown as { key: string }).key === "title");
    expect((title?.data as unknown as { pinned?: string[] } | undefined)?.pinned).toEqual(["title"]);
  });
});
