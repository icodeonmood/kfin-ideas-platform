"use client";

import { Conversation } from "@/components/convo/conversation";
import type { ConversationView, FileItem } from "@/lib/contracts";
import { REVIEW_DESK_START } from "@/lib/review-desk";

/** Synthetic: the pack's fictional cast and idea ("Ravi's idea, after teaming up"). The e2e spec answers every call
 * for this reference. */
export const DEMO_IDEA = "IDEA-2026-001412";

const RAVI = {
  id: "6c1f6a0e-1b8e-4d0a-9a51-0d6f3e2a1b01",
  name: "Ravi Nair",
  first_name: "Ravi",
  initials: "RN",
};
const ADITI = {
  id: "6c1f6a0e-1b8e-4d0a-9a51-0d6f3e2a1b02",
  name: "Aditi Sharma",
  first_name: "Aditi",
  initials: "AS",
};
const PRAKASH = {
  id: "6c1f6a0e-1b8e-4d0a-9a51-0d6f3e2a1b03",
  name: "Prakash Kumar",
  first_name: "Prakash",
  initials: "PK",
};
const KAVYA = {
  id: "6c1f6a0e-1b8e-4d0a-9a51-0d6f3e2a1b04",
  name: "Kavya Menon",
  first_name: "Kavya",
  initials: "KM",
};

export const DEMO_VIEW: ConversationView = {
  idea: {
    id: DEMO_IDEA,
    title: "Rejection SMS codes confuse investors",
    status: "with_review_desk",
    meta: `${DEMO_IDEA}, with the review desk`,
  },
  audience: "crew_and_desk",
  header: { whose: "The idea", line: "Ravi Nair’s idea, Investor service, Hyderabad" },
  participants: [
    { person: RAVI, label: "Ravi Nair", doing: "Shared the idea", you: false },
    { person: ADITI, label: "Aditi Sharma", doing: "On the crew", you: false },
    { person: PRAKASH, label: "Prakash Kumar", doing: "On the crew", you: false },
    { person: KAVYA, label: "You", doing: "Joined today", you: true },
  ],
  entries: [
    {
      type: "event",
      id: "6c1f6a0e-0000-4000-8000-000000000001",
      code: "idea.shared",
      text: "Ravi Nair shared it. Monday 9 November",
      at: "2026-11-09T10:00:00+05:30",
    },
    {
      type: "event",
      id: "6c1f6a0e-0000-4000-8000-000000000002",
      code: "teamup.approved_team_only",
      text: "Ravi Nair approved your team-up request. Today, 10:05 am",
      at: "2026-11-17T10:05:00+05:30",
    },
    {
      type: "message",
      id: "6c1f6a0e-0000-4000-8000-000000000003",
      from: RAVI,
      from_label: "Ravi Nair",
      you: false,
      text: "Welcome to the crew, Kavya. Your call log is exactly what this idea needed. Could you add last week’s R07 calls before the review desk looks at it on Friday?",
      files: [],
      at: "2026-11-17T10:07:00+05:30",
      at_label: "Today, 10:07 am",
      mentions: [],
      mentions_you: false,
      removed: false,
    },
  ],
  composer: {
    placeholder: "Message the crew",
    visibility: "The crew and the review desk see this conversation.",
    can_attach: false,
  },
  // The board draws Teams on (Messages.md), so the kit shows its words for side-by-side checks; the live screen
  // follows the `comms.teams` switch, off at launch (DEC-105, BLD-F086)
  teams_on: true,
};

/** The review desk as the sharer reads it: never the person at it (DEC-111). */
const DESK = { id: "", name: REVIEW_DESK_START, first_name: REVIEW_DESK_START, initials: "" };

/** The sharer's own idea with the review desk's open questions (Messages.md's default; lane B's card, BLD-B249). The
 * e2e spec answers `GET /api/ideas/:id/question-set` for it. */
export const DEMO_QUESTIONS_VIEW: ConversationView = {
  ...DEMO_VIEW,
  idea: { ...DEMO_VIEW.idea, status: "needs_you", meta: `${DEMO_IDEA}, needs you` },
  audience: "you_and_desk",
  header: { whose: "Your idea", line: "Your idea, shared Monday 9 November" },
  participants: [
    { person: DESK, label: REVIEW_DESK_START, doing: "Reviewing it", you: false },
    { person: KAVYA, label: "You", doing: "Shared the idea", you: true },
  ],
  entries: [
    {
      type: "event",
      id: "6c1f6a0e-0000-4000-8000-000000000011",
      code: "desk.opened",
      text: "The review desk opened it. Monday 16 November, 9:50 am",
      at: "2026-11-16T09:50:00+05:30",
    },
    {
      type: "questions",
      id: "6c1f6a0e-0000-4000-8000-000000000012",
      set_id: "6c1f6a0e-0000-4000-8000-000000000013",
      state: "seen",
      by: DESK,
      by_label: REVIEW_DESK_START,
      count: 3,
      answered: 0,
      due_at: "2026-11-19T18:00:00+05:30",
      title: "The review desk has 3 questions about your idea",
      deadline:
        "Answer by Thursday 19 November, 6 pm. One at a time, typed or spoken, and each answer is added to its part of your idea.",
      answer_url: `/ideas/${DEMO_IDEA}/answer`,
      at: "2026-11-16T11:20:00+05:30",
      at_label: "Monday 16 November, 11:20 am",
    },
  ],
  composer: {
    placeholder: "Message the review desk",
    visibility: "Only you and the review desk see this conversation.",
    questions_line:
      "Answer the review desk’s 3 questions with Answer the questions, so each answer lands on its part of your idea. Write here for anything else.",
    can_attach: true,
  },
};

