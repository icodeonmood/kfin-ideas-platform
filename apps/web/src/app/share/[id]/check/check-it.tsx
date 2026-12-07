"use client";

/**
 * S-05 "Check it, then send it" (steps 2 and 3 of 3; J-SHARE/7–11, the S-05 steps of J-SIMILAR and J-RECOVER).
 *
 * Desktop: the task bar, a rail of the seven parts, each with a one-line status that changes the moment its content
 * does (S-05.rules/2), and one part on stage at a time; parts slide forward and back (S-05.rules/1), and optional
 * parts skip with no extra clicks (/3). Phone: one scrolling page with the same parts in the same order, then the
 * declaration and Submit (S-05.phone). Every message sits under what it is about (S-05.rules/5); no snackbars.
 *
 * Data: the draft (A-API.drafts), its sorting, fix, helpers and the Send part's last look (lane C), similar ideas and
 * "Keep mine separate" (c/similar), files and links (A-API.files), the merge request (lane F). Submit sends the
 * declaration's version with an idempotency key and hands over to S-06 with the idea's reference (L-SUBMIT.send).
 *
 * Flag S2 "Check first" (P-DECISIONS.experiments, L-SIMILAR "Flag S2"; BLD-C176), handed in by the page: when the top
 * similar idea is `close`, the comparison comes first. On desktop the similar ideas become part 1 of the rail and Check
 * it opens on them (Review.md, `simulatorS2=Check first`); on a phone the comparison stands before the rest of the page
 * until the person teams up or says "Mine is different" (PhoneReview.md). With no close match, or without the flag,
 * Check it is exactly the default.
 */
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState, useSyncExternalStore } from "react";

import { IconTick } from "@/components/shell/icons";
import { Taskbar, type SaveState } from "@/components/shell/taskbar";
import { useTeamUpSheet, type TeamUpSent } from "@/components/teamup/teamup-sheet";
import { Button, ButtonLink } from "@/components/ui/button";
import { FieldMsg } from "@/components/ui/field";
import { Loading, SkeletonRows } from "@/components/ui/skeleton";
import type {
  ApiError,
  ConfigResponse,
  HiddenDetail,
  SendViewResponse,
  ShowReason,
  SortingResponse,
  UploadConfig,
} from "@/lib/contracts";
import { believe, fromBeforeHide } from "@/lib/compose/hidden";
import { flagEvent } from "@/lib/flags-client";

import { CheckFirstPhone } from "./check-first";
import { api, sendKey, sendQueue, type Call, type CheckDraft, type MergeState } from "./client";
import { CHECK_COPY, PARTS, type PartNo } from "./copy";
import { FixPartBody, FixSheet, typedAnything, type FixPart, type FixProblem } from "./fix";
import { HiddenTile } from "./hidden";
import { lastLook } from "./last-look";
import {
  CHECK_FIRST_ORDER,
  DEFAULT_ORDER,
  EMPTY_FIX,
  fixFormFrom,
  fixRequest,
  mergedView,
  mergeView,
  nextIn,
  oneLine,
  partFromStep,
  passedParts,
  placeIn,
  prevIn,
  proofCounts,
  READ_TRIES,
  rowView,
  similarRail,
  sortingCount,
  stepOf,
  stillUploading,
  strongMatch,
  type FixForm,
  type SimilarLoad,
  type TileAction,
} from "./model";
import {
  BackToWords,
  HelpersBody,
  PartFrame,
  SendBar,
  SendRows,
  SortingBody,
  WordsBody,
  type LineEdits,
  type SendState,
} from "./parts";
import { NO_LINK, ProofBody, type LinkBox } from "./proof";
import { SimilarGrid } from "./similar";
import { useProof } from "./use-proof";

import "./check.css";

const C = CHECK_COPY;
const DEFAULT_LIMIT_MB = 25;

// ---------------------------------------------------------------------------------------------------------------
// Small browser hooks
// ---------------------------------------------------------------------------------------------------------------

