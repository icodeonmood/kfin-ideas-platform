// @vitest-environment jsdom
/**
 * DEC-144 (2), BLD-B286: the review desk lists a file still being checked as a grey "Being checked" row and one that
 * failed as "Didn’t pass the checks", neither with "Open" (non-negotiables 4 and 8); a checked file keeps its green
 * badge and its "Open". The same field (`check`, the worker's `file_check`) drives the idea's files and a merged
 * idea's (`FileArtefact`), the files sent with an answer (`AskedQuestion`) and the conversation's file rows, which
 * the desk and the Ones Committee read (`fileStatus`). Synthetic data only.
 */
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
    createElement("a", { href, ...rest }, children),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined, push: () => undefined }),
}));

const { AskedQuestion, FileArtefact } = await import("@/app/desk/ideas/[id]/reviewer-idea");
const { BEING_CHECKED, CHECKED_FOR_DETAILS, DIDNT_PASS, fileHref } = await import("@/lib/desk/files");
const { fileStatus } = await import("@/components/convo/compose");
type Artefact = import("@/lib/contracts").ReviewerArtefact;
type Question = import("@/lib/contracts").ReviewerQuestion;
type FileItem = import("@/lib/contracts").FileItem;

function artefact(extra: Partial<Artefact>): Artefact {
  return {
    kind: "file",
    id: "ATT-2026-500301",
    title: "call-log-week-47.pdf",
    line: "Attached by Kavya. 220 KB, 4 pages.",
    action: "Open",
    ...extra,
  };
}

function html(el: ReturnType<typeof createElement>): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(el);
  return host;
}

const pills = (root: Element) =>
  [...root.querySelectorAll(".pill")].map((p) => [p.className, p.textContent?.trim()]);

describe("DEC-144 (2), BLD-B286: the desk's rows for files not checked yet", () => {
  it("the words, with the typographic ’", () => {
    expect(BEING_CHECKED).toBe("Being checked");
    expect(DIDNT_PASS).toBe("Didn’t pass the checks");
  });

  it("a file still being checked is a grey row with no Open, even if the worker sent one", () => {
    const row = html(createElement(FileArtefact, { a: artefact({ check: "checking", checked: false }) }));
    expect(pills(row)).toEqual([["pill", BEING_CHECKED]]);
    expect(row.querySelector("a")).toBeNull();
  });

  it("a file that failed reads Didn’t pass the checks, with no Open", () => {
    const row = html(createElement(FileArtefact, { a: artefact({ check: "failed", action: "" }) }));
    expect(pills(row)).toEqual([["pill bad", DIDNT_PASS]]);
    expect(row.querySelector("a")).toBeNull();
  });

  it("a checked file keeps its badge and its Open", () => {
    const row = html(createElement(FileArtefact, { a: artefact({ check: "checked", checked: true }) }));
    expect(pills(row)).toEqual([["pill ok", CHECKED_FOR_DETAILS]]);
    expect(row.querySelector("a")?.textContent).toBe("Open");
  });

  it("fileHref never opens a checking or failed file, whatever its state says", () => {
    const id = "ATT-2026-500302";
    expect(fileHref({ id, file_state: "checked", check: "checking" })).toBeNull();
    expect(fileHref({ id, file_state: "checked", check: "failed" })).toBeNull();
    expect(fileHref({ id, file_state: "checked", check: "checked" })).toBe(`/api/files/${id}/view`);
  });

  it("an answer's files carry the same three", () => {
    const q: Question = {
      id: "5d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1b",
      text: "Can you add the November returns count for branch R07?",
      asked_at: "2026-11-16T05:50:00Z",
      asked_by: "Meera",
      asked_line: "You asked, Monday 16 November, 11:20 am",
      state: "Answered",
      answer: {
        id: "9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c6c",
        text: "Here they are.",
        at: "2026-11-16T11:02:00Z",
        by: "Kavya",
        line: "Kavya answered, Monday 16 November, 4:32 pm",
        files: [
          {
            id: "ATT-2026-500303",
            name: "returns-R07.xlsx",
            hidden: null,
            customer_detail: false,
            checked: true,
            check: "checked",
          },
          {
            id: "ATT-2026-500304",
            name: "returns-R08.xlsx",
            hidden: null,
            customer_detail: false,
            checked: false,
            check: "checking",
          },
          {
            id: "ATT-2026-500305",
            name: "returns-R09.xlsx",
            hidden: null,
            customer_detail: false,
            checked: false,
            check: "failed",
          },
        ],
        files_removed: null,
      },
    };
    const host = html(createElement(AskedQuestion, { ideaId: "IDEA-2026-000933", q }));
    expect(pills(host)).toEqual([
      ["pill ok", CHECKED_FOR_DETAILS],
      ["pill", BEING_CHECKED],
      ["pill bad", DIDNT_PASS],
    ]);
  });
});

describe("DEC-144 (2), BLD-B286: the conversation's file rows for the desk and the committee", () => {
  const base: FileItem = {
    id: "ATT-2026-500306",
    kind: "file",
    name: "week-48-calls.pdf",
    type: "PDF",
    state: "checked",
    added_by: { name: "Kavya Menon", first_name: "Kavya" } as FileItem["added_by"],
    added_at: "2026-11-21T04:30:00Z",
  };

  it("checking, failed and checked read the desk's words", () => {
    expect(fileStatus({ ...base, state: "checking", check: "checking" })).toEqual({
      status: "checking",
      text: BEING_CHECKED,
    });
    expect(fileStatus({ ...base, state: "infected", check: "failed" })).toEqual({
      status: "failed",
      text: DIDNT_PASS,
    });
    expect(fileStatus({ ...base, check: "checked", view_url: "/api/files/x/view" })).toEqual({
      status: "checked",
      text: CHECKED_FOR_DETAILS,
    });
  });

  it("a reader with no `check` (the crew, the sharer) reads C-FILE's Checked, as before", () => {
    expect(fileStatus(base)).toEqual({ status: "checked", text: "Checked" });
    expect(fileStatus({ ...base, state: "hidden_checked", hidden_note: "Folio hidden" })).toEqual({
      status: "hidden",
      text: "Folio hidden",
    });
  });
});
