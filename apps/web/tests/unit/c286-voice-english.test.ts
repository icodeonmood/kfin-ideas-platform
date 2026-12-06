// @vitest-environment jsdom
/**
 * BLD-C286, DEC-169 (the lead, Sun 6 Dec 2026): "when mic is switched on it shows only recording bar with a dynamic
 * clock of the recording time (since it started), then once i stop it, it should transcribe the entire thing to
 * english and put it in prompt box - there can be subtle loading transitions in the bottom bar of prompt box while it
 * is doing the activity". In C-PROMPT (Home, S-04, S-04B):
 *
 * - while recording, the row is the recording bar only: Stop with its clock from 0:00, then the listening line; no
 *   send button, no mic icon, no "+", and no words in the box until the note is in;
 * - after Stop, the row says "Typing it up in English…" (said once, politely) over a quiet moving bar that stands
 *   still when the person asks for less motion; no Stop and no send while it works;
 * - then the screen puts the English words in the box, editable, with no English copy under it, and the focus goes
 *   to the box's end.
 *
 * Synthetic words only.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { act, createElement, type ReactElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { VoiceCaptureState } from "@/lib/voice-capture";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const { Prompt, PROMPT_COPY } = await import("@/components/compose/prompt");
type PromptProps = import("@/components/compose/prompt").PromptProps;
const { VOICE_LISTENING } = await import("@/lib/voice-capture");

const TYPED = "It happens every morning.";
const HEARD = "Ten people stand at the front desk every morning"; // what translate mode hands back: English
const TYPING_UP = "Typing it up in English…";

const recording = (seconds: number, text = HEARD): VoiceCaptureState => ({
  status: "recording",
  seconds,
  maxSeconds: 180,
  text,
  spans: [],
});
const SENDING: VoiceCaptureState = { status: "sending", seconds: 14, text: HEARD, spans: [] };

let host: HTMLDivElement;
let root: Root;

beforeEach(() => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

/** The tool row from the left, as c284-voice-row.test.ts reads it, plus the typing-up line. */
function toolRow(): string[] {
  const foot = host.querySelector(".cfoot")!;
  const out: string[] = [];
  for (const el of foot.children) {
    if (el.classList.contains("vh")) continue; // said, not seen
    if (el.matches(".attach-w, .attach-btn")) out.push("+");
    else if (el.classList.contains("vstop")) out.push("stop");
    else if (el.classList.contains("vtyping")) out.push("typing");
    else if (el.classList.contains("cnt")) out.push("line");
    else if (el.classList.contains("mic2") && !el.classList.contains("hid")) out.push("mic");
    else if (el.classList.contains("sendw") && el.querySelector(".send")) out.push("send");
  }
  return out;
}

type Calls = { send: number; start: number; stop: number };

