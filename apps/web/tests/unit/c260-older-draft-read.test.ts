// @vitest-environment jsdom
/**
 * S-04B, L-DRAFT.parts/10 (BLD-C260): a read of the draft that left before the person's answer, and lands after it,
 * never takes the answer off the screen. Seen three times in CI as S1's answer missing for the full 5 s
 * (e2e/variants.spec.ts, desktop). An interview answer is kept without building, so no new run starts and the read
 * after the last run's "done" is still the screen's own.
 *
 * The stand-in server answers with the draft as it was when the request arrived, and can hold a reply back, so a test
 * sets the order the replies land in and nothing else. Synthetic words only.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Draft } from "@/lib/contracts";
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

const DRAFT = "6f1c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5b";
const WORDS =
  "Investors who change their bank mandate at the branch wait a week before the new mandate shows.";
const ANSWER = "About 20 times a week at one branch";
const TITLE = "Bank mandate changes take a week to show";
const SENT = {
  kind: "teamup",
  id: "t-1",
  ideaId: "IDEA-2026-001412",
  note: "",
  brought: [],
} as unknown as TeamUpSent;
const STARTED: InterviewPlace = { started: true, done: {}, ended: null };

function message(id: string, text: string): Draft["messages"][number] {
  return {
    id,
    text,
    at: "2026-12-03T05:00:00.000Z",
    at_label: "Just now",
    device: "laptop",
    via: "typed",
    files: [],
    spans: [],
  };
}

const filled: Draft["parts"] = {
  title: { state: "filled", value: TITLE },
  summary: { state: "filled", value: "A new mandate takes a week to show." },
  often: { state: "filled", value: null },
  who: { state: "filled", value: ["Investors"] },
  value: { state: "filled", value: ["saves_time"] },
  area: { state: "filled", value: "Investor service" },
  similar: { state: "filled", value: [] },
};

/** The first telling, while its run is still building. */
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
  /** With the server's number on the event's `id:` line, as the browser hands it over (BLD-C261). */
  emit(type: string, data: unknown) {
    for (const fn of this.on.get(type) ?? [])
      fn(new MessageEvent(type, { data: JSON.stringify(data), lastEventId: String(server.n) }) as Event);
  }
}

/** The server counts every change it makes, each time its draft is set, as the worker's number does (BLD-C261), and
 * every reply carries the count as it was when the reply was made. */
let server: { draft: Draft; place: InterviewPlace; n: number };
function serverWith(draft: Draft, place: InterviewPlace): typeof server {
  let now = draft;
  return {
    n: 500,
    place,
    get draft() {
      return now;
    },
    set draft(next: Draft) {
      now = next;
      this.n += 1;
    },
  };
}
const numbered = () => ({ ...server.draft, as_of: server.n });
let reads: number;
/** While true, a read's reply waits in `waiting` with the draft it already took. */
let holdReads: boolean;
let waiting: (() => void)[];
/** The same for the reply to an answer or a change by hand. */
let holdReplies: boolean;
let replies: (() => void)[];
/** True while another device is the draft's editor: a change from here is refused until this one opens it again. */
let onAnotherDevice: boolean;
/** The same for a message, and what "Hide it" changes on the draft besides the detail itself (BLD-C264). */
let holdSends: boolean;
let onHide: () => void;
/** True while a part changed by hand cannot be saved. */
let partsFail: boolean;
const FAILED = "That did not save. Try again.";
const ELSEWHERE = "This draft is open on your phone. Carry on here?";

