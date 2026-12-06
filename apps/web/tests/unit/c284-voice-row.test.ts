// @vitest-environment jsdom
/**
 * BLD-C284, the lead's ask of Sun 6 Dec 2026: once you are speaking, the next step is clear. In C-PROMPT (Home, S-04
 * and S-04B) while recording, the tool row reads from the left: "Stop" (its time shown, not read), the listening line,
 * then the screen's own send button at the right, on. There is no mic icon and no "+" while recording, and no
 * pause-and-resume. Stop stops: the words wait in the box to change or add to, and the send button sends them. Send
 * while recording stops, waits for the words, then sends. If the note fails, the words stay in the box and nothing is
 * sent. With S3 listening on a phone, the dock's Stop is the only one (`stopInDock`).
 *
 * Home's own tests are in s03-home.test.ts, and S3's in s04-variants.test.ts. Synthetic words only.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { act, createElement, type ReactElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Draft } from "@/lib/contracts";
import type { VoiceCaptureState } from "@/lib/voice-capture";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// The capture is an outside system: a small store, so a test moves it to recording, done or failed and the screen
// draws the new state (as s03-home.test.ts and s04-variants.test.ts do).
const v = vi.hoisted(() => ({
  state: { status: "idle", notice: null } as unknown,
  listeners: new Set<() => void>(),
  start: null as unknown as () => Promise<void>,
  stop: null as unknown as () => void,
}));
function setVoice(s: VoiceCaptureState) {
  v.state = s;
  for (const l of v.listeners) l();
}
vi.mock("@/lib/use-voice-capture", async () => {
  const React = await import("react");
  return {
    useVoiceCapture: () => {
      const state = React.useSyncExternalStore(
        (l: () => void) => {
          v.listeners.add(l);
          return () => v.listeners.delete(l);
        },
        () => v.state as VoiceCaptureState,
        () => v.state as VoiceCaptureState,
      );
      return {
        state,
        start: v.start,
        stop: v.stop,
        reset: () => setVoice({ status: "idle", notice: null }),
        noticeShown: () => undefined,
      };
    },
  };
});
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push, refresh: vi.fn() }),
  usePathname: () => "/share",
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: unknown }) =>
    createElement("a", { href, ...rest }, children as never),
}));

const { Prompt, PROMPT_COPY } = await import("@/components/compose/prompt");
type PromptProps = import("@/components/compose/prompt").PromptProps;
const { Compose } = await import("@/app/share/compose");
const { VOICE_LISTENING } = await import("@/lib/voice-capture");

const DRAFT = "284c2a8e-3b4d-4e5f-8a9b-0c1d2e3f4a5b";
const STREAM = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
const WORDS = "Visitors wait at reception because no meeting room shows as free on the screen.";
const TYPED = "It happens every morning.";
const HEARD = "Front desk pe roz subah das log khade rehte hain";
const NOTE = {
  streamId: STREAM,
  text: HEARD,
  spans: [],
  textEn: "Ten people stand at the front desk every morning",
  enLabel: "Typed up in English",
  seconds: 14,
  endedBy: "person",
  hiddenCount: 0,
  translated: true,
  translationFailure: null,
  lang: "hi-IN",
  language: "Hindi",
  summary: "Voice message, 14 seconds, in Hindi",
};
const RECORDING: VoiceCaptureState = {
  status: "recording",
  seconds: 14,
  maxSeconds: 180,
  text: HEARD,
  spans: [],
};

let host: HTMLDivElement;
let root: Root;

beforeEach(() => {
  v.state = { status: "idle", notice: null };
  v.listeners.clear();
  v.start = vi.fn(async () => undefined);
  v.stop = vi.fn();
  push.mockClear();
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** The accessible name as a screen reader gets it: aria-label, or the words that are not aria-hidden. */
function nameOf(el: Element): string {
  const label = el.getAttribute("aria-label");
  if (label !== null) return label;
  const read = (n: Node): string =>
    n.nodeType === Node.TEXT_NODE
      ? (n.textContent ?? "")
      : n instanceof Element && n.getAttribute("aria-hidden") === "true"
        ? ""
        : [...n.childNodes].map(read).join("");
  return read(el).replace(/\s+/g, " ").trim();
}
const named = (name: string) =>
  [...host.querySelectorAll("button, a")].filter((b) => nameOf(b) === name) as HTMLElement[];

