/** BLD-B275, S-R3, C-FILE.row, L-QUESTIONS.answer: the plain rules behind the "+" on an answer. Synthetic data only. */
import { describe, expect, it } from "vitest";

import type { ProofItem } from "@/app/share/[id]/check/model";
import { S08_COPY } from "@/components/convo/compose";
import type { AnswerFile, SetQuestion } from "@/lib/contracts";
import {
  ANSWER_FILES_COPY,
  answerFileItem,
  answerUploadForm,
  attachedOf,
  counts,
  deskSees,
  filesLine,
  isAnswered,
  seedRows,
  sentFiles,
} from "@/lib/desk/answer-files";

const file = (over: Partial<AnswerFile> = {}): AnswerFile => ({
  id: "F-1",
  kind: "file",
  name: "sms-screenshot.png",
  type: "image/png",
  size: 2048,
  pages: null,
  state: "checked",
  hidden_note: null,
  customer_detail: false,
  ...over,
});

const row = (over: Partial<ProofItem> = {}): ProofItem => ({
  key: "k1",
  item: answerFileItem(file()),
  name: "sms-screenshot.png",
  ...over,
});

describe("BLD-B275 S-R3 answerUploadForm (A-API.files)", () => {
  it("carries the answer's id and the file, and never `for` (an answer's file is the idea's own, BLD-B274)", () => {
    const f = new File(["Calls about R07: 40 a day."], "branch-call-log.md", { type: "text/markdown" });
    const form = answerUploadForm("A-1", f);
    expect(form.get("answer_id")).toBe("A-1");
    expect((form.get("file") as File).name).toBe("branch-call-log.md");
    expect(form.has("for")).toBe(false);
    expect(form.has("idea_id")).toBe(false);
    expect(form.has("draft_id")).toBe(false);
    expect(Array.from(form.keys()).sort()).toEqual(["answer_id", "file"]);
  });
});

describe("BLD-B275 L-QUESTIONS.answer isAnswered (the worker's _has_content)", () => {
  it("words alone, or a file the review desk sees alone, count as answered", () => {
    expect(isAnswered("Our Hyderabad branch alone.", [])).toBe(true);
    expect(isAnswered("", [row()])).toBe(true);
    expect(isAnswered("   ", [row({ item: answerFileItem(file({ state: "personal_data_found" })) })])).toBe(
      true,
    );
  });

  it("nothing, spaces, or a file that never reached the server do not", () => {
    expect(isAnswered("", [])).toBe(false);
    expect(isAnswered(undefined, undefined)).toBe(false);
    expect(isAnswered("  \n", [row({ item: null, localState: "uploading" })])).toBe(false);
    expect(isAnswered("", [row({ item: null, localState: "too_big" })])).toBe(false);
  });

  it("DEC-132: a file the desk never sees does not count; one still being checked does (DEC-144 (2), BLD-B287)", () => {
    expect(isAnswered("", [row({ item: answerFileItem(file({ state: "checking" })) })])).toBe(true);
    for (const state of ["infected", "upload_failed", "locked", "too_big", "uploading"]) {
      expect(isAnswered("", [row({ item: answerFileItem(file({ state })) })]), state).toBe(false);
      expect(isAnswered("Branch R07 only.", [row({ item: answerFileItem(file({ state })) })]), state).toBe(
        true,
      );
    }
    const infected = row({ key: "k2", item: answerFileItem(file({ id: "F-2", state: "infected" })) });
    expect(isAnswered("", [infected, row({ item: answerFileItem(file({ state: "hidden_checked" })) })])).toBe(
      true,
    );
  });
});

describe("DEC-132 BLD-B275 deskSees and counts (the worker's DESK_SEES and _counts)", () => {
  it("the desk's states are the worker's DESK_SEES, word for word", () => {
    const all = [
      "uploading",
      "checking",
      "checked",
      "upload_failed",
      "personal_data_found",
      "hidden_checked",
    ];
    const seen = [...all, "too_big", "locked", "infected", "ok", "unreachable", null, undefined].filter(
      deskSees,
    );
    expect(seen).toEqual(["checked", "personal_data_found", "hidden_checked", "ok"]);
  });

  it("a row counts only once the server holds it, with no local state", () => {
    expect(counts(row())).toBe(true);
    expect(counts(row({ item: null, localState: "uploading" }))).toBe(false);
    expect(counts(row({ localState: "refused" }))).toBe(false);
  });
});

