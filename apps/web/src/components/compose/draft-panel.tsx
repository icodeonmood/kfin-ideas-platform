"use client";
/**
 * C-DRAFT-PANEL: the draft as a live document beside the conversation (BLD-C125). Fixed slots so nothing jumps:
 * the title and summary, the four facts as tiles (How often, Who it affects, What it's worth, Area), the hidden
 * details bar (C-HIDDEN) and the similar-ideas line (C-PREVIEW on demand). "Move to Review" and its readiness line
 * are not the panel's: Tell it's bar at the screen's foot holds them (DEC-166, BLD-C283), and the first telling has
 * none. The loader (C-DRAFT-LOADER) sits at the top while parts build; each part shows its own
 * skeleton. "Change" opens a part in place; the person's own value is pinned and reads "Your call" (L-DRAFT.pins).
 * On a phone the panel is a bottom sheet that peeks with the title and the loader's tube (C-DRAFT-PANEL.behaviour/6);
 * while parts build the peek reads "Building your draft" and the loader's line (PhoneComposeResume.md, loader=Held for
 * review), and Escape closes the open sheet. Each part that lands is said once in a polite live region, on both
 * layouts (behaviour/2). "Change" is a real disclosure: `aria-expanded`, and focus comes back to it after Done or
 * Escape. One part is edited at a time; `editTitle()` opens the title from a receipt's "Change the title".
 */
import {
  forwardRef,
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  useRef,
  useState,
  type Dispatch,
  type ReactNode,
  type RefObject,
  type SetStateAction,
} from "react";

import { HiddenDetails, type HiddenActions } from "@/components/compose/hidden";
import { INTERVIEW_COPY, InterviewIntro } from "@/components/compose/interview";
import { DraftLoader, useLoaderClock } from "@/components/compose/draft-loader";
import { IdeaPreviewDialog } from "@/components/preview/idea-preview";
import { IconTick } from "@/components/shell/icons";
import { Button } from "@/components/ui/button";
import { MultiChips } from "@/components/ui/chips";
import { Field } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/skeleton";
import { BRINGS_LABEL, type Brings, type DraftPartKey, type Part, type SimilarMatch } from "@/lib/contracts";
import { labelOnce } from "@/lib/compose/hidden";
import { allIn, hasValue, hasWords, type Live } from "@/lib/compose/live";
import { LOADER_TITLE, loaderLine } from "@/lib/compose/loader";
import { useKeepCursor } from "@/lib/keep-cursor";

export const PANEL_COPY = {
  heading: "Your draft",
  forms: "Forms as you write",
  updating: "Updating",
  upToDate: "Up to date",
  titleWaiting: "Your title appears here",
  waiting: "Waiting for your words",
  titleWhy: "From your first sentence.",
  yourCall: "Your call",
  change: "Change",
  failed: "Couldn't work this out. Add it yourself.",
  fewWords: "Give it a few words.",
  done: "Done",
  move: "Move to Review",
  similarSub: "Colleagues raised something close",
  preview: "Preview",
  phonePeekEmpty: "Forms here as you write. Tap to see it.",
  /** PhoneCompose.md, state Speaking: the peek's line while the draft updates and the run's parts are not known. */
  phoneUpdating: "Updating your draft",
  /** PhoneCompose.md, state Offline. */
  phoneOffline: "Paused while you’re offline",
  /** L-SIMILAR.failure, C-DRAFT-LOADER.failure/2; the same characters as Check it's (c/sort-submit, check.py). */
  similarFailed: "Couldn’t check for similar ideas. The review desk will.",
  /** A receipt's suggestion that opens the title (C-DRAFT-PANEL.behaviour/5). */
  changeTitle: "Change the title",
} as const;

/** S-04.rules/2: the line under "Move to Review". */
export const READINESS = {
  start: "Start your draft first. It forms from your words.",
  more: "Your draft needs a little more first.",
  working: "Still working through your words.",
  finishing: "Finishing your last detail first.",
  ready: "Looks right? Check the sorting and send it.",
} as const;
export type Readiness = keyof typeof READINESS;

