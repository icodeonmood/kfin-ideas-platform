/** Throwaway (BLD-D046): the made-up answers of four specs, copied here so one spec can open all their screens. */
import { type Page } from "@playwright/test";

export const IDEA = "IDEA-2026-001412";
export const TITLE = "Rejection SMS codes confuse investors";
export const RAVI = {
  id: "p-ravi",
  name: "Ravi Nair",
  first_name: "Ravi",
  initials: "RN",
  area: "Investor service",
};
export const KAVYA = { id: "p-kavya", name: "Kavya Iyer", first_name: "Kavya", initials: "KI" };
export const DRAFTED =
  "I’m in Investor service (Senior executive). I shared “Investors call to ask why a redemption was rejected”, which is close to yours, and I can bring what I learned from it.";
export const NOTE =
  "I take these calls at our Hyderabad branch every day, about 40 a day, and most are about R07. I can bring the call log and real examples of what investors ask.";
export const OWN = [
  {
    id: "IDEA-2026-001481",
    title: "Investors call to ask why a redemption was rejected",
    status: "with_review_desk",
    meta: "IDEA-2026-001481, with the review desk",
  },
  {
    id: "IDEA-2026-001502",
    title: "No script for calls about rejections",
    status: "shared",
    meta: "IDEA-2026-001502, shared",
  },
];
export const WAITING = {
  state: "waiting",
  line: "Waiting for Ravi",
  detail: "Ravi reads your note, then approves or declines. You’ll hear in your Inbox.",
  action: { label: "Withdraw", op: "withdraw" },
};

/** The sheet's calls for IDEA (A-API.team-up), answered here. */
export async function answerTeamUp(page: Page) {
  await page.route(`**/api/ideas/${IDEA}/team-up/draft-note`, (route) =>
    route.fulfill({
      json: {
        note: DRAFTED,
        own_ideas: OWN,
        idea: { id: IDEA, title: TITLE },
        lead: RAVI,
        min_chars: 30,
        max_chars: 600,
      },
    }),
  );
  await page.route(`**/api/ideas/${IDEA}/team-up`, (route) => {
    const req = route.request();
    if (req.method() !== "POST") {
      return route.fulfill({
        json: {
          idea_id: IDEA,
          lead: RAVI,
          me: null,
          crew_count: 4,
          can_request: true,
          why_not: null,
          request: null,
          after: null,
        },
      });
    }
    const body = req.postDataJSON() as { note: string };
    return route.fulfill({
      status: 201,
      json: {
        id: "req-e2e",
        request: "teamup",
        idea_id: IDEA,
        from: KAVYA,
        note: body.note,
        brought: [],
        state: "sent",
        sent_at: "2026-11-17T10:30:00+05:30",
        after: WAITING,
      },
    });
  });
}