/** The tool row from the left: "+", "stop", "line" (the listening or key line), "mic", "send". */
function toolRow(): string[] {
  const foot = host.querySelector(".cfoot")!;
  const out: string[] = [];
  for (const el of foot.children) {
    if (el.classList.contains("vh")) continue; // said, not seen
    if (el.matches(".attach-w, .attach-btn")) out.push("+");
    else if (el.classList.contains("vstop")) out.push("stop");
    else if (el.classList.contains("cnt")) out.push("line");
    else if (el.classList.contains("mic2") && !el.classList.contains("hid")) out.push("mic");
    else if (el.classList.contains("sendw")) out.push("send");
  }
  return out;
}

// ── C-PROMPT while recording ─────────────────────────────────────────────────────────────────────────────────────

type Calls = { send: number; start: number; stop: number; after: number };

/** Props this build adds (`onSendAfterStop`, `stopInDock`) pass as data, so the test compiles before them (red first). */
type Over = Partial<PromptProps> & Record<string, unknown>;

function promptEl(calls: Calls, voice: VoiceCaptureState, over: Over = {}): ReactElement {
  const props = {
    value: TYPED,
    onChange: () => undefined,
    onSend: () => (calls.send += 1),
    onSendAfterStop: () => (calls.after += 1),
    sendLabel: "Add to your draft",
    label: PROMPT_COPY.moreLabel,
    placeholder: "",
    device: "desktop",
    attach: createElement(
      "span",
      { className: "attach-w" },
      createElement("button", { type: "button", className: "attach-btn", "aria-label": "Add files" }, "+"),
    ),
    voice: {
      state: voice,
      start: () => (calls.start += 1),
      stop: () => (calls.stop += 1),
      noticeShown: () => undefined,
    },
    ...over,
  } as PromptProps;
  return createElement(Prompt, props);
}

function prompt(voice: VoiceCaptureState, over: Over = {}) {
  const calls: Calls = { send: 0, start: 0, stop: 0, after: 0 };
  act(() => root.render(promptEl(calls, voice, over)));
  return {
    calls,
    again: (next: VoiceCaptureState, more: Over = {}) =>
      act(() => root.render(promptEl(calls, next, { ...over, ...more }))),
  };
}