async function reply(body: unknown) {
  const asItWas = JSON.stringify(body);
  if (holdReplies) await new Promise<void>((go) => replies.push(go));
  return new Response(asItWas, { status: 200 });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  FakeStream.all = [];
  server = serverWith(building(), STARTED);
  reads = 0;
  holdReads = false;
  waiting = [];
  holdReplies = false;
  replies = [];
  onAnotherDevice = false;
  holdSends = false;
  partsFail = false;
  onHide = () => undefined;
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
      if (method === "GET" && url.startsWith(`/api/drafts/${DRAFT}`)) {
        reads += 1;
        if (url.endsWith("?open=1")) onAnotherDevice = false;
        const asItWas = JSON.stringify(numbered());
        if (holdReads) await new Promise<void>((go) => waiting.push(go));
        return new Response(asItWas, { status: 200 });
      }
      if (onAnotherDevice)
        return new Response(JSON.stringify({ error: { code: "open_elsewhere", message: ELSEWHERE } }), {
          status: 409,
        });
      if (method === "POST" && url === `/api/drafts/${DRAFT}/interview` && body.action === "answer") {
        tell(String(body.text));
        server.place = { started: true, done: { [String(body.question)]: "answered" }, ended: null };
        return reply({ interview: server.place, run_id: null, draft: numbered() });
      }
      if (method === "POST" && url === `/api/drafts/${DRAFT}/messages`) {
        tell(String(body.text));
        server.draft = { ...server.draft, run: { id: "r-2", state: "running" } };
        const sent = JSON.stringify({
          run_id: "r-2",
          draft: numbered(),
          message: server.draft.messages.at(-1),
        });
        if (holdSends) await new Promise<void>((go) => replies.push(go));
        return new Response(sent, { status: 200 });
      }
      if (method === "PATCH" && partsFail)
        return new Response(JSON.stringify({ error: { code: "bad_value", message: FAILED } }), {
          status: 422,
        });
      if (method === "PATCH" && url === `/api/drafts/${DRAFT}/parts/area`) {
        const area = { state: "pinned" as const, value: String(body.value) };
        server.draft = { ...server.draft, parts: { ...server.draft.parts, area } };
        return reply({ run_id: null, draft: numbered() });
      }
      if (method === "POST" && url.startsWith(`/api/drafts/${DRAFT}/hidden/h-1/`)) {
        const state = url.endsWith("/show") ? ("shown" as const) : ("hidden" as const);
        const detail = { ...server.draft.hidden[0]!, state };
        server.draft = { ...server.draft, hidden: [detail, ...server.draft.hidden.slice(1)] };
        if (state === "hidden") onHide();
        return new Response(JSON.stringify({ ...detail, as_of: server.n }), { status: 200 });
      }
      return new Response(JSON.stringify({ error: { code: "not_found", message: "Not here." } }), {
        status: 404,
      });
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

function tell(words: string) {
  const messages = [...server.draft.messages, message(`m-${server.draft.messages.length + 1}`, words)];
  server.draft = { ...server.draft, messages, char_count: server.draft.char_count + words.length };
}

async function settle(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

async function mount(interview: boolean, captureFirst = false) {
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
        captureFirst,
      }),
    );
  });
  await settle();
}

/** The worker finishes the first telling's build, and the stream says so. */
async function runDone() {
  const { area } = server.draft.parts;
  const parts = area.state === "pinned" ? { ...filled, area } : filled;
  server.draft = { ...server.draft, parts, ready: true, run: { id: "r-1", state: "done" } };
  await act(async () => FakeStream.all[0]!.emit("done", { ready: true }));
  await settle();
}

async function release() {
  holdReads = false;
  await act(async () => {
    for (const go of waiting.splice(0)) go();
  });
  await settle();
}

/** The reply to the person's answer or change, held until now. */
async function releaseReplies() {
  holdReplies = false;
  holdSends = false;
  await act(async () => {
    for (const go of replies.splice(0)) go();
  });
  await settle();
}

const text = () => host.textContent ?? "";
/** "Move to Review": a link once it can be pressed, a greyed button while something is building. */
const canMove = () =>
  [...host.querySelectorAll("a, button")].some(
    (b) => b.tagName === "A" && (b.textContent ?? "").includes("Move to Review"),
  );
const button = (name: string) =>
  [...host.querySelectorAll("button")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim() === name,
  );

function type(box: HTMLInputElement, words: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box, words);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

/** A part that has landed, changed by hand in the panel while the others may still be building. */
async function changeArea(value: string) {
  act(() => button("Change Area")!.click());
  type(host.querySelector(".ed input") as HTMLInputElement, value);
  await act(async () => button("Done")!.click());
  await settle();
}

/** A message of the person's own, which starts a new run. */
async function send(words: string) {
  const box = host.querySelector("textarea")!;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, words);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await act(async () => button("Add to your draft")!.click());
  await settle();
}

async function answer(words: string) {
  type(host.querySelector(".iv input") as HTMLInputElement, words);
  await act(async () => button("Next question")!.click());
  await settle();
}

