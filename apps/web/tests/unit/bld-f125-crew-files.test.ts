/**
 * BLD-F125: on S-09 the crew see the idea's own checked files under "Attached" (P-PRODUCT.privacy: "Attached files
 * (after checking)" are for the sharer, crew, desk and committee), drawn with S-06's C-FILE tile. Files only: links
 * wait for the lead (P18). DEC-107 holds: a file with a customer detail found never reaches the crew. The web app's
 * guard lets `page.files` out only to the crew, and only checked files with the tile's fields, whatever the worker
 * sends (defence in depth, non-negotiable 7). C-FILE.row: a file with details hidden says what was hidden ("Checked ·
 * Folio hidden"), on S-06 and S-09 alike, since both draw the one tile. Synthetic people and files only.
 */
import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined, replace: () => undefined, push: () => undefined }),
  useParams: () => ({ id: "IDEA-2026-004410" }),
  usePathname: () => "/ideas/IDEA-2026-004410",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) =>
    createElement("a", { href, ...rest }, children),
}));
vi.mock("@/lib/motion/spark", () => ({ sparkBurst: vi.fn() }));
vi.mock("@/components/teamup/teamup-sheet", async (actual) => ({
  ...(await actual<typeof import("@/components/teamup/teamup-sheet")>()),
  useTeamUpSheet: () => ({ open: vi.fn(), close: vi.fn(), isOpen: false, sheet: null }),
}));

const { ColleagueScreen } = await import("@/app/ideas/[id]/colleague-screen");
const { guardView } = await import("@/server/idea-page");
const { FileTile } = await import("@/app/ideas/[id]/sharer-screen");
type View = Parameters<typeof ColleagueScreen>[0]["view"];
type Me = Parameters<typeof guardView>[1];
type Tile = Parameters<typeof FileTile>[0]["f"];

const IDEA = "IDEA-2026-004410";
const ME = { id: "u-arjun", name: "Arjun Menon", contributorCode: "CTR-a1b2c3" } as unknown as Me;

/** S-06's tile shape (`ideapage.sharer._file`), as the worker sends it to the crew. */
const CHECKED = {
  id: "ATT-2026-004101",
  kind: "file",
  name: "branch-queue-log.pdf",
  type: "PDF",
  size: 48_000,
  pages: 3,
  state: "checked",
  state_label: "Checked",
  meta: "PDF, 3 pages, 48 KB",
  added_at: "2026-11-16T10:01:00+05:30",
  view_url: "/api/files/ATT-2026-004101/view",
};
const HIDDEN = {
  id: "ATT-2026-004102",
  kind: "file",
  name: "rejection-codes-week-46.pdf",
  type: "PDF",
  size: 21_000,
  state: "hidden_checked",
  state_label: "Checked, details hidden",
  meta: "PDF, 21 KB",
  hidden_note: "Folio hidden",
  added_at: "2026-11-16T10:02:00+05:30",
  view_url: "/api/files/ATT-2026-004102/view",
};
const FOUND = {
  ...CHECKED,
  id: "ATT-2026-004103",
  name: "counter-register-scan.pdf",
  state: "personal_data_found",
  state_label: "Personal details found",
  view_url: "/api/files/ATT-2026-004103/view",
};
const CHECKING = {
  ...CHECKED,
  id: "ATT-2026-004104",
  name: "sms-templates-draft.pdf",
  state: "checking",
  state_label: "Checking",
  view_url: undefined,
};
const LINK = {
  id: "ATT-2026-004105",
  kind: "link",
  name: "intranet.kfintech.com/ops/rejection-codes",
  type: "LINK",
  state: "ok",
  state_label: "Checked",
  meta: "Link, inside KFintech",
  link_scope: "internal",
  url: "https://intranet.kfintech.com/ops/rejection-codes",
  added_at: "2026-11-16T10:06:00+05:30",
};
/** A checked file that still says it holds a customer detail, or carries the uploader's line: never the crew's. */
const MARKED = { ...CHECKED, id: "ATT-2026-004106", name: "marked.pdf", customer_detail: true };
const EXTRAS = {
  ...HIDDEN,
  id: "ATT-2026-004107",
  name: "with-extras.pdf",
  problem: "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it.",
  url: "https://example.test/x",
  added_by: { id: "p-revathi", name: "Revathi Iyer" },
  view_url: "/api/files/ATT-2026-004107/view",
};

function body(state: string, files?: unknown[]): Record<string, unknown> {
  return {
    view: "colleague",
    screen: "S-09",
    idea: {
      id: IDEA,
      ref: IDEA,
      status: "with_review_desk",
      title: "Investors call to ask why a redemption was rejected",
      summary: "Investors call the branch because the SMS gives a code, not a reason.",
      stages: [],
    },
    page: {
      back: { from: "wall", label: "Back to the Wall", to: "/wall" },
      pill: { status: "with_review_desk", label: "With the review desk", variant: "info" },
      shared_line: "Shared 16 Nov by Revathi Iyer, Investor service, Hyderabad",
      summary_heading: "The problem",
      summary_note: "This is the short summary everyone at KFintech sees.",
      about: [{ label: "Area", value: "Investor service" }],
      team_up: {
        state,
        line: state === "on_crew" ? "You’re on the crew. You’ll get its updates." : "Send Revathi a note.",
        count: 2,
        count_line: "2 colleagues on it.",
        faces: [],
        can_team_up: state === "not_asked",
        ...(state === "on_crew"
          ? { action: { label: "Say hello", to: `/ideas/${IDEA}/conversation#say-hello` } }
          : {}),
      },
      ...(files ? { files } : {}),
    },
  };
}

