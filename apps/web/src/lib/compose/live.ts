/**
 * The draft panel's state as the stream builds it (S-04, S-04B; C-DRAFT-PANEL, C-DRAFT-LOADER; A-API.draft-stream;
 * BLD-C123). Starts from GET /api/drafts/:id; each event changes only what it names, so a part that did not change
 * keeps its value and never flickers (C-DRAFT-PANEL.behaviour/1, L-DRAFT.parts/4).
 *
 * The newest draft wins (BLD-C261, L-DRAFT.parts/10). Replies and events do not land in the order the server gave
 * them. Every draft reply, every stream event (on its `id:` line) and the replies to "Show it" and "Hide it" carry the
 * server's number, `as_of`: how many transactions had finished when it was read. It only rises, and two equal numbers
 * saw the same data. Each piece of the screen keeps the number it came with, and a reply or an event replaces a piece
 * only when its number is the same or higher:
 * - the draft itself (messages, files, sorting), with which build is newest;
 * - each part, the title and the summary as two;
 * - each hidden detail;
 * - the receipt and the next prompts.
 * Only a draft reply says which build is newest, which parts are being built and which details are on the list. The
 * stream's `run` sets the loader and touches no part; its `done` says only that its own build has ended, and a build
 * that has ended never runs again. A reply or an event with no number (a worker from before this) counts as the newest.
 */
import type {
  DetailReply,
  Draft,
  DraftPartKey,
  DraftStreamEvent,
  HiddenDetail,
  Part,
  SimilarMatch,
} from "@/lib/contracts";

import { givenUp, type LoaderRun } from "./loader";

export type Parts = Draft["parts"];
export type SlotKey = "title" | "summary" | "often" | "who" | "value" | "area" | "similar";

/** The number each piece came with. Nothing shown yet is NONE, which any number beats. */
export interface Numbers {
  draft: number;
  parts: Partial<Record<SlotKey, number>>;
  hidden: Record<string, number>;
  receipt: number;
  /** The highest number shown here. A request that left after it cannot honestly come back lower (a new Postgres). */
  top: number;
  /** The number of the last "Hide it": nothing read before it goes on screen, since its words, receipt and details
   * can still hold the value; only the part the person changed, in the reply to that change (case 5, case 12). */
  floor: number;
}

export interface Live {
  /** The whole draft last shown: its messages, files, sorting and step. */
  draft: Draft | null;
  parts: Parts;
  /** Parts being built in the newest build, as a draft reply said: their slots show a skeleton. */
  updating: DraftPartKey[];
  loader: LoaderRun | null;
  /** The build the loader is about (its `run` event). */
  loaderRun: string | null;
  /** The newest build, as a draft reply said. */
  runId: string | null;
  /** That build is running, and has not ended or been lost or given up here. */
  running: boolean;
  receipt: string[];
  suggestions: string[];
  ready: boolean;
  hidden: HiddenDetail[];
  at: Numbers;
  /** Builds that have ended: their `done`, or a draft reply that says so. */
  ended: string[];
  /** The build whose stream was lost or given up on this screen: it is not followed again. */
  lost: string | null;
  /** The parts this screen gave up on, with their build: they stay given up until a value lands or a newer build starts. */
  gaveUp: { run: string; keys: DraftPartKey[] } | null;
}

const NONE = -1;
const SLOT_KEYS: readonly SlotKey[] = ["title", "summary", "often", "who", "value", "area", "similar"];

const EMPTY_PART = <T>(value: T): Part<T> => ({ state: "waiting", value });

export function emptyParts(): Parts {
  return {
    title: EMPTY_PART(""),
    summary: EMPTY_PART(""),
    often: EMPTY_PART<string | null>(null),
    who: EMPTY_PART<string[]>([]),
    value: EMPTY_PART([]),
    area: EMPTY_PART(""),
    similar: EMPTY_PART<SimilarMatch[]>([]),
  };
}

