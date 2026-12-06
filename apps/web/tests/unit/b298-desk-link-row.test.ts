// @vitest-environment jsdom
/**
 * BLD-B298 (S-R2.left/2): a link the sharer added is a row on the review desk's and the Ones Committee's page, for
 * the idea, a merged idea and an answer. The row has the "Link" badge, the masked address as plain text the desk can
 * select and copy, and "Attached by Kavya. External link.". Nothing of ours opens it and it is never fetched
 * (non-negotiable 8): no "Open", no link to the address and no green "Checked for personal details", whatever the
 * worker sent. Synthetic data only.
 */
import { createElement, type ComponentProps, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
    createElement("a", { href, ...rest }, children),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined, push: () => undefined }),
}));

const { AskedQuestion, LinkArtefact } = await import("@/app/desk/ideas/[id]/reviewer-idea");
const { CHECKED_FOR_DETAILS } = await import("@/lib/desk/files");
const { HideThisProvider } = await import("@/components/review/hide-this");
type Artefact = import("@/lib/contracts").ReviewerArtefact;
type Question = import("@/lib/contracts").ReviewerQuestion;

const ADDRESS = "https://dashboards.example.org/refunds/today?folio=Folio ••••89&view=branch";

function link(extra: Partial<Artefact> = {}): Artefact {
  return {
    kind: "link",
    id: "ATT-2026-500401",
    title: ADDRESS,
    line: "Attached by Kavya. External link.",
    action: "",
    customer_detail: false,
    checked: false,
    check: null,
    ...extra,
  };
}

function html(el: ReturnType<typeof createElement>): HTMLElement {
  const host = document.createElement("div");
  host.innerHTML = renderToStaticMarkup(el);
  return host;
}

describe("BLD-B298: the desk's row for a link", () => {
  it("S-R2.left/2 BLD-B298 the Link badge, the masked address as plain text and its line, with nothing to open", () => {
    const row = html(createElement(LinkArtefact, { a: link(), ideaId: "IDEA-2026-000934" }));
    expect(row.querySelector(".ri-art-ic")?.textContent).toBe("Link");
    expect(row.querySelector(".ri-art-b strong")?.textContent).toBe(ADDRESS);
    expect(row.querySelector(".ri-art-b .meta")?.textContent).toBe("Attached by Kavya. External link.");
    expect(row.querySelector("a, button")).toBeNull();
    expect(row.querySelector(".pill")).toBeNull();
    // lane D: a tile with no labels has no label row, which would still take a gap
    expect(row.querySelector(".ri-art-l")).toBeNull();
  });

  it("S-R2.left/2 BLD-B298 never an Open or a green check on a link, whatever the worker sent", () => {
    const a = link({ action: "Open", checked: true, check: "checked" });
    const row = html(createElement(LinkArtefact, { a, ideaId: "IDEA-2026-000934" }));
    expect(row.querySelector("a, button")).toBeNull();
    expect(row.textContent).not.toContain(CHECKED_FOR_DETAILS);
    expect(row.textContent).not.toContain("Open");
  });

  it("L-HIDE.rules/7 BLD-B298 with Hide this on, the address is a text the desk can hide words in", () => {
    const inner = createElement(LinkArtefact, { a: link(), ideaId: "IDEA-2026-000934" });
    const props = { enabled: true } as ComponentProps<typeof HideThisProvider>;
    const row = html(createElement(HideThisProvider, props, inner));
    const text = row.querySelector<HTMLElement>('[data-hide-kind="link"]')!;
    expect(text.dataset.hideId).toBe("ATT-2026-500401");
    expect(text.dataset.hideIdea).toBe("IDEA-2026-000934");
    expect(text.textContent).toBe(ADDRESS);
    expect(text.getAttribute("aria-label")).toBe("Link, text");
    expect(row.querySelector("a")).toBeNull();
  });

  it("S-R2.left/3 BLD-B298 a link sent with an answer is named, with no green check", () => {
    const q: Question = {
      id: "5d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b2b",
      text: "Where do the branches see the refunds?",
      asked_at: "2026-11-16T05:50:00Z",
      asked_by: "Meera",
      asked_line: "You asked, Monday 16 November, 11:20 am",
      state: "Answered",
      answer: {
        id: "9e8d7c6b-5a4f-4e3d-8c2b-1a0f9e8d7c7d",
        text: "On this dashboard.",
        at: "2026-11-16T11:02:00Z",
        by: "Kavya",
        line: "Kavya answered, Monday 16 November, 4:32 pm",
        files: [
          {
            id: "ATT-2026-500402",
            kind: "link",
            name: "dashboards.example.org/refunds/today",
            hidden: null,
            customer_detail: false,
            checked: true,
            check: "checked",
          },
        ],
        files_removed: null,
      },
    };
    const host = html(createElement(AskedQuestion, { ideaId: "IDEA-2026-000934", q }));
    const item = host.querySelector(".ri-a-files li")!;
    expect(item.textContent).toContain("dashboards.example.org/refunds/today");
    expect(item.querySelector(".pill")).toBeNull();
    expect(item.querySelector("a, button")).toBeNull();
  });
});