describe("S-04B: an older read of the draft never replaces a newer one (BLD-C260)", () => {
  it("S1: the read after the run's done left before the answer and lands after it; the answer stays", async () => {
    await mount(true);
    expect(FakeStream.all).toHaveLength(1);
    holdReads = true;
    await runDone();
    expect(waiting).toHaveLength(1); // the read is out, with the draft as it was before the answer

    await answer(ANSWER);
    expect(text()).toContain("Question 2 of 3. Skip any of them.");
    expect(text()).toContain(ANSWER);

    await release();
    expect(text()).toContain(ANSWER);
    expect(server.draft.messages.map((m) => m.text)).toEqual([WORDS, ANSWER]); // the words were never lost
  });

  it("the finished draft still arrives: a read that came too late is dropped, and not asked again (BLD-C261)", async () => {
    await mount(true);
    holdReads = true;
    await runDone();
    await answer(ANSWER);
    const before = reads;
    await release();
    expect(reads).toBe(before); // the answer's reply is newer, and has the finished draft
    await settle(60_000);
    expect(reads).toBe(before);
    expect(text()).toContain(ANSWER);
  });

  it("with nothing newer on screen, the read after done is used as it is and not asked again", async () => {
    await mount(false);
    const before = reads;
    await runDone();
    expect(reads).toBe(before + 1);
    expect(text()).toContain(TITLE);
  });

  it.each([
    ["Hide it", "shown", "Show it"],
    ["Show it", "hidden", "Hide it"],
  ] as const)("%s: the older read does not put the detail back", async (press, state, after) => {
    server.draft = {
      ...server.draft,
      hidden: [{ id: "h-1", kind: "folio", masked: "Folio ••••89", state }],
    };
    await mount(false);
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    holdReads = true;
    await runDone();
    await act(async () => button(press)!.click());
    if (press === "Show it") {
      // it asks why first; the second "Show it" sends it
      act(() => (host.querySelector(".hopt input") as HTMLInputElement).click());
      await act(async () => button("Show it")!.click());
    }
    await settle();
    expect(server.draft.hidden[0]!.state).toBe(press === "Hide it" ? "hidden" : "shown");
    expect(button(after)).toBeTruthy();
    expect(button(press)).toBeUndefined();
    await release();
    expect(button(after)).toBeTruthy();
    expect(button(press)).toBeUndefined();
  });

  it("opening a draft: a message queued offline goes while the first read is out, and stays on screen", async () => {
    server.draft = { ...server.draft, parts: filled, ready: true, run: { id: "r-1", state: "done" } };
    window.localStorage.setItem(
      `1pc.outbox.${DRAFT}`,
      JSON.stringify([{ clientId: "6f1c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5c", text: ANSWER, via: "typed" }]),
    );
    holdReads = true;
    await mount(false);
    expect(server.draft.messages.map((m) => m.text)).toEqual([WORDS, ANSWER]);
    expect(text()).toContain(ANSWER);
    await release();
    expect(text()).toContain(ANSWER);
  });

  it("once a message of the person's starts a new run, the old run's read is dropped and not asked again", async () => {
    await mount(false);
    holdReads = true;
    await runDone();
    await send(ANSWER);
    expect(FakeStream.all.at(-1)!.url).toContain("run=r-2");
    const before = reads;
    await release();
    expect(reads).toBe(before);
    expect(text()).toContain(ANSWER);
  });

  it.each(["onSent", "onWithdrawn"] as const)(
    "Team up, %s: the read it asks for does not take the answer off either",
    async (told) => {
      server.draft = { ...server.draft, parts: filled, ready: true, run: { id: "r-1", state: "done" } };
      await mount(true);
      holdReads = true;
      await act(async () => (sheet.options as TeamUp)[told]!(SENT));
      expect(waiting).toHaveLength(1);
      await answer(ANSWER);
      expect(text()).toContain(ANSWER);
      await release();
      expect(text()).toContain(ANSWER);
    },
  );

  // ── how long it goes on asking ──────────────────────────────────────────────────────────────────────────────
  it("has a limit: something newer landing during every read cannot keep it reading", async () => {
    await mount(false);
    const before = reads;
    holdReads = true;
    await runDone();
    let last = "";
    for (let n = 1; n <= 40 && waiting.length; n += 1) {
      last = `Investor service ${n}`;
      await changeArea(last);
      await act(async () => waiting.shift()!());
      await settle();
    }
    expect(waiting).toHaveLength(0);
    expect(reads - before).toBeLessThanOrEqual(5);
    await settle(120_000);
    expect(reads - before).toBeLessThanOrEqual(5);
    expect(text()).toContain(last); // what the person did last stays, and so does the finished draft
    expect(text()).toContain(TITLE);
    expect(canMove()).toBe(true);
  });

  it("stops when the screen closes", async () => {
    server.draft = { ...server.draft, parts: filled, ready: true, run: { id: "r-1", state: "done" } };
    await mount(false);
    holdReads = true;
    await act(async () => (sheet.options as TeamUp).onSent!(SENT));
    await changeArea("Operations");
    const before = reads;
    act(() => root.unmount());
    await release();
    await settle(120_000);
    expect(reads).toBe(before);
  });

  it("stops when a newer run starts: that run's own end reads the draft", async () => {
    server.draft = { ...server.draft, parts: filled, ready: true, run: { id: "r-1", state: "done" } };
    await mount(false);
    holdReads = true;
    await act(async () => (sheet.options as TeamUp).onSent!(SENT));
    await send(ANSWER);
    expect(FakeStream.all.at(-1)!.url).toContain("run=r-2");
    const before = reads;
    await release();
    expect(reads).toBe(before);
    expect(text()).toContain(ANSWER);
  });
});