function blank(): Live {
  return {
    draft: null,
    parts: emptyParts(),
    updating: [],
    loader: null,
    loaderRun: null,
    runId: null,
    running: false,
    receipt: [],
    suggestions: [],
    ready: false,
    hidden: [],
    at: { draft: NONE, parts: {}, hidden: {}, receipt: NONE, top: NONE, floor: NONE },
    ended: [],
    lost: null,
    gaveUp: null,
  };
}

/** The server's number, from a reply's `as_of` or an event's `id:` line (`lastEventId`, where "" means none). */
export function numberOf(raw: unknown): number | undefined {
  const n = typeof raw === "string" ? (raw.trim() ? Number(raw) : NaN) : raw;
  return typeof n === "number" && Number.isSafeInteger(n) && n >= 0 ? n : undefined;
}

/** A piece is replaced by something with the same number or a higher one, or with none. */
function wins(n: number | undefined, have: number | undefined): boolean {
  return n === undefined || n >= (have ?? NONE);
}

/** The row a slot belongs to: the title and the summary are one part on the server. */
const rowOf = (k: SlotKey): DraftPartKey => (k === "summary" ? "title" : k);

/** A part being built: for the title, either half (a half the person set is never being built). */
function building(parts: Parts, k: DraftPartKey): boolean {
  if (k === "title") return parts.title.state === "updating" || parts.summary.state === "updating";
  return parts[k].state === "updating";
}

export function fromDraft(d: Draft | null): Live {
  return d ? withDraft(blank(), d) : blank();
}

/**
 * A draft reply. `left` is the highest number this screen had shown when the request left: a reply lower than that
 * comes from a database whose numbers started again, and everything starts again from it.
 *
 * A reply older than the whole draft on screen loses on every piece (each piece is at least that new), so it is dropped
 * and nothing is read again: what it carried is already in the newer one.
 */
export function withDraft(live: Live, d: Draft, left?: number, own?: SlotKey): Live {
  const n = numberOf(d.as_of);
  if (n !== undefined && left !== undefined && n < left) return withDraft(restarted(live), d, undefined, own);
  if (n !== undefined && n < live.at.draft) return live;
  if (n !== undefined && n < live.at.floor) return ownOnly(live, d, n, own);

  const run = d.run ?? null;
  const ended =
    run && run.state !== "running" && !live.ended.includes(run.id) ? [...live.ended, run.id] : live.ended;
  const running =
    Boolean(run) && run!.state === "running" && !ended.includes(run!.id) && live.lost !== run!.id;
  const gaveUp = live.gaveUp && run?.id === live.gaveUp.run ? live.gaveUp : null; // a newer build: building again

  const incoming = d.parts ? { ...emptyParts(), ...d.parts } : emptyParts();
  const parts = { ...live.parts };
  const partsAt = { ...live.at.parts };
  for (const k of SLOT_KEYS) {
    if (!wins(n, live.at.parts[k])) continue; // this screen has something newer for it
    const p = incoming[k] as Part<unknown>;
    const mine = live.parts[k] as Part<unknown>;
    // Still out on the server, but given up here, or its build is not running here any more: it stays as it is on
    // this screen, failed or already in, instead of going back to a skeleton no stream will fill.
    const stays =
      p.state === "updating" && mine.state !== "updating" && (!running || gaveUp?.keys.includes(rowOf(k)));
    if (stays) continue;
    parts[k] = p as never;
    if (n !== undefined) partsAt[k] = n;
  }

  // The list is the draft's; a detail this screen has newer word of keeps it, and one added since stays on.
  const hiddenAt = { ...live.at.hidden };
  const hidden = (d.hidden ?? []).map((h) => {
    const mine = live.hidden.find((x) => x.id === h.id);
    if (mine && !wins(n, live.at.hidden[h.id])) return mine;
    if (n !== undefined) hiddenAt[h.id] = n;
    return h;
  });
  for (const mine of live.hidden) {
    const at = live.at.hidden[mine.id];
    if (!hidden.some((h) => h.id === mine.id) && n !== undefined && at !== undefined && at > n)
      hidden.push(mine);
  }

  const receiptWins = wins(n, live.at.receipt);
  const sameLoader = Boolean(run) && run!.id === live.loaderRun;
  return {
    ...live,
    draft: d,
    parts,
    updating: running ? PART_KEYS.filter((k) => building(parts, k)) : [],
    loader: sameLoader ? live.loader : null,
    loaderRun: sameLoader ? live.loaderRun : null,
    runId: run?.id ?? null,
    running,
    receipt: receiptWins ? (d.receipt ?? []) : live.receipt,
    suggestions: receiptWins ? (d.suggestions ?? []) : live.suggestions,
    ready: Boolean(d.ready),
    hidden,
    at: {
      draft: n ?? live.at.draft,
      parts: partsAt,
      hidden: hiddenAt,
      receipt: receiptWins && n !== undefined ? n : live.at.receipt,
      top: Math.max(live.at.top, n ?? NONE),
      floor: live.at.floor,
    },
    ended,
    gaveUp,
  };
}

