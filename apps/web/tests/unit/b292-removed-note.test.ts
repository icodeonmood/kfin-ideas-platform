// @vitest-environment jsdom
/**
 * S-R2.left/3, S-06, BLD-B292 (lane E's week-of-30-Nov item (3), its default; DEC-107, BLD-B280, BLD-B288): a sent
 * answer that kept its words, or a file, and lost a file its sharer removed after sending says so under them, muted,
 * on the desk's page and on the sharer's idea page: "A file sent with this answer was removed." (plural from 2).
 * B280's line for an answer left with nothing is unchanged, and an answer that lost nothing shows no note. Synthetic
 * data only.
 */
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
    createElement("a", { href, ...rest }, children),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined, push: () => undefined, replace: () => undefined }),
  usePathname: () => "/ideas/IDEA-2026-000941",
  useSearchParams: () => new URLSearchParams(),
}));

const { AskedQuestion } = await import("@/app/desk/ideas/[id]/reviewer-idea");
const { Answers } = await import("@/app/ideas/[id]/sharer-screen");
type Question = import("@/lib/contracts").ReviewerQuestion;
type DeskAnswer = NonNullable<Question["answer"]>;
type SharerAnswer = import("@/lib/contracts").SharerAnswer;

const IDEA = "IDEA-2026-000941";
const ONE = "A file sent with this answer was removed.";
const TWO = "2 files sent with this answer were removed.";
const EMPTIED = "The file sent with this answer was removed.";
const WORDS = "Only branch R07 sends the code-only SMS.";

function question(answer: Partial<DeskAnswer>): Question {
  return {
    id: "3f2a9c1e-7b4d-4e8a-9c6f-1d2e3f4a5b6d",
    text: "Can you add the November call log for branch R07?",
    asked_at: "2026-11-16T05:50:00Z",
    asked_by: "Meera",
    asked_line: "You asked, Monday 16 November, 11:20 am",
    state: "Answered",
    answer: {
      id: "8c7b6a5d-4e3f-4a2b-9c1d-0e9f8a7b6c5e",
      text: WORDS,
      at: "2026-11-16T11:02:00Z",
      by: "Kavya",
      line: "Kavya answered, Monday 16 November, 4:32 pm",
      files: [],
      files_removed: null,
      ...answer,
    },
  };
}

function html(el: ReturnType<typeof createElement>): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(el);
  return host;
}

describe("S-R2.left/3, BLD-B292: the desk reads the note under a kept answer", () => {
  it("shows the note, muted, after the words and the files left", () => {
    const host = html(
      createElement(AskedQuestion, {
        q: question({
          removed_note: ONE,
          files: [{ id: "ATT-2026-500102", name: "call-log-R08.xlsx", hidden: null, customer_detail: false }],
        }),
        ideaId: IDEA,
      }),
    );
    const answer = host.querySelector(".ri-a")!;
    const note = answer.querySelector("p.meta > span.muted");
    expect(note?.textContent).toBe(ONE);
    expect(answer.lastElementChild).toBe(note?.parentElement); // under the words and the files
    expect(answer.textContent).toContain(WORDS);
    expect(answer.textContent).not.toContain(EMPTIED);
  });

  it("says how many from two", () => {
    const host = html(createElement(AskedQuestion, { q: question({ removed_note: TWO }), ideaId: IDEA }));
    expect(host.querySelector(".ri-a p.meta > span.muted")?.textContent).toBe(TWO);
  });

  it("shows nothing for an answer that lost nothing, and B280's line alone for one left with nothing", () => {
    expect(html(createElement(AskedQuestion, { q: question({}), ideaId: IDEA })).textContent).not.toContain(
      "sent with this answer",
    );
    const emptied = html(
      createElement(AskedQuestion, {
        q: question({ text: "", files_removed: EMPTIED, removed_note: null }),
        ideaId: IDEA,
      }),
    );
    expect([...emptied.querySelectorAll(".ri-a span.muted")].map((s) => s.textContent)).toEqual([EMPTIED]);
  });
});

describe("S-06, BLD-B292: the sharer reads the same note under their answer", () => {
  const base: SharerAnswer = {
    id: "q1",
    text: WORDS,
    line: "From your answer to the review desk, Monday 16 November",
    files: [],
  };

  it("shows the note after the words, in the answer's muted words", () => {
    const host = html(createElement(Answers, { answers: [{ ...base, removed_note: ONE }] }));
    const item = host.querySelector(".ip-answers > li")!;
    expect(item.lastElementChild?.textContent).toBe(ONE);
    expect(item.lastElementChild?.className).toBe("ip-ans-text ip-ans-check");
    expect(item.textContent).toContain(WORDS);
  });

  it("shows nothing for an answer that lost nothing", () => {
    const host = html(createElement(Answers, { answers: [base] }));
    expect(host.textContent).not.toContain("sent with this answer");
  });
});
