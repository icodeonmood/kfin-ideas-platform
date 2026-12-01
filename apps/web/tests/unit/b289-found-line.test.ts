// @vitest-environment jsdom
/**
 * S-06, C-FILE.row, BLD-B289 (lane E's ruling): on the sharer's idea page a file with a customer detail found reads
 * C-FILE.row's found line under it, on the idea's file tiles and on an answer's files: the worker's line for the
 * person who added it, else Check it's second sentence, as Check it falls back (lane C's words, DEC-107). A checked
 * file has none, and the tile still offers View only when the worker gives one. Synthetic data only.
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

const { Answers, FileTile, foundLine } = await import("@/app/ideas/[id]/sharer-screen");
const { CHECK_COPY } = await import("@/app/share/[id]/check/copy");
type FileItem = import("@/lib/contracts").FileItem;

const FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it.";
const by = { name: "Kavya Menon", first_name: "Kavya" } as FileItem["added_by"];
const file = (extra: Partial<FileItem>): FileItem => ({
  id: "ATT-2026-000931",
  kind: "file",
  name: "returns-R07.pdf",
  type: "application/pdf",
  state: "personal_data_found",
  added_by: by,
  added_at: "2026-11-16T05:00:00Z",
  ...extra,
});

function html(el: ReturnType<typeof createElement>): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(el);
  return host;
}

describe("S-06 BLD-B289: the found line", () => {
  it("reads the worker's line, else Check it's second sentence, and only for a file with a detail found", () => {
    expect(foundLine(file({ problem: FOUND }))).toBe(FOUND);
    expect(foundLine(file({}))).toBe(CHECK_COPY.proof.found);
    expect(CHECK_COPY.proof.found).toBe("Only you, the review desk and the Ones Committee can open it.");
    expect(foundLine(file({ state: "checked" }))).toBeNull();
    expect(foundLine(file({ state: "checking", problem: "Still checking" }))).toBeNull();
  });

  it("sits under the file tile as C-FILE.row's warning, with no View the worker did not give", () => {
    const host = html(createElement(FileTile, { f: file({ problem: FOUND }) }));
    const warn = host.querySelector(".ip-file-t .fmsg.warn");
    expect(warn?.textContent).toBe(FOUND);
    expect(warn?.getAttribute("role")).toBeNull(); // part of the page, not news
    expect(host.querySelector("a")).toBeNull();
  });

  it("a checked tile has no warning and keeps its View", () => {
    const host = html(
      createElement(FileTile, {
        f: file({ state: "checked", view_url: "/api/files/ATT-2026-000931/view" }),
      }),
    );
    expect(host.querySelector(".fmsg")).toBeNull();
    expect(host.querySelector("a")?.getAttribute("aria-label")).toBe("View returns-R07.pdf");
  });

  it("sits under an answer's file row too", () => {
    const host = html(
      createElement(Answers, {
        answers: [
          {
            id: "q1",
            text: "The SMS gives a code only.",
            line: "From your answer to the review desk, Monday 16 November",
            files: [file({ problem: FOUND })],
          },
        ],
      }),
    );
    const row = host.querySelector('ul[aria-label="Files with this answer"] > li')!;
    expect(row.querySelector(".fmsg.warn")?.textContent).toBe(FOUND);
    expect(row.textContent).toContain("returns-R07.pdf");
  });
});