describe("BLD-B275 C-FILE.row seedRows", () => {
  it("seeds the rows of each unsent answer from the set's own files, and none for a sent answer", () => {
    const q = (id: string, sent: boolean, files: AnswerFile[]) =>
      ({
        id,
        seq: 1,
        part: "evidence",
        part_name: "Attached",
        text: "Can you add a screenshot of the SMS, with the folio hidden?",
        suggested: false,
        answer: {
          id: `A-${id}`,
          question_id: id,
          text: "",
          files,
          by: null,
          at: null,
          added_to: "evidence",
          added_to_name: "Attached",
          saved_at: null,
          sent_at: null,
          sent,
        },
      }) as unknown as SetQuestion;
    const seeded = seedRows([
      q("Q-1", false, [file()]),
      q("Q-2", true, [file({ id: "F-2" })]),
      q("Q-3", false, []),
    ]);
    expect(Object.keys(seeded)).toEqual(["Q-1"]);
    expect(seeded["Q-1"]![0]).toMatchObject({ key: "srv-F-1", name: "sms-screenshot.png" });
    expect(seeded["Q-1"]![0]!.item).toMatchObject({ id: "F-1", state: "checked", type: "image/png" });
  });
});

describe('BLD-B275 S-R3 filesLine (Answer.md: "Two screenshots attached, folio hidden.")', () => {
  it("draws the board's line", () => {
    expect(
      filesLine([
        { type: "image/png", hidden_note: "Folio hidden" },
        { type: "image/jpeg", hidden_note: "Folio hidden" },
      ]),
    ).toBe("Two screenshots attached, folio hidden.");
  });

  it("counts in words, says file for anything but images, and names nothing hidden when nothing was", () => {
    expect(filesLine([{ type: "text/markdown" }])).toBe("One file attached.");
    expect(filesLine([{ type: "image/png" }, { type: "application/pdf" }])).toBe("Two files attached.");
    expect(filesLine([{ type: "image/png" }])).toBe("One screenshot attached.");
    expect(filesLine([])).toBe("");
    expect(filesLine(Array.from({ length: 11 }, () => ({ type: "application/pdf" })))).toBe(
      "11 files attached.",
    );
  });

  it("reads only the rows the server holds", () => {
    expect(filesLine(attachedOf([row(), row({ key: "k2", item: null, localState: "upload_failed" })]))).toBe(
      "One screenshot attached.",
    );
  });

  it("DEC-132: names only the files that go to the desk, before and after sending", () => {
    const infected = file({ id: "F-2", state: "infected" });
    expect(filesLine(attachedOf([row(), row({ key: "k2", item: answerFileItem(infected) })]))).toBe(
      "One screenshot attached.",
    );
    // BLD-B287: a file still being checked goes with the answer, so it is named
    expect(filesLine(attachedOf([row({ item: answerFileItem(file({ state: "checking" })) })]))).toBe(
      "One screenshot attached.",
    );
    expect(
      sentFiles([
        file(),
        infected,
        file({ id: "F-3", state: "personal_data_found" }),
        file({ id: "F-4", state: "checking" }),
      ]).map((x) => x.id),
    ).toEqual(["F-1", "F-3", "F-4"]);
  });
});

describe("BLD-B275 S-R3 ANSWER_FILES_COPY", () => {
  it("the list's name is lane F's for S-08's box, word for word", () => {
    expect(ANSWER_FILES_COPY.files).toBe(S08_COPY.files);
  });

  it('the "+" takes the Answer board\'s name and tooltip (Answer.md, PhoneAnswer.md)', () => {
    expect(ANSWER_FILES_COPY.attach).toBe("Attach files to this answer");
    expect(ANSWER_FILES_COPY.attachTip).toBe("Attach files");
  });
});
