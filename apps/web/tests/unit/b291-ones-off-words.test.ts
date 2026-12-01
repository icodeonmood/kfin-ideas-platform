// @vitest-environment jsdom
/**
 * BLD-B291 (lane E's week-of-30-Nov list item (5), DEC-143 (f) as BLD-B282): the two Ones forms outside B282, a One's
 * impact brief on My ideas and the tier-change message at /ones/write/:id, now say what the Showcase brief, Ember and
 * delivery say while the assistant is off: it cannot be saved yet, the words are still there, save again once it is
 * back. Both calls already show that refusal as `assistant_off` (`server/ones.ts` `call`, `refusalCode`); the words
 * the maps write themselves use the typographic ’ beside it (BLD-B285). The worker is a stub; synthetic ids only.
 */
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ASSISTANT_OFF, SAVES_ONCE_BACK } from "@/lib/assistant-off";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const reply = vi.hoisted(() => ({ status: 503, body: {} as Record<string, unknown> }));

vi.mock("@/server/worker", () => ({
  workerFetch: async () => new Response(JSON.stringify(reply.body), { status: reply.status }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: unknown }) =>
    createElement("a", { href }, children as never),
}));

const { proposeBrief, addMessage } = await import("@/server/ones");
const { SubmissionError } = await import("@/server/submissions");
const { ERRORS: BRIEF } = await import("@/app/my-ideas/one-dashboard");
const { ERRORS: MESSAGE, WriteForm } = await import("@/app/ones/write/[id]/write-form");

const me = { id: "0b7e6a52-6c1a-4e0e-8f43-0000000000aa", name: "Kavya Menon" } as never;
const PROPOSAL = "41"; // a proposal's id is its number (`server/ones.ts` `id`)

async function refusal(save: () => Promise<unknown>): Promise<string> {
  const err = await save().then(
    () => null,
    (e: unknown) => e,
  );
  expect(err).toBeInstanceOf(SubmissionError);
  return (err as InstanceType<typeof SubmissionError>).code;
}

beforeEach(() => {
  reply.status = 503;
  reply.body = {};
});

describe("BLD-B291: the Ones forms' calls", () => {
  it.each([
    ["the impact brief", () => proposeBrief(me, { text: "Fewer returned forms at six branches." })],
    ["a tier-change message", () => addMessage(me, PROPOSAL, { from: "peer", text: "She fixed the queue." })],
  ])("%s: the assistant off is assistant_off; the checks down stay checks_unavailable", async (_, save) => {
    reply.body = { error: "checks_unavailable", code: "switched_off" };
    expect(await refusal(save)).toBe(ASSISTANT_OFF);
    reply.body = { error: "checks_unavailable", code: "daily_budget" };
    expect(await refusal(save)).toBe(ASSISTANT_OFF);
    reply.body = { error: "checks_unavailable", code: "leak_check" };
    expect(await refusal(save)).toBe("checks_unavailable");
  });
});

describe("BLD-B291: the Ones forms' words", () => {
  it.each([
    ["the impact brief", BRIEF],
    ["the tier-change message", MESSAGE],
  ])("%s says it saves once the assistant is back, and the checks down still say try again", (_, map) => {
    expect(map[ASSISTANT_OFF]).toBe(SAVES_ONCE_BACK);
    expect(map.checks_unavailable).toBe("We can’t check text just now. Please try again in a few minutes.");
    expect(Object.values(map).filter((words) => words.includes("'"))).toEqual([]);
  });
});

describe("BLD-B291: the tier-change message keeps its words when the assistant is off", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  it("shows SAVES_ONCE_BACK under the box and leaves the message as typed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ error: ASSISTANT_OFF }), { status: 503 })),
    );
    await act(async () => root.render(createElement(WriteForm, { proposalId: PROPOSAL, as: "peer" })));
    const box = host.querySelector("textarea")!;
    const words = "She cut the branch queue from forty minutes to ten.";
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(box, words);
      box.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => host.querySelector<HTMLButtonElement>("button[type=submit]")!.click());
    await act(async () => undefined);
    expect(host.querySelector('[role="alert"]')?.textContent).toBe(SAVES_ONCE_BACK);
    expect(host.querySelector("textarea")!.value).toBe(words);
    expect(host.querySelector("textarea")!.getAttribute("aria-invalid")).toBe("true");
  });
});
