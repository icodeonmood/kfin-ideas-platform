/**
 * L-DRAFT.parts/10 (BLD-C261, step 5 of design note v3): a seeded run of a few hundred random orders through the
 * screen's pure functions (`lib/compose/live.ts`).
 *
 * The stand-in server counts every change once, as the worker's number does. A new build takes over the parts an older
 * build has not finished, and changing one half of the title keeps the row building for the other (case 11). The
 * screen sends its requests, follows the build it shows as running, and reads the draft once after that build's
 * `done`. Replies land in any order; a stream's events land in their own order, and a stream the screen stops
 * following says nothing more.
 *
 * The person also presses "Hide it" or "Show it" on a name in the words, as the screen shows it; the server hides or
 * shows it in every row at once, and the screen reads the draft once after the reply, as Tell it does.
 *
 * On the way: once the reply to the person's own change has landed, the part shows as theirs ("Your call", never
 * grey) until a newer change of theirs; and once a "Hide it" reply has landed, no part takes the name from anything
 * read before it (BLD-C264's rule, case 12). At the end: every part's state and value, the receipt, the name's state,
 * and nothing building. Synthetic words only.
 */
import { describe, expect, it } from "vitest";

import { applyEvent, fromDraft, withDetail, withDraft, type Live, type SlotKey } from "@/lib/compose/live";
import type { DetailReply, Draft, DraftStreamEvent } from "@/lib/contracts";

type Row = "title" | "often" | "area";
type Half = "title" | "summary";
const ROWS: Row[] = ["title", "often", "area"];
const SLOTS: SlotKey[] = ["title", "summary", "often", "area"];
const SEEDS = 300;
const STEPS = 40;
/** A made-up name in the words: as shown, and as hidden. */
const NAME = "~Kiran Rao";
const MASK = "~Name ••••ao";

function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface ServerRow {
  state: "waiting" | "updating" | "filled" | "pinned";
  value: string;
  summary: string;
  pinned: Set<Half>;
  run: string | null;
}
interface Build {
  id: string;
  rows: Row[];
  done: boolean;
  wrote: Row[];
}
interface Ev {
  ev: DraftStreamEvent;
  n: number;
}
interface Change {
  slot: SlotKey;
  n: number;
  value: string;
  landed: boolean;
}

class Server {
  n = 500;
  builds: Build[] = [];
  /** The name is shown in the words; "Hide it" hides it in every row (BLD-C264). */
  shown = true;
  rows: Record<Row, ServerRow> = {
    title: {
      state: "filled",
      value: `title@r-0${NAME}`,
      summary: `summary@r-0${NAME}`,
      pinned: new Set(),
      run: null,
    },
    often: { state: "filled", value: `often@r-0${NAME}`, summary: "", pinned: new Set(), run: null },
    area: { state: "filled", value: `area@r-0${NAME}`, summary: "", pinned: new Set(), run: null },
  };
  /** Events go to the stream of the build the screen follows. */
  constructor(private readonly onEvent: (build: string, e: Ev) => void) {}

