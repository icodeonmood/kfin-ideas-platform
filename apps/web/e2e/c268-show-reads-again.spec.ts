/**
 * BLD-C268 in the browser (L-HIDE.rules/6, C-HIDDEN.list/3): after "Show it" the server puts the value back in the line
 * it was pressed for, which may be the title. Check it, Tell it and the edit page read the page again, and the line
 * shows the value. The person has a line open and is typing while that read is out: what they typed stays.
 *
 * The page and the shell are real; the draft's and the idea's own API answers are synthetic and served by `page.route`,
 * as in check-it.spec.ts and edit.spec.ts. The next read after "Show it" waits until the test has typed. The rules of
 * what the server shows are in services/worker/tests/test_c268_show_typed_lines_db.py. Synthetic values only: the
 * folio number is made up.
 */
import { expect, test, type Route } from "@playwright/test";

import { PERSONAS, signIn } from "./helpers";

const DRAFT = "6e1d0b2f-8c3a-4d4e-9f0a-b2c3d4e5f6a7";
const REF = "IDEA-2026-001482";
const ME = { id: "u-syn", name: "Kavya Menon", first_name: "Kavya", initials: "KM" };

const MASKED = "Folio ••••89";
const FOLIO = "1000000089"; // made up
const title = (value: string) => `The statement for ${value} went out a week late`;
const SUMMARY = "The statement went out a week late, so investors call the branch to ask where it is.";
const OFTEN = "About 30 calls a week at one branch";
const TYPED = "About 45 calls a week at two branches";

const HIDDEN = { id: "h1", kind: "folio", masked: MASKED, state: "hidden" };
const SHOWN = { ...HIDDEN, state: "shown", reason: "made_up_example" };

/** The read after "Show it" waits here until `release()`, so a line can be opened and typed in while it is out. */
function hold() {
  let armed = false;
  let waiting = false;
  let release: () => void = () => {};
  let gate = Promise.resolve();
  return {
    arm() {
      armed = true;
      gate = new Promise<void>((r) => (release = () => r()));
    },
    async pass() {
      if (!armed) return;
      armed = false;
      waiting = true;
      await gate;
      waiting = false;
    },
    waiting: () => waiting,
    release: () => release(),
  };
}

/** The draft as Check it and Tell it read it (A-API.drafts), with the title masked until "Show it". */
function draftBody(shown: boolean, often: string) {
  return {
    id: DRAFT,
    owner_id: ME.id,
    channel: "web",
    messages: [] as unknown[],
    parts: {
      title: { state: "filled", value: title(shown ? FOLIO : MASKED) },
      summary: { state: "filled", value: SUMMARY },
      often: { state: "filled", value: often },
      who: { state: "filled", value: [] },
      value: { state: "filled", value: [] },
      area: { state: "filled", value: "Investor service" },
      similar: { state: "filled", value: [] },
    },
    hidden: [shown ? SHOWN : HIDDEN],
    sorting: {},
    files: [] as unknown[],
    step: "check:1",
    saved_at: "2026-11-17T08:08:00Z",
    saved_on: { device: "laptop", this_device: true },
    ready: true,
    min_chars: 30,
    char_count: 180,
  };
}

const SORTING = {
  affects: { value: ["Investors"], source: "suggested", why: null, why_line: null },
  kind: { value: "problem", source: "suggested", why: null, why_line: null },
  area: { value: "Investor service", source: "suggested", why: null, why_line: null },
  brings: { value: ["saves_time"], source: "suggested", why: null, why_line: null },
  confirmed: false,
  complete: true,
  confirmed_at: null,
  rail: "Suggested, not confirmed yet",
  summary: "Not confirmed yet",
  note: "These are suggestions from your words. Not confirmed yet.",
  problem: null,
};