/** A draft read before the last "Hide it" (`at.floor`): its words can still hold the value, so it goes on screen only
 * for the part the person changed, when it is the reply to that change and nothing newer of that part is shown
 * (case 5). The read after "Hide it" brings the rest. */
function ownOnly(live: Live, d: Draft, n: number, own?: SlotKey): Live {
  const p = own && d.parts ? d.parts[own] : undefined;
  if (!own || !p || !wins(n, live.at.parts[own])) return live;
  const parts = { ...live.parts, [own]: p };
  const row = rowOf(own);
  return {
    ...live,
    parts,
    updating: building(parts, row) ? live.updating : live.updating.filter((k) => k !== row),
    at: { ...live.at, parts: { ...live.at.parts, [own]: n }, top: Math.max(live.at.top, n) },
  };
}

/** The numbers started again (a new Postgres): every piece takes the next reply as it is. Builds stay as they were. */
function restarted(live: Live): Live {
  return { ...live, at: { draft: NONE, parts: {}, hidden: {}, receipt: NONE, top: NONE, floor: NONE } };
}

/** The reply to "Show it" or "Hide it": the detail and the number read with it. It changes that detail only. After
 * "Hide it" its number is the floor (`at.floor`): the server hid the value in the words, the receipt and the other
 * places at that number, and an older reply or update can still hold it, so none goes on screen but the person's own
 * change in its reply (BLD-C264's rule, by number; case 12 both ways; case 5). The read that follows brings the rest. */
export function withDetail(live: Live, reply: DetailReply): Live {
  const { as_of, ...detail } = reply;
  const n = numberOf(as_of);
  const top = Math.max(live.at.top, n ?? NONE);
  // The server hid it at `n`, even when this screen already has newer word of the detail itself.
  const floor = n !== undefined && detail.state === "hidden" ? Math.max(live.at.floor, n) : live.at.floor;
  if (!wins(n, live.at.hidden[detail.id]) || !live.hidden.some((h) => h.id === detail.id))
    return { ...live, at: { ...live.at, top, floor } };
  return {
    ...live,
    hidden: live.hidden.map((h) => (h.id === detail.id ? detail : h)),
    at: {
      ...live.at,
      hidden: n === undefined ? live.at.hidden : { ...live.at.hidden, [detail.id]: n },
      top,
      floor,
    },
  };
}

/** One stream event. `now` is the page's clock (ms), for the loader; `n` the number on the event's `id:` line; `run`
 * the build whose stream sent it. */