describe("BLD-C284 C-PROMPT.voice while recording: Stop on the left, the screen's send on the right", () => {
  it("the row reads Stop, the listening line, then send; no mic and no '+' while recording", () => {
    prompt(RECORDING);
    expect(toolRow()).toEqual(["stop", "line", "send"]);
    expect(host.querySelector(".cfoot .cnt")!.textContent).toBe(VOICE_LISTENING);
    expect(host.querySelector(".mic2"), "no mic icon while recording").toBeNull();
    expect(host.querySelector(".attach-w"), "the '+' steps aside").toBeNull();
    expect(host.querySelector(".stopi"), "no stop icon in the round button").toBeNull();
  });

  it("Stop is named exactly 'Stop'; its time shows ('Stop, 0:14') but is not read; no aria-pressed", () => {
    prompt(RECORDING);
    const stops = [...host.querySelectorAll(".cfoot .vstop")];
    expect(stops).toHaveLength(1);
    const stop = stops[0]!;
    expect(stop.tagName).toBe("BUTTON");
    expect(stop.getAttribute("type")).toBe("button");
    expect(nameOf(stop)).toBe("Stop");
    expect(stop.textContent!.replace(/\s+/g, " ").trim()).toBe("Stop, 0:14");
    const unread = [...stop.querySelectorAll('[aria-hidden="true"]')]
      .map((el) => el.textContent ?? "")
      .join("");
    expect(unread, "the time is in the part that is not read").toContain("0:14");
    expect(stop.hasAttribute("aria-pressed")).toBe(false);
    expect(stop.hasAttribute("aria-label")).toBe(false); // the visible word is the name (WCAG 2.5.3)
  });

  it("Stop's word and its time are one piece, so the row's gap never lands before the comma (lane D, walk 7)", () => {
    prompt(RECORDING);
    const stop = host.querySelector(".cfoot .vstop")!;
    // The button lays its children out with a gap: the square, then one label holding "Stop" and ", 0:14".
    const parts = [...stop.childNodes].filter(
      (n) => n.nodeType !== Node.TEXT_NODE || (n.textContent ?? "").trim() !== "",
    );
    expect(parts).toHaveLength(2);
    expect((parts[0] as Element).classList.contains("stopsq")).toBe(true);
    expect(parts[1]!.nodeType).toBe(Node.ELEMENT_NODE);
    expect(parts[1]!.textContent).toBe("Stop, 0:14");
  });

  it("the send button is on, with the screen's own name and its arrow", () => {
    prompt(RECORDING);
    const send = host.querySelector(".cfoot .sendw .send")!;
    expect(nameOf(send)).toBe("Add to your draft");
    expect(send.classList.contains("on")).toBe(true);
    expect(send.getAttribute("aria-disabled")).toBeNull();
    expect(send.querySelector("svg.arrow")).toBeTruthy();
    expect(named("Type or speak first")).toHaveLength(0);
  });

  it("Stop stops, and nothing is sent", () => {
    const { calls } = prompt(RECORDING);
    act(() => (host.querySelector(".cfoot .vstop") as HTMLButtonElement).click());
    expect(calls).toEqual({ send: 0, start: 0, stop: 1, after: 0 });
  });

  it("send while recording stops it and asks the screen to send once the words are in", () => {
    const { calls } = prompt(RECORDING);
    act(() => (host.querySelector(".cfoot .sendw .send") as HTMLButtonElement).click());
    expect(calls).toEqual({ send: 0, start: 0, stop: 1, after: 1 });
  });

  it("asking for the microphone: Stop with no time yet; the last words on their way: Stop is busy", () => {
    const { again } = prompt({ status: "asking" });
    expect(toolRow()).toEqual(["stop", "line", "send"]);
    const asking = host.querySelector(".cfoot .vstop")!;
    expect(asking.textContent!.trim()).toBe("Stop");
    again({ status: "sending", seconds: 21, text: HEARD, spans: [] });
    const sending = host.querySelector(".cfoot .vstop")!;
    expect(nameOf(sending)).toBe("Stop");
    expect(sending.getAttribute("aria-busy")).toBe("true");
  });

  it("each screen keeps its own send name: Home's (a button while recording), S-04's", () => {
    prompt(RECORDING, { sendLabel: "Continue to Share a problem", sendHref: "/share", value: "" });
    expect(named("Continue to Share a problem")).toHaveLength(1);
    expect(named("Continue to Share a problem")[0]!.tagName).toBe("BUTTON");
    act(() => root.unmount());
    root = createRoot(host);
    prompt(RECORDING, { sendLabel: "Start my draft", value: "" });
    expect(named("Start my draft")).toHaveLength(1);
    expect(named("Start my draft")[0]!.getAttribute("aria-disabled")).toBeNull();
  });

  it("S3: with the dock's Stop on screen (`stopInDock`) the box has none of its own", () => {
    prompt(RECORDING, { stopInDock: true, device: "phone" });
    expect(host.querySelector(".cfoot .vstop")).toBeNull();
    expect(toolRow()).toEqual(["line", "send"]);
  });

  it("once stopped: the words wait, editable; the mic and the '+' come back; Stop goes", () => {
    const { again } = prompt(RECORDING);
    again({ status: "idle", notice: null }, { value: `${TYPED} ${HEARD}` });
    expect(toolRow()).toEqual(["+", "line", "mic", "send"]);
    expect(host.querySelector(".vstop")).toBeNull();
    const box = host.querySelector("textarea")!;
    expect(box.readOnly).toBe(false);
    expect(box.value).toBe(`${TYPED} ${HEARD}`);
  });

  it("focus: from the round mic to Stop as it starts; from Stop to the box's end as it stops (WCAG 2.4.3)", () => {
    const { again } = prompt({ status: "idle", notice: null }, { value: "", micFirst: true });
    const round = named(PROMPT_COPY.tapToSpeak)[0]!;
    act(() => round.focus());
    again({ status: "recording", seconds: 0, maxSeconds: 180, text: "", spans: [] });
    const stop = host.querySelector(".cfoot .vstop") as HTMLButtonElement;
    expect(document.activeElement).toBe(stop);
    again({ status: "idle", notice: null }, { value: HEARD });
    const box = host.querySelector("textarea")!;
    expect(document.activeElement).toBe(box);
    expect(box.selectionStart).toBe(HEARD.length);
    expect(box.selectionEnd).toBe(HEARD.length);
  });
});

