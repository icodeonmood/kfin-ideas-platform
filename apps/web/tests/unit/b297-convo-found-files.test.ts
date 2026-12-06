// @vitest-environment jsdom
/**
 * BLD-B297 (DEC-127, DEC-107): S-08's row for a file in which the checks found a customer detail, on a message and on an
 * answer. The worker sends it only to the review desk, the Ones Committee and the person who added it, marked
 * `customer_detail`; the person who added it also gets C-FILE.row's found line as `problem`. The words are the ones
 * already on screen for such a file: S-R2's "Has a customer detail" and S-06's found line. Synthetic data only.
 */
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
    createElement("a", { href, ...rest }, children),
}));

const { Conversation } = await import("@/components/convo/conversation");
const { fileStatus } = await import("@/components/convo/compose");
const { CUSTOMER_DETAIL } = await import("@/lib/desk/files");
type View = import("@/lib/contracts").ConversationView;
type FileItem = import("@/lib/contracts").FileItem;

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const KAVYA = { id: "u-kavya", name: "Kavya Menon", first_name: "Kavya", initials: "KM" };
const FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it.";
const VIEW = "/api/files/ATT-2026-500307/view";

function found(extra: Partial<FileItem> = {}): FileItem {
  return {
    id: "ATT-2026-500307",
    kind: "file",
    name: "week-48-calls.pdf",
    type: "PDF",
    size: 2048,
    state: "personal_data_found",
    added_by: KAVYA as FileItem["added_by"],
    added_at: "2026-11-21T04:30:00Z",
    view_url: VIEW,
    customer_detail: true,
    ...extra,
  };
}

function view(f: FileItem): View {
  const at = { at: "2026-11-21T10:00:00+05:30", at_label: "Today, 10:00 am" };
  return {
    idea: { id: "IDEA-2026-001481", title: "Redemption calls", status: "being_built", meta: "" },
    audience: "crew_and_desk",
    header: { whose: "The idea", line: "Kavya Menon’s idea" },
    participants: [],
    entries: [
      {
        type: "message",
        id: "m",
        from: KAVYA,
        from_label: "Kavya Menon",
        you: false,
        text: "",
        files: [f],
        mentions: [],
        mentions_you: false,
        removed: false,
        ...at,
      },
      {
        type: "answers",
        id: "a",
        set_id: "set-1",
        from: KAVYA,
        title: "Kavya’s answers to your 1 question",
        answers: [
          {
            id: "a1",
            question_id: "q1",
            text: "",
            added_to: "evidence",
            added_to_label: "Attached",
            at: at.at,
            files: [f],
          },
        ],
        ...at,
      },
    ],
    composer: { placeholder: "Message the crew", visibility: "" },
  } as unknown as View;
}

let host: HTMLElement;
let root: Root;
beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

async function show(f: FileItem): Promise<{ row: Element; chip: Element }> {
  await act(async () => {
    root.render(createElement(Conversation, { initial: view(f), ideaId: "IDEA-2026-001481" }));
  });
  return { row: host.querySelector("#entry-m .frow")!, chip: host.querySelector("#entry-a .cv-afiles li")! };
}

describe("BLD-B297: a file with a customer detail found, in the conversation", () => {
  it("the desk and the committee read Has a customer detail, with its View, on a message and on an answer", async () => {
    const { row, chip } = await show(found({ check: "checked" }));
    expect(row.className).toContain("frow-found");
    expect(row.querySelector(".fmsg.warn")?.textContent).toBe(CUSTOMER_DETAIL);
    expect(row.querySelector("[role=alert]")).toBeNull(); // part of the page as it loads, not news (as S-06, BLD-B289)
    // never the green badge's words, nor its tick, beside it
    expect(row.querySelector(".frow-st")?.textContent).toBe("");
    expect(row.querySelector(".frow-st.ok")).toBeNull();
    const open = row.querySelector("a")!;
    expect(open.getAttribute("href")).toBe(VIEW);
    expect(open.textContent).toBe("View");
    expect(open.getAttribute("aria-label")).toBe("View week-48-calls.pdf, which has a customer detail");
    const link = chip.querySelector("a")!;
    expect(link.getAttribute("href")).toBe(VIEW);
    expect(link.getAttribute("aria-label")).toBe("week-48-calls.pdf, which has a customer detail");
    expect(chip.querySelector(".meta")?.textContent?.trim()).toBe(CUSTOMER_DETAIL);
  });

  it("the person who added it reads the found line, as on their idea's page", async () => {
    const { row, chip } = await show(found({ problem: FOUND }));
    expect(row.querySelector(".fmsg.warn")?.textContent).toBe(FOUND);
    expect(chip.querySelector(".meta")?.textContent?.trim()).toBe(FOUND);
    expect(host.textContent).not.toContain(CUSTOMER_DETAIL);
  });

  it("a checked file reads as before: no warning, and its View names only the file", async () => {
    const { row, chip } = await show(found({ state: "checked", customer_detail: undefined }));
    expect(row.querySelector(".fmsg")).toBeNull();
    expect(row.querySelector(".frow-st.ok")?.textContent).toBe("Checked");
    expect(row.querySelector("a")?.getAttribute("aria-label")).toBe("View week-48-calls.pdf");
    expect(chip.querySelector("a")?.hasAttribute("aria-label")).toBe(false);
    expect(chip.querySelector(".meta")).toBeNull();
  });

  it("a file still being checked or that failed never reads as found", () => {
    for (const check of ["checking", "failed"] as const)
      expect(fileStatus(found({ check, view_url: undefined })).status).toBe(check);
  });
});