export function applyEvent(live: Live, e: DraftStreamEvent, now: number, n?: number, run?: string): Live {
  const top = Math.max(live.at.top, n ?? NONE);
  /** Sent before the last "Hide it": its words or details can still hold the value (case 12, before the read). */
  const beforeHide = n !== undefined && n < live.at.floor;
  switch (e.event) {
    case "run": {
      // The browser's own reconnect replays `?run=` from its start: the run already followed keeps its clock and
      // its answers, so the bar never moves back (maths/4). The event sets the loader and touches no part (A1).
      if (live.loader && live.loaderRun === e.data.run_id) return live;
      const keys = e.data.parts.map((p) => p.key);
      // A part this run leaves out that is still empty keeps the loader from saying all six are in (BLD-C157).
      const waiting = PART_KEYS.filter((k) => !keys.includes(k) && !partIn(live.parts, k));
      return {
        ...live,
        loader: { parts: e.data.parts, startedAt: now, answered: {}, waiting },
        loaderRun: e.data.run_id,
        at: { ...live.at, top },
      };
    }
    case "hidden": {
      // The event's spans are the worker's code points with no text beside them, so they are not drawn: the
      // underline comes from each message's own spans, converted at the web edge (`spansForBrowser`, BLD-C121).
      // It names the details its message found; the others stay on the list (case 10).
      const hidden = [...live.hidden];
      const hiddenAt = { ...live.at.hidden };
      for (const h of e.data.details ?? []) {
        if (beforeHide || !wins(n, hiddenAt[h.id])) continue;
        const i = hidden.findIndex((x) => x.id === h.id);
        if (i >= 0) hidden[i] = h;
        else hidden.push(h);
        if (n !== undefined) hiddenAt[h.id] = n;
      }
      return { ...live, hidden, at: { ...live.at, hidden: hiddenAt, top } };
    }
    case "part": {
      const { key, state, value, why, source_quote, pinned } = e.data;
      const parts = { ...live.parts };
      const partsAt = { ...live.at.parts };
      const extra = { ...(why ? { why } : {}), ...(source_quote ? { source_quote } : {}) };
      let took = false;
      const take = (k: SlotKey, p: Part<unknown>) => {
        if (beforeHide || !wins(n, partsAt[k])) return;
        parts[k] = p as never;
        took = true;
        if (n !== undefined) partsAt[k] = n;
      };
      if (key === "title") {
        const v = (value && typeof value === "object" ? value : {}) as { title?: unknown; summary?: unknown };
        const text = (x: unknown) => (typeof x === "string" ? x : "");
        // A half the person set stays theirs, whatever the state says (stream rule 2).
        take(
          "title",
          pinned?.includes("title")
            ? { state: "pinned", value: text(v.title) }
            : { state, value: text(v.title), ...extra },
        );
        take(
          "summary",
          pinned?.includes("summary")
            ? { state: "pinned", value: text(v.summary) }
            : { state, value: text(v.summary) },
        );
      } else {
        take(key, { state, value: value ?? live.parts[key].value, ...extra } as Part<unknown>);
      }
      // Answered either way; one that came back with nothing the words support is not in (L-DRAFT.parts/1).
      const waiting = (live.loader?.waiting ?? []).filter((k) => k !== key);
      if (!partIn(parts, key)) waiting.push(key);
      const loader = live.loader
        ? {
            ...live.loader,
            answered: { ...live.loader.answered, [key]: live.loader.answered[key] ?? now },
            waiting,
          }
        : null;
      // A value landed: no longer given up.
      const landed = hasValue(parts[key] as Part<unknown>);
      const gaveUp =
        live.gaveUp && landed
          ? { ...live.gaveUp, keys: live.gaveUp.keys.filter((k) => k !== key) }
          : live.gaveUp;
      return {
        ...live,
        parts,
        loader,
        // An update older than what is shown leaves the row as it is: still being built if it was, and not "Waiting
        // for your words" (case 12, before the read).
        updating: took ? live.updating.filter((k) => k !== key) : live.updating,
        gaveUp,
        at: { ...live.at, parts: partsAt, top },
      };
    }
    case "receipt":
      if (beforeHide || !wins(n, live.at.receipt)) return { ...live, at: { ...live.at, top } };
      return {
        ...live,
        receipt: e.data.lines ?? [],
        suggestions: e.data.suggestions ?? [],
        at: { ...live.at, receipt: n ?? live.at.receipt, top },
      };
    case "done": {
      const build = run ?? live.loaderRun ?? live.runId;
      if (!build) return live;
      const ended = live.ended.includes(build) ? live.ended : [...live.ended, build];
      if (build !== live.runId) return { ...live, ended, at: { ...live.at, top } };
      return {
        ...live,
        ended,
        running: false,
        updating: [],
        ready: Boolean(e.data.ready),
        at: { ...live.at, top },
      };
    }
    default:
      return live;
  }
}