// ── S-04B: send while recording, then the words go ──────────────────────────────────────────────────────────────

function draft(): Draft {
  return {
    id: DRAFT,
    owner_id: "u-1",
    channel: "web",
    messages: [
      {
        id: "m-1",
        text: WORDS,
        at: "2026-12-06T05:00:00.000Z",
        at_label: "Just now",
        device: "laptop",
        via: "typed",
        files: [],
        spans: [],
      },
    ],
    parts: {
      title: { state: "filled", value: "Visitors wait at reception for a free room" },
      summary: { state: "filled", value: "No room shows as free, so visitors wait." },
      often: { state: "filled", value: null },
      who: { state: "filled", value: ["Visitors"] },
      value: { state: "filled", value: ["saves_time"] },
      area: { state: "filled", value: "Facilities" },
      similar: { state: "filled", value: [] },
    },
    hidden: [],
    sorting: {} as Draft["sorting"],
    files: [],
    step: "tell",
    saved_at: new Date().toISOString(),
    saved_on: { device: "laptop", this_device: true },
    saved_labels: null,
    ready: true,
    min_chars: 30,
    char_count: WORDS.length,
    receipt: [],
    suggestions: [],
    run: { id: "r-0", state: "done" },
  };
}

type Sent = { method: string; url: string; key: string | null; body: Record<string, unknown> };

describe("BLD-C284 C-PROMPT.voice: Stop's focus ring (WCAG 2.4.7)", () => {
  it("Stop has the ring the mic and the send button have, in its own rule", () => {
    const css = readFileSync(path.resolve(__dirname, "../../src/app/share/compose.css"), "utf8");
    const ring = (selector: string) => {
      const at = css.indexOf(`${selector} {`);
      expect(at, `a rule for ${selector}`).toBeGreaterThanOrEqual(0);
      const body = css.slice(at, css.indexOf("}", at));
      return [/outline:\s*([^;]+);/.exec(body)?.[1], /outline-offset:\s*([^;]+);/.exec(body)?.[1]];
    };
    expect(ring(".cz .vstop:focus-visible")).toEqual(ring(".cz :is(.mic2, .send):focus-visible"));
    expect(ring(".cz .vstop:focus-visible")).toEqual(["2px solid var(--blue)", "2px"]);
  });
});

