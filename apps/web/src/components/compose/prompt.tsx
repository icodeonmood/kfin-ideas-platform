"use client";
/**
 * C-PROMPT: the box where a problem is told (S-04, S-04B; BLD-C124). The person's words stay exactly as typed; a
 * mirror behind the text underlines each hidden detail (C-HIDDEN.where/1) and the phrase a draft part came from.
 * Enter sends, Shift and Enter adds a line (C-PROMPT.keys). Speaking (C-PROMPT.voice) runs on `useVoiceCapture`:
 * recording starts only when the person presses the mic, the words appear in the box as they are heard, and the
 * blocked warning sits under the box as an alert. Copy is the boards' (reference/copy/Compose.md, PhoneCompose.md).
 * The tool row reads, from the left: the "+" (`attach`, DEC-124), the key hint, then the mic and the round button at
 * the right; Move to Review is never in it (Tell it's bar holds it, DEC-166). Files show as rows above the
 * words (`files`) and the picker opens between the words and the tool row (`picker`), as the Home board draws them.
 * While recording (BLD-C286, DEC-169, the lead's ask of 6 Dec 2026) the row is the recording bar only: "Stop" with
 * its clock from 0:00 (BLD-C284), then the listening line; no send button, no mic icon and no "+", and no words in
 * the box. After Stop the row says "Typing it up in English…" over a quiet moving bar (still for less motion) while
 * the whole note is typed up in English; then the screen puts the words in the box, editable. Focus goes from the
 * round mic to Stop, and from Stop to the end of the box.
 */
import { forwardRef, useEffect, useId, useImperativeHandle, useRef, useState, type ReactNode } from "react";

import {
  IconArrowUp,
  IconCall,
  IconLoop,
  IconMic,
  IconMicOff,
  IconScreens,
  IconWave,
} from "@/components/compose/icons";
import type { HiddenSpan } from "@/lib/contracts";
import { segments } from "@/lib/compose/hidden";
import { VOICE_LISTENING, type VoiceCaptureState } from "@/lib/voice-capture";
import { VOICE_EN_LABEL } from "@/lib/voice-stream";

export const PROMPT_COPY = {
  firstLabel: "Describe the problem",
  firstPlaceholder:
    "For example: when a redemption is rejected, the SMS only gives a code, so investors call the branch to ask what it means.",
  firstPlaceholderPhone:
    "For example: the rejection SMS only gives a code, so investors call the branch to ask what it means.",
  moreLabel: "Add a detail, like how often it happens or what you tried",
  keys: "Enter starts your draft. Shift and Enter for a new line.",
  help: "Say it in whichever language feels most natural to you.",
  tapToSpeak: "Tap to start speaking",
  notRecording: "Not recording until you do",
  speakInstead: "Speak instead",
  sayInstead: "Say it instead",
  stopAndUse: "Stop, and use what you said",
  /** BLD-C284: the recording's Stop in the box's row; its time shows beside it, not read */
  stop: "Stop",
  /** BLD-C286, DEC-169: after Stop, while the note is typed up (To confirm later) */
  typingUp: "Typing it up in English…",
  typeOrSpeak: "Type or speak first",
  micBlocked: "Microphone blocked",
  startersLabel: "Or start from one of these",
} as const;

/** C-PROMPT.anatomy/3: the label, and the opener it puts in the box (the prototype's own words). */
export const STARTERS: { label: string; opener: string; icon: ReactNode }[] = [
  {
    label: "A step customers keep calling about",
    opener: "Customers keep calling us about ",
    icon: <IconCall />,
  },
  {
    label: "Something we redo by hand every month",
    opener: "Every month we redo this by hand: ",
    icon: <IconLoop />,
  },
  {
    label: "A screen that asks for the same thing twice",
    opener: "This screen asks for the same thing twice: ",
    icon: <IconScreens />,
  },
];

/** The phone's four sentence starters (PhoneCompose.md, state Empty). */
export const PHONE_STARTERS = [
  "Every day I have to",
  "Investors keep calling us about",
  "We find out too late when",
  "It takes too long to",
] as const;