/** S-04.rules/2 with DEC-118, which overrides L-DRAFT.parts/7 for launch (BLD-C195): which line "Move to Review"
 * shows. It turns on once the words reach the minimum to check (V-FIELDS.tellit/1) and nothing is building, the same
 * rule as the worker's `ready`. A run that failed, or that the page gave up on or lost, counts as finished
 * (C-DRAFT-LOADER.failure/1). Title, summary and area are not waited for: Check it fills them and Send checks them.
 * "All 6 parts are in" stays the loader's line for all six (BLD-C157) and no longer holds the button. */
export function readinessOf(s: {
  chars: number;
  minChars: number;
  /** A detail is still on its way from this device. */
  sending: boolean;
  running: boolean;
  /** The saved draft's side of the rule: there is one, it is not merged, and its own count is at the minimum, so
   * words typed but not sent yet never move it on. */
  saved: boolean;
}): Readiness {
  if (!s.chars || s.chars < s.minChars) return "more";
  if (s.sending) return "finishing";
  if (s.running) return "working";
  return s.saved ? "ready" : "more";
}

type FactKey = "often" | "who" | "value" | "area";
type EditKey = FactKey | "title";
const FACTS: { key: FactKey; label: string }[] = [
  { key: "often", label: "How often" },
  { key: "who", label: "Who it affects" },
  { key: "value", label: "What it’s worth" },
  { key: "area", label: "Area" },
];

const BRINGS_ORDER: Brings[] = [
  "saves_time",
  "saves_cost",
  "earns_revenue",
  "less_outside_tools",
  "not_sure",
];

export function factText(key: FactKey | "title", p: Part<unknown>): string {
  const v = p.value;
  if (key === "value" && Array.isArray(v))
    return v.map((b) => BRINGS_LABEL[b as Brings] ?? String(b)).join(", ");
  if (Array.isArray(v)) return v.join(", ");
  return typeof v === "string" ? v : "";
}

/** Flag S1 "Interview" (BLD-C172): before the first telling the panel lists the three questions, and on desktop it
 * keeps listing them while they are asked in the conversation; the phone's sheet holds the card; then the panel is
 * the draft as usual. */
export type PanelInterview = { stage: "intro" } | { stage: "asking"; card: ReactNode; soFar: string };

/** A part being changed by hand: what stands in its box, and the part as it was when the person opened it ("Hide it" can
 * mask it meanwhile, BLD-C264). One thing, so all of it goes together on Done and Escape. The screen keeps it, because the
 * panel is drawn again when the window crosses the phone's width, and not at all on a desk with Capture first (BLD-D047). */
export type PartEdit = {
  key: EditKey;
  text: string;
  opened: string;
  picked: string[];
  error: string | null;
};
export type PartEditState = [PartEdit | null, Dispatch<SetStateAction<PartEdit | null>>];

/** A part as its box opens. */
function openPart(key: EditKey, live: Live): PartEdit {
  const text = partText(key, live);
  return { key, text, opened: text, picked: key === "value" ? partPicks(live) : [], error: null };
}
function partText(key: EditKey, live: Live): string {
  const p = live.parts[key] as Part<unknown>;
  return key !== "value" && hasValue(p) ? factText(key, p) : "";
}
function partPicks(live: Live): string[] {
  const picks = live.parts.value.value;
  return Array.isArray(picks) ? picks : [];
}

export type PanelProps = {
  live: Live;
  /** Set and pin a part (PATCH /api/drafts/:id/parts/:part). Rejects with the refusal's words, if any. */
  onChangePart?(part: DraftPartKey | "summary", value: unknown): Promise<void>;
  /** The part being changed by hand, kept by the screen; without it the panel keeps it itself. */
  partEdit?: PartEditState;
  hidden: HiddenActions | null;
  onFocusDetail?(id: string | null): void;
  /** A filled part was focused: underline its phrase in the person's text (C-DRAFT-PANEL.behaviour/3). */
  onFocusQuote?(quote: string | null): void;
  /** The empty preview on S-04 before any words (S-04.empty/2): no status beyond "Forms as you write". */
  quiet?: boolean;
  phone?: boolean;
  offline?: boolean;
  /** Team up from a similar idea's preview (lane F's sheet, C-SHEET-TEAMUP): `open` is C-PREVIEW's `onPrimary`;
   * `waiting` holds, per idea, the line to show once a request is sent ("" when the sheet gave none). */
  teamUp?: {
    open(ideaId: string): void;
    waiting: Record<string, string>;
    /** Lane F's `teamUpOpener`: marks where focus returns when the sheet closes (WCAG 2.4.3, BLD-F074). */
    opener?(ideaId: string): Record<string, string>;
  };
  /** Flag S1 "Interview"; absent or null is the default, the live draft. */
  interview?: PanelInterview | null;
};