describe("S-04B, DEC-118: a reply that left while the draft was building never greys Move to Review again (BLD-C260)", () => {
  it("S1: an answer's reply lands after the finished read", async () => {
    await mount(true);
    holdReplies = true;
    await answer(ANSWER);
    await runDone();
    expect(canMove()).toBe(true);
    holdReads = true;
    await releaseReplies();
    expect(canMove()).toBe(true); // at once, not only when the draft has been read again
    expect(text()).toContain(ANSWER);
    expect(waiting).toHaveLength(0); // nothing is read again (BLD-C261)
    await release();
    expect(canMove()).toBe(true);
    expect(text()).toContain(ANSWER);
  });

  it("a part changed by hand: its reply lands after the finished read", async () => {
    await mount(false);
    expect(canMove()).toBe(false);
    holdReplies = true;
    await changeArea("Operations");
    await runDone();
    expect(canMove()).toBe(true);
    holdReads = true;
    await releaseReplies();
    for (const step of ["at once", "once the draft has been read again"]) {
      expect(canMove(), step).toBe(true);
      expect(text(), step).toContain("Operations");
      expect(text(), step).toContain(TITLE); // the title that landed, not a skeleton
      await release();
    }
  });

  it("with a newer run already building, the older reply does not turn Move to Review on early", async () => {
    await mount(false);
    holdReplies = true;
    await changeArea("Operations");
    await runDone();
    await send(ANSWER);
    expect(canMove()).toBe(false);
    holdReads = true;
    await releaseReplies();
    expect(canMove()).toBe(false);
    await release();
    expect(canMove()).toBe(false);
    expect(text()).toContain(ANSWER);
    server.draft = { ...server.draft, run: { id: "r-2", state: "done" } };
    await act(async () => FakeStream.all.at(-1)!.emit("done", { ready: true }));
    await settle();
    expect(canMove()).toBe(true);
  });

  it.each([
    ["says its own run is done", { id: "r-1", state: "done" }],
    ["left before the first run", null],
  ] as const)("the same when the older reply %s: the newer one is still building", async (_, run) => {
    server.draft = { ...server.draft, parts: filled, ready: true, run };
    await mount(false);
    holdReplies = true;
    await changeArea("Operations");
    await send(ANSWER);
    expect(canMove()).toBe(false);
    holdReads = true;
    await releaseReplies();
    expect(canMove()).toBe(false);
    expect(text()).toContain(ANSWER);
    await release();
    expect(canMove()).toBe(false);
    expect(text()).toContain(ANSWER);
    expect(text()).toContain("Operations"); // the change itself comes with the read
    server.draft = { ...server.draft, run: { id: "r-2", state: "done" } };
    await act(async () => FakeStream.all.at(-1)!.emit("done", { ready: true }));
    await settle();
    expect(canMove()).toBe(true);
  });

  it("a part's reply from the run before, landing after the newer run has finished", async () => {
    await mount(false);
    holdReplies = true;
    await changeArea("Operations");
    await send(ANSWER);
    const { area } = server.draft.parts;
    server.draft = {
      ...server.draft,
      parts: { ...filled, area },
      ready: true,
      run: { id: "r-2", state: "done" },
    };
    await act(async () => FakeStream.all.at(-1)!.emit("done", { ready: true }));
    await settle();
    expect(canMove()).toBe(true);
    holdReads = true;
    await releaseReplies();
    for (const step of ["at once", "once the draft has been read again"]) {
      expect(canMove(), step).toBe(true);
      expect(text(), step).toContain(ANSWER);
      expect(text(), step).toContain("Operations");
      await release();
    }
  });

  it("the same reply while the newer run's own last read is out: that read is used as it lands (BLD-C261)", async () => {
    await mount(false);
    holdReplies = true;
    await changeArea("Operations");
    await send(ANSWER);
    const { area } = server.draft.parts;
    server.draft = {
      ...server.draft,
      parts: { ...filled, area },
      ready: true,
      run: { id: "r-2", state: "done" },
    };
    holdReads = true;
    await act(async () => FakeStream.all.at(-1)!.emit("done", { ready: true }));
    await releaseReplies();
    expect(waiting).toHaveLength(1);
    const before = reads;
    await release();
    await settle(120_000);
    expect(reads).toBe(before);
    expect(canMove()).toBe(true);
    expect(text()).toContain(ANSWER);
    expect(text()).toContain("Operations");
  });

  it("the same reply while a read for the run before is out: that one is dropped when it lands, and no new one is made (BLD-C261)", async () => {
    await mount(false);
    holdReplies = true;
    await changeArea("Operations");
    holdReads = true;
    await runDone();
    await send(ANSWER);
    expect(waiting).toHaveLength(1);
    await releaseReplies();
    expect(waiting).toHaveLength(1);
    await release();
    expect(text()).toContain("Operations");
    expect(text()).toContain(ANSWER);
    expect(canMove()).toBe(false); // the newer run is still building
  });

  it("a part changed by hand after the stream was lost, while the server still builds", async () => {
    await mount(false);
    await act(async () => FakeStream.all[0]!.emit("error", { message: "lost" }));
    await settle();
    expect(canMove()).toBe(true); // a lost run has stopped building here (DEC-118, J-RECOVER)
    await changeArea("Operations");
    expect(canMove()).toBe(true);
    expect(text()).toContain("Operations");
    await settle(120_000);
    expect(canMove()).toBe(true);
  });
});

