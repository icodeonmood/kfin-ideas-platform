/**
 * A-API.draft-stream, L-DRAFT.parts/10 (BLD-C261, step 4 of design note v3): a run speaks only for what is still its
 * own, the title's event says which halves the person set, and every event carries the server's number on its `id:`
 * line. Synthetic words only.
 */
import { describe, expect, it } from "vitest";

import { freshSent, nextEvents, sse, type LivePartView, type LiveRunView } from "@/lib/draft-stream";

const run = (over: Partial<LiveRunView> = {}): LiveRunView => ({
  id: "run-1",
  state: "running",
  parts: [
    { key: "title", mean_ms: 1800 },
    { key: "often", mean_ms: 900 },
  ],
  part_ms: {},
  receipt: [],
  suggestions: [],
  ready: false,
  hidden: { spans: [], details: [] },
  ...over,
});

const part = (value: unknown, run_id: string | null | undefined, state = "filled"): LivePartView => ({
  state,
  value,
  why: null,
  source_quote: null,
  ...(run_id === undefined ? {} : { run_id }),
});

const keys = (events: ReturnType<typeof nextEvents>) =>
  events.flatMap((e) => (e.event === "part" ? [e.data.key] : []));

describe("BLD-C261 the stream speaks only for its own (A-API.draft-stream)", () => {
  it("rule 1: a part a newer run took over is not sent by the older run, even when it ends", () => {
    const sent = freshSent("run-1");
    nextEvents(run(), {}, sent);
    const parts = {
      title: part({ title: "Mandates wait a week", summary: "A new mandate takes a week." }, "run-1"),
      often: part("About 40 times a week", "run-2"),
    };
    expect(keys(nextEvents(run({ part_ms: { often: 700 } }), parts, sent))).toEqual([]);
    const end = nextEvents(run({ state: "done", part_ms: { title: 900, often: 700 } }), parts, sent);
    expect(keys(end)).toEqual(["title"]);
    expect(end.map((e) => e.event)).toEqual(["part", "receipt", "done"]);
  });

  it("rule 1: a part the person set (no run owns it) is not sent", () => {
    const sent = freshSent("run-1");
    nextEvents(run(), {}, sent);
    const parts = { often: part("Twice a day at our branch", null, "pinned") };
    expect(keys(nextEvents(run({ part_ms: { often: 640 } }), parts, sent))).toEqual([]);
  });

  it("guard: a view from a worker before C261 has no run on its parts, and every part is sent as before", () => {
    const sent = freshSent("run-1");
    nextEvents(run(), {}, sent);
    const parts = { often: part("About 40 times a week", undefined) };
    expect(keys(nextEvents(run({ part_ms: { often: 640 } }), parts, sent))).toEqual(["often"]);
  });

  it("rule 2: the title's event says which halves the person set", () => {
    const sent = freshSent("run-1");
    nextEvents(run(), {}, sent);
    const parts = {
      title: part(
        {
          title: "Mandates wait a week at the branch",
          summary: "A new mandate takes a week.",
          pinned: ["title"],
        },
        "run-1",
      ),
    };
    const [event] = nextEvents(run({ part_ms: { title: 900 } }), parts, sent);
    expect(event).toMatchObject({
      event: "part",
      data: {
        key: "title",
        value: { title: "Mandates wait a week at the branch", summary: "A new mandate takes a week." },
        pinned: ["title"],
      },
    });
  });

  it("the number: every event carries it on its id line, which the browser hands over as lastEventId", () => {
    const [first] = nextEvents(run(), {}, freshSent("run-1"));
    expect(sse(first!, 512)).toBe(`id: 512\nevent: run\ndata: ${JSON.stringify(first!.data)}\n\n`);
    expect(sse(first!)).toBe(`event: run\ndata: ${JSON.stringify(first!.data)}\n\n`);
  });
});