  private ownReceipt(b: Build): string[] {
    return [`${b.id} wrote ${b.wrote.join(", ") || "nothing"}`];
  }
  /** The draft's receipt is the newest finished build's (`store._view`). */
  receipt(): string[] {
    const done = [...this.builds].reverse().find((b) => b.done);
    return done ? this.ownReceipt(done) : [];
  }
  /** One half of the title row on the wire (`store._wire_parts`). */
  private half(h: Half) {
    const r = this.rows.title;
    const value = h === "title" ? r.value : r.summary;
    if (r.pinned.has(h) || r.state === "pinned") return { state: "pinned" as const, value };
    if (r.state === "updating") return { state: "updating" as const, value };
    return { state: value ? ("filled" as const) : ("waiting" as const), value };
  }
  wire(): Record<string, { state: string; value: string }> {
    return {
      title: this.half("title"),
      summary: this.half("summary"),
      often: { state: this.rows.often.state, value: this.rows.often.value },
      area: { state: this.rows.area.state, value: this.rows.area.value },
    };
  }
  detail() {
    return {
      id: "h-1",
      kind: "name",
      masked: "Name ••••ao",
      state: this.shown ? "shown" : "hidden",
    } as const;
  }
  /** "Hide it" or "Show it" (`hide/desk.py`): every row at once; pressed again, nothing changes. The reply carries the
   * number read after the change (`hide/api.py`). */
  press(hide: boolean): DetailReply {
    if (hide === this.shown) {
      this.n += 1;
      this.shown = !hide;
      const [from, to] = hide ? [NAME, MASK] : [MASK, NAME];
      for (const r of Object.values(this.rows)) {
        r.value = r.value.replace(from, to);
        r.summary = r.summary.replace(from, to);
      }
    }
    return { ...this.detail(), as_of: this.n };
  }
  /** The words a build writes: with the name as it is now. */
  private words(k: string, b: Build): string {
    return `${k}@${b.id}${this.shown ? NAME : MASK}`;
  }
  draft(): Draft {
    const b = this.builds.at(-1);
    return {
      id: "d-1",
      parts: this.wire(),
      hidden: [this.detail()],
      receipt: this.receipt(),
      suggestions: [],
      ready: !b || b.done,
      run: b ? { id: b.id, state: b.done ? "done" : "running" } : undefined,
      as_of: this.n,
    } as unknown as Draft;
  }
  private runnable(k: Row): boolean {
    const r = this.rows[k];
    return k === "title" ? r.pinned.size < 2 : r.state !== "pinned";
  }
  /** A message: a build of the planned parts, which also takes every part an older build has not finished. */
  message(plan: Row[]): void {
    this.n += 1;
    const own = plan.filter((k) => this.runnable(k));
    if (!own.length) return;
    const id = `r-${this.builds.length + 1}`;
    const taken = ROWS.filter((k) => !own.includes(k) && this.rows[k].state === "updating");
    const rows = [...own, ...taken];
    for (const k of rows) Object.assign(this.rows[k], { state: "updating", run: id });
    this.builds.push({ id, rows, done: false, wrote: [] });
  }
  /** The person's own value (`store.set_part`). */
  change(slot: SlotKey, value: string): void {
    this.n += 1;
    if (slot === "title" || slot === "summary") {
      const r = this.rows.title;
      if (slot === "title") r.value = value;
      else r.summary = value;
      r.pinned.add(slot);
      if (r.pinned.size === 2) Object.assign(r, { state: "pinned", run: null });
      else if (r.state !== "updating") r.state = "filled"; // case 11: the other half is still being built
      return;
    }
    Object.assign(this.rows[slot as Row], { value, state: "pinned", run: null });
  }
  landable(): [Build, Row][] {
    return this.builds
      .filter((b) => !b.done)
      .flatMap((b) =>
        b.rows
          .filter((k) => this.rows[k].run === b.id && this.rows[k].state === "updating")
          .map((k): [Build, Row] => [b, k]),
      );
  }
  /** A build's answer lands only on a part still its own; the title keeps the halves the person set (`_write`). */
  land(b: Build, k: Row): void {
    this.n += 1;
    const r = this.rows[k];
    if (k === "title") {
      if (!r.pinned.has("title")) r.value = this.words("title", b);
      if (!r.pinned.has("summary")) r.summary = this.words("summary", b);
    } else r.value = this.words(k, b);
    r.state = "filled";
    b.wrote.push(k);
    this.onEvent(b.id, this.partEvent(k));
  }
  partEvent(k: Row): Ev {
    const r = this.rows[k];
    const data =
      k === "title"
        ? {
            key: "title",
            state: "filled",
            value: { title: r.value, summary: r.summary },
            took_ms: 900,
            pinned: [...r.pinned].sort(),
          }
        : { key: k, state: "filled", value: r.value, took_ms: 900 };
    return { ev: { event: "part", data } as DraftStreamEvent, n: this.n };
  }
  finishable(): Build[] {
    return this.builds.filter(
      (b) => !b.done && !b.rows.some((k) => this.rows[k].run === b.id && this.rows[k].state === "updating"),
    );
  }
  finish(b: Build): void {
    this.n += 1;
    b.done = true;
    const lines = this.ownReceipt(b);
    this.onEvent(b.id, { ev: { event: "receipt", data: { lines, suggestions: [] } }, n: this.n });
    this.onEvent(b.id, { ev: { event: "done", data: { ready: true } }, n: this.n });
  }
  /** A stream opened now, from the build's start (A-API.draft-stream `?run=`): it speaks only for its own parts. */
  open(id: string): Ev[] {
    const b = this.builds.find((x) => x.id === id)!;
    const run = { run_id: id, parts: b.rows.map((key) => ({ key, mean_ms: 60_000 })) };
    const out: Ev[] = [{ ev: { event: "run", data: run }, n: this.n }];
    for (const k of b.rows)
      if (this.rows[k].run === id && this.rows[k].state === "filled") out.push(this.partEvent(k));
    if (b.done) {
      out.push({ ev: { event: "receipt", data: { lines: this.ownReceipt(b), suggestions: [] } }, n: this.n });
      out.push({ ev: { event: "done", data: { ready: true } }, n: this.n });
    }
    return out;
  }
}