/** Twelve messages back and forth after the kit's lines: long enough to open past the fold at any width, so e2e can
 * check that it opens at the newest one (BLD-F081). */
export const DEMO_LONG_VIEW: ConversationView = {
  ...DEMO_VIEW,
  entries: [
    ...DEMO_VIEW.entries,
    ...Array.from({ length: 12 }, (_, i) => {
      const p = [RAVI, ADITI, PRAKASH][i % 3]!;
      return {
        type: "message" as const,
        id: `6c1f6a0e-0000-4000-8000-0000000003${String(i).padStart(2, "0")}`,
        from: p,
        from_label: p.name,
        you: false,
        text: `Call log, day ${i + 1}: most callers asked why the redemption did not go through, and what R07 means.`,
        files: [],
        at: "2026-11-17T11:00:00+05:30",
        at_label: "Today, 11:00 am",
        mentions: [],
        mentions_you: false,
        removed: false,
      };
    }),
  ],
};

function demoFile(n: number, name: string, more: Partial<FileItem>): FileItem {
  const id = `ATT-2026-5004${String(n).padStart(2, "0")}`;
  return {
    id,
    kind: "file",
    name,
    type: name.split(".").pop()!.toUpperCase(),
    size: 220_160,
    state: "checked",
    added_by: RAVI,
    added_at: "2026-11-17T11:00:00+05:30",
    ...(more.check === "checking" || more.check === "failed" ? {} : { view_url: `/api/files/${id}/view` }),
    ...more,
  };
}

const FOUND: Partial<FileItem> = { state: "personal_data_found", check: "checked", customer_detail: true };

/** As the review desk reads it: every state a file's row can be in, on a message and on an answer, one with a customer
 * detail found among them, and one such file the reader added (DEC-127, BLD-B297; DEC-144, BLD-B286). */
export const DEMO_FILES_VIEW: ConversationView = {
  ...DEMO_VIEW,
  entries: [
    ...DEMO_VIEW.entries,
    {
      type: "message",
      id: "6c1f6a0e-0000-4000-8000-000000000021",
      from: RAVI,
      from_label: "Ravi Nair",
      you: false,
      text: "Last week’s calls.",
      files: [
        demoFile(1, "branch-call-log-week-47.pdf", FOUND),
        demoFile(2, "reasons-in-plain-words.xlsx", { check: "checked" }),
        demoFile(3, "week-48-calls.pdf", { state: "checking", check: "checking" }),
        demoFile(4, "slip-scan.png", { state: "infected", check: "failed" }),
      ],
      at: "2026-11-17T11:00:00+05:30",
      at_label: "Today, 11:00 am",
      mentions: [],
      mentions_you: false,
      removed: false,
    },
    {
      type: "message",
      id: "6c1f6a0e-0000-4000-8000-000000000022",
      from: KAVYA,
      from_label: "You",
      you: true,
      text: "A similar case from March.",
      files: [
        demoFile(5, "march-case.pdf", {
          ...FOUND,
          problem:
            "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it.",
        }),
      ],
      at: "2026-11-17T11:05:00+05:30",
      at_label: "Today, 11:05 am",
      mentions: [],
      mentions_you: false,
      removed: false,
    },
    {
      type: "answers",
      id: "6c1f6a0e-0000-4000-8000-000000000023",
      set_id: "6c1f6a0e-0000-4000-8000-000000000013",
      from: RAVI,
      title: "Ravi’s answers to your 1 question",
      answers: [
        {
          id: "6c1f6a0e-0000-4000-8000-000000000024",
          question_id: "6c1f6a0e-0000-4000-8000-000000000025",
          text: "Three screenshots attached.",
          added_to: "evidence",
          added_to_label: "Attached",
          at: "2026-11-17T11:10:00+05:30",
          files: [
            demoFile(6, "rejection-sms-1.png", FOUND),
            demoFile(7, "rejection-sms-2.png", { check: "checked" }),
            demoFile(8, "rejection-sms-3.png", { state: "checking", check: "checking" }),
            demoFile(9, "rejection-sms-4.png", {
              ...FOUND,
              problem:
                "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it.",
            }),
          ],
        },
      ],
      at: "2026-11-17T11:10:00+05:30",
      at_label: "Today, 11:10 am",
    },
  ],
};

const VIEWS = {
  crew: DEMO_VIEW,
  questions: DEMO_QUESTIONS_VIEW,
  long: DEMO_LONG_VIEW,
  files: DEMO_FILES_VIEW,
} satisfies Record<string, ConversationView>;

export type DemoView = keyof typeof VIEWS;

export function ConversationDemo({ view = "crew" }: { view?: DemoView }) {
  return <Conversation initial={VIEWS[view]} ideaId={DEMO_IDEA} />;
}
