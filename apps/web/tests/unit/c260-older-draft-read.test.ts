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
  emit(type: string, data: unknown) {
    for (const fn of this.on.get(type) ?? [])
      fn(new MessageEvent(type, { data: JSON.stringify(data) }) as Event);
  }
}

let server: { draft: Draft; place: InterviewPlace };
let reads: number;
/** While true, a read's reply waits in `waiting` with the draft it already took. */
let holdReads: boolean;
let waiting: (() => void)[];

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  FakeStream.all = [];
  server = { draft: building(), place: STARTED };
  reads = 0;
  holdReads = false;
  waiting = [];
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
        const asItWas = JSON.stringify(server.draft);
        if (holdReads) await new Promise<void>((go) => waiting.push(go));
        return new Response(asItWas, { status: 200 });
      }
      if (method === "POST" && url === `/api/drafts/${DRAFT}/interview` && body.action === "answer") {
        tell(String(body.text));
        server.place = { started: true, done: { [String(body.question)]: "answered" }, ended: null };
        return new Response(JSON.stringify({ interview: server.place, run_id: null, draft: server.draft }), {
          status: 200,
        });
      }
      if (method === "POST" && url === `/api/drafts/${DRAFT}/messages`) {
        tell(String(body.text));
        server.draft = { ...server.draft, run: { id: "r-2", state: "running" } };
        return new Response(
          JSON.stringify({ run_id: "r-2", draft: server.draft, message: server.draft.messages.at(-1) }),
          { status: 200 },
        );
      }
      if (method === "POST" && url === `/api/drafts/${DRAFT}/hidden/h-1/hide`) {
        const detail = { ...server.draft.hidden[0]!, state: "hidden" as const };
        server.draft = { ...server.draft, hidden: [detail] };
        return new Response(JSON.stringify(detail), { status: 200 });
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

async function mount(interview: boolean) {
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
      }),
    );
  });
  await settle();
}

/** The worker finishes the first telling's build, and the stream says so. */
async function runDone() {
  server.draft = { ...server.draft, parts: filled, ready: true, run: { id: "r-1", state: "done" } };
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

const text = () => host.textContent ?? "";
const button = (name: string) =>
  [...host.querySelectorAll("button")].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent ?? "").trim() === name,
  );

async function answer(words: string) {
  const box = host.querySelector(".iv input") as HTMLInputElement;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box, words);
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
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

  it("the finished draft still arrives: a read that came too late is asked again, once", async () => {
    await mount(true);
    holdReads = true;
    await runDone();
    await answer(ANSWER);
    const before = reads;
    await release();
    expect(reads).toBe(before + 1);
    await settle(60_000);
    expect(reads).toBe(before + 1);
    expect(text()).toContain(ANSWER);
  });

  it("with nothing newer on screen, the read after done is used as it is and not asked again", async () => {
    await mount(false);
    const before = reads;
    await runDone();
    expect(reads).toBe(before + 1);
    expect(text()).toContain(TITLE);
  });

  it("Hide it: the older read does not say the detail still shows", async () => {
    server.draft = {
      ...server.draft,
      hidden: [
        { id: "h-1", kind: "folio", masked: "Folio ••••89", state: "shown", reason: "made_up_example" },
      ],
    };
    await mount(false);
    act(() => (host.querySelector(".hidb") as HTMLButtonElement).click());
    holdReads = true;
    await runDone();
    await act(async () => button("Hide it")!.click());
    await settle();
    expect(button("Hide it")).toBeUndefined();
    expect(button("Show it")).toBeTruthy();
    await release();
    expect(button("Hide it")).toBeUndefined();
    expect(button("Show it")).toBeTruthy();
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
    const box = host.querySelector("textarea")!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, ANSWER);
      box.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => button("Add to your draft")!.click());
    await settle();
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
      const sent = { kind: "teamup", id: "t-1", ideaId: "IDEA-2026-001412", note: "", brought: [] };
      await act(async () => (sheet.options as TeamUp)[told]!(sent as unknown as TeamUpSent));
      expect(waiting).toHaveLength(1);
      await answer(ANSWER);
      expect(text()).toContain(ANSWER);
      await release();
      expect(text()).toContain(ANSWER);
    },
  );
});
