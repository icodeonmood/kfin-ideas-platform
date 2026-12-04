/** Throwaway (BLD-D046): the made-up answers of four specs, copied here so one spec can open all their screens. */
import { type Page } from "@playwright/test";

export const REF = "IDEA-2026-001481";
export const UUID = "7c1d2e3f-4a5b-4c6d-8e9f-0a1b2c3d4e5f";
export const ME = { id: "u-syn", name: "Kavya Menon", first_name: "Kavya", initials: "KM" };
export const SAVED = "Saved. The review desk will see the latest version.";

export const PAGE = {
  screen: "S-06B",
  id: UUID,
  ref: REF,
  status: "with_review_desk",
  kind: "problem",
  bar: {
    title: `Edit ${REF}`,
    line: "Shared Saturday 14 November. You can edit until the review desk opens it, at the latest Tuesday 17 November.",
    back: { label: "Back to your idea", to: `/ideas/${REF}` },
  },
  window: {
    open: true,
    closes_at: "2026-11-17T10:00:00+05:30",
    countdown: { label: "3 days left", variant: "neutral", until: "2026-11-17T10:00:00+05:30" },
  },
  fields: {
    title: "Investors call to ask why a redemption was rejected",
    summary:
      "The rejection SMS only gives a code, such as R07. Investors don’t know what it means, so they call the branch. One branch takes about 40 of these calls a day, at 5 to 10 minutes each.",
    often: "About 40 calls a day at one branch",
  },
  hidden: [
    { id: "a1b2c3d4-0000-4000-8000-000000000001", kind: "folio", masked: "Folio ••••89", state: "hidden" },
  ],
  sorting: {
    affects: {
      value: ["Investors", "KFin teams"],
      source: "confirmed",
      why: null,
      why_line: "Suggested because you mentioned investors and the branch.",
    },
    kind: {
      value: "problem",
      source: "confirmed",
      why: null,
      why_line: "Suggested because you described something that goes wrong today.",
    },
    area: {
      value: "Investor service",
      source: "confirmed",
      why: null,
      why_line: "Suggested because it’s about investors and the SMS they get.",
    },
    brings: { value: ["saves_time", "saves_cost"], source: "confirmed", why: null, why_line: null },
    confirmed: true,
    complete: true,
    confirmed_at: "2026-11-14T10:00:00+05:30",
    rail: "Investor service, saves time, saves cost",
    summary: "Investor service, affecting investors and KFin teams, saves time, saves cost",
    note: "Confirmed when you shared it. You can still change any of these.",
    problem: null,
  },
  fix: null,
  helpers: { picks: [], text: null, line: "Not said", part: { rail: "Optional" } },
  files: [] as unknown[],
  prompts: {},
  side: [
    {
      when: "Straight away",
      line: "The review desk sees the latest version. Earlier versions are kept on the timeline.",
    },
    {
      when: "At the latest Tuesday 17 November",
      line: "Editing closes when the review desk opens it. After that, you can add a note for them instead.",
    },
    { when: "By Friday 20 November", line: "The review desk decides, and tells you why." },
  ],
  declaration: {
    version: "1pc-2026-11",
    text: "By saving, you confirm there’s no customer personal data in it or its files, and it’s your own work or you’ve credited others.",
  },
  versions: { count: 1, summary: "1 version. Sorting confirmed." },
};

/** Edit.md `evidence=Added` and `evidence=Personal data found`, with a link kept as typed (BLD-E001). */
export const FILES = [
  {
    id: "f1",
    kind: "file",
    name: "rejection-sms-screenshot.png",
    type: "image/png",
    size: 86016,
    state: "checked",
    added_by: ME,
    added_at: "2026-11-15T08:00:00Z",
  },
  {
    id: "f2",
    kind: "file",
    name: "branch-call-log-nov.pdf",
    type: "application/pdf",
    size: 143360,
    state: "personal_data_found",
    problem: "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it.",
    added_by: ME,
    added_at: "2026-11-15T08:01:00Z",
  },
  {
    id: "l1",
    kind: "link",
    name: "https://intranet.kfintech.example/rejection-codes",
    type: "link",
    state: "ok",
    link_scope: "internal",
    added_by: ME,
    added_at: "2026-11-15T08:02:00Z",
  },
];

/** The idea's edit API, synthetic: only this test's browser sees these answers. */
export async function serveIdea(page: Page, body: object = PAGE, save?: { status: number; json: object }) {
  await page.route(`**/api/ideas/${REF}/edit`, (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: body });
    return route.fulfill(
      save ?? {
        json: {
          version: { n: 2, changed_fields: ["title"], at: "2026-11-15T08:09:00Z" },
          changed_fields: ["title"],
          saved_label: "Saved at 1:39 pm",
          message: SAVED,
          next: { to: `/ideas/${REF}`, replace: true },
        },
      },
    );
  });
}

