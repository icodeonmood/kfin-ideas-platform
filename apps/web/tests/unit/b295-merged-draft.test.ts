// @vitest-environment jsdom
/**
 * L-HIDE.rules/7, L-MERGE.request/5, S-R2, BLD-B295: a draft merged into someone's idea has no IDEA- reference, so the
 * desk's page names it without one ("Kavya’s idea") and "Hide this" on its texts goes to the idea's own id. Two such
 * drafts on one page stay apart: their texts, their headings and their "Read" buttons. Synthetic data only.
 */
import { act, createElement, type ComponentProps, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
    createElement("a", { href, ...rest }, children),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined, push: () => undefined }),
}));

const { Contributions } = await import("@/app/desk/ideas/[id]/reviewer-idea");
const { HideThisProvider } = await import("@/components/review/hide-this");
const { hideUrl } = await import("@/lib/desk/hide");
type Contribution = import("@/lib/contracts").ReviewerContribution;

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const KAVYA = "3f2a9c1e-7b4d-4e8a-9c6f-1d2e3f4a5b6d";
const ANIL = "8c7b6a5d-4e3f-4a2b-9c1d-0e9f8a7b6c5e";
const RAVI = "5d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a";
const RAVI_REF = "IDEA-2026-001412";

function contribution(id: string, ref: string | null, first: string, words: string): Contribution {
  return {
    id,
    idea_id: ref,
    title: `${first} on the rejection SMS`,
    into: "IDEA-2026-001481",
    merged_at: "2026-11-16T05:50:00Z",
    sharer: {
      id: `user-${first}`,
      name: first,
      first_name: first,
      initials: first.slice(0, 2).toUpperCase(),
      city: "Hyderabad",
      area: "Investor service",
    },
    label: ref ? `${first}’s idea, ${ref}` : `${first}’s idea`,
    parts: [
      {
        part: "summary",
        name: "The problem",
        text: `${first}: the SMS gives a code.`,
        empty: "Not given.",
        questions: [],
      },
    ],
    files: [],
    own_words: [{ id: `message-${first}`, seq: 1, via: "typed", at: "2026-11-14T04:20:00Z", text: words }],
  };
}

const THREE = [
  contribution(KAVYA, null, "Kavya", "Lakshmi rang four times."),
  contribution(ANIL, null, "Anil", "Nobody has a script for this call."),
  contribution(RAVI, RAVI_REF, "Ravi", "The SMS wording is the cause."),
];
const page = () =>
  createElement(
    HideThisProvider,
    { enabled: true } as ComponentProps<typeof HideThisProvider>,
    createElement(Contributions, { contributions: THREE }),
  );

describe("BLD-B295: drafts merged into this idea, on the desk's page", () => {
  it("every text is hidden at its own idea's id, with or without a reference", () => {
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(page());
    const texts = [...host.querySelectorAll<HTMLElement>("[data-hide-key]")];
    expect(texts.map((t) => hideUrl(t.dataset.hideIdea ?? ""))).toEqual(
      [KAVYA, ANIL, RAVI].map((id) => `/api/desk/ideas/${id}/hide`),
    );
    expect(new Set(texts.map((t) => t.dataset.hideKey)).size).toBe(3); // the same part of two drafts is two texts
  });

  it("each is a region under its own heading, which names no reference when there is none", () => {
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(page());
    const regions = [...host.querySelectorAll<HTMLElement>("section.ri-contrib")];
    const heads = regions.map(
      (r) => host.querySelector(`[id="${r.getAttribute("aria-labelledby")}"]`)?.textContent,
    );
    expect(heads).toEqual(["Kavya’s idea", "Anil’s idea", `Ravi’s idea, ${RAVI_REF}`]);
    const ids = [...host.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(host.textContent).not.toMatch(/null|None|undefined/);
  });

  it("“Read” opens that person’s own words only", () => {
    const host = document.body.appendChild(document.createElement("div"));
    const root = createRoot(host);
    act(() => root.render(page()));
    const read = [...host.querySelectorAll("button")].find((b) =>
      b.textContent?.includes("Kavya’s own words"),
    )!;
    act(() => read.click());
    const open = [...host.querySelectorAll(".ri-words")].map((w) => w.textContent);
    expect(open).toEqual(["Lakshmi rang four times."]);
    expect(
      [...host.querySelectorAll("button[aria-expanded]")].map((b) => b.getAttribute("aria-expanded")),
    ).toEqual(["true", "false", "false"]);
    act(() => root.unmount());
    host.remove();
  });
});