describe("S-04B: Continue that draft, when the draft is open on another device (BLD-C260)", () => {
  const MORE = "The branch calls the back office to ask.";
  /** Finished here; then the other device took the draft over, and told it more. */
  async function takenOver(run: Draft["run"]) {
    const before = run ? { id: "r-1", state: "done" as const } : null;
    server.draft = { ...server.draft, parts: filled, ready: true, run: before };
    await mount(false);
    expect(FakeStream.all).toHaveLength(0);
    tell(ANSWER);
    const title = { state: "updating" as const, value: TITLE };
    server.draft = {
      ...server.draft,
      parts: run?.state === "running" ? { ...filled, title } : filled,
      run,
    };
    onAnotherDevice = true;
    await send(MORE); // refused, and back in the box
    expect(text()).toContain(ELSEWHERE);
  }
  const carryOn = async () => {
    await act(async () => button("Continue that draft")!.click());
    await settle();
  };

  it("its run is still building: this screen follows it, and Move to Review comes on when it ends", async () => {
    await takenOver({ id: "r-2", state: "running" });
    await carryOn();
    expect(text()).not.toContain(ELSEWHERE);
    expect(text()).toContain(ANSWER);
    expect(canMove()).toBe(false);
    expect(FakeStream.all.map((es) => es.url)).toEqual([`/api/drafts/${DRAFT}/stream?run=r-2`]);

    server.draft = { ...server.draft, parts: filled, run: { id: "r-2", state: "done" } };
    await act(async () => FakeStream.all[0]!.emit("done", { ready: true }));
    await settle();
    expect(canMove()).toBe(true);
  });

  it.each([
    ["finished", { id: "r-2", state: "done" }],
    ["never built", null],
  ] as const)("a draft that is %s opens no stream", async (_, run) => {
    await takenOver(run);
    const before = reads;
    await carryOn();
    expect(text()).not.toContain(ELSEWHERE);
    expect(text()).toContain(ANSWER);
    expect(canMove()).toBe(true);
    await settle(120_000);
    expect(FakeStream.all).toHaveLength(0);
    expect(reads).toBe(before + 1);
  });

  it("the run this screen follows ends while it is being opened: it stays over, and nothing is read again (BLD-C261)", async () => {
    await mount(false);
    onAnotherDevice = true;
    await send(MORE); // refused, and back in the box
    holdReads = true;
    await act(async () => button("Continue that draft")!.click());
    expect(waiting).toHaveLength(1); // the draft as it was, still building
    const [opened] = waiting.splice(0);
    holdReads = false;
    await runDone();
    expect(canMove()).toBe(true);
    const before = reads;
    await act(async () => opened!());
    await settle();
    expect(canMove()).toBe(true);
    expect(text()).toContain(TITLE);
    expect(reads).toBe(before); // the opened draft is older than the read after done: dropped
    expect(FakeStream.all).toHaveLength(1);
  });
});