export type PanelHandle = {
  /** Opens the title's editor (and the sheet, on a phone): a receipt's "Change the title". */
  editTitle(): void;
};

/** Rule 6 (BLD-C261): a half given up beside one the person set keeps the words it had, as the server's settle does. */
function keepsWords(half: Part<unknown>, other: Part<unknown>): boolean {
  return half.state === "failed" && other.state === "pinned" && hasWords(half);
}

/** C-DRAFT-PANEL.behaviour/2: the part that landed last, said once ("How often: About 15 times a week …"). */
export function landedLine(live: Live): string {
  const answered = live.loader?.answered ?? {};
  let key: EditKey | "similar" | null = null;
  let at = -Infinity;
  for (const [k, t] of Object.entries(answered)) {
    if (typeof t === "number" && t >= at && !live.updating.includes(k as never)) {
      key = k as EditKey | "similar";
      at = t;
    }
  }
  if (!key) return "";
  const p = live.parts[key] as Part<unknown>;
  const label = key === "title" ? "Title" : key === "similar" ? "" : FACTS.find((f) => f.key === key)!.label;
  if (p.state === "failed") {
    // A title that keeps its words beside the person's summary shows no change, so nothing is said (lane A's N10).
    if (key === "title" && keepsWords(p, live.parts.summary as Part<unknown>)) return "";
    return key === "similar" ? PANEL_COPY.similarFailed : `${label}: ${PANEL_COPY.failed}`;
  }
  if (!hasValue(p)) return "";
  if (key === "similar") {
    const n = Array.isArray(p.value) ? p.value.length : 0;
    return `${n} similar ${n === 1 ? "idea" : "ideas"}`;
  }
  return `${label}: ${factText(key, p)}`;
}

/** The header, in the boards' drawn states (Compose.md, ComposeResume.md): "Updating" while a run builds, and only
 * then; once nothing is building, "Up to date" when any part shows a value (all six in, maths/7, or a run that ended
 * with a part still waiting for words, BLD-C157), and "Forms as you write" before any. */
export function panelStatus(live: Live): string {
  if (live.running) return PANEL_COPY.updating;
  const any = (["title", "often", "who", "value", "area"] as const).some((k) => hasValue(live.parts[k]));
  return any ? PANEL_COPY.upToDate : PANEL_COPY.forms;
}