export type PromptVoice = {
  state: VoiceCaptureState;
  start(): void;
  stop(): void;
  /** The screen showed VOICE_NOTICE (the hook marks it seen only after that). */
  noticeShown(): void;
};

export type PromptProps = {
  value: string;
  onChange(value: string): void;
  onSend(): void;
  /** Ctrl or ⌘ with Enter: on to Check it, when the draft is ready (C-PROMPT.keys/2). */
  onModEnter?(): void;
  /** The send button's name: "Start my draft", "Add to your draft", "Queue it for your draft". */
  sendLabel: string;
  label: string;
  placeholder: string;
  /** Show "Enter starts your draft. Shift and Enter for a new line." once there is text (first message only). */
  keyHint?: boolean;
  /** Hidden details in the box's text, when the text is what was saved. */
  spans?: HiddenSpan[] | null;
  /** The phrase a focused draft part came from, underlined in the box. */
  source?: { start: number; end: number } | null;
  voice?: PromptVoice | null;
  device: "desktop" | "phone";
  /** The empty first box: the round button is the microphone, with "Tap to start speaking" (S-04.empty/1). */
  micFirst?: boolean;
  /** The English copy of a voice note in another language, under the box (L-DRAFT.voice/4); one line per note
   * when the box holds several (BLD-C150). A note made since DEC-169 is in English already and has none. */
  english?: string | readonly string[] | null;
  /** C-PROMPT.anatomy/2: the "+" that opens the attach picker (DEC-124, C-FILE.uploader), first in the tool row. */
  attach?: ReactNode;
  /** C-PROMPT.attach: the files and links in the box, as rows above the words (the Home board's `attachments`). */
  files?: ReactNode;
  /** The attach picker, open between the words and the tool row (Home.md, `attachments=Picker open`). */
  picker?: ReactNode;
  /** Lines under the box (help, starters), in the screen's words. */
  children?: ReactNode;
  className?: string;
  sending?: boolean;
  /** Home (S-03): with words in the box the round button is a link on to Tell it, named by `sendLabel`
   * ("Continue to Share a problem", Home.md); a click sends (`onSend`) instead of following it. */
  sendHref?: string;
  /** S3 listening on a phone: the dock holds the Stop and the typing-up line, so the box shows none of its own
   * (BLD-C284, BLD-C286). */
  stopInDock?: boolean;
};