describe("BLD-C284 S-04B: send while recording, then the typed words and the note go, each its own message", () => {
  let sent: Sent[];

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    sent = [];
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
        const s: Sent = {
          method: init.method ?? "GET",
          url: String(input),
          key: new Headers(init.headers).get("Idempotency-Key"),
          body: typeof init.body === "string" ? JSON.parse(init.body) : {},
        };
        sent.push(s);
        if (s.method === "POST" && s.url === `/api/drafts/${DRAFT}/messages`)
          return new Response(
            JSON.stringify({ run_id: "r-9", message: { id: `m-${sent.length}` }, draft: draft() }),
            { status: 202 },
          );
        return new Response(JSON.stringify(draft()), { status: 200 });
      }),
    );
  });

  // 1 ms a tick, not 0: the fake clock gives a 0 ms timer set during a tick 1 ms (vitest's fake timers), and the send
  // that a note asks for is set as the screen settles inside one, so a 0 ms advance would never reach it.
  async function settle() {
    for (let i = 0; i < 4; i++)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1);
      });
  }
  async function showTellIt() {
    await act(async () => {
      root.render(createElement(Compose, { firstName: "Kavya", draftId: DRAFT }));
    });
    await settle();
  }
  const box = () => host.querySelector(".cdock textarea") as HTMLTextAreaElement;
  function type(value: string) {
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box(), value);
      box().dispatchEvent(new Event("input", { bubbles: true }));
    });
  }
  const posts = () => sent.filter((s) => s.method === "POST");

  it("Add to your draft while recording: it stops, waits for the note, then sends both, in order", async () => {
    await showTellIt();
    type(TYPED);
    act(() => setVoice(RECORDING));
    await settle();
    const send = named("Add to your draft")[0]!;
    expect(send.getAttribute("aria-disabled")).toBeNull();
    await act(async () => send.click());
    expect(v.stop).toHaveBeenCalledTimes(1);
    expect(posts(), "nothing goes before the words are in").toHaveLength(0);

    act(() => setVoice({ status: "sending", seconds: 14, text: HEARD, spans: [] }));
    await settle();
    expect(posts()).toHaveLength(0);
    act(() => setVoice({ status: "done", note: NOTE } as VoiceCaptureState));
    await settle();
    expect(posts().map((p) => [p.body.via, p.body.text, p.body.stream_id])).toEqual([
      ["typed", TYPED, undefined],
      ["voice", HEARD, STREAM],
    ]);
    expect(posts()[0]!.key).not.toBe(posts()[1]!.key);
    expect(box().value, "the box is free again").toBe("");
  });

  it("if the note fails, nothing is sent and every word stays in the box", async () => {
    await showTellIt();
    type(TYPED);
    act(() => setVoice(RECORDING));
    await settle();
    await act(async () => named("Add to your draft")[0]!.click());
    act(() =>
      setVoice({ status: "failed", reason: "stream_lost", text: HEARD, spans: [] } as VoiceCaptureState),
    );
    await settle();
    expect(posts()).toHaveLength(0);
    expect(box().value).toBe(`${TYPED} ${HEARD}`);
    // A later note is not sent by that old press: the person sends when ready.
    act(() =>
      setVoice({
        status: "done",
        note: { ...NOTE, streamId: "1b2c3d4e-5f60-4b7c-9d8e-0f1a2b3c4d5e" },
      } as VoiceCaptureState),
    );
    await settle();
    expect(posts()).toHaveLength(0);
  });

  it("Stop, then add words by hand, then send: the typed words, the note and the added words go", async () => {
    await showTellIt();
    act(() => setVoice(RECORDING));
    await settle();
    await act(async () => (host.querySelector(".cfoot .vstop") as HTMLButtonElement).click());
    expect(v.stop).toHaveBeenCalledTimes(1);
    act(() => setVoice({ status: "done", note: NOTE } as VoiceCaptureState));
    await settle();
    expect(posts(), "Stop sends nothing").toHaveLength(0);
    expect(box().value).toBe(HEARD);
    type(`${HEARD} Mostly on Mondays.`);
    await act(async () => named("Add to your draft")[0]!.click());
    await settle();
    expect(posts().map((p) => [p.body.via, p.body.text, p.body.stream_id])).toEqual([
      ["voice", `${HEARD} Mostly on Mondays.`, STREAM],
    ]);
  });
});