export const DraftPanel = forwardRef<PanelHandle, PanelProps>(function DraftPanel(props, ref) {
  const { live, offline, onChangePart } = props;
  const phone = Boolean(props.phone);
  const own = useState<PartEdit | null>(null);
  const [edit, setEdit] = props.partEdit ?? own;
  /** "Change" was pressed on this panel: only then does the box take the cursor as it opens. */
  const [pressed, setPressed] = useState(false);
  const openBox = useCallback(
    (key: EditKey) => {
      setPressed(true);
      setEdit((e) => (e?.key === key ? e : openPart(key, live)));
    },
    [setEdit, live],
  );
  const [open, setOpen] = useState(edit !== null);
  const peekRef = useRef<HTMLButtonElement>(null);
  const bodyId = useId();
  const status = panelStatus(live);
  const title = live.parts.title;
  const now = useLoaderClock(live.loader, !live.running);
  const iv = props.interview ?? null;
  const asking = iv?.stage === "asking" ? iv : null;
  // The phone's sheet opens on the first question (PhoneCompose.md, `simulatorS1=Interview`), once.
  const openedForQuestions = useRef(false);
  useEffect(() => {
    if (!phone || !asking || openedForQuestions.current) return;
    openedForQuestions.current = true;
    setOpen(true);
  }, [phone, asking]);
  // The window became a phone's with a box open, or a question waiting: the sheet opens with it, in the same update, so the
  // cursor can go in it.
  const [drawnFor, setDrawnFor] = useState(phone);
  if (drawnFor !== phone) {
    setDrawnFor(phone);
    if (phone && (edit || asking)) setOpen(true);
  }
  // "All 6 parts are in" only when every part shows a value or asks to be added; never because the run ended.
  const all = allIn(live);

  useImperativeHandle(
    ref,
    () => ({
      editTitle: () => {
        if (!onChangePart) return;
        setOpen(true);
        openBox("title");
      },
    }),
    [onChangePart, openBox],
  );

  const slots = { ...props, edit, setEdit, openBox, pressed };
  const questions = iv ? (
    <div className="cvb">
      {iv.stage === "intro" ? (
        <InterviewIntro />
      ) : phone && asking ? (
        <>
          <div className="dhead">
            <span className={`dstat${live.running ? " ing" : ""}`} role="status">
              <i aria-hidden="true" />
              {status}
            </span>
            <button
              type="button"
              className="tb"
              onClick={() => {
                setOpen(false);
                peekRef.current?.focus();
              }}
            >
              {INTERVIEW_COPY.done}
            </button>
          </div>
          {asking.soFar ? <p className="rcpt">{asking.soFar}</p> : null}
          {asking.card}
        </>
      ) : (
        // Desktop: the questions are in the conversation; the panel keeps saying what they are (Compose.md).
        <InterviewIntro />
      )}
    </div>
  ) : null;
  const body = questions ?? (
    <>
      {/* On a phone the one loader is the tube under the peek (C-DRAFT-LOADER.anatomy/3). */}
      {phone ? null : <DraftLoader run={live.loader} done={all} ended={!live.running} phone={false} />}
      <div className="cvb">
        <TitleSlot {...slots} />
        <dl className="rows">
          {FACTS.map((f) => (
            <FactRow key={f.key} fact={f} {...slots} />
          ))}
        </dl>
        {props.hidden ? (
          <HiddenDetails details={live.hidden} actions={props.hidden} onFocusDetail={props.onFocusDetail} />
        ) : null}
        <Similar
          part={live.parts.similar}
          updating={live.updating.includes("similar")}
          teamUp={props.teamUp}
        />
      </div>
    </>
  );
  const landed = (
    <p className="vh" aria-live="polite">
      {iv ? "" : landedLine(live)}
    </p>
  );

  if (phone) {
    // While S1's questions wait, the draft is not shown yet: no loader, and the peek says what comes next.
    const building = !iv && live.running && live.loader !== null;
    const titled = iv?.stage !== "intro" && hasValue(title);
    const peekTitle = building ? LOADER_TITLE : titled ? String(title.value) : PANEL_COPY.heading;
    const peekLine = offline
      ? PANEL_COPY.phoneOffline
      : building && live.loader
        ? loaderLine(live.loader, now)
        : live.running
          ? PANEL_COPY.phoneUpdating
          : asking
            ? INTERVIEW_COPY.peek
            : titled
              ? peekSummary(live)
              : PANEL_COPY.phonePeekEmpty;
    return (
      <section
        className={`dsheet${open ? " open" : ""}`}
        aria-label={PANEL_COPY.heading}
        onKeyDown={(e) => {
          if (e.key !== "Escape" || !open) return;
          e.stopPropagation();
          setOpen(false);
          peekRef.current?.focus();
        }}
      >
        <button
          ref={peekRef}
          type="button"
          className="dpeek"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="dpeek-t">{peekTitle}</span>
          <span className="dpeek-s">{peekLine}</span>
        </button>
        <DraftLoader run={iv ? null : live.loader} done={all} ended={!live.running} phone now={now} />
        {landed}
        <div id={bodyId} className="dsheet-b" hidden={!open}>
          <h2 className="cvt">{PANEL_COPY.heading}</h2>
          {body}
        </div>
      </section>
    );
  }

  return (
    <section className="canvas" aria-labelledby={`${bodyId}-h`}>
      <header className="cvh">
        <h2 className="cvt" id={`${bodyId}-h`}>
          {PANEL_COPY.heading}
        </h2>
        <span
          className={`dstat${live.running ? " ing" : status === PANEL_COPY.forms ? " idle" : ""}`}
          role="status"
        >
          <i aria-hidden="true" />
          {status}
        </span>
      </header>
      {landed}
      {body}
    </section>
  );
});