describe("S-04B, L-HIDE.rules/6: after Hide it the screen shows what the server hid with it (BLD-C264)", () => {
  const NAMED = "Refunds for Kiran Rao are late";
  const MASKED = "Refunds for Name ••••ao are late";
  const detail = (id: string, state: "shown" | "hidden") =>
    ({
      id,
      kind: "name",
      masked: "Name ••••ao",
      state,
      reason: "made_up_example",
    }) as Draft["hidden"][number];
  const titled = (value: string): Draft["parts"] => ({
    ...server.draft.parts,
    title: { state: "filled", value },
  });
  const named = (name: string) =>
    [...host.querySelectorAll("button")].filter((b) => b.textContent?.trim() === name);

  /** A finished draft whose title has the name, shown in two places of the person's words. */
  async function open() {
    server.draft = {
      ...server.draft,
      parts: {
        ...filled,
        title: { state: "filled", value: NAMED },
        often: { state: "filled", value: "Each time the form comes back" },
      },
      hidden: [detail("h-1", "shown"), detail("h-2", "shown")],
      ready: true,
      run: { id: "r-1", state: "done" },
    };
    onHide = () => {
      const hidden = server.draft.hidden.map((h) => ({ ...h, state: "hidden" as const }));
      server.draft = { ...server.draft, hidden, parts: titled(MASKED) };
    };
    await mount(false);
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    expect(text()).toContain(NAMED);
    expect(named("Hide it")).toHaveLength(2);
  }
  async function hideIt() {
    await act(async () => named("Hide it")[0]!.click());
    await settle();
  }

  it("the title and the person's other place of the value read as hidden", async () => {
    await open();
    const before = reads;
    await hideIt();
    expect(reads).toBe(before + 1);
    expect(text()).toContain(MASKED);
    expect(text()).not.toContain("Kiran Rao");
    expect(named("Hide it")).toHaveLength(0);
    expect(named("Show it")).toHaveLength(2);
  });

  it("what the person is typing stays, in the box and in a part that is open", async () => {
    await open();
    const box = host.querySelector("textarea")!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, ANSWER);
      box.dispatchEvent(new Event("input", { bubbles: true }));
    });
    act(() => button("Change Area")!.click());
    holdReads = true;
    await hideIt();
    type(host.querySelector(".ed input") as HTMLInputElement, "Operations");
    await release();
    expect(text()).toContain(MASKED);
    expect((host.querySelector(".ed input") as HTMLInputElement).value).toBe("Operations");
    expect(host.querySelector("textarea")!.value).toBe(ANSWER);
  });

  it.each([
    ["Change the title", "Refunds take three weeks"],
    ["Change How often", "Twice a week"],
    ["Change Who it affects", "Distributors"],
    ["Change Area", "Operations"],
  ])(
    "%s: what is typed stays, while the draft is read and after a save that failed",
    async (change, words) => {
      await open();
      partsFail = true;
      act(() => button(change)!.click());
      const input = () => host.querySelector(".ed input") as HTMLInputElement;
      holdReads = true;
      await hideIt();
      type(input(), words);
      await act(async () => button("Done")!.click());
      await settle();
      expect(text()).toContain(FAILED);
      await release();
      expect(text()).not.toContain("Kiran Rao");
      expect(input().value).toBe(words);
    },
  );

  it("Change What it’s worth: what is picked stays the same way", async () => {
    await open();
    partsFail = true;
    act(() => button("Change What it’s worth")!.click());
    const chip = () =>
      [...host.querySelectorAll(".ed button")].find((b) => b.textContent?.trim() === "Saves cost")!;
    holdReads = true;
    await hideIt();
    act(() => (chip() as HTMLButtonElement).click());
    await act(async () => button("Done")!.click());
    await settle();
    expect(text()).toContain(FAILED);
    await release();
    expect(text()).not.toContain("Kiran Rao");
    expect(chip().getAttribute("aria-pressed")).toBe("true");
  });

  it("a title opened before Hide it and left as it was is not saved back with the name", async () => {
    await open();
    act(() => button("Change the title")!.click());
    expect((host.querySelector(".ed input") as HTMLInputElement).value).toBe(NAMED);
    await hideIt();
    await act(async () => button("Done")!.click());
    await settle();
    const sent = vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === "PATCH");
    expect(sent).toEqual([]);
    expect(host.querySelector(".ed")).toBeNull();
    expect(text()).toContain(MASKED);
    expect(text()).not.toContain("Kiran Rao");
  });

  it.each(["a part changed by hand", "a message"])(
    "%s sent just before Hide it, whose reply lands after it: the name does not come back",
    async (what) => {
      await open();
      if (what === "a message") {
        holdSends = true;
        await send(ANSWER);
      } else {
        holdReplies = true;
        await changeArea("Operations");
      }
      await hideIt();
      expect(text()).not.toContain("Kiran Rao");
      holdReads = true;
      await releaseReplies();
      expect(text()).not.toContain("Kiran Rao"); // at once, not only when the draft has been read again
      expect(named("Hide it")).toHaveLength(0);
      await release();
      expect(text()).not.toContain("Kiran Rao");
      expect(text()).toContain(what === "a message" ? ANSWER : "Operations");
      if (what === "a message") expect(FakeStream.all.at(-1)!.url).toContain("run=r-2"); // still followed
    },
  );

  it("shown again on another device: the next read of the draft is believed", async () => {
    await open();
    await hideIt();
    server.draft = {
      ...server.draft,
      hidden: [detail("h-1", "shown"), detail("h-2", "hidden")],
      parts: titled(NAMED),
    };
    await act(async () => (sheet.options as TeamUp).onSent!(SENT));
    await settle();
    expect(text()).toContain(NAMED);
    expect(named("Hide it")).toHaveLength(1);
  });
});