/** C-DRAFT-LOADER.failure/1: these parts stop counting as pending. Each slot says "Couldn't work this out. Add it
 * yourself." with "Change", and the bar counts it as answered. A `part` that lands later still fills its slot. The
 * parts are remembered with their build, so a draft reply that says they are still building leaves them so. A half of
 * the title the person set is never touched (rule 6); the other half keeps its words (`TitleSlot`). */
export function failParts(live: Live, keys: readonly DraftPartKey[], now: number): Live {
  const out = keys.filter((k) => live.updating.includes(k));
  if (!out.length) return live;
  const parts = { ...live.parts };
  for (const k of out) {
    const slots: SlotKey[] = k === "title" ? ["title", "summary"] : [k];
    for (const s of slots)
      if (parts[s].state !== "pinned") parts[s] = { ...parts[s], state: "failed" } as never;
  }
  const answered = { ...(live.loader?.answered ?? {}) };
  for (const k of out) answered[k] ??= now;
  const updating = live.updating.filter((k) => !out.includes(k));
  const run = live.runId;
  const kept = live.gaveUp && live.gaveUp.run === run ? live.gaveUp.keys : [];
  const running = live.running && updating.length > 0;
  return {
    ...live,
    parts,
    updating,
    loader: live.loader ? { ...live.loader, answered } : null,
    running,
    gaveUp: run ? { run, keys: [...kept, ...out.filter((k) => !kept.includes(k))] } : live.gaveUp,
    // Nothing left to wait for: given up here, so it is not followed again.
    lost: live.running && !running ? run : live.lost,
  };
}

/** Parts past 10 × their mean are given up (failure/1). True in `ended` once nothing is left to wait for. */
export function giveUp(live: Live, now: number): Live {
  if (!live.running || !live.loader) return live;
  return failParts(live, givenUp(live.loader, now), now);
}

/** The stream is gone for good (closed, the server's `error`, no reconnect): every part still out fails. */
export function loseStream(live: Live, now: number): Live {
  if (!live.running) return live;
  return { ...failParts(live, live.updating, now), running: false, updating: [], lost: live.runId };
}

/** The six parts, in E-ENUMS.draft order. */
export const PART_KEYS: readonly DraftPartKey[] = ["title", "often", "who", "value", "area", "similar"];

/** C-DRAFT-LOADER.maths/7 with L-DRAFT.parts/1 (BLD-C157): a part is in when it shows a value, or when it failed or
 * was given up and asks the person to add it (failure/1). One the words do not support reads "Waiting for your
 * words" and is not in. Similar ideas are in unless they are being built: they may be empty (L-DRAFT.parts/7), their
 * slot never reads "Waiting for your words", and the draft's read shows "checked, no match" as `waiting`, the same
 * as "not checked yet" (the stream says `filled` with no matches), so both wire shapes agree. */
export function partIn(parts: Parts, key: DraftPartKey): boolean {
  const p = parts[key] as Part<unknown>;
  if (p.state === "failed") return true;
  if (key === "similar") return p.state !== "updating";
  return hasValue(p);
}

/** All six are in and nothing is building: the loader fills, says "All 6 parts are in" and folds (maths/7). A run
 * that finishes with any part waiting for words is not all in: the strip folds away without that line. */
export function allIn(live: Live): boolean {
  return !live.running && PART_KEYS.every((k) => partIn(live.parts, k));
}

/** A part to show as a value: filled, or changed by the person ("Your call"). */
export function hasValue(p: Part<unknown> | undefined): boolean {
  if (!p || (p.state !== "filled" && p.state !== "pinned")) return false;
  return hasWords(p);
}

/** The part holds something to show, whatever its state. */
export function hasWords(p: Part<unknown> | undefined): boolean {
  const v = p?.value;
  if (v === null || v === undefined) return false;
  if (typeof v === "string") return v.trim().length > 0;
  if (Array.isArray(v)) return v.length > 0;
  return true;
}