type SlotProps = PanelProps & {
  edit: PartEdit | null;
  setEdit: PartEditState[1];
  openBox(key: EditKey): void;
  pressed: boolean;
};

/** "Change" as a disclosure: focus comes back to its button (`button`) when its editor closes (Done or Escape). */
function useChange(
  key: EditKey,
  props: SlotProps,
  button: RefObject<HTMLButtonElement | null>,
): { open: PartEdit | null; editorId: string; toggle(): void; close(): void } {
  const back = useRef(false);
  const editorId = useId();
  const { edit, setEdit, openBox } = props;
  const open = edit?.key === key && props.onChangePart ? edit : null;
  const isOpen = open !== null;
  useEffect(() => {
    if (!isOpen && back.current) {
      back.current = false;
      button.current?.focus();
    }
  }, [isOpen, button]);
  return {
    open,
    editorId,
    toggle: () => (open ? setEdit(null) : openBox(key)),
    close: () => {
      back.current = true;
      setEdit((e) => (e?.key === key ? null : e));
    },
  };
}

/** The phone peek's line: "Hid 3 details, 3 sortings, 2 similar ideas" (PhoneCompose.md). */
export function peekSummary(live: Live): string {
  const bits: string[] = [];
  const hid = live.hidden.filter((d) => d.state === "hidden").length;
  if (hid) bits.push(`Hid ${hid} ${hid === 1 ? "detail" : "details"}`);
  const sorts = (["who", "value", "area"] as const).filter((k) => hasValue(live.parts[k])).length;
  if (sorts) bits.push(`${sorts} ${sorts === 1 ? "sorting" : "sortings"}`);
  const sim = Array.isArray(live.parts.similar.value) ? live.parts.similar.value.length : 0;
  if (sim) bits.push(`${sim} similar ${sim === 1 ? "idea" : "ideas"}`);
  return bits.join(", ");
}

function Why({ part, fallback }: { part: Part<unknown>; fallback?: string }) {
  if (part.state === "pinned") return <span className="why pin">{PANEL_COPY.yourCall}</span>;
  const why = part.why ?? fallback;
  // A quote from the masked copy says a detail's label once ("with Folio ••••17", BLD-C193)
  return why ? <span className="why">{labelOnce(why)}</span> : null;
}

function TitleSlot(props: SlotProps) {
  const { live } = props;
  const title = live.parts.title;
  const summary = live.parts.summary;
  // Rule 6 (BLD-C261): each half goes grey on its own, and a half the person set is never covered. The other half,
  // given up or its stream lost, keeps the words it had, as the server's own settle does.
  const building = live.updating.includes("title");
  const updating = building && title.state === "updating";
  const summaryUpdating = building && summary.state === "updating";
  const titleWords = keepsWords(title as Part<unknown>, summary as Part<unknown>);
  const summaryWords = keepsWords(summary as Part<unknown>, title as Part<unknown>);
  const changeRef = useRef<HTMLButtonElement>(null);
  const change = useChange("title", props, changeRef);
  const canChange = Boolean(props.onChangePart) && !updating && (hasValue(title) || title.state === "failed");
  return (
    <>
      <div
        className="tslot"
        onFocus={() => props.onFocusQuote?.(title.source_quote ?? null)}
        onBlur={() => props.onFocusQuote?.(null)}
      >
        {change.open ? (
          <div id={change.editorId}>
            <PartEditor
              label="Title"
              edit={change.open}
              setEdit={props.setEdit}
              onOpen={props.pressed}
              now={partText("title", live)}
              maxLength={70}
              onCancel={change.close}
              onSave={async (v) => {
                await props.onChangePart?.("title", v);
                change.close();
              }}
            />
          </div>
        ) : updating ? (
          <span className="sk-group" aria-hidden="true">
            <Skeleton width="78%" height={18} tint />
            <Skeleton width="48%" height={18} tint />
          </span>
        ) : title.state === "failed" && !titleWords ? (
          <p className="wait">{PANEL_COPY.failed}</p>
        ) : hasValue(title) || titleWords ? (
          <div>
            <h3 className="dt">{String(title.value)}</h3>
            <Why part={title} fallback={PANEL_COPY.titleWhy} />
          </div>
        ) : (
          <p className="wait dt-wait">{PANEL_COPY.titleWaiting}</p>
        )}
        {canChange || change.open ? (
          <button
            ref={changeRef}
            type="button"
            className="tb"
            aria-expanded={change.open !== null}
            aria-controls={change.open ? change.editorId : undefined}
            onClick={change.toggle}
          >
            {PANEL_COPY.change}
            <span className="vh"> the title</span>
          </button>
        ) : null}
      </div>
      <div className="sslot">
        {summaryUpdating ? (
          <span className="sk-group" aria-hidden="true">
            <Skeleton height={13} tint />
            <Skeleton width="92%" height={13} tint />
            <Skeleton width="50%" height={13} tint />
          </span>
        ) : hasValue(summary) || summaryWords ? (
          <p>{String(summary.value)}</p>
        ) : null}
      </div>
    </>
  );
}