const SEND = {
  id: DRAFT,
  rows: [{ key: "sorting", label: "Sorting", value: "Not confirmed yet", ok: false, step: "check:2" }],
  declaration: {
    version: "2026-11-17",
    text: "By submitting, you confirm there’s no customer personal data in it or its files, and it’s your own work or you’ve credited others.",
  },
  button: "Submit",
  ready: false,
  problems: [{ code: "sorting_unconfirmed", message: "Confirm the sorting first, or change any of it." }],
  go_to: { label: "Go to the sorting", step: "check:2" },
};

/** "Show it" on the draft's one hidden detail, by its id: the server's answer, and the draft from then on. */
function showAnswer(route: Route, shown: { on: boolean }) {
  shown.on = true;
  return route.fulfill({ json: SHOWN });
}

/** Opens a line, types in it and leaves it open while the read after "Show it" is out, then lets the read land. */
async function typeWhileItReads(held: ReturnType<typeof hold>, open: () => Promise<void>) {
  await expect.poll(held.waiting, { message: "the page is read again after “Show it”" }).toBe(true);
  await open();
  held.release();
}

test("BLD-C268 S-06B: after “Show it” the edit page reads the idea again; the title shows the value and a line being typed keeps its words", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the desk's edit page; the rules are the same on a phone");
  const shown = { on: false };
  const held = hold();
  const saves: string[] = [];
  await signIn(page, PERSONAS.contributor);
  await page.route(`**/api/ideas/${REF}/edit`, async (route) => {
    if (route.request().method() !== "GET") {
      saves.push(route.request().method());
      return route.fulfill({ status: 500, json: { error: { code: "unexpected", message: "" } } });
    }
    await held.pass();
    return route.fulfill({ json: editPage(shown.on) });
  });
  await page.route(`**/api/drafts/${REF}/hidden/h1/show`, (route) => showAnswer(route, shown));

  await page.goto(`/ideas/${REF}/edit`);
  await expect(page.getByRole("heading", { level: 1, name: "Edit your problem" })).toBeVisible();
  await expect(page.locator("h3.ck-title")).toHaveText(title(MASKED));

  await page.getByRole("button", { name: "Show it" }).click();
  await page.getByRole("radio", { name: /made up for the example/ }).click();
  held.arm();
  await page.getByRole("button", { name: "Show it" }).last().click();
  const often = page.getByRole("textbox", { name: "How often" });
  await typeWhileItReads(held, async () => {
    await page.getByRole("button", { name: "Change how often" }).click();
    await often.fill(TYPED);
  });

  await expect(page.locator("h3.ck-title")).toHaveText(title(FOLIO));
  await expect(often).toHaveValue(TYPED);
  await expect(often).toBeFocused();
  expect(saves, "nothing is saved until Save changes").toEqual([]);
});

test("BLD-C268 S-05: after “Show it” Check it reads the draft again; the title shows the value and a line being typed keeps its words", async ({
  page,
}, info) => {
  test.skip(
    info.project.name !== "desktop",
    "the desk's Check it; the phone's is the same screen in one column",
  );
  const shown = { on: false };
  const held = hold();
  let often = OFTEN;
  await signIn(page, PERSONAS.contributor);
  await page.route(`**/api/drafts/${DRAFT}**`, async (route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    if (path === `/api/drafts/${DRAFT}` && method === "GET") {
      await held.pass();
      return route.fulfill({ json: draftBody(shown.on, often) });
    }
    if (path.endsWith("/hidden/h1/show")) return showAnswer(route, shown);
    if (path.endsWith("/parts/often")) {
      often = String((route.request().postDataJSON() as { value: string }).value);
      return route.fulfill({ json: {} });
    }
    if (path.endsWith("/sorting")) return route.fulfill({ json: SORTING });
    if (path.endsWith("/merge-request")) return route.fulfill({ json: { state: "none", after: null } });
    if (path.endsWith("/send")) return route.fulfill({ json: SEND });
    return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "" } } });
  });
  await page.route(`**/api/ideas/${DRAFT}/similar**`, (route) => route.fulfill({ json: [] }));

  await page.goto(`/share/${DRAFT}/check`);
  await expect(page.getByRole("heading", { level: 1, name: "Is this how you’d put it?" })).toBeVisible();
  await expect(page.locator("h3.ck-title")).toHaveText(title(MASKED));

  await page.getByRole("button", { name: "Show it" }).click();
  await page.getByRole("radio", { name: /made up for the example/ }).click();
  held.arm();
  await page.getByRole("button", { name: "Show it" }).last().click();
  const box = page.getByRole("textbox", { name: "How often" });
  await typeWhileItReads(held, async () => {
    await page.getByRole("button", { name: "Change how often" }).click();
    await box.fill(TYPED);
  });

  await expect(page.locator("h3.ck-title")).toHaveText(title(FOLIO));
  await expect(box).toHaveValue(TYPED);
  await expect(box).toBeFocused();
  expect(often, "the open line is not saved by the read").toBe(OFTEN);
});