/** "0:14": minutes and seconds of a voice note so far. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function Mirror({
  text,
  spans,
  source,
}: {
  text: string;
  spans?: HiddenSpan[] | null;
  source?: PromptProps["source"];
}) {
  const segs = segments(text, spans ?? []);
  return (
    <div className="mirror" aria-hidden="true">
      {segs.map((s) => {
        const src = source && s.at < source.end && s.at + s.text.length > source.start;
        const cls = [s.kind ? "pii" : "", src ? "src" : ""].filter(Boolean).join(" ");
        return cls ? (
          <span key={s.at} className={cls}>
            {s.text}
          </span>
        ) : (
          <span key={s.at}>{s.text}</span>
        );
      })}
      {"​"}
    </div>
  );
}

export const Prompt = forwardRef<HTMLTextAreaElement, PromptProps>(function Prompt(props, ref) {
  const {
    value,
    onChange,
    onSend,
    onModEnter,
    sendLabel,
    label,
    placeholder,
    keyHint,
    spans,
    source,
    voice,
    device,
    micFirst,
    english,
    attach,
    files,
    picker,
    children,
    className,
    sending,
    sendHref,
    stopInDock,
  } = props;
  const id = useId();
  // Typed once (BLD-C240): the hint never comes back after the box is cleared, as the board's `!draft && !typed`.
  const [typed, setTyped] = useState(false);
  const v = voice?.state ?? null;
  const status = v?.status ?? "idle";
  // Listening (Stop on screen), then finishing (the note typed up in English); "recording" is both (DEC-169).
  const listening = status === "recording" || status === "asking";
  const finishing = status === "sending";
  const recording = listening || finishing;
  const blocked = v?.status === "blocked" ? v : null;
  const has = value.trim().length > 0;
  const notice = v?.status === "idle" ? v.notice : null;
  // No words in the box while recording: the note is typed up in English after Stop, then the screen puts it in.
  const shown = value;

  useEffect(() => {
    if (notice) voice?.noticeShown();
  }, [notice, voice]);

  const micLabel = blocked
    ? PROMPT_COPY.micBlocked
    : device === "phone"
      ? PROMPT_COPY.sayInstead
      : PROMPT_COPY.speakInstead;
  const roundIsMic = Boolean(voice) && micFirst && !has && !recording && !blocked;
  // While the words are sending the small mic does nothing, and says so as Send does (lane D, BLD-C232).
  const micInert = Boolean(sending) && !recording;
  const canSend = has && !recording && !sending;
  const seconds = v && v.status === "recording" ? v.seconds : null;

  // Focus follows the row (WCAG 2.4.3): the round mic that started it goes, so Stop takes the focus; Stop goes as
  // it stops, so the box takes it, the cursor at the end, ready for words by hand.
  const box = useRef<HTMLTextAreaElement | null>(null);
  const stopRef = useRef<HTMLButtonElement>(null);
  useImperativeHandle(ref, () => box.current as HTMLTextAreaElement, []); // the screen's ref is the same box
  const stopShown = Boolean(voice) && listening && !stopInDock;
  const wasStop = useRef(stopShown);
  useEffect(() => {
    if (wasStop.current === stopShown) return;
    wasStop.current = stopShown;
    const active = document.activeElement;
    if (active && active !== document.body) return; // the person is somewhere else on the page
    if (stopShown) stopRef.current?.focus();
    else if (box.current) {
      const el = box.current;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
    }
  }, [stopShown]);
  const englishLines = english ? (typeof english === "string" ? [english] : english) : [];

  const stop =
    voice && stopShown ? (
      <button ref={stopRef} type="button" className="vstop" onClick={() => voice.stop()}>
        <span className="stopsq" aria-hidden="true" />
        {/* One label: the button's gap sits after the square, never between "Stop" and its time (lane D, walk 7). */}
        <span className="vlbl">
          {PROMPT_COPY.stop}
          {seconds !== null ? (
            <span className="vtime" aria-hidden="true">
              , {clock(seconds)}
            </span>
          ) : null}
        </span>
      </button>
    ) : null;
  // After Stop, while the note is typed up: the line over a quiet moving bar (said by the row's status below).
  const typingUp =
    voice && finishing && !stopInDock ? (
      // The box's description while it works, in the help line's place (WCAG 1.3.1; lane D's review of 7 Dec).
      <p className="vtyping" id={`${id}-help`}>
        <span className="vbar" aria-hidden="true" />
        {PROMPT_COPY.typingUp}
      </p>
    ) : null;

  // Not while recording: Stop is its own button then (BLD-C284), so the mic only starts, never toggles.
  const mic =
    voice && !recording ? (
      <button
        type="button"
        className={`mic2${blocked ? " blk" : ""}${roundIsMic ? " hid" : ""}${micInert ? " dim" : ""}`}
        aria-disabled={micInert ? true : undefined}
        aria-label={micLabel}
        title={micLabel}
        onClick={() => {
          if (!micInert) voice.start();
        }}
      >
        {blocked ? <IconMicOff /> : <IconMic />}
      </button>
    ) : null;

  return (
    // `picking` while the picker is open, so a screen can style around it without :has() (Firefox 111, the floor).
    <div className={`cbox prompt${picker ? " picking" : ""}${className ? ` ${className}` : ""}`}>
      {files}
      <div className="tx">
        {/* The mirror sizes the box: with no words yet it holds the placeholder, so the example is never cut. */}
        <Mirror
          text={shown || placeholder}
          spans={recording || !shown ? null : spans}
          source={recording || !shown ? null : source}
        />
        <label className="vh" htmlFor={id}>
          {label}
        </label>
        <textarea
          ref={box}
          id={id}
          className="ta"
          value={shown}
          placeholder={placeholder}
          readOnly={recording}
          aria-describedby={`${id}-help`}
          onChange={(e) => {
            setTyped(true);
            onChange(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
            if (e.metaKey || e.ctrlKey) {
              e.preventDefault();
              onModEnter?.();
              return;
            }
            if (e.shiftKey) return;
            e.preventDefault();
            if (canSend) onSend();
          }}
          rows={2}
        />
      </div>
      {picker}
      {/* The typing-up line keeps Stop's place, also on a screen with no "+" (lane D's review of 7 Dec). */}
      <div className={`cfoot${attach || stop || typingUp ? " tools" : ""}`}>
        {recording ? null : attach}
        {stop}
        {typingUp ?? (
          <p className="cnt" id={`${id}-help`}>
            {listening ? VOICE_LISTENING : has && keyHint ? PROMPT_COPY.keys : null}
          </p>
        )}
        <span className="vh" role="status">
          {status === "recording" ? VOICE_LISTENING : finishing ? PROMPT_COPY.typingUp : ""}
        </span>
        {mic}
        {recording ? null : (
          <span className="sendw">
            {roundIsMic && !typed ? (
              <span className="vhint" aria-hidden="true">
                <b>{PROMPT_COPY.tapToSpeak}</b>
                <span>{PROMPT_COPY.notRecording}</span>
              </span>
            ) : null}
            {roundIsMic && voice ? (
              // Its own node (the key), so as it goes the focus goes with it and Stop takes it, never the send button.
              <button
                key="round-mic"
                type="button"
                className="send voice"
                aria-label={PROMPT_COPY.tapToSpeak}
                title={PROMPT_COPY.tapToSpeak}
                onClick={() => voice.start()}
              >
                <IconWave className="wave" />
              </button>
            ) : sendHref && canSend ? (
              <a
                href={sendHref}
                className="send on"
                aria-label={sendLabel}
                title={sendLabel}
                onClick={(e) => {
                  e.preventDefault(); // the words go with it, so never an empty Tell it in a new tab (P-ROUTES.graph)
                  onSend();
                }}
                onAuxClick={(e) => {
                  if (e.button !== 1) return; // a middle click sends here too, never a new tab with an empty S-04
                  e.preventDefault();
                  onSend();
                }}
                onKeyDown={(e) => {
                  if (e.key !== " ") return; // Enter is the link's own click; Space sends as on a button
                  e.preventDefault();
                  onSend();
                }}
              >
                <IconArrowUp className="arrow" />
              </a>
            ) : (
              <button
                type="button"
                className={`send${canSend ? " on" : " dim"}`}
                aria-label={blocked ? PROMPT_COPY.typeOrSpeak : sendLabel}
                title={blocked ? PROMPT_COPY.typeOrSpeak : sendLabel}
                aria-disabled={canSend ? undefined : true}
                onClick={() => {
                  if (canSend) onSend();
                }}
              >
                <IconArrowUp className="arrow" />
              </button>
            )}
          </span>
        )}
      </div>
      {englishLines.length ? (
        <div className="cen">
          <p className="cen-l">{VOICE_EN_LABEL}</p>
          {englishLines.map((line, i) => (
            <p key={i} className="cen-t">
              {line}
            </p>
          ))}
        </div>
      ) : null}
      {blocked ? (
        <div className="blkn" role="alert">
          <IconMicOff />
          <div>
            <p className="blkn-t">{blocked.title}</p>
            <p className="blkn-b">{blocked.body}</p>
          </div>
        </div>
      ) : null}
      {notice ? <p className="vnotice">{notice}</p> : null}
      {children}
    </div>
  );
});

export function Starters({ onPick, device }: { onPick(opener: string): void; device: "desktop" | "phone" }) {
  if (device === "phone") {
    return (
      <div className="hstarters ph" role="group" aria-label={PROMPT_COPY.startersLabel}>
        {PHONE_STARTERS.map((s) => (
          <button key={s} type="button" className="chip nx" onClick={() => onPick(`${s} `)}>
            {s}…
          </button>
        ))}
      </div>
    );
  }
  return (
    <div className="hstarters" role="group" aria-label={PROMPT_COPY.startersLabel}>
      {STARTERS.map((s) => (
        <button key={s.label} type="button" className="hstarter" onClick={() => onPick(s.opener)}>
          {s.icon}
          <span>{s.label}</span>
        </button>
      ))}
    </div>
  );
}
