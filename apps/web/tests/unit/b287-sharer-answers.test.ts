// @vitest-environment jsdom
/**
 * DEC-144 (2), BLD-B287, S-06's half: an answer sent with its only file still being checked is never blank to the
 * person who sent it. The sharer's idea page draws each answer's files under its words: their own held file reads
 * "Being checked", one that failed "Didn’t pass the checks", a checked one "Checked", and none is a link. Synthetic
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

const { Answers } = await import("@/app/ideas/[id]/sharer-screen");
const { BEING_CHECKED, DIDNT_PASS } = await import("@/lib/desk/files");
type Answer = import("@/lib/contracts").SharerAnswer;
type FileItem = import("@/lib/contracts").FileItem;

const by = { name: "Kavya Menon", first_name: "Kavya" } as FileItem["added_by"];
const file = (id: string, name: string, extra: Partial<FileItem>): FileItem => ({
  id,
  kind: "file",
  name,
  type: "application/pdf",
  state: "checked",
  added_by: by,
  added_at: "2026-11-16T05:00:00Z",
  ...extra,
});

function html(el: ReturnType<typeof createElement>): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(el);
  return host;
}

describe("BLD-B287: the sharer's answers on S-06 carry their files", () => {
  it("a file-only answer shows its held file as Being checked, never a blank answer", () => {
    const answers: Answer[] = [
      {
        id: "q1",
        text: "",
        line: "From your answer to the review desk, Monday 16 November",
        files: [file("ATT-2026-000971", "returns-R07.xlsx", { state: "checking", check: "checking" })],
      },
    ];
    const host = html(createElement(Answers, { answers }));
    expect(host.querySelector(".ip-ans-text")).toBeNull();
    const rows = [...host.querySelectorAll('ul[aria-label="Files with this answer"] > li')].map(
      (li) => li.textContent,
    );
    expect(rows).toEqual([`returns-R07.xlsx · ${BEING_CHECKED}`]);
    expect(host.querySelector("a")).toBeNull();
  });

  it("words, a checked file and a failed one", () => {
    const answers: Answer[] = [
      {
        id: "q2",
        text: "Here it is.",
        line: "From your answer to the review desk, Monday 16 November",
        files: [
          file("ATT-2026-000972", "call-log-w47.pdf", {}),
          file("ATT-2026-000973", "call-log-w47-scan.pdf", { state: "infected", check: "failed" }),
        ],
      },
    ];
    const host = html(createElement(Answers, { answers }));
    expect(host.querySelector(".ip-ans-text")?.textContent).toBe("Here it is.");
    const rows = [...host.querySelectorAll('ul[aria-label="Files with this answer"] > li')].map(
      (li) => li.textContent,
    );
    expect(rows).toEqual(["call-log-w47.pdf · Checked", `call-log-w47-scan.pdf · ${DIDNT_PASS}`]);
    expect(host.querySelector("a")).toBeNull();
  });

  it("BLD-B288 (the lead's L1): an answer emptied by Remove reads S-R2's line, never blank", () => {
    const answers: Answer[] = [
      {
        id: "q3",
        text: "",
        line: "From your answer to the review desk, Monday 16 November",
        files: [],
        files_removed: "The file sent with this answer was removed.",
      },
    ];
    const host = html(createElement(Answers, { answers }));
    expect([...host.querySelectorAll(".ip-ans-text")].map((p) => p.textContent)).toEqual([
      "The file sent with this answer was removed.",
    ]);
    expect(host.querySelector('ul[aria-label="Files with this answer"]')).toBeNull();
  });
});