describe("S-04B: a part changed by hand when the window crosses 640 px (BLD-D047)", () => {
  // A phone turned on its side, a zoom or a window made narrow: the panel is drawn again as the phone's sheet, or back.
  let phone: boolean;
  let tellWidth: Set<() => void>;
  const NAMED = "Refunds for Kiran Rao are late";
  const MASKED = "Refunds for Name ••••ao are late";
  const box = () => host.querySelector(".ed input") as HTMLInputElement;
  const saves = () => vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === "PATCH");
  async function turn(to: "phone" | "desk") {
    phone = to === "phone";
    act(() => tellWidth.forEach((tell) => tell()));
    await settle();
    expect(host.querySelector(".dsheet") !== null).toBe(phone);
  }
  async function open(first: "phone" | "desk", captureFirst = false) {
    phone = first === "phone";
    server.draft = {
      ...server.draft,
      parts: {
        ...filled,
        title: { state: "filled", value: NAMED },
        often: { state: "filled", value: "Each time the form comes back" },
      },
      hidden: ["h-1", "h-2"].map((id) => ({
        id,
        kind: "name",
        masked: "Name ••••ao",
        state: "shown",
        reason: "made_up_example",
      })) as Draft["hidden"],
      ready: true,
      run: { id: "r-1", state: "done" },
    };
    onHide = () => {
      server.draft = {
        ...server.draft,
        hidden: server.draft.hidden.map((h) => ({ ...h, state: "hidden" as const })),
        parts: { ...server.draft.parts, title: { state: "filled", value: MASKED } },
      };
    };
    await mount(false, captureFirst);
    if (phone) act(() => (host.querySelector(".dpeek") as HTMLButtonElement).click());
  }
  const named = (name: string) =>
    [...host.querySelectorAll("button")].filter((b) => b.textContent?.trim() === name);
  async function hideIt() {
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    await act(async () => named("Hide it")[0]!.click());
    await settle();
  }

  beforeEach(() => {
    tellWidth = new Set();
    vi.stubGlobal(
      "matchMedia",
      vi.fn((query: string) => ({
        get matches() {
          return query === "(max-width: 640px)" && phone;
        },
        addEventListener: (_: string, tell: () => void) => tellWidth.add(tell),
        removeEventListener: (_: string, tell: () => void) => tellWidth.delete(tell),
      })),
    );
  });

  for (const first of ["desk", "phone"] as const) {
    const then = first === "desk" ? "phone" : "desk";
    it.each([
      ["Change the title", "Refunds take three weeks"],
      ["Change How often", "Twice a week"],
      ["Change Who it affects", "Distributors"],
      ["Change Area", "Operations"],
    ])(
      `%s: words typed on a ${first} are in the box on a ${then} and back, and Done saves them`,
      async (change, words) => {
        await open(first);
        act(() => button(change)!.click());
        type(box(), words);
        box().setSelectionRange(3, 5);
        for (const to of [then, first, then] as const) {
          await turn(to);
          expect(box().value).toBe(words);
          // The cursor is in the box again, at the same place, and the sheet that holds the box is open.
          expect(document.activeElement).toBe(box());
          expect([box().selectionStart, box().selectionEnd]).toEqual([3, 5]);
          expect(box().closest("[hidden]")).toBeNull();
        }
        expect(saves()).toEqual([]);
        await act(async () => button("Done")!.click());
        await settle();
        expect(saves().map(([, init]) => JSON.stringify(JSON.parse(String(init!.body))))).toEqual([
          expect.stringContaining(words),
        ]);
      },
    );
  }

  it("Change What it’s worth: what is picked stays the same way", async () => {
    await open("desk");
    act(() => button("Change What it’s worth")!.click());
    const chip = () => named("Saves cost")[0]!;
    act(() => chip().click());
    await turn("phone");
    expect(chip().getAttribute("aria-pressed")).toBe("true");
    expect(chip().closest("[hidden]")).toBeNull();
    await turn("desk");
    expect(chip().getAttribute("aria-pressed")).toBe("true");
    expect(saves()).toEqual([]);
  });

  it("the assistant off: a desk draws no panel; back on the phone the sheet is open with the words, and the cursor stays", async () => {
    await open("phone", true);
    act(() => button("Change the title")!.click());
    type(box(), "Refunds take three weeks");
    phone = false;
    act(() => tellWidth.forEach((tell) => tell()));
    await settle();
    expect(host.querySelector(".ed")).toBeNull();
    const main = host.querySelector("textarea")!;
    act(() => main.focus());
    await turn("phone");
    expect(box().value).toBe("Refunds take three weeks");
    expect(box().closest("[hidden]")).toBeNull();
    expect(document.activeElement).toBe(main);
    expect(saves()).toEqual([]);
  });

  it("the cursor stays where it was when that is another box", async () => {
    await open("desk");
    act(() => button("Change Area")!.click());
    type(box(), "Operations");
    const main = host.querySelector("textarea")!;
    act(() => main.focus());
    await turn("phone");
    expect(box().value).toBe("Operations");
    expect(document.activeElement).toBe(main);
  });

  it("a title opened before Hide it and left as it was is not saved back with the name, after a turn", async () => {
    await open("desk");
    act(() => button("Change the title")!.click());
    expect(box().value).toBe(NAMED);
    await hideIt();
    await turn("phone");
    expect(box().value).toBe(NAMED);
    await act(async () => button("Done")!.click());
    await settle();
    expect(saves()).toEqual([]);
    expect(host.querySelector(".ed")).toBeNull();
    expect(text()).toContain(MASKED);
    expect(text()).not.toContain("Kiran Rao");
    act(() => button("Change the title")!.click());
    expect(box().value).toBe(MASKED); // opened again: the part as it is now, never the old words
  });

  it("what is typed stays while the draft is read after Hide it, with a turn in between", async () => {
    await open("desk");
    act(() => button("Change Area")!.click());
    holdReads = true;
    await hideIt();
    type(box(), "Operations");
    await turn("phone");
    await release();
    expect(box().value).toBe("Operations");
    expect(text()).toContain(MASKED);
    expect(text()).not.toContain("Kiran Rao");
  });

  it("Escape and Done drop the words with the box: opened again, it has the part's own", async () => {
    await open("desk");
    act(() => button("Change Area")!.click());
    type(box(), "Operations");
    await turn("phone");
    act(() => box().dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    expect(host.querySelector(".ed")).toBeNull();
    await turn("desk");
    expect(host.querySelector(".ed")).toBeNull();
    act(() => button("Change Area")!.click());
    expect(box().value).toBe("Investor service");
  });

  it("leaving the page drops the words: opened again, every part has its own", async () => {
    await open("desk");
    act(() => button("Change Area")!.click());
    type(box(), "Operations");
    await turn("phone");
    act(() => root.unmount());
    host.remove();
    await mount(false);
    act(() => (host.querySelector(".dpeek") as HTMLButtonElement).click());
    expect(host.querySelector(".ed")).toBeNull();
    act(() => button("Change Area")!.click());
    expect(box().value).toBe("Investor service");
  });
});