function FactRow({ fact, ...props }: SlotProps & { fact: { key: FactKey; label: string } }) {
  const p = props.live.parts[fact.key] as Part<unknown>;
  const updating = props.live.updating.includes(fact.key);
  const filled = hasValue(p);
  const changeRef = useRef<HTMLButtonElement>(null);
  const change = useChange(fact.key, props, changeRef);
  let content: ReactNode;
  if (change.open) {
    content = (
      <div id={change.editorId}>
        <PartEditor
          label={fact.label}
          kind={fact.key === "value" ? "brings" : "text"}
          edit={change.open}
          setEdit={props.setEdit}
          onOpen={props.pressed}
          now={partText(fact.key, props.live)}
          onCancel={change.close}
          onSave={async (v) => {
            const value = fact.key === "who" && typeof v === "string" ? [v] : v;
            await props.onChangePart?.(fact.key, value);
            change.close();
          }}
        />
      </div>
    );
  } else if (updating) {
    content = <Skeleton width="70%" height={13} tint style={{ marginTop: 12 }} />;
  } else if (p.state === "failed") {
    content = <span className="wait">{PANEL_COPY.failed}</span>;
  } else if (filled) {
    content = (
      <>
        <span className="val">{factText(fact.key, p)}</span>
        <Why part={p} />
      </>
    );
  } else {
    content = <span className="wait">{PANEL_COPY.waiting}</span>;
  }
  const canChange = Boolean(props.onChangePart) && !updating && (filled || p.state === "failed");
  return (
    <div
      className="row"
      onFocus={() => props.onFocusQuote?.(p.source_quote ?? null)}
      onBlur={() => props.onFocusQuote?.(null)}
    >
      <dt>{fact.label}</dt>
      <dd>
        {content}
        {canChange || change.open ? (
          <button
            ref={changeRef}
            type="button"
            className="tb"
            aria-expanded={change.open !== null}
            aria-controls={change.open ? change.editorId : undefined}
            onClick={change.toggle}
          >
            {PANEL_COPY.change}
            <span className="vh"> {fact.label}</span>
          </button>
        ) : null}
      </dd>
    </div>
  );
}