function guarded(state: string, files?: unknown[]): Record<string, unknown> {
  const out = guardView(body(state, files), ME) as { page: Record<string, unknown> };
  return out.page;
}

describe("BLD-F125 guardView: page.files leaves only to the crew, and only checked files", () => {
  it("the crew get the checked and hidden-checked files, in the worker's order", () => {
    const page = guarded("on_crew", [CHECKED, FOUND, HIDDEN, CHECKING, LINK]);
    expect(page.files).toEqual([CHECKED, HIDDEN]);
  });

  it("DEC-107: a file marked as holding a customer detail never leaves, whatever its state says", () => {
    const page = guarded("on_crew", [MARKED, CHECKED]);
    expect(page.files).toEqual([CHECKED]);
  });

  it("only the tile's fields leave: never the uploader's line, an address or who added it", () => {
    const page = guarded("on_crew", [EXTRAS]);
    const [f] = page.files as Record<string, unknown>[];
    expect(f).toBeDefined();
    expect(Object.keys(f!).sort()).toEqual(
      [
        "added_at",
        "hidden_note",
        "id",
        "kind",
        "meta",
        "name",
        "size",
        "state",
        "state_label",
        "type",
        "view_url",
      ].sort(),
    );
  });

  it("a View link leaves only as the file's own masked copy", () => {
    const odd = { ...CHECKED, view_url: "https://example.test/ATT-2026-004101" };
    const [f] = guarded("on_crew", [odd]).files as Record<string, unknown>[];
    expect(f).toBeDefined();
    expect(f!.view_url).toBeUndefined();
  });

  it("P18: a link is not drawn for the crew yet", () => {
    expect(guarded("on_crew", [LINK]).files).toEqual([]);
  });

  it.each(["not_asked", "request_sent", "closed", "merged"])(
    "S-09.rules/1: off the crew (%s) no files at all, even if the worker sent some",
    (state) => {
      expect("files" in guarded(state, [CHECKED, HIDDEN])).toBe(false);
    },
  );

  it("a withdrawn idea's one line carries no files", () => {
    const b = body("on_crew", [CHECKED]);
    (b.page as Record<string, unknown>).state = "withdrawn";
    const out = guardView(b, ME) as { page: Record<string, unknown> };
    expect("files" in out.page).toBe(false);
  });
});

function html(files?: unknown[]): string {
  const view = guardView(body("on_crew", files), ME) as View;
  return renderToStaticMarkup(createElement(ColleagueScreen, { view }));
}

describe("BLD-F125 S-09: Attached, with S-06's file tiles", () => {
  it("draws Attached after About this idea, a tile and View for each file", () => {
    const out = html([CHECKED, HIDDEN]);
    expect(out).toContain(">Attached</h2>");
    expect(out.indexOf(">About this idea</h2>")).toBeLessThan(out.indexOf(">Attached</h2>"));
    expect(out.match(/<li class="ip-file"/g)).toHaveLength(2);
    expect(out).toContain('href="/api/files/ATT-2026-004101/view"');
    expect(out).toContain('aria-label="View rejection-codes-week-46.pdf"');
    expect(out).toContain('<span class="ip-file-m">21 KB · Checked · Folio hidden</span>');
  });

  it("no extra line: the heading, then the list", () => {
    const out = html([CHECKED]);
    const after = out.slice(out.indexOf(">Attached</h2>") + ">Attached</h2>".length);
    expect(after.startsWith('<ul class="ip-files"')).toBe(true);
  });

  it.each([[undefined], [[]]])("no files (%j): no Attached", (files) => {
    expect(html(files as unknown[] | undefined)).not.toContain("Attached");
  });
});

const tile = (f: unknown) => renderToStaticMarkup(createElement(FileTile, { f: f as Tile }));

describe("BLD-F125 C-FILE.row: a file with details hidden says what was hidden, on S-06 and S-09", () => {
  it('"Hidden after check" reads "Checked", with what was hidden', () => {
    expect(tile(HIDDEN)).toContain('<span class="ip-file-m">21 KB · Checked · Folio hidden</span>');
  });

  it("a checked file reads Checked alone", () => {
    expect(tile(CHECKED)).toContain('<span class="ip-file-m">3 pages, 48 KB · Checked</span>');
  });

  it("a hidden-checked file with no note reads Checked alone", () => {
    expect(tile({ ...HIDDEN, hidden_note: undefined })).toContain(
      '<span class="ip-file-m">21 KB · Checked</span>',
    );
  });

  it("only a file with details hidden shows the note, whatever else carries one", () => {
    expect(tile({ ...CHECKED, hidden_note: "Folio hidden" })).not.toContain("Folio hidden");
    expect(tile({ ...FOUND, hidden_note: "Folio hidden" })).not.toContain("Folio hidden");
  });
});
