/**
 * The scan's live stream, `GET /api/submissions/:id/scan-events` (AT-B4-09/10; BLD-A270, W-796). The stream reads
 * the scan's version before its first view, so a scan that settles between those two reads still reaches the page
 * on the next tick. Read the other way round, the stream kept the first view ("Checking for personal details") and
 * sent nothing more until it closed, up to 5 minutes later; the page had no error, so it never fell back to polling.
 * `scanStatus` and `scanVersion` are stubbed on one made-up scan row, and the clock is fake. Synthetic ids only.
 */
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const scan = vi.hoisted(() => ({
  state: "running",
  step: "gatekeeper",
  outcome: null as string | null,
  settleAfterView: 0, // the worker finishes the scan straight after this view read (0: not on a read)
  views: 0,
}));

function settle() {
  scan.state = "done";
  scan.step = "done";
  scan.outcome = "redirect";
}

vi.mock("@/server/auth/authorize", () => ({
  authorize: async () => ({ id: "0b6c1f0e-1d2a-4c3b-9e8f-7a6b5c4d3e21", contributorCode: "CTR-0a1b2c" }),
}));
vi.mock("@/server/http", () => ({ asResponse: () => Response.json({ error: "test" }, { status: 500 }) }));
vi.mock("@/server/scan", () => ({
  scanStatus: async () => {
    const view = {
      state: scan.state,
      step: scan.step,
      outcome: scan.outcome,
      idea_id: "IDEA-2026-000412",
      stage: "scanning",
    };
    scan.views += 1;
    if (scan.views === scan.settleAfterView) settle();
    return view;
  },
  scanVersion: async () => [scan.state, scan.step, scan.outcome].join("|"),
}));

const { GET } = await import("@/app/api/submissions/[id]/scan-events/route");

const ID = "5d0c2a9e-7b41-4f3a-9c6e-2e8f1a7b3c40";

type Event = { event: string; state?: unknown; outcome?: unknown };

/** The stream's events within `ms` of fake time; a stream still open then is cancelled, as a page that goes away. */
async function events(ms: number): Promise<Event[]> {
  const res = await GET(
    new NextRequest(new URL(`/api/submissions/${ID}/scan-events`, "http://localhost:3000")),
    {
      params: Promise.resolve({ id: ID }),
    },
  );
  expect(res.headers.get("Content-Type")).toContain("text/event-stream");
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let text = "";
  let ended = false;
  const pump = (async () => {
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) {
        ended = true;
        return;
      }
      text += decoder.decode(chunk.value, { stream: true });
    }
  })();
  await vi.advanceTimersByTimeAsync(ms);
  if (!ended) await reader.cancel();
  await pump;
  return text
    .split("\n\n")
    .filter((block) => block.startsWith("event: "))
    .map((block) => {
      const [head, body] = block.split("\n");
      const data = JSON.parse((body ?? "data: {}").slice("data: ".length)) as Record<string, unknown>;
      return { event: head!.slice("event: ".length), state: data.state, outcome: data.outcome };
    });
}

beforeEach(() => {
  vi.useFakeTimers();
  scan.state = "running";
  scan.step = "gatekeeper";
  scan.outcome = null;
  scan.settleAfterView = 0;
  scan.views = 0;
});

afterEach(() => {
  vi.useRealTimers();
});

describe("AT-B4-09/10: the scan's live stream follows a scan to its outcome (BLD-A270)", () => {
  it("W-796: a scan that settles between the stream's first view and its version read reaches the page on the next tick", async () => {
    scan.settleAfterView = 1;
    expect(await events(3_000)).toEqual([
      { event: "status", state: "running", outcome: null },
      { event: "status", state: "done", outcome: "redirect" },
      { event: "end", state: undefined, outcome: undefined },
    ]);
  });

  it("a scan that settles while the stream is open is sent once it moves, then the stream ends", async () => {
    setTimeout(settle, 2_500);
    expect(await events(5_000)).toEqual([
      { event: "status", state: "running", outcome: null },
      { event: "status", state: "done", outcome: "redirect" },
      { event: "end", state: undefined, outcome: undefined },
    ]);
  });

  it("a scan already settled when the page opens the stream is sent once, and the stream ends at once", async () => {
    settle();
    expect(await events(1_000)).toEqual([
      { event: "status", state: "done", outcome: "redirect" },
      { event: "end", state: undefined, outcome: undefined },
    ]);
  });
});