function subscribeOnline(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

export function useOnline(): boolean {
  return useSyncExternalStore(
    subscribeOnline,
    () => navigator.onLine,
    () => true,
  );
}

const PHONE = "(max-width: 720px)";

function subscribePhone(cb: () => void) {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const m = window.matchMedia(PHONE);
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
}

export function usePhone(): boolean {
  return useSyncExternalStore(
    subscribePhone,
    () => typeof window.matchMedia === "function" && window.matchMedia(PHONE).matches,
    () => false,
  );
}

/** The part whose text box has the cursor, as the page stands. */
function partTypedIn(): PartNo | null {
  const box = document.activeElement?.closest<HTMLElement>(".fld");
  const part = box?.closest<HTMLElement>("[data-part]")?.dataset.part;
  return part ? (Number(part) as PartNo) : null;
}

// ---------------------------------------------------------------------------------------------------------------
// The screen
// ---------------------------------------------------------------------------------------------------------------

export function CheckIt({
  draftId,
  config: initialConfig,
  blackout = false,
  flags = null,
}: {
  draftId: string;
  config: ConfigResponse | null;
  /** `files.blackout` (DEC-107, BLD-C064): "Hide it for me" on a file is offered only while it is on. */
  blackout?: boolean;
  /** S2 as the server decided it for this person (P-DECISIONS.experiments). Null: the default, and nothing logged. */
  flags?: { checkFirst: boolean } | null;
}) {
  const router = useRouter();
  const online = useOnline();
  const phone = usePhone();

  const [draft, setDraft] = useState<CheckDraft | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [config, setConfig] = useState<ConfigResponse | null>(initialConfig);
  const [uploads, setUploads] = useState<UploadConfig | null>(null);
  const [part, setPart] = useState<PartNo>(1);
  // The part open now, for replies that arrive after an await (BLD-C233): a late answer never moves the page.
  const partRef = useRef<PartNo>(1);
  useEffect(() => {
    partRef.current = part;
  }, [part]);
  const [dir, setDir] = useState<1 | -1>(1);
  const [done, setDone] = useState<ReadonlySet<PartNo>>(new Set());
  /** BLD-C156: the parts the saved step is past when the draft was read, ticked after a reload as well. */
  const [passed, setPassed] = useState<ReadonlySet<PartNo>>(new Set());

  const [sorting, setSorting] = useState<SortingResponse | null>(null);
  const [sortError, setSortError] = useState<string | null>(null);
  const [triedUnconfirmed, setTriedUnconfirmed] = useState(false);

  const [similar, setSimilar] = useState<SimilarLoad>({ state: "loading" });
  // Flag S2 (BLD-C176): the page renders in the drawn order at once. A close match that arrives while a Check it
  // opened fresh is still untouched puts the similar ideas first (the alternative), and is the exposure (either).
  const s2On = flags !== null;
  const checkFirst = Boolean(flags?.checkFirst);
  const [order, setOrder] = useState<readonly PartNo[]>(DEFAULT_ORDER);
  const orderRef = useRef<readonly PartNo[]>(DEFAULT_ORDER);
  const [firstUp, setFirstUp] = useState(false);
  const [compareDone, setCompareDone] = useState(false);
  const openedFresh = useRef(false);
  const touched = useRef(false);
  const decided = useRef(false);
  const compareOutcome = useRef(false);
  const checkLogged = useRef(false);
  const focusAfterCompare = useRef(false);
  const [merge, setMerge] = useState<MergeState | null>(null);
  const [kept, setKept] = useState(false);
  const [mergeError, setMergeError] = useState<{ where: "bar" | "grid"; text: string } | null>(null);

  const [fixPart, setFixPart] = useState<FixPart>({ kind: "none" });
  const [fixForm, setFixForm] = useState<FixForm>(EMPTY_FIX);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [fixError, setFixError] = useState<string | null>(null);
  const [removingFix, setRemovingFix] = useState(false);

  const [helpers, setHelpers] = useState<{ picks: string[]; text: string }>({ picks: [], text: "" });
  const [helpersError, setHelpersError] = useState<string | null>(null);

  const [sendView, setSendView] = useState<SendViewResponse | null>(null);
  const [sendLoad, setSendLoad] = useState<"idle" | "failed">("idle");
  const [sendState, setSendState] = useState<SendState>({ kind: "idle" });
  /** Bumped when a send kept on this device is found on load, so it is sent once the page is ready. */
  const [replay, setReplay] = useState(0);
  /** Submit's `not_ready` for the title or what happens, shown under that line on part 1. */
  const [wordErrors, setWordErrors] = useState<Partial<Record<"title" | "summary", string>>>({});

  // What is being typed, and not on the server yet. Here, above the phone's one page and the desk's one part at a time: a
  // window that crosses the width between them takes every box away and draws it again (BLD-D047).
  const lines = useState<LineEdits>({});
  const link = useState<LinkBox>(NO_LINK);

  const [save, setSave] = useState<SaveState>("saved");
  const [savedAt, setSavedAt] = useState<Date | string | null>(null);
  /** The server's words for `savedAt`, read with it: "Saved Monday, 10:59 pm" on an earlier day (BLD-C192). A save
   * made here is now, so it reads the time alone again. */
  const [savedLabel, setSavedLabel] = useState<string | null>(null);

  const heading = useRef<HTMLHeadingElement>(null);
  const railStatusId = useId();
  const moved = useRef(false);
  const idemKey = useRef<string | null>(null);
  const queued = useRef(false);
  const writes = useRef(0);
  /** Every change on its way or back, counted, so a read of the draft can tell that something newer happened while it
   * was out (as Tell it does, BLD-C260). */
  const changes = useRef(0);
  /** "Hide it" or "Show it" was pressed and the draft has not been read since; and the details hidden again here
   * (BLD-C264, BLD-C268). */
  const mustRead = useRef(false);
  const hidAgain = useRef(new Set<string>());
  const helperTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** The latest picks and words, so a save that waits for typing to pause never sends picks from before a click. */
  const helpersNow = useRef<{ picks: string[]; text: string }>({ picks: [], text: "" });
  /** What is on screen for them is not on the server: waiting for a pause, on its way, or its save failed. */
  const helpersUnsaved = useRef(false);

  const applyFix = useCallback((fix: CheckDraft["fix"]) => {
    if (fix && fix.how && fix.included) {
      setFixPart({ kind: "added", line: C.fix.included(fix.ready_count), fixLine: oneLine(fix.how) });
    } else if (fix) setFixPart({ kind: "started" });
    setFixForm(fixFormFrom(fix));
  }, []);

  const applyHelpers = useCallback((h: CheckDraft["helpers"]) => {
    const saved = { picks: h?.picks ?? [], text: h?.text ?? "" };
    helpersNow.current = saved;
    setHelpers(saved);
  }, []);

  /** After "Hide it" or "Show it": the words, the hidden list, the fix and the helper line as the server has them now. Nothing else on
   * the page moves, and what the person typed and the server does not have stays: a line being changed and the fix sheet
   * keep their own text, and so do the helpers while they are not saved. While a change is on its way its reply asks (`track`);
   * one that happened during the read makes it ask again, READ_TRIES at most. */
  const readAgain = useCallback(async () => {
    for (let left = READ_TRIES; left > 0 && mustRead.current && writes.current === 0; left -= 1) {
      const before = changes.current;
      const r = await api.draft(draftId);
      if (!r.ok || !r.body) return;
      if (changes.current !== before) continue;
      mustRead.current = false;
      believe(r.body.hidden, hidAgain.current);
      setDraft(r.body);
      applyFix(r.body.fix);
      if (!helpersUnsaved.current) applyHelpers(r.body.helpers);
    }
  }, [draftId, applyFix, applyHelpers]);

  const applySend = useCallback((r: Call<SendViewResponse>) => {
    if (r.ok) {
      setSendView(r.body);
      setSendLoad("idle");
    } else setSendLoad("failed");
  }, []);
  const look = useMemo(() => lastLook(() => api.send(draftId), applySend), [draftId, applySend]);

  /** A write the task bar's save status follows: "Saving…", then "Saved at 1:38 pm" (C-TASKBAR.save). */
  const track = useCallback(
    async <T,>(p: Promise<Call<T>>): Promise<Call<T>> => {
      touched.current = true;
      writes.current += 1;
      changes.current += 1;
      setSave("saving");
      const r = await p;
      writes.current -= 1;
      changes.current += 1;
      if (r.ok) {
        setSavedAt(new Date());
        setSavedLabel(null);
        if (writes.current === 0) setSave("saved");
      } else if (writes.current === 0) setSave(navigator.onLine ? "saved" : "offline");
      void readAgain(); // only when "Hide it" or "Show it" is still waiting for a read
      look.changed(); // also when it failed: the server may have it, with only the answer lost
      return r;
    },
    [readAgain, look],
  );

  /** J-SIMILAR/6a, L-MERGE.request/5 (BLD-C155): merged into another idea, so nothing here changes or sends. */
  const readOnly = Boolean(draft?.merged_into) || merge?.state === "accepted";

  const limits = uploads ?? config?.uploads ?? null;
  const limitMb = limits?.limit_mb ?? DEFAULT_LIMIT_MB;
  // Part 4's rows and what adding, retrying, hiding and removing does (use-proof.ts, shared with the edit page).
  const {
    proof,
    load: loadProof,
    addFiles,
    addLinks,
    retryFile,
    hideFile,
    removeFile,
    noteFile,
  } = useProof(draftId, track, limitMb);

  // --- Loading ----------------------------------------------------------------------------------------------------

  const loadSimilar = useCallback(async () => {
    // Both answers are applied together, as the grid needs them: a tile never shows "Team up" for a moment before the
    // merge request says it is already asked. The page itself never waits for them.
    const [s, m] = await Promise.all([api.similar(draftId), api.merge(draftId)]);
    const load: SimilarLoad =
      s.ok && Array.isArray(s.body) ? { state: "ok", matches: s.body } : { state: "failed" };
    setSimilar(load);
    if (m.ok && m.body && typeof m.body === "object") setMerge(m.body);
    if (!s2On || decided.current) return;
    decided.current = true;
    // S2: only a close top match on a Check it opened fresh and not yet touched changes anything (BLD-C176). An
    // accepted merge request makes the page read-only (BLD-C155), so S2 never reorders it or shows the comparison.
    const accepted = Boolean(m.ok && m.body && typeof m.body === "object" && m.body.state === "accepted");
    if (accepted || !strongMatch(load) || !openedFresh.current || moved.current || touched.current) return;
    flagEvent("s2", "s2.check", "close_match", "S-05", draftId); // the exposure, in either variant
    if (!checkFirst) return;
    orderRef.current = CHECK_FIRST_ORDER;
    setOrder(CHECK_FIRST_ORDER);
    setFirstUp(true);
    setPart(3);
    flagEvent("s2", "s2.compare", "shown", "S-05", draftId);
  }, [draftId, s2On, checkFirst]);

  const fetchAll = useCallback(
    () =>
      Promise.all([
        api.draft(draftId),
        api.sorting(draftId),
        initialConfig ? Promise.resolve(null) : api.config(),
        api.uploads(),
      ]),
    [draftId, initialConfig],
  );

  const apply = useCallback(
    ([d, s, cfg, up]: Awaited<ReturnType<typeof fetchAll>>) => {
      if (!d.ok || !d.body) {
        setLoadFailed(true);
        return;
      }
      setLoadFailed(false);
      const body = d.body;
      setDraft(body);
      setSavedAt(body.saved_at ?? null);
      setSavedLabel(body.saved_labels?.status ?? null);
      const merged = Boolean(body.merged_into);
      // Merged: nothing to send, so a saved "send" opens part 1, as the board draws it (BLD-C155).
      const at = partFromStep(body.step);
      setPart(merged && at === 7 ? 1 : at);
      setPassed(passedParts(body.step));
      // Not in Check it before (Tell it's step): S2 may open it on the comparison. A merged draft is only read, each
      // part as it was left, so S2 never reorders it (BLD-C155).
      const onlyRead = merged || body.merge_request?.state === "accepted";
      openedFresh.current = !onlyRead && !/^(?:check:|send$)/.test(String(body.step ?? ""));
      if (flags && !onlyRead && !checkLogged.current) {
        // S2's deciding metrics need the draft that reached Check it, in either variant (codes and an id only). A
        // read-only page (merged, BLD-C155) is not one S2 can change, so it is not counted.
        checkLogged.current = true;
        flagEvent("s2", "s2.check", "opened", "S-05", draftId);
      }
      if (s.ok) setSorting(s.body);
      if (cfg && cfg.ok) setConfig(cfg.body);
      if (up.ok && up.body && typeof up.body.limit_mb === "number") setUploads(up.body);
      setKept(Boolean(body.kept_separate));
      loadProof(body.files ?? []);
      const asked = body.merge_request;
      if (asked && asked.state !== "none") setMerge((m) => m ?? { ...asked, after: null });
      applyFix(body.fix);
      applyHelpers(body.helpers);
      const waiting = merged ? null : sendQueue.load(draftId);
      if (merged) sendQueue.clear(draftId); // a send kept on this device has nothing left to send
      if (waiting) {
        idemKey.current = waiting;
        queued.current = true;
        setSendState({ kind: "queued" });
        setReplay((n) => n + 1);
      }
      void loadSimilar();
    },
    [loadSimilar, loadProof, applyFix, applyHelpers, draftId, flags],
  );

  useEffect(() => {
    let live = true;
    void fetchAll().then((r) => {
      if (live) apply(r);
    });
    return () => {
      live = false;
    };
  }, [fetchAll, apply]);

  // On a phone the last look is on the same page as everything else. A merged draft's parts 2 and 4 to 6 read as
  // the last look words them (BLD-C155).
  useEffect(() => {
    if ((phone || readOnly) && draft && !sendView && sendLoad === "idle") look.open();
  }, [phone, readOnly, draft, sendView, sendLoad, look]);

  // There it follows what is saved on the page (BLD-C280).
  useEffect(() => {
    look.follow(phone && !readOnly && online);
    return () => look.follow(false);
  }, [phone, readOnly, online, look]);

  // A file's check ends on the server, with nothing saved here, and may take the file out of the count.
  const fileStates = useRef(new Map<string, string>());
  useEffect(() => {
    const before = fileStates.current;
    const now = new Map<string, string>();
    for (const p of proof) if (p.item?.id) now.set(p.item.id, p.item.state);
    fileStates.current = now;
    if ([...now].some(([id, state]) => before.has(id) && before.get(id) !== state)) look.changed();
  }, [proof, look]);

  // --- Moving between parts ---------------------------------------------------------------------------------------

  const go = useCallback(
    (n: PartNo, opts: { forwardFrom?: PartNo } = {}) => {
      touched.current = true;
      if (phone) {
        // One page: "Go to the sorting", a Send row's "Change" and "Change the attached files" take the person to
        // that part's heading, scrolled to and focused (L-SORT.rules/4, WCAG 2.4.3).
        const h = document.querySelector<HTMLElement>(`[data-part="${n}"] .ck-h`);
        h?.scrollIntoView?.({ block: "start" });
        h?.focus({ preventScroll: true });
        return;
      }
      setDir(n >= part ? 1 : -1);
      if (opts.forwardFrom) {
        const from = opts.forwardFrom;
        setDone((s) => new Set([...s, from]));
      }
      moved.current = true;
      setPart(n);
      if (n === 7) {
        // A message from an earlier try is about a state that may have changed since; the last look is read again.
        setSendState((st) => (st.kind === "sending" || st.kind === "queued" ? st : { kind: "idle" }));
        void look.ask();
      }
      // A merged draft is read, never written: moving between its parts saves nothing (BLD-C155).
      if (!readOnly) void api.step(draftId, stepOf(n));
    },
    [draftId, part, look, phone, readOnly],
  );

  useEffect(() => {
    if (!moved.current || phone) return;
    // A width change leaves the cursor in the box being typed in, or in the sheet open over the page (BLD-D047).
    if (document.activeElement?.closest('.fld, [role="dialog"]')) return;
    heading.current?.focus();
  }, [part, phone]);

  // --- Part 1: your words, hidden details --------------------------------------------------------------------------

  const saveWord = async (key: "title" | "summary" | "often", value: string) => {
    const r = await track(api.part(draftId, key, value));
    if (!r.ok) return false;
    if (key !== "often") setWordErrors((e) => ({ ...e, [key]: undefined }));
    const reply = (r.body as { draft?: CheckDraft } | null)?.draft;
    const old = fromBeforeHide(reply?.hidden, hidAgain.current);
    const next = old ? undefined : reply; // from before "Hide it": only the line just saved is shown from it
    setDraft(
      (d) =>
        next ?? (d ? { ...d, parts: { ...d.parts, [key]: { ...d.parts[key], value, state: "pinned" } } } : d),
    );
    return true;
  };

  const updateHidden = (h: HiddenDetail) =>
    setDraft((d) => (d ? { ...d, hidden: d.hidden.map((x) => (x.id === h.id ? h : x)) } : d));

  const showHidden = async (id: string, reason: ShowReason): Promise<boolean | string> => {
    const r = await track(api.showHidden(draftId, id, reason));
    if (r.ok && r.body) {
      hidAgain.current.delete(id);
      updateHidden(r.body);
      // The server put the value back in its line, which may be the title, the fix or the helper line (BLD-C268).
      mustRead.current = true;
      void readAgain();
      return true;
    }
    // 403 and 409: the server's words, under the tile ("The review desk hid this…", "This line has changed since…").
    return (!r.ok && (r.status === 403 || r.status === 409) && r.error?.message) || false;
  };

  const hideAgain = async (id: string) => {
    const r = await track(api.hideAgain(draftId, id));
    if (r.ok && r.body) {
      updateHidden(r.body);
      // The server hid the value in the title, the fix and their other places too (BLD-C264).
      hidAgain.current.add(id);
      mustRead.current = true;
      void readAgain();
    }
    return r.ok;
  };

  // --- Part 2: sorting ---------------------------------------------------------------------------------------------

  const changeSorting = async (patch: Parameters<typeof api.patchSorting>[1]) => {
    setSortError(null);
    const r = await track(api.patchSorting(draftId, patch));
    if (r.ok) setSorting(r.body);
    else setSortError(r.error?.message || C.failed);
  };

  const confirmSorting = async () => {
    setSortError(null);
    const r = await track(api.patchSorting(draftId, { confirm: true }));
    if (!r.ok) {
      setSortError(r.error?.message || C.failed);
      return;
    }
    setSorting(r.body);
    if (r.body.confirmed) {
      setTriedUnconfirmed(false);
      if (phone) return;
      // On to the next part only if the sorting is still open: someone who opened another part while the reply was
      // on its way stays where they are (BLD-C176's "never move the page under someone who is busy", BLD-C233).
      if (partRef.current === 2) go(nextIn(orderRef.current, 2), { forwardFrom: 2 });
      else setDone((d) => new Set([...d, 2]));
    }
  };

  // --- Part 3: similar ideas ---------------------------------------------------------------------------------------

  const matches = similar.state === "ok" ? similar.matches : [];
  const asked = mergeView(merge, matches);
  // Merged: lane F's words when its read says so, else the drawn ones from the draft's own `merged_into`.
  const mv = readOnly ? (mergedView(draft?.merged_into, asked) ?? asked) : asked;

  /** S2: typing in, or moving into, anything on the page counts as begun, so a late close match never reorders the
   * page, or moves it to the comparison, under someone who is busy with it (BLD-C176). Only the person's own focus
   * and input: the page moves focus itself only after they have moved. */
  const touchWatch = {
    onFocusCapture: () => {
      touched.current = true;
    },
    onInputCapture: () => {
      touched.current = true;
    },
  };

  /** S2 on a phone: the comparison closes, and focus goes to the first part of the page it reveals (WCAG 2.4.3). */
  const closeCompare = () => {
    focusAfterCompare.current = true;
    setCompareDone(true);
  };
  useEffect(() => {
    if (!compareDone || !focusAfterCompare.current) return;
    focusAfterCompare.current = false;
    requestAnimationFrame(() =>
      document.querySelector<HTMLElement>(".ck-ph [data-part] .ck-h")?.focus({ preventScroll: false }),
    );
  }, [compareDone]);

  /** S2: what the person did with the comparison put first, logged once (codes only, BLD-C176). */
  const compared = (outcome: "moved_on" | "kept_separate" | "merge_asked" | "mine_is_different") => {
    if (!firstUp || compareOutcome.current) return;
    compareOutcome.current = true;
    flagEvent("s2", "s2.compare", outcome, "S-05", draftId);
  };

  /** A failed Withdraw says so where it was pressed: on the bar under the task bar, or under the grid. */
  const withdraw = async (
    action: Extract<TileAction, { kind: "waiting" }>,
    where: "bar" | "grid" = "grid",
  ) => {
    setMergeError(null);
    const r =
      "merge" in action.withdraw
        ? await track(api.withdrawMerge(draftId))
        : await track(api.withdrawTeamUp(action.withdraw.requestId));
    if (!r.ok) setMergeError({ where, text: r.error?.message || C.failed });
    await loadSimilar();
  };

  const mergeAction = async () => {
    const a = mv?.action;
    if (!a) return;
    if (a.op === "withdraw") await withdraw({ kind: "waiting", label: "", withdraw: { merge: true } }, "bar");
    else if (a.op === "submit") go(7);
  };

  // "Next" only moves on: it records nothing. Only an explicit "Keep mine separate" in lane F's sheet does, so the
  // review desk never reads "kept it separate" for someone who only carried on (BLD-C131, as amended).
  const similarNext = () => {
    compared("moved_on");
    go(nextIn(orderRef.current, 3), { forwardFrom: 3 });
  };

  /** The sheet's send. "Keep mine separate" is a team-up request sent with the draft (BLD-F020, BLD-F071): the
   * draft is kept separate and the grid folds (C-SIMGRID.grid/4, V-ACC.share/7); a merge request reloads the bar.
   * The grid folds only once the server has recorded it; if it has not, the grid stays and the drawn line under it
   * says so, so the person can choose again (BLD-C131). */
  const teamUpSent = async (sent: TeamUpSent) => {
    if (sent.kind === "teamup") {
      setMergeError(null);
      const r = await track(api.keepSeparate(draftId, true));
      if (r.ok) {
        setKept(true);
        // S2: only once it is recorded (BLD-C176).
        compared("kept_separate");
        closeCompare();
      } else setMergeError({ where: "grid", text: C.failed });
    } else {
      look.changed(); // the sheet posted it by itself
      compared("merge_asked");
      closeCompare();
    }
    void loadSimilar();
  };
  const teamUpWithdrawn = () => {
    look.changed();
    void loadSimilar();
  };

  const showAgain = async () => {
    const r = await track(api.keepSeparate(draftId, false));
    if (r.ok) setKept(false);
  };

  // The sheet is the page's, so it stays open, with its note, while the grid folds behind it and while the window crosses
  // the phone's width (BLD-D047). Focus goes back to the button that opened it; once the grid has folded ("Keep mine
  // separate"), to "Show them again"; else to what stands where "Team up" was, marked with teamUpOpener (WCAG 2.4.3,
  // BLD-F074).
  const showAgainButton = useRef<HTMLButtonElement>(null);
  const teamUp = useTeamUpSheet({
    onSent: (sent) => void teamUpSent(sent),
    onWithdrawn: teamUpWithdrawn,
    draftId,
    draftTitle: String(draft?.parts?.title?.value ?? ""),
    returnFocus: () => showAgainButton.current,
  });

  // The window became a desk's, which shows one part at a time: it opens on the part the person is busy with.
  const [drawnFor, setDrawnFor] = useState(phone);
  if (drawnFor !== phone) {
    setDrawnFor(phone);
    const busyWith = phone ? null : teamUp.isOpen ? 3 : sheetOpen ? 5 : partTypedIn();
    if (busyWith) setPart(busyWith);
  }

  // --- Part 5: the fix ---------------------------------------------------------------------------------------------

  const addFix = async (form: FixForm) => {
    const r = await track(api.putFix(draftId, fixRequest(form, true)));
    if (!r.ok) {
      const code = r.error?.code;
      const message = r.error?.message;
      if (code === "fix_how_needed" || r.error?.field === "how") {
        return { field: "how" as const, message: message || C.sheet.howNeeded };
      }
      if (code === "worth_unclear")
        return { field: "worth" as const, message: message || C.sheet.worthUnclear };
      return { field: null, message: message || C.failed };
    }
    const p = r.body.part;
    setFixPart(
      p.rail === "Added"
        ? { kind: "added", line: p.line, fixLine: p.fix_line, sizeLine: p.size_line }
        : { kind: "started" },
    );
    setFixForm(form);
    setSheetOpen(false);
    return null;
  };

  /** The cross, "Close, and keep what you wrote": saved first, closed after, so nothing is lost on a failed save.
   * A figure the server cannot read (`worth_unclear`) keeps the sheet open with its line under the figure. */
  const keepFix = async (form: FixForm): Promise<FixProblem | null> => {
    // An added fix stays as it was; a sheet with nothing typed just closes.
    if (fixPart.kind === "added" || !typedAnything(form)) {
      setSheetOpen(false);
      return null;
    }
    const r = await track(api.putFix(draftId, fixRequest(form, false)));
    if (!r.ok) {
      if (r.error?.code === "worth_unclear") {
        return { field: "worth", message: r.error.message || C.sheet.worthUnclear };
      }
      return { field: null, message: r.error?.message || C.failed };
    }
    setFixForm(form);
    setFixPart({ kind: "started" });
    setFixError(null);
    setSheetOpen(false);
    return null;
  };

  const removeFix = async () => {
    setRemovingFix(true);
    const r = await track(api.removeFix(draftId));
    setRemovingFix(false);
    if (r.ok) {
      setFixPart({ kind: "none" });
      setFixForm(EMPTY_FIX);
      setFixError(null);
    } else setFixError(C.failed);
  };

  // --- Part 6: who would help --------------------------------------------------------------------------------------

  const putHelpers = useCallback(
    async (next: { picks: string[]; text: string }) => {
      const r = await track(
        api.putHelpers(draftId, { picks: next.picks, text: next.text.trim() || undefined }),
      );
      if (r.ok && helpersNow.current === next) helpersUnsaved.current = false;
      setHelpersError(r.ok ? null : C.failed);
    },
    [draftId, track],
  );

  const pickHelpers = (picks: string[]) => {
    const next = { ...helpersNow.current, picks };
    helpersNow.current = next;
    helpersUnsaved.current = true;
    setHelpers(next);
    if (helperTimer.current) clearTimeout(helperTimer.current);
    void putHelpers(next);
  };

  const typeHelpers = (text: string) => {
    const next = { ...helpersNow.current, text };
    helpersNow.current = next;
    helpersUnsaved.current = true;
    setHelpers(next);
    if (helperTimer.current) clearTimeout(helperTimer.current);
    helperTimer.current = setTimeout(() => {
      helperTimer.current = null;
      void putHelpers(helpersNow.current);
    }, 700);
  };

  // --- Part 7: send ------------------------------------------------------------------------------------------------

  const sortingUnconfirmed =
    sorting !== null
      ? !sorting.confirmed
      : Boolean(sendView?.go_to || sendView?.problems.some((p) => p.code === "sorting_unconfirmed"));
  const canSubmit = !(mv && !mv.canSubmit);

  /** Offline at Submit: kept on this device and sent when the connection is back (V-FIELDS.checkit/14). */
  const queue = () => {
    idemKey.current ??= sendKey(draftId);
    sendQueue.save(draftId, idemKey.current);
    queued.current = true;
    setSendState({ kind: "queued" });
  };

  const submit = async () => {
    if (!navigator.onLine) {
      queue();
      return;
    }
    if (sortingUnconfirmed) {
      sendQueue.clear(draftId);
      setSendState({ kind: "unconfirmed" });
      return;
    }
    // A file still uploading holds Submit, in the server's words under its row (DEC-144 (1), amending
    // L-SUBMIT.pre/3, BLD-B283); the server has no row for it yet. One still being checked goes with the idea and
    // opens for nobody else until both checks pass (DEC-127 (3)).
    const uploading = proof.filter(stillUploading);
    if (uploading.length) {
      sendQueue.clear(draftId);
      for (const p of uploading) noteFile(p.item?.id ?? p.key, C.proof.stillUploading);
      setSendState({ kind: "idle" });
      go(4);
      return;
    }
    // Words typed for "Who would help" that are still waiting for a pause go first (S-05 part 6).
    if (helperTimer.current) {
      clearTimeout(helperTimer.current);
      helperTimer.current = null;
      await putHelpers(helpersNow.current);
    }
    let view = sendView;
    if (!view) {
      const v = await api.send(draftId);
      if (!v.ok) {
        if (v.status === 0 && !navigator.onLine) queue();
        else setSendState({ kind: "failed" });
        return;
      }
      view = v.body;
      setSendView(view);
    }
    setSendState({ kind: "sending" });
    idemKey.current ??= sendKey(draftId);
    const r = await api.submit(draftId, view.declaration.version, idemKey.current);
    if (r.ok) {
      sendQueue.clear(draftId);
      // Straight after a send S-06 opens as the first arrival (`from=share`, S-06.rules/6, BLD-C084): the server's
      // `next.to` carries it, and so does this fallback.
      const to = r.body.next?.to || `/ideas/${encodeURIComponent(r.body.ref || r.body.idea_id)}?from=share`;
      router.replace(to);
      return;
    }
    if (r.status === 0) {
      if (!navigator.onLine) queue();
      else setSendState({ kind: "failed" });
      return;
    }
    // The server answered: nothing is left to send from this device.
    sendQueue.clear(draftId);
    refused(r.error);
  };

  /** A refusal goes where it is about (S-05.rules/5, A-API POST /drafts/:id/submit): the file's row, the words, the
   * sorting, or its own line under Submit; only a failure with no answer is "Couldn't send…" with Try again. */
  const refused = (error: ApiError["error"] | null) => {
    const code = error?.code;
    const message = error?.message || "";
    const field = error?.field;
    if (code === "sorting_unconfirmed") {
      // Not confirmed, or confirmed with a field left empty: the server's own line for which (L-SORT.rules/2).
      setSendState({ kind: "unconfirmed", message: message || undefined });
      return;
    }
    if (code === "file_blocked" && field && proof.some((p) => p.item?.id === field)) {
      noteFile(field, message || C.failed);
      setSendState({ kind: "idle" });
      go(4);
      return;
    }
    if (code === "not_ready" && (field === "title" || field === "summary")) {
      setWordErrors((e) => ({ ...e, [field]: message || C.failed }));
      setSendState({ kind: "idle" });
      go(1);
      return;
    }
    if (code === "not_a_draft") {
      // Already sent: its own line, and Submit stays unavailable rather than looping on Try again.
      setSendState({ kind: "refused", message: message || C.failed, final: true });
      return;
    }
    if (code === "not_ready") {
      // Any other part not ready (how often, for one): the server's words under Submit, never "Try again", which
      // would only meet the same refusal (S-05.rules/5).
      setSendState({ kind: "refused", message: message || C.failed });
      return;
    }
    if (
      message &&
      code &&
      ["merge_waiting", "file_blocked", "declaration_changed", "merged"].includes(code)
    ) {
      setSendState({ kind: "refused", message });
      void look.ask();
      return;
    }
    setSendState({ kind: "failed" });
  };

  // Offline at Submit, or a send kept on this device from an earlier visit: it goes when the connection is back,
  // with the page as it is then.
  const latestSubmit = useRef(submit);
  useEffect(() => {
    latestSubmit.current = submit;
  });
  useEffect(() => {
    if (online && queued.current) {
      queued.current = false;
      void latestSubmit.current();
    }
  }, [online, replay]);

  const goToSorting = () => {
    setTriedUnconfirmed(true);
    setSendState({ kind: "idle" });
    go(2);
  };

  // --- What each part shows ----------------------------------------------------------------------------------------

  if (loadFailed) {
    return (
      <div className="ck ck-loading">
        <FieldMsg>{C.failed}</FieldMsg>
        <Button
          variant="line"
          onClick={() => {
            setLoadFailed(false);
            void fetchAll().then(apply);
          }}
        >
          {C.retry}
        </Button>
      </div>
    );
  }
  if (!draft) {
    return (
      <div className="ck ck-loading">
        <Loading what={C.rail}>
          <SkeletonRows what={C.rail} rows={4} />
        </Loading>
      </div>
    );
  }

  const title = String(draft.parts?.title?.value ?? "");
  const summary = String(draft.parts?.summary?.value ?? "");
  const often = String(draft.parts?.often?.value ?? "");
  const attached = (draft.files ?? []).filter((f) => (f as { message_id?: string }).message_id);
  const controls = config?.sorting.controls;
  const helpersOptions = controls?.helpers ?? config?.sorting.helpers ?? [];
  const helpersAdded = helpers.picks.length > 0 || helpers.text.trim() !== "";
  const proofTrouble = proof.some((p) => {
    const s = rowView(p, limitMb).status;
    return s === "failed" || s === "found" || s === "too-big";
  });

  const proofCount = proofCounts(proof);
  const rail: Record<PartNo, string> = {
    1: attached.length ? C.words.railFiles(attached.length) : C.words.rail,
    2: sorting?.rail ?? "",
    3: similarRail(similar, mv),
    4: proof.length ? C.proof.count(proofCount.files, proofCount.links) : C.optional,
    5: fixPart.kind === "added" ? C.added : C.optional,
    6: helpersAdded ? C.added : C.optional,
    7: C.send.rail,
  };
  const attention: Record<PartNo, boolean> = {
    1: false,
    2: triedUnconfirmed && sortingUnconfirmed,
    3: mv?.state === "waiting",
    4: proofTrouble,
    5: false,
    6: false,
    7: false,
  };
  // A tick follows what the server keeps (BLD-C156): the sorting confirmed; the saved step past the part when the
  // draft was read; for part 3, "Keep mine separate" kept or a merge request answered; for part 5, a fix added. Moving
  // on in this visit ticks the part at once, as before.
  const answered = mv !== null && mv.state !== "waiting";
  // DEC-118 (BLD-C195): a draft can arrive with no title or no "what happens"; part 1 is not done until both are there.
  const wordsIn = title.trim() !== "" && summary.trim() !== "";
  const isDone = (n: PartNo) =>
    !attention[n] &&
    (n === 1 && !wordsIn
      ? false
      : n === 2
        ? Boolean(sorting?.confirmed)
        : done.has(n) ||
          passed.has(n) ||
          (n === 3 && (kept || answered)) ||
          (n === 5 && fixPart.kind === "added"));

  /** A merged draft's parts 2, 4, 5 and 6: the value its last look gives that part (BLD-C155). */
  const readRow = (key: string) => {
    const row = sendView?.rows.find((r) => r.key === key);
    if (row) return <p className="ck-v">{row.value}</p>;
    return sendLoad === "failed" ? (
      <FieldMsg>{C.failed}</FieldMsg>
    ) : (
      <SkeletonRows what={PARTS.find((p) => p.key === key)?.label ?? C.rail} rows={1} />
    );
  };
  /** Read-only: Back and Next only move between the parts; nothing is confirmed, skipped or sent. */
  const readFoot = (n: PartNo) =>
    phone ? undefined : (
      <>
        {n > 1 ? (
          <Button variant="text" onClick={() => go((n - 1) as PartNo)}>
            {C.back}
          </Button>
        ) : (
          <span />
        )}
        {n < 6 ? (
          <Button variant="line" onClick={() => go((n + 1) as PartNo)}>
            {C.next}
          </Button>
        ) : null}
      </>
    );

  // The first part in the order goes back to the words on Tell it; any other to the part before it (S2 reorders).
  const back = (n: PartNo) => {
    const before = prevIn(order, n);
    return before === null ? (
      <BackToWords href={`/share/${encodeURIComponent(draftId)}`} />
    ) : (
      <Button variant="text" onClick={() => go(before)}>
        {C.back}
      </Button>
    );
  };
  const forward = (n: PartNo, filled: boolean) => (
    <Button variant={filled ? "primary" : "line"} onClick={() => go(nextIn(order, n), { forwardFrom: n })}>
      {filled ? C.next : C.skip}
    </Button>
  );

  const hiddenTile = (
    <HiddenTile
      id={phone ? "pr-hidden" : undefined}
      details={draft.hidden ?? []}
      onShow={showHidden}
      onHide={hideAgain}
      readOnly={readOnly}
    />
  );

  const content: Record<
    PartNo,
    { heading: string; line?: string; body: React.ReactNode; foot?: React.ReactNode }
  > = {
    1: {
      heading: phone ? C.phone.words : C.words.heading,
      line: phone ? undefined : C.words.line,
      body: (
        <WordsBody
          values={{ title, summary, often }}
          attached={attached}
          onSave={saveWord}
          errors={wordErrors}
          onAttached={() => go(4)}
          hidden={hiddenTile}
          readOnly={readOnly}
          edits={lines}
        />
      ),
      foot: readOnly ? (
        readFoot(1)
      ) : (
        <>
          {back(1)}
          <Button onClick={() => go(nextIn(order, 1), { forwardFrom: 1 })}>{C.words.forward}</Button>
        </>
      ),
    },
    2: {
      heading: phone ? C.phone.sorting : C.sorting.heading,
      line: phone ? undefined : C.sorting.line,
      body:
        sorting && controls ? (
          <SortingBody
            sorting={sorting}
            controls={controls}
            onChange={(patch) => void changeSorting(patch as Parameters<typeof api.patchSorting>[1])}
            unconfirmedTried={triedUnconfirmed}
            error={sortError}
          />
        ) : (
          <>
            <SkeletonRows what={C.sorting.heading} rows={4} />
            {sortError ? <FieldMsg>{sortError}</FieldMsg> : null}
          </>
        ),
      foot: (
        <>
          {phone ? null : back(2)}
          <Button onClick={() => void confirmSorting()} disabled={!sorting}>
            {phone ? C.phone.confirm : C.sorting.forward}
          </Button>
        </>
      ),
    },
    3: {
      heading: phone ? C.phone.similar : C.similar.heading,
      line:
        similar.state === "failed"
          ? C.similar.couldnt
          : similar.state === "ok" && !matches.length
            ? C.similar.none
            : similar.state === "ok"
              ? phone
                ? C.phone.similarLine(matches.length)
                : C.similar.line(matches.length)
              : undefined,
      body:
        similar.state === "loading" ? (
          <SkeletonRows what={C.similar.heading} rows={3} />
        ) : (
          <>
            <SimilarGrid
              draftTitle={title}
              draftSummary={summary}
              load={similar}
              merge={mv}
              keptSeparate={kept}
              onShowAgain={() => void showAgain()}
              showAgain={showAgainButton}
              onTeamUp={teamUp.open}
              onWithdraw={(a) => withdraw(a, "grid")}
              readOnly={readOnly}
            />
            {mergeError?.where === "grid" ? <FieldMsg>{mergeError.text}</FieldMsg> : null}
          </>
        ),
      foot: (
        <>
          {back(3)}
          <Button onClick={similarNext}>{C.next}</Button>
        </>
      ),
    },
    4: {
      heading: C.proof.heading,
      line: phone ? C.phone.proofLine : C.proof.line,
      body: (
        <ProofBody
          items={proof}
          limitMb={limitMb}
          help={limits?.help_text || C.proof.dropHelp}
          accept={limits?.types?.length ? limits.types.join(",") : undefined}
          onFiles={addFiles}
          onLinks={addLinks}
          onRetry={(k) => void retryFile(k)}
          onHide={(k) => void hideFile(k)}
          onRemove={(k) => void removeFile(k)}
          showHelps={!phone}
          canHide={blackout}
          link={link}
        />
      ),
      foot: (
        <>
          {back(4)}
          {forward(4, proof.length > 0)}
        </>
      ),
    },
    5: {
      heading: phone ? C.phone.fix : C.fix.heading,
      line: phone ? C.phone.fixLine : C.fix.line,
      body: (
        <FixPartBody
          part={fixPart}
          onOpen={() => {
            setFixError(null);
            setSheetOpen(true);
          }}
          onRemove={() => void removeFix()}
          removing={removingFix}
          error={fixError}
        />
      ),
      foot: (
        <>
          {back(5)}
          {forward(5, fixPart.kind === "added")}
        </>
      ),
    },
    6: {
      heading: C.helpers.heading,
      line: C.helpers.line,
      body: (
        <HelpersBody
          options={helpersOptions}
          picks={helpers.picks}
          text={helpers.text}
          onPicks={pickHelpers}
          onText={typeHelpers}
          error={helpersError}
        />
      ),
      foot: (
        <>
          {back(6)}
          {forward(6, helpersAdded)}
        </>
      ),
    },
    7: {
      heading: C.send.heading,
      line: C.send.line,
      body: (
        <>
          {sendView ? (
            <SendRows view={sendView} onChange={(step) => go(partFromStep(step))} />
          ) : sendLoad === "failed" ? (
            <div className="ck-sendfail">
              <FieldMsg>{C.failed}</FieldMsg>
              <Button
                variant="line"
                size="sm"
                onClick={() => {
                  setSendLoad("idle");
                  void look.ask();
                }}
              >
                {C.retry}
              </Button>
            </div>
          ) : (
            <SkeletonRows what={C.send.heading} rows={6} />
          )}
          <SendBar
            declaration={sendView?.declaration.text ?? config?.declaration?.submit ?? ""}
            button={sendView?.button ?? C.send.submit}
            state={sendState}
            offline={!online}
            blockedLine={phone && mv && !mv.canSubmit ? mv.line : null}
            canSubmit={canSubmit}
            onSubmit={() => void submit()}
            onGoToSorting={goToSorting}
            back={phone ? null : back(7)}
          />
        </>
      ),
    },
  };

  if (readOnly) {
    // J-SIMILAR/6a (BLD-C155): each part as it was left, to read. No explanation line asks for a change, no control
    // changes anything, and there is no Send it: the bar says where the draft went, with "See the merged idea".
    content[2] = { heading: content[2].heading, body: readRow("sorting"), foot: readFoot(2) };
    content[3] = { ...content[3], line: undefined, foot: readFoot(3) };
    content[4] = { heading: content[4].heading, body: readRow("proof"), foot: readFoot(4) };
    content[5] = { heading: content[5].heading, body: readRow("fix"), foot: readFoot(5) };
    content[6] = { heading: content[6].heading, body: readRow("helpers"), foot: readFoot(6) };
  }

  // The live region is on the page before its words, so a merge outcome that arrives later is announced (WCAG
  // 4.1.3); a failed Withdraw pressed here says so here (C-FIELD-MSG).
  const bar = (
    <div className="ck-mlive" role="status">
      {mv ? (
        <div className={`ck-mbar ck-mbar-${mv.state}`}>
          {mv.line ? <p>{mv.line}</p> : null}
          {mv.action?.to ? (
            <ButtonLink variant="text-blue" href={mv.action.to}>
              {mv.action.label}
            </ButtonLink>
          ) : mv.action ? (
            <Button variant="text-blue" onClick={() => void mergeAction()}>
              {mv.action.label}
            </Button>
          ) : null}
          {mergeError?.where === "bar" ? <FieldMsg>{mergeError.text}</FieldMsg> : null}
        </div>
      ) : null}
    </div>
  );

  // Merged: nothing to send, so no Send it part (BLD-C155).
  const shownParts = readOnly ? PARTS.filter((p) => p.n !== 7) : PARTS;
  // The desktop rail in S2's order when it applies (BLD-C176), with no Send it for a merged draft.
  const shownOrder = readOnly ? order.filter((no) => no !== 7) : order;

  const taskbar = (
    <Taskbar
      step={part === 7 && !readOnly ? "send" : "check"}
      // Merged: Tell it would only come back here (BLD-C155), so "Tell it, done" is words, not a link.
      stepHrefs={readOnly ? {} : { tell: `/share/${encodeURIComponent(draftId)}` }}
      save={online ? save : "offline"}
      savedAt={savedAt}
      savedLabel={savedLabel}
      closeHref="/home"
    />
  );

  const sheet = (
    <FixSheet
      open={sheetOpen}
      initial={fixForm}
      onCancel={() => setSheetOpen(false)}
      onKeep={keepFix}
      onAdd={addFix}
    />
  );
  // One place in all three layouts below, so neither sheet closes, or starts again, as one takes over from another.
  const sheets = (
    <>
      {sheet}
      {teamUp.sheet}
    </>
  );

  const close = firstUp && !compareDone && !readOnly ? strongMatch(similar) : null;
  if (phone && close) {
    // S2 "Check first" on a phone: the comparison before the rest of the page (PhoneReview.md).
    const after = similar.state === "ok" ? (similar.matches[1] ?? null) : null;
    return (
      <div className="ck ck-phone" {...touchWatch}>
        {taskbar}
        {bar}
        <div className="ck-ph">
          <h1 className="h1">{C.phone.heading}</h1>
          <CheckFirstPhone
            draftId={draftId}
            draftTitle={title}
            draftSummary={summary}
            close={close}
            next={after}
            onSent={(sent) => void teamUpSent(sent)}
            onWithdrawn={teamUpWithdrawn}
            error={mergeError?.where === "grid" ? mergeError.text : null}
            onDifferent={() => {
              compared("mine_is_different");
              closeCompare();
            }}
          />
        </div>
        {sheets}
      </div>
    );
  }

  if (phone) {
    // PhoneReview.md: "1 detail hidden", "3 sortings", "2 similar ideas", each a link to its part. A count of none
    // is left out (NOT DRAWN), so no link points at a part with nothing to show (BLD-C138).
    const hiddenNow = (draft.hidden ?? []).filter((d) => d.state !== "shown").length;
    const counts = [
      { n: hiddenNow, words: C.phone.hiddenCount(hiddenNow), href: "#pr-hidden" },
      { n: sortingCount(sorting), words: C.phone.sortingsCount(sortingCount(sorting)), href: "#pr-sort-h" },
      { n: matches.length, words: C.phone.similarCount(matches.length), href: "#pr-sim-h" },
    ].filter((x) => x.n > 0);
    return (
      <div className="ck ck-phone" {...touchWatch}>
        {taskbar}
        {bar}
        <div className="ck-ph">
          <h1 className="h1">{C.phone.heading}</h1>
          <p className="ck-line">{C.phone.line}</p>
          {counts.length ? (
            <div className="ck-stats">
              {counts.map((x) => (
                <a key={x.href} className="ck-stat" href={x.href}>
                  <b className="num">{x.n}</b> {x.words}
                </a>
              ))}
            </div>
          ) : null}
          {readOnly ? null : <BackToWords href={`/share/${encodeURIComponent(draftId)}`} />}
          {shownParts.map(({ n }) => {
            const c = content[n as PartNo];
            const foot = n === 2 && !sorting?.confirmed && !readOnly ? c.foot : undefined;
            return (
              <PartFrame
                key={n}
                n={n as PartNo}
                heading={c.heading}
                line={c.line}
                phone
                foot={foot}
                headingId={n === 2 ? "pr-sort-h" : n === 3 ? "pr-sim-h" : undefined}
              >
                {c.body}
              </PartFrame>
            );
          })}
        </div>
        {sheets}
      </div>
    );
  }

  const open: PartNo = readOnly && part === 7 ? 1 : part;
  const c = content[open];
  return (
    <div className="ck" {...touchWatch}>
      {taskbar}
      {bar}
      <div className="ck-grid">
        <nav className="ck-rail" aria-label={C.rail}>
          <ol>
            {shownOrder.map((no) => {
              const { n, label } = PARTS[no - 1]!;
              const place = placeIn(order, no);
              const now = no === open;
              const ok = isDone(no) && !now;
              // The Send it row's line ("One last look, then submit") sits beside its button as its description, not
              // inside it, so "Submit" names one button on the page and the button's name is its visible words
              // (BLD-C130; J-SHARE/11, J-RECOVER/12–14 find Submit by name; WCAG 2.5.3).
              const send = no === 7;
              return (
                <li key={n}>
                  <button
                    type="button"
                    className={["ck-rb", now ? "now" : "", ok ? "done" : "", attention[no] ? "warn" : ""]
                      .filter(Boolean)
                      .join(" ")}
                    aria-current={now ? "step" : undefined}
                    aria-describedby={send ? railStatusId : undefined}
                    onClick={() => go(no)}
                  >
                    <span className="ck-rn" aria-hidden={ok || attention[no] ? true : undefined}>
                      {ok ? <IconTick size={12} /> : attention[no] ? "!" : place}
                    </span>
                    {/* The tick and the "!" are drawn only; a screen reader hears ", done" (the task bar's words)
                        or the part's number, as the board names the button ("2 Sorting Suggested, …"). */}
                    {attention[no] && !ok ? <span className="vh">{`${place} `}</span> : ok ? null : " "}
                    <span className="ck-rl">{label}</span>
                    {ok ? <span className="vh">{C.done}</span> : null}
                    {send ? (
                      <span className="ck-rs ck-rs-gap" aria-hidden="true" />
                    ) : (
                      <>
                        {" "}
                        <span className="ck-rs">{rail[no]}</span>
                      </>
                    )}
                  </button>
                  {send ? (
                    <span className="ck-rs ck-rs-over" id={railStatusId}>
                      {rail[no]}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ol>
        </nav>
        <div className="ck-stage panel" data-dir={dir > 0 ? "fwd" : "back"}>
          <div key={open} className="ck-slide">
            <PartFrame
              ref={heading}
              n={open}
              place={placeIn(order, open)}
              heading={c.heading}
              line={c.line}
              foot={open === 7 ? undefined : c.foot}
            >
              {c.body}
            </PartFrame>
          </div>
        </div>
      </div>
      {sheets}
    </div>
  );
}