test("BLD-C268 S-04: after “Show it” Tell it reads the draft again; the title shows the value and the words being typed stay", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone-360", "the draft and its hidden details are in the phone's sheet");
  const shown = { on: false };
  const held = hold();
  const told = (on: boolean) => ({
    ...draftBody(on, OFTEN),
    messages: [
      {
        id: "m1",
        text: SUMMARY,
        at: "2026-11-17T08:00:00Z",
        at_label: "Just now",
        device: "phone",
        via: "typed",
        files: [],
        spans: [],
      },
    ],
    step: "tell",
    saved_at: new Date().toISOString(),
    saved_labels: null,
    receipt: [],
    suggestions: [],
    run: null,
  });
  await signIn(page, PERSONAS.contributor);
  await page.route(`**/api/drafts/${DRAFT}**`, async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === `/api/drafts/${DRAFT}` && route.request().method() === "GET") {
      await held.pass();
      return route.fulfill({ json: told(shown.on) });
    }
    if (path.endsWith("/hidden/h1/show")) return showAnswer(route, shown);
    return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "" } } });
  });

  await page.goto(`/share/${DRAFT}`);
  const box = page.getByRole("textbox", {
    name: "Add a detail, like how often it happens or what you tried",
  });
  const words = "It is worst in the first week of the month.";
  await box.fill(words);

  const sheet = page.locator(".dsheet");
  await sheet.locator(".dpeek").click();
  await expect(sheet.locator("h3.dt")).toHaveText(title(MASKED));
  await sheet.locator(".hidb").click();
  await sheet.locator(".hidl").getByRole("button", { name: "Show it" }).click();
  await sheet.locator(".hopt", { hasText: /made up for the example/ }).click();
  held.arm();
  await sheet.locator(".hact").getByRole("button", { name: "Show it" }).click();
  await typeWhileItReads(held, async () => {});

  await expect(sheet.locator("h3.dt")).toHaveText(title(FOLIO));
  await expect(box).toHaveValue(words);
});

/** S-06B's page for the idea (A-API.ideas edit), with the title masked until "Show it". */
function editPage(shown: boolean) {
  return {
    screen: "S-06B",
    id: "7c1d2e3f-4a5b-4c6d-8e9f-0a1b2c3d4e60",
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
    fields: { title: title(shown ? FOLIO : MASKED), summary: SUMMARY, often: OFTEN },
    hidden: [shown ? SHOWN : HIDDEN],
    sorting: {
      ...SORTING,
      affects: { ...SORTING.affects, source: "confirmed" },
      kind: { ...SORTING.kind, source: "confirmed" },
      area: { ...SORTING.area, source: "confirmed" },
      brings: { ...SORTING.brings, source: "confirmed" },
      confirmed: true,
      confirmed_at: "2026-11-14T10:00:00+05:30",
      rail: "Investor service, saves time",
      summary: "Investor service, affecting investors, saves time",
      note: "Confirmed when you shared it. You can still change any of these.",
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
    ],
    declaration: {
      version: "1pc-2026-11",
      text: "By saving, you confirm there’s no customer personal data in it or its files, and it’s your own work or you’ve credited others.",
    },
    versions: { count: 1, summary: "1 version. Sorting confirmed." },
  };
}