/** One seeded order. Returns what went wrong, if anything. */
function play(seed: number): string[] {
  const random = rng(seed);
  const pick = <T>(xs: readonly T[]): T => xs[Math.floor(random() * xs.length)]!;
  const wrong: string[] = [];
  let following: string | null = null;
  let queue: Ev[] = [];
  const server = new Server((build, e) => {
    if (build === following) queue.push(e);
  });
  const replies: ({ d: Draft; left: number; change?: Change } | { detail: DetailReply })[] = [];
  const changes: Change[] = [];
  let live: Live = withDraft(fromDraft(null), server.draft());
  let clock = 0;
  /** The number of the newest "Hide it" reply this screen has taken. */
  let hidAt = -1;

  const ask = (change?: Change) => replies.push({ d: server.draft(), left: live.at.top, change });
  const follow = () => {
    const f = live.running && live.runId !== live.lost ? live.runId : null;
    if (f && f !== following) {
      following = f;
      queue = server.open(f);
    }
  };
  const check = (step: string) => {
    for (const slot of SLOTS) {
      const landed = changes.filter((c) => c.slot === slot && c.landed);
      if (!landed.length) continue;
      const since = Math.max(...landed.map((c) => c.n));
      const allowed = changes.filter((c) => c.slot === slot && c.n >= since).map((c) => c.value);
      const p = live.parts[slot];
      const row = slot === "summary" ? "title" : slot;
      const grey = live.updating.includes(row as never) && p.state === "updating";
      if (p.state !== "pinned" || grey || !allowed.includes(String(p.value)))
        wrong.push(`seed ${seed}, ${step}: own ${slot} shows ${p.state} "${String(p.value)}"`);
    }
  };
  /** A part that takes the name from something read before a "Hide it" this screen has already taken. */
  const nameBack = (step: string, before: Live, read: number | undefined) => {
    for (const slot of SLOTS) {
      const v = String(live.parts[slot].value);
      if (v !== String(before.parts[slot].value) && v.includes(NAME) && read !== undefined && read < hidAt)
        wrong.push(`seed ${seed}, ${step}: ${slot} took the name from ${read}, after Hide it at ${hidAt}`);
    }
  };
  const deliver = (step: string): boolean => {
    const canEvent = queue.length > 0;
    if (!replies.length && !canEvent) return false;
    const before = live;
    if (replies.length && (!canEvent || random() < 0.5)) {
      const [r] = replies.splice(Math.floor(random() * replies.length), 1);
      if ("detail" in r!) {
        live = withDetail(live, r.detail);
        if (r.detail.state === "hidden") hidAt = Math.max(hidAt, r.detail.as_of!);
        ask(); // the one read after Show it or Hide it
      } else {
        live = withDraft(live, r!.d, r!.left, r!.change?.slot);
        if (r!.change) r!.change.landed = true;
        nameBack(step, before, r!.d.as_of);
      }
    } else {
      const e = queue.shift()!;
      live = applyEvent(live, e.ev, (clock += 100), e.n, following!);
      nameBack(step, before, e.n);
      if (e.ev.event === "done") {
        queue = []; // the stream closes
        ask(); // the one read after done
      }
    }
    follow();
    check(step);
    return true;
  };

  server.message(["title", "often", "area"]); // the first telling
  ask();
  for (let i = 0; i < STEPS; i += 1) {
    const step = `step ${i}`;
    const roll = random();
    if (roll < 0.12) {
      server.message(ROWS.filter(() => random() < 0.5));
      ask();
    } else if (roll < 0.24) {
      const change: Change = { slot: pick(SLOTS), n: 0, value: `mine-${i}`, landed: false };
      server.change(change.slot, change.value);
      change.n = server.n;
      changes.push(change);
      ask(change);
    } else if (roll < 0.28) {
      ask(); // a read: Team up, Continue that draft
    } else if (roll < 0.34) {
      const h = live.hidden.find((x) => x.id === "h-1");
      replies.push({ detail: server.press(h?.state === "shown") }); // "Hide it" on a shown name, else "Show it"
    } else if (roll < 0.5 && server.landable().length) {
      server.land(...pick(server.landable()));
    } else if (roll < 0.62 && server.finishable().length) {
      server.finish(pick(server.finishable()));
    } else deliver(step);
  }
  // The end: every build finishes and everything lands, in any order.
  for (let i = 0; i < 2000; i += 1) {
    const step = `end ${i}`;
    const landable = server.landable();
    const finishable = server.finishable();
    const roll = random();
    if (landable.length && roll < 0.3) server.land(...pick(landable));
    else if (finishable.length && roll < 0.5) server.finish(pick(finishable));
    else if (!deliver(step)) {
      if (landable.length) server.land(...pick(landable));
      else if (finishable.length) server.finish(pick(finishable));
      else break;
    }
  }
  const wire = server.wire();
  for (const slot of SLOTS) {
    const p = live.parts[slot];
    if (p.state !== wire[slot]!.state || p.value !== wire[slot]!.value)
      wrong.push(
        `seed ${seed}, at the end: ${slot} shows ${p.state} "${String(p.value)}", the server has ${wire[slot]!.state} "${wire[slot]!.value}"`,
      );
  }
  if (live.running) wrong.push(`seed ${seed}, at the end: still building ${live.runId}`);
  const name = live.hidden.find((x) => x.id === "h-1")?.state;
  if (name !== server.detail().state)
    wrong.push(`seed ${seed}, at the end: the name shows ${name}, the server has ${server.detail().state}`);
  if (JSON.stringify(live.receipt) !== JSON.stringify(server.receipt()))
    wrong.push(
      `seed ${seed}, at the end: receipt ${JSON.stringify(live.receipt)}, the server has ${JSON.stringify(server.receipt())}`,
    );
  return wrong;
}

describe("L-DRAFT.parts/10 BLD-C261: the newest wins in a few hundred random orders", () => {
  it(`${SEEDS} seeded orders end as the server is, and never cover the person's own change on the way`, () => {
    const wrong = Array.from({ length: SEEDS }, (_, seed) => play(seed + 1)).flat();
    expect(wrong.slice(0, 10)).toEqual([]);
  });
});