function promptEl(calls: Calls, voice: VoiceCaptureState, over: Partial<PromptProps> = {}): ReactElement {
  const props = {
    value: TYPED,
    onChange: () => undefined,
    onSend: () => (calls.send += 1),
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

function prompt(voice: VoiceCaptureState, over: Partial<PromptProps> = {}) {
  const calls: Calls = { send: 0, start: 0, stop: 0 };
  act(() => root.render(promptEl(calls, voice, over)));
  return {
    calls,
    again: (next: VoiceCaptureState, more: Partial<PromptProps> = {}) =>
      act(() => root.render(promptEl(calls, next, { ...over, ...more }))),
  };
}

const box = () => host.querySelector("textarea")!;
const stopButton = () => host.querySelector<HTMLButtonElement>(".cfoot .vstop");

describe("BLD-C286 C-PROMPT.voice while recording: the recording bar only (DEC-169)", () => {
  it("the row is Stop then the listening line: no send, no mic, no '+'", () => {
    prompt(recording(14));
    expect(toolRow()).toEqual(["stop", "line"]);
    expect(host.querySelector(".cfoot .cnt")!.textContent).toBe(VOICE_LISTENING);
    expect(host.querySelector(".cfoot .send"), "no send while recording").toBeNull();
  });

  it("the clock runs from the start, 0:00, before any words are heard", () => {
    const p = prompt(recording(0, ""));
    expect(stopButton()!.textContent).toBe("Stop, 0:00");
    p.again(recording(1, ""));
    expect(stopButton()!.textContent).toBe("Stop, 0:01");
    p.again(recording(75, ""));
    expect(stopButton()!.textContent).toBe("Stop, 1:15");
  });

  it("no words appear in the box while recording: it keeps what was typed, and the mirror too", () => {
    prompt(recording(14));
    expect(box().value).toBe(TYPED);
    expect(host.querySelector(".mirror")!.textContent).not.toContain("front desk");
  });

  it("asking for the microphone: Stop, still no send", () => {
    prompt({ status: "asking" });
    expect(toolRow()).toEqual(["stop", "line"]);
  });
});

describe("BLD-C286 C-PROMPT.voice after Stop: 'Typing it up in English…' in the row (DEC-169)", () => {
  it("the row reads the typing-up line only: no Stop, no send, no mic, no '+'", () => {
    prompt(SENDING);
    expect(toolRow()).toEqual(["typing"]);
    expect(host.querySelector(".cfoot .vtyping")!.textContent).toBe(TYPING_UP);
    expect(PROMPT_COPY.typingUp).toBe(TYPING_UP);
  });

  it("it is said once, politely, by the row's own status (there from the start, as 'Listening' is); the bar is not read", () => {
    const p = prompt(recording(14));
    const said = host.querySelector('.cfoot .vh[role="status"]')!;
    expect(said.textContent).toBe(VOICE_LISTENING);
    p.again(SENDING);
    expect(host.querySelector('.cfoot .vh[role="status"]'), "the same live region, not a new one").toBe(said);
    expect(said.textContent).toBe(TYPING_UP);
    expect(host.querySelectorAll('[role="status"], [aria-live]')).toHaveLength(1);
    expect(host.querySelector(".cfoot .vtyping .vbar")!.getAttribute("aria-hidden")).toBe("true");
  });

  it("the words still are not in the box while it works", () => {
    prompt(SENDING);
    expect(box().value).toBe(TYPED);
  });

  it("from Stop to the box's end: the focus goes to the box as Stop goes (WCAG 2.4.3)", () => {
    const p = prompt(recording(14));
    stopButton()!.focus();
    expect(document.activeElement).toBe(stopButton());
    p.again(SENDING);
    expect(document.activeElement).toBe(box());
    expect(box().selectionStart).toBe(TYPED.length);
  });

  it("once the note is in: the mic, the '+' and the send come back, and no English line under the box", () => {
    const p = prompt(SENDING);
    p.again({ status: "idle", notice: null }, { value: `${TYPED} ${HEARD}`, english: null });
    expect(toolRow()).toEqual(["+", "line", "mic", "send"]); // the line is the key hint's place, empty here
    expect(host.querySelector(".cen"), "no English copy: the words are English").toBeNull();
  });
});

describe("BLD-C286 the moving bar stands still for less motion (C-PROMPT.voice, WCAG 2.3.3)", () => {
  const css = readFileSync(path.join(process.cwd(), "src/app/share/compose.css"), "utf8");
  it("the bar moves, in its own rule", () => {
    expect(css).toMatch(/\.cz \.vtyping \.vbar[^{]*\{[^}]*animation:/);
  });
  it("and under prefers-reduced-motion it has no animation", () => {
    const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reduced).toMatch(/\.cz \.vtyping \.vbar[^{]*\{[^}]*animation:\s*none/);
  });
});

describe("BLD-C286 lane D's review (7 Dec): the typing-up line in the box's row", () => {
  it("while it is typed up, the box's description is the typing-up line: aria-describedby points at it (WCAG 1.3.1)", () => {
    prompt(SENDING);
    const help = box().getAttribute("aria-describedby")!;
    expect(document.getElementById(help), "the box's description is on the page").toBe(
      host.querySelector(".cfoot .vtyping"),
    );
  });

  it("on a screen with no '+', the typing-up line starts where Stop stood: the foot keeps its tool row", () => {
    const p = prompt(recording(14), { attach: undefined });
    expect(host.querySelector(".cfoot")!.classList.contains("tools"), "with Stop").toBe(true);
    p.again(SENDING);
    expect(host.querySelector(".cfoot")!.classList.contains("tools"), "with the typing-up line").toBe(true);
  });
});

describe("BLD-C286 lane D's review (7 Dec): the S3 dock's Stop and typing-up line (compose.css)", () => {
  const css = readFileSync(path.join(process.cwd(), "src/app/share/compose.css"), "utf8");
  it("the typing-up line sits in the dock's centre: no auto margin pulls it to the left", () => {
    expect(css).toMatch(/\.dock \.vdock\.typing \.vtyping\s*\{[^}]*margin:\s*0;/);
  });
  it("the dock's Stop keeps its place as its clock runs: tabular figures", () => {
    expect(css).toMatch(/\.dock \.vdock \.stopb\s*\{[^}]*font-variant-numeric:\s*tabular-nums/);
  });
});