function PartEditor({
  label,
  kind = "text",
  edit,
  setEdit,
  onOpen,
  now,
  maxLength,
  onSave,
  onCancel,
}: {
  label: string;
  kind?: "text" | "brings";
  edit: PartEdit;
  setEdit: PartEditState[1];
  onOpen: boolean;
  /** The part's words as the draft has them now. */
  now: string;
  maxLength?: number;
  onSave(value: unknown): Promise<void>;
  onCancel(): void;
}) {
  const { key, text, opened, picked, error } = edit;
  const change = (next: Partial<PartEdit>) => setEdit((e) => (e?.key === key ? { ...e, ...next } : e));
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useKeepCursor(input, `part:${key}`, onOpen);

  async function done() {
    const value = kind === "brings" ? picked : text.trim();
    if ((kind === "brings" && !picked.length) || (kind === "text" && !text.trim())) {
      change({ error: PANEL_COPY.fewWords });
      return;
    }
    // Left as it was opened while the part itself changed ("Hide it" masked it, BLD-C264): the old words are not saved.
    if (kind === "text" && value === opened.trim() && opened !== now) {
      onCancel();
      return;
    }
    setBusy(true);
    change({ error: null });
    try {
      await onSave(value);
    } catch (err) {
      change({
        error:
          err instanceof Error && "text" in err && typeof err.text === "string"
            ? err.text
            : PANEL_COPY.fewWords,
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="ed"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onCancel();
        }
      }}
    >
      {kind === "brings" ? (
        <>
          <MultiChips
            label={label}
            options={BRINGS_ORDER.map((b) => ({ value: b, label: BRINGS_LABEL[b] }))}
            values={picked}
            onChange={(v) => {
              // "Not sure yet" clears the others, and any other choice clears it (V-FIELDS.checkit/3)
              const added = v.find((x) => !picked.includes(x));
              change({ picked: added === "not_sure" ? ["not_sure"] : v.filter((x) => x !== "not_sure") });
            }}
          />
          {error ? (
            <p className="fmsg field-msg" role="alert">
              <span className="fmsg-ic" aria-hidden="true" />
              <span>{error}</span>
            </p>
          ) : null}
        </>
      ) : (
        <Field label={label} error={error ?? undefined}>
          {(c) => (
            <input
              {...c}
              ref={input}
              type="text"
              value={text}
              maxLength={maxLength}
              onChange={(e) => change({ text: e.target.value })}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void done();
                }
              }}
            />
          )}
        </Field>
      )}
      <div className="edf">
        <button type="button" className="rdone" aria-busy={busy || undefined} onClick={() => void done()}>
          <span className="tk" aria-hidden="true">
            <IconTick size={12} />
          </span>
          {PANEL_COPY.done}
        </button>
      </div>
    </div>
  );
}

/** C-PREVIEW's green status once a team-up request is sent: the sheet's own line, or "Waiting for Ravi". */
export function waitingLine(
  m: SimilarMatch,
  waiting: Record<string, string> | undefined,
): string | undefined {
  if (!waiting || !(m.idea.id in waiting)) return undefined;
  return waiting[m.idea.id] || `Waiting for ${m.idea.lead.first_name}`;
}

function Similar({
  part,
  updating,
  teamUp,
}: {
  part: Part<SimilarMatch[]>;
  updating: boolean;
  teamUp?: PanelProps["teamUp"];
}) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<SimilarMatch | null>(null);
  const listId = useId();
  if (updating) {
    return (
      <div className="sim-sk" aria-hidden="true">
        <Skeleton width={120} height={22} tint />
        <Skeleton width="50%" height={12} tint />
      </div>
    );
  }
  if (part.state === "failed") return <p className="sim-f wait">{PANEL_COPY.similarFailed}</p>;
  const matches = Array.isArray(part.value) ? part.value : [];
  if (part.state !== "filled" || !matches.length) return null;
  const n = matches.length;
  return (
    <div className="sim">
      <button
        type="button"
        className="simb"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="simt">
          <b>{`${n} similar ${n === 1 ? "idea" : "ideas"}`}</b>
          <span>{PANEL_COPY.similarSub}</span>
        </span>
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>
      {open ? (
        <ul className="siml" id={listId}>
          {matches.map((m) => (
            <li key={m.idea.id} className="sli">
              <span className="sit">
                <p className="st">{m.idea.title}</p>
                <p className="sm">{m.reason}</p>
              </span>
              {/* C-PREVIEW closes before the sheet opens, so this row's Preview is where focus comes back. */}
              <Button
                variant="line"
                size="sm"
                className="spv"
                onClick={() => setPreview(m)}
                {...(teamUp?.opener?.(m.idea.id) ?? {})}
              >
                {PANEL_COPY.preview}
                <span className="vh">: {m.idea.title}</span>
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {preview ? (
        <IdeaPreviewDialog
          ideaId={preview.idea.id}
          view="sharer"
          open
          preview={preview.idea}
          matchReason={preview.reason}
          yours="draft"
          onClose={() => setPreview(null)}
          onPrimary={teamUp?.open}
          primaryDone={waitingLine(preview, teamUp?.waiting)}
        />
      ) : null}
    </div>
  );
}
