/**
 * Throwaway, never lands: the scripted walk of Tell it for the r9 tag (DEC-160), and for r9.1 with walk 7 (Tell it's bar,
 * BLD-C283; the recording row, BLD-C284; the earlier draft's card, BLD-C285). It goes through the real screens on the CI
 * stack as a person would and takes a picture after every step; lane D then reads every picture. A step that fails writes
 * its picture and what a screen reader hears, and the walk goes on. Made-up people, names and numbers only.
 */
/* eslint-disable no-console */
import fs from "node:fs";
import path from "node:path";

import {
  devices,
  expect,
  test,
  type Browser,
  type BrowserContext,
  type BrowserContextOptions,
  type Locator,
  type Page,
} from "@playwright/test";

import { resizeTo, setSwitch, signIn } from "../e2e/helpers";
import { personWithFlag } from "../e2e/variants-lib";
import { pdfWith } from "./lib";

const OUT = path.join(__dirname, "..", "test-results", "journeys", "shots");
type Form = "desk" | "phone";
const FORMS: Form[] = ["desk", "phone"];
const SIZE = { desk: { width: 1440, height: 900 }, phone: { width: 360, height: 780 } } as const;
const ADD = "Add a detail, like how often it happens or what you tried";
const REF = /\/ideas\/IDEA-\d{4}-\d{6}/;

test.describe.configure({ timeout: 900_000 });

function say(line: string) {
  fs.mkdirSync(OUT, { recursive: true });
  fs.appendFileSync(path.join(OUT, "results.txt"), `${line}\n`);
  console.log(line);
}

const one = (s: string) => s.replace(/\s+/g, " ").trim();

class Walk {
  n = 0;
  faults = 0;
  constructor(
    readonly name: string,
    readonly form: Form,
  ) {}

  get id() {
    return `${this.name}-${this.form}`;
  }

  ok(what: string, good: boolean, seen = "") {
    if (!good) this.faults += 1;
    say(`${good ? "PASS " : "FAULT"} ${this.id} ${String(this.n).padStart(2, "0")} ${what}${seen ? ` | ${one(seen).slice(0, 420)}` : ""}`);
  }

  note(what: string, seen = "") {
    say(`NOTE  ${this.id} ${String(this.n).padStart(2, "0")} ${what}${seen ? ` | ${one(seen).slice(0, 900)}` : ""}`);
  }

  async shot(page: Page, label: string, { full = false } = {}) {
    this.n += 1;
    fs.mkdirSync(OUT, { recursive: true });
    const file = path.join(OUT, `${this.id}-${String(this.n).padStart(2, "0")}-${label}.png`);
    await page.screenshot({ path: file, fullPage: full, animations: "disabled", timeout: 20_000 }).catch((e) => {
      this.note(`no picture of ${label}`, String(e));
    });
  }

  /** One step: what goes wrong in it is written down with a picture and what a screen reader hears, and the walk goes on. */
  async step(page: Page, what: string, fn: () => Promise<void>): Promise<boolean> {
    try {
      await fn();
      return true;
    } catch (e) {
      this.ok(`step "${what}" broke off`, false, e instanceof Error ? e.message : String(e));
      await this.shot(page, `BROKE-${what.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}`);
      const heard = await page.locator("body").ariaSnapshot({ timeout: 10_000 }).catch(() => "");
      fs.writeFileSync(path.join(OUT, `${this.id}-${String(this.n).padStart(2, "0")}-heard.txt`), `${page.url()}\n${heard}`);
      return false;
    }
  }
}

function context(browser: Browser, form: Form, extra: BrowserContextOptions = {}): Promise<BrowserContext> {
  return form === "phone"
    ? browser.newContext({ ...devices["Pixel 7"], viewport: SIZE.phone, deviceScaleFactor: 2, ...extra })
    : browser.newContext({ viewport: SIZE.desk, ...extra });
}

let made = 0;
function person(): { id: string; claims: Record<string, string> } {
  made += 1;
  const id = `SYN-RW${Date.now().toString(36).toUpperCase()}${made}${Math.random().toString(36).slice(2, 5).toUpperCase()}`;
  return { id, claims: { employeeId: id, email: `${id.toLowerCase()}@kfintech.example`, name: "Journey Walker" } };
}

type Customer = { name: string; folio: string; phone: string };
const masked = (c: Customer) => `Name ••••${c.name.slice(-2)}`;
const raws = (c: Customer) => [c.name, c.folio, c.phone, c.name.split(" ")[0]!];

// --- Reading the page ----------------------------------------------------------------------------------------------------

/** Everything on the page that someone could read, the boxes' words too. */
const allText = (page: Page) =>
  page.evaluate(() =>
    [
      document.body.innerText,
      ...Array.from(document.querySelectorAll<HTMLInputElement>("input, textarea"), (b) => b.value),
    ].join("\n"),
  );

/** Nobody but the person who typed them may read the customer's details: looked for in all the page was sent, not only in
 * what it draws. */
async function nothingOf(w: Walk, page: Page, c: Customer, who: string) {
  const html = await page.content();
  const text = await allText(page);
  for (const raw of raws(c)) w.ok(`${who} can't read "${raw}"`, !html.includes(raw) && !text.includes(raw));
  w.ok(`${who} reads the masked name`, text.includes(masked(c)));
}

const firstBox = (page: Page) => page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
const addBox = (page: Page) => page.getByRole("textbox", { name: ADD });
const move = (page: Page) => page.getByRole("link", { name: "Move to Review" }).filter({ visible: true });

/** The build is over, on the server and then on the page. */
async function built(page: Page) {
  const id = new URL(page.url()).pathname.split("/")[2]!;
  await expect
    .poll(
      async () =>
        ((await (await page.request.get(`/api/drafts/${id}`)).json()) as { run?: { state: string } | null }).run?.state ??
        "none",
      { timeout: 60_000 },
    )
    .not.toBe("running");
  await expect(page.locator(".cdock > .phint")).toHaveText("Add a detail any time. It goes straight into the draft.", {
    timeout: 60_000,
  });
}

const receipts = async (page: Page) => (await page.locator(".msg.sys p").allInnerTexts()).map(one).join(" // ");

// --- The same steps on Check it and on the edit page -----------------------------------------------------------------------

async function toPart(page: Page, form: Form, part: string) {
  if (form === "phone") return;
  await page.getByRole("button", { name: new RegExp(`^(?:\\d )?${part}\\b`) }).click();
  await page.waitForTimeout(700);
}

const LINES = {
  title: [/^Change (?:the )?title$/, "Title"],
  summary: [/^Change what happens$/, "What happens"],
  often: [/^Change how often$/, "How often"],
} as const;

async function changeLine(page: Page, line: keyof typeof LINES, words: string) {
  const [change, label] = LINES[line];
  await page.locator(".ck-words").getByRole("button", { name: change }).click();
  const box = page.getByRole("textbox", { name: label, exact: true });
  await box.fill(words);
  if (line === "summary") await box.press("Tab");
  else await box.press("Enter");
  await expect(box).toHaveCount(0);
  await page.waitForTimeout(500);
}

const title = async (page: Page) => one(await page.locator(".ck-title").first().innerText());
const lines = async (page: Page) =>
  (await page.locator(".ck-words .ck-w-v").allInnerTexts()).map((t) => one(t.replace(/Change.*$/s, ""))).join(" // ");
const changeFix = (page: Page) => page.locator('button[aria-haspopup="dialog"][aria-label="Change your fix"]');
const tile = (page: Page) => page.locator(".ck-hid");
const nameRow = (page: Page, c: Customer) => tile(page).locator("li").filter({ hasText: masked(c) });

async function showName(w: Walk, page: Page, c: Customer, where: string) {
  w.note(`${where}: the hidden details before`, await tile(page).innerText());
  await nameRow(page, c).getByRole("button", { name: /Show it$/ }).first().click();
  await expect(page.getByText(/^Only show it if it isn[’']t about a real customer\. What is it\?$/).first()).toBeVisible();
  await page.getByRole("radio", { name: /^it[’']s made up for the example$/ }).click();
  await tile(page).scrollIntoViewIfNeeded();
  await w.shot(page, `${where}-show-it-asks-why`);
  await page.locator(".ck-hid-ask").getByRole("button", { name: "Show it", exact: true }).click();
  await expect(tile(page).getByText(/^Shown, because it[’']s made up for the example\.?$/).first()).toBeVisible();
  w.note(`${where}: the hidden details after "Show it"`, await tile(page).innerText());
}

async function hideName(w: Walk, page: Page, where: string) {
  await tile(page).getByRole("button", { name: "Hide it", exact: true }).first().click();
  await expect(tile(page).getByText(/^Shown, because/)).toHaveCount(0);
  w.note(`${where}: the hidden details after "Hide it"`, await tile(page).innerText());
}

/** On a phone "Ready to send?" is on the page all the time: its list and its button say what the server says now, without
 * a reload (BLD-C280). `want`: what one row has to say, so that the server's own answer is looked at too. */
async function listFollows(w: Walk, page: Page, form: Form, after: string, want: { row: string; says: RegExp }, ms = 10_000) {
  if (form !== "phone") return;
  const opened = await page.evaluate(() => performance.timeOrigin);
  const id = new URL(page.url()).pathname.split("/")[2]!;
  const onPage = async () =>
    one(
      (await page.locator(".ck-rows .ck-row").evaluateAll((rows) =>
        rows.map(
          (r) =>
            `${r.querySelector("dt")!.lastChild!.textContent}: ${r.querySelector(".ck-v")!.textContent} [${r.querySelector(".ck-mark.ok") ? "ok" : "!"}]`,
        ),
      )).join(" // ") + ` // ${await page.getByRole("button", { name: /^Submit\b/ }).innerText()}`,
    );
  const onServer = async () => {
    const v = (await (await page.request.get(`/api/drafts/${id}/send`)).json()) as {
      rows: { label: string; value: string | null; ok: boolean }[];
      button: string;
    };
    return one(
      v.rows.map((r) => `${r.label}: ${r.value?.trim() || "Not given."} [${r.ok ? "ok" : "!"}]`).join(" // ") + ` // ${v.button}`,
    );
  };
  let page1 = "";
  let server = "";
  for (const from = Date.now(); Date.now() - from < ms; await page.waitForTimeout(250)) {
    page1 = await onPage();
    server = await onServer();
    if (page1 === server && want.says.test(page1.split(" // ").find((r) => r.startsWith(`${want.row}: `)) ?? "")) break;
  }
  const row = page1.split(" // ").find((r) => r.startsWith(`${want.row}: `)) ?? "no such row";
  w.ok(`"Ready to send?" after ${after}: the row "${want.row}" is right`, want.says.test(row), row);
  w.ok(`"Ready to send?" after ${after}: the list and the button are the server's, without a reload`, page1 === server && (await page.evaluate(() => performance.timeOrigin)) === opened, page1 === server ? page1 : `PAGE ${page1} SERVER ${server}`);
  // The end of the list on the Submit bar, or the row in question under the task bar: the row and the button in one picture.
  await page.evaluate((label) => {
    const box = (el: Element) => el.getBoundingClientRect();
    const rows = Array.from(document.querySelectorAll(".ck-rows .ck-row"));
    const it = rows.find((r) => r.querySelector("dt")!.lastChild!.textContent === label) ?? rows[0]!;
    const list = document.querySelector(".ck-rows")!;
    list.scrollIntoView({ block: "end", behavior: "instant" }); // the Submit bar sticks only once its part is on the screen
    window.scrollBy({ top: box(list).bottom - box(document.querySelector(".ck-send")!).top, behavior: "instant" });
    if (box(it).top < 72) window.scrollBy({ top: box(it).top - 72, behavior: "instant" });
  }, want.row);
  await page.waitForTimeout(200);
  const at = await page.evaluate((label) => {
    const it = Array.from(document.querySelectorAll(".ck-rows .ck-row")).find((r) => r.querySelector("dt")!.lastChild!.textContent === label);
    const bar = document.querySelector(".ck-send")!.getBoundingClientRect();
    const b = it?.getBoundingClientRect();
    return { in: !!b && b.top >= 56 && b.bottom <= bar.top + 1 && bar.bottom <= window.innerHeight + 1, row: b && [b.top, b.bottom], bar: [bar.top, bar.bottom] };
  }, want.row);
  w.ok(`the row "${want.row}" and the button are in one view`, at.in, JSON.stringify(at));
  await w.shot(page, `list-after-${after.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}`);
}

/** BLD-C264 in one go: "Show it", a title with the name in it, "Hide it", and the title is masked without a reload. */
async function showChangeHide(
  w: Walk,
  page: Page,
  form: Form,
  c: Customer,
  where: "check" | "edit",
  colleague?: { page: Page; idea: string },
) {
  const save = async () => {
    if (where !== "edit") return;
    const saved = page.waitForResponse((r) => r.request().method() !== "GET" && /\/api\/ideas\//.test(r.url()));
    await page.getByRole("button", { name: "Save changes" }).click();
    await saved;
    await page.waitForTimeout(1_200);
    await expect(page.getByText("Saved. The review desk will see the latest version.").first()).toBeVisible();
  };
  await w.step(page, `${where}: a line half typed while the window changes`, async () => {
    const half = "Refunds wait for a form that";
    await page.locator(".ck-words").getByRole("button", { name: LINES.title[0] }).click();
    const box = page.getByRole("textbox", { name: "Title", exact: true });
    await box.fill(half);
    for (const [what, size] of [["changed", form === "phone" ? { width: 780, height: 360 } : { width: 600, height: 900 }], ["back", SIZE[form]]] as const) {
      await resizeTo(page, size);
      await page.waitForTimeout(500);
      w.ok(`${where}: the half-typed title stays, window ${what}`, (await box.inputValue()) === half);
      w.ok(`${where}: the cursor is still in it, window ${what}`, await box.evaluate((el) => el === document.activeElement));
      await w.shot(page, `${where}-title-half-typed-window-${what}`);
    }
    await box.press("Escape");
    await expect(box).toHaveCount(0);
  });
  await w.step(page, `${where}: a line typed while the name is hidden`, async () => {
    const times = where === "check" ? "Three" : "Four";
    await changeLine(page, "often", `${times} times for ${c.name} this month`);
    await save();
    w.ok(`${where}: "How often" typed while the name is hidden is masked`, (await lines(page)).includes(`${times} times for ${masked(c)} this month`), await lines(page));
    w.ok(`${where}: no line has the name`, !(await allText(page)).includes(c.name));
    await page.evaluate(() => window.scrollTo(0, 0));
    await w.shot(page, `${where}-typed-while-hidden`, { full: true });
  });
  await w.step(page, `${where}: Show it with a reason`, async () => {
    const before = await lines(page);
    await showName(w, page, c, where);
    w.ok(`${where}: after "Show it" the lines stay as they were until they are changed (known)`, (await lines(page)) === before, await lines(page));
    await w.shot(page, `${where}-shown`, { full: true });
  });
  await w.step(page, `${where}: change the lines so that the name is in them`, async () => {
    await changeLine(page, "title", `${c.name} waits weeks for a refund`);
    await changeLine(page, "summary", `${c.name} fills the same form twice, and the branch calls again.`);
    await save();
    w.ok(`${where}: while it is shown, the title has the name`, (await title(page)) === `${c.name} waits weeks for a refund`, await lines(page));
    w.ok(`${where}: while it is shown, what happens has the name`, (await lines(page)).includes(`${c.name} fills the same form twice`));
    await page.evaluate(() => window.scrollTo(0, 0));
    await w.shot(page, `${where}-title-with-the-name`, { full: true });
    if (where === "check") await listFollows(w, page, form, "the title is changed", { row: "Title", says: new RegExp(`${c.name} waits weeks`) });
  });
  if (colleague)
    await w.step(colleague.page, "a colleague looks while the name is shown", async () => {
      await colleague.page.goto(colleague.idea);
      await expect(colleague.page.getByRole("heading", { level: 1 })).toBeVisible();
      await colleague.page.waitForTimeout(800);
      const main = await colleague.page.locator("main").first().innerText();
      w.ok("the colleague reads the name in the title while the sharer shows it", main.includes(`${c.name} waits weeks for a refund`), main);
      w.ok("the colleague reads neither the folio nor the phone", !main.includes(c.folio) && !main.includes(c.phone));
      await w.shot(colleague.page, "a-colleague-while-it-is-shown");
    });
  if (where === "check")
    await w.step(page, "check: my fix with the name in it", async () => {
      await toPart(page, form, "Your fix");
      const add = async () => {
        await page.getByRole("button", { name: "Add your fix" }).click();
        const sheet = page.getByRole("dialog", { name: "Your fix" });
        await sheet.getByRole("textbox", { name: /How would you solve it/ }).fill(`Send ${c.name} one clear message when the form is accepted.`);
        await sheet.getByRole("button", { name: "Add my fix" }).click();
        await expect(sheet).toHaveCount(0);
        await page.waitForTimeout(500);
      };
      await add();
      if (form === "phone") await changeFix(page).scrollIntoViewIfNeeded();
      await w.shot(page, "check-my-fix-with-the-name");
      await listFollows(w, page, form, "the fix is added", { row: "Your fix", says: /^Your fix: (?!None added)\S/ });
      if (form === "phone") {
        const button = async (name: string) => (await page.getByRole("button", { name, exact: true }).count()) === 1;
        w.ok('the button says "Submit with my fix"', await button("Submit with my fix"));
        await page.getByRole("button", { name: "Remove your fix" }).click();
        await listFollows(w, page, form, "the fix is removed again", { row: "Your fix", says: /^Your fix: None added \[ok\]$/ });
        w.ok('the button says "Submit" again', await button("Submit"));
        await add();
        await listFollows(w, page, form, "the fix is added once more", { row: "Your fix", says: /^Your fix: (?!None added)\S/ });
        w.ok('the button says "Submit with my fix" again', await button("Submit with my fix"));
      }
      await toPart(page, form, "Your words");
    });
  // On one of the two phone walks the page is opened anew while the name is shown, so the list comes with the name in it.
  if (where === "check" && form === "phone" && w.name === "1off")
    await w.step(page, "check: opened while the name is shown", async () => {
      await page.reload();
      await expect(page.locator(".ck-title").first()).toBeVisible();
      await listFollows(w, page, form, "opening while the name is shown", { row: "Title", says: new RegExp(`${c.name} waits weeks`) });
      await page.evaluate(() => window.scrollTo(0, 0));
    });
  await w.step(page, `${where}: Hide it, and the title is masked without a reload`, async () => {
    const opened = await page.evaluate(() => performance.timeOrigin);
    await hideName(w, page, where);
    const from = Date.now();
    await expect.poll(async () => (await allText(page)).includes(c.name), { timeout: 10_000, intervals: [50] }).toBe(false);
    w.note(`${where}: ms from the detail hidden to no line with the name`, String(Date.now() - from));
    w.ok(`${where}: "Hide it" masks the title without a reload`, (await title(page)) === `${masked(c)} waits weeks for a refund` && (await page.evaluate(() => performance.timeOrigin)) === opened, await lines(page));
    w.ok(`${where}: "Hide it" masks what happens without a reload`, (await lines(page)).includes(`${masked(c)} fills the same form twice`), await lines(page));
    await page.evaluate(() => window.scrollTo(0, 0));
    await w.shot(page, `${where}-hidden-again`, { full: true });
    if (where === "check") {
      await listFollows(w, page, form, "Hide it", { row: "Title", says: new RegExp(`^Title: ${masked(c)} waits weeks`) });
      w.ok('after "Hide it" the name is nowhere on the page, the list included', !(await allText(page)).includes(c.name));
    }
  });
  if (where === "check")
    await w.step(page, "check: my fix after Hide it", async () => {
      await toPart(page, form, "Your fix");
      await changeFix(page).click();
      const how = page.getByRole("dialog", { name: "Your fix" }).getByRole("textbox", { name: /How would you solve it/ });
      w.ok("check: my fix is masked too", (await how.inputValue()).includes(masked(c)), await how.inputValue());
      await w.shot(page, "check-my-fix-hidden-again");
      await page.getByRole("dialog", { name: "Your fix" }).getByRole("button", { name: "Cancel" }).click();
      await toPart(page, form, "Your words");
    });
  await w.step(page, `${where}: the same after a reload`, async () => {
    await page.reload();
    await expect(page.locator(".ck-title").first()).toBeVisible();
    await toPart(page, form, "Your words").catch(() => undefined);
    w.ok(`${where}: after a reload the title is still masked`, (await title(page)) === `${masked(c)} waits weeks for a refund`, await lines(page));
    w.ok(`${where}: after a reload no line has the name`, !(await allText(page)).includes(c.name));
  });
}

async function sortAndSend(w: Walk, page: Page, form: Form): Promise<string> {
  await toPart(page, form, "Sorting");
  const group = page.getByRole("group", { name: "Who it affects" });
  if (!(await group.locator('button[aria-pressed="true"]').count())) await group.getByRole("button", { name: "Investors" }).click();
  for (const [name, pick] of [
    ["What kind it is", "A problem to fix"],
    ["Area", "Operations"],
  ] as const) {
    const radios = page.getByRole("radiogroup", { name });
    if (!(await radios.getByRole("radio", { checked: true }).count())) await radios.getByRole("radio", { name: pick, exact: true }).click();
  }
  const brings = page.getByRole("group", { name: "What it would bring" });
  if (!(await brings.locator('button[aria-pressed="true"]').count())) await brings.getByRole("button").first().click();
  await page.waitForTimeout(600);
  await w.shot(page, "sorting", { full: form === "desk" });
  await page.getByRole("button", { name: form === "phone" ? "Yes, that’s right" : "Confirm sorting" }).click();
  await page.waitForTimeout(1_200);
  await listFollows(w, page, form, "the sorting is confirmed", { row: "Sorting", says: /^Sorting: (?!Not confirmed yet).+ \[ok\]$/ });
  // The rest of the list, on a phone: who would help, a link, and a file whose check ends by itself (BLD-C280).
  if (form === "phone")
    await w.step(page, "the rest of the list follows", async () => {
      await page.getByRole("button", { name: "Someone from tech", exact: true }).click();
      await listFollows(w, page, form, "a helper is picked", { row: "Who would help", says: /^Who would help: .*tech/i });
      await page.getByRole("textbox", { name: /Paste a link, or attach files/ }).fill("https://status.kfintech.example/refunds");
      await page.getByRole("button", { name: "Add a link" }).click();
      await listFollows(w, page, form, "a link is added", { row: "Proof", says: /^Proof: 1 link \[ok\]$/ });
      const chooser = page.waitForEvent("filechooser");
      await page.getByRole("button", { name: "Attach files" }).click();
      await page.getByRole("button", { name: "browse", exact: true }).click();
      await (await chooser).setFiles({ name: "refund-steps.pdf", mimeType: "application/pdf", buffer: pdfWith("The four steps of a refund, as the branch does them.") });
      await listFollows(w, page, form, "the file is checked", { row: "Proof", says: /^Proof: .*1 file.* \[ok\]$/ }, 90_000);
      await page.waitForTimeout(500);
    });
  await toPart(page, form, "Send it");
  const submit = page.getByRole("button", { name: /^Submit\b/ });
  await submit.scrollIntoViewIfNeeded();
  await w.shot(page, "ready-to-send", { full: true });
  await submit.click();
  await page.waitForURL(REF, { timeout: 30_000 });
  return new URL(page.url()).pathname;
}

/** After sending: the sharer's own page, the edit page, another employee, then the review desk (which ends the editing). */
async function afterSending(w: Walk, browser: Browser, page: Page, form: Form, c: Customer, idea: string) {
  await w.step(page, "the sharer's own idea page", async () => {
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForTimeout(1_000);
    w.note("the sharer's idea page", await page.locator("main").first().innerText());
    await w.shot(page, "sent-the-sharer", { full: true });
  });
  const other = await context(browser, form);
  const desk = await context(browser, form);
  try {
    const them = await other.newPage();
    const q = person();
    await signIn(them, q.id, { ...q.claims, name: "Journey Colleague" });
    await w.step(page, "the edit page", async () => {
      await page.goto(`${idea}/edit`);
      await expect(page.getByRole("heading", { level: 1, name: "Edit your problem" })).toBeVisible();
      w.ok("edit: the page opens with the title masked", (await title(page)).includes(masked(c)), await lines(page));
      await w.shot(page, "edit-opens", { full: true });
      await showChangeHide(w, page, form, c, "edit", { page: them, idea });
    });
    await w.step(them, "another employee", async () => {
      await them.goto(idea);
      await expect(them.getByRole("heading", { level: 1 })).toBeVisible();
      await them.waitForTimeout(1_000);
      await nothingOf(w, them, c, "another employee");
      w.note("another employee's page", await them.locator("main").first().innerText());
      await w.shot(them, "another-employee", { full: true });
    });
    const lavanya = await desk.newPage();
    await w.step(lavanya, "the review desk", async () => {
      await signIn(lavanya, "SYN-10003");
      await expect(async () => {
        await lavanya.goto(idea.replace("/ideas/", "/desk/ideas/"));
        await expect(lavanya.getByRole("heading", { level: 1 })).toContainText("waits weeks", { timeout: 4_000 });
      }).toPass({ timeout: 150_000 });
      await lavanya.waitForTimeout(1_500);
      await lavanya.locator('button[aria-controls="ri-own-words"]').click();
      await expect(lavanya.locator(".ri-words").first()).toBeVisible();
      w.note("the sharer's own words as the desk reads them", await lavanya.locator(".ri-words").first().innerText());
      await nothingOf(w, lavanya, c, "the review desk");
      w.note("the review desk's page", await lavanya.locator("main").first().innerText());
      await w.shot(lavanya, "the-review-desk", { full: true });
      await lavanya.goto(`${idea}/conversation`);
      await lavanya.waitForTimeout(1_500);
      for (const raw of raws(c)) w.ok(`the desk's conversation has no "${raw}"`, !(await lavanya.content()).includes(raw));
      await w.shot(lavanya, "the-desk-s-conversation");
    });
  } finally {
    await other.close();
    await desk.close();
  }
}

/** Step 4: the words being typed stay when the window changes, the page is zoomed to 200% and a phone is turned. */
async function typingStays(w: Walk, page: Page, form: Form) {
  const words = "Staff at the branch note each call in a";
  const turns =
    form === "phone"
      ? ([["turned", { width: 780, height: 360 }], ["turned-back", SIZE.phone]] as const)
      : ([
          ["narrow-600", { width: 600, height: 900 }],
          ["wide-again", SIZE.desk],
          ["zoom-200", { width: 720, height: 450 }],
          ["zoom-100-again", SIZE.desk],
        ] as const);
  await addBox(page).fill(words);
  for (const [what, size] of turns) {
    await resizeTo(page, size);
    await page.waitForTimeout(400);
    w.ok(`typing, ${what}: the words stay`, (await addBox(page).inputValue()) === words);
    w.ok(`typing, ${what}: the cursor is still in the box`, await addBox(page).evaluate((el) => el === document.activeElement));
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    w.ok(`typing, ${what}: the page doesn't go sideways`, over <= 0, String(over));
    await w.shot(page, `typing-${what}`);
  }
  await addBox(page).fill("");
}

/** On a phone the typing box stands over the messages until the person scrolls: the page's foot too, then back to the top. */
async function talk(w: Walk, page: Page, form: Form, label: string) {
  await w.shot(page, label);
  if (form === "desk") return;
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await page.waitForTimeout(400);
  await w.shot(page, `${label}-scrolled-down`);
  await page.evaluate(() => window.scrollTo(0, 0));
}

/** The draft's sheet on a phone: opened or closed by its peek. */
async function sheet(page: Page, form: Form, open: boolean) {
  if (form === "desk") return;
  const peek = page.locator(".dpeek");
  if ((await peek.getAttribute("aria-expanded")) !== String(open)) await peek.click();
  await page.waitForTimeout(500);
}

async function start(w: Walk, page: Page, words: string) {
  await firstBox(page).fill(words);
  await expect(page.getByText(/^Saved at \d{1,2}:\d{2} (am|pm)$/).first()).toBeVisible({ timeout: 15_000 });
  w.ok("the box still has the words as typed", (await firstBox(page).inputValue()) === words);
  await w.shot(page, "typed");
  await page.getByRole("button", { name: "Start my draft" }).click();
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
}

async function sharerReads(w: Walk, page: Page, words: string, when: string) {
  const bubbles = (await page.locator(".msg.me .btx").allInnerTexts()).map(one);
  w.ok(`${when}: the sharer reads their own words as typed`, bubbles.includes(words), bubbles.join(" // "));
}

// --- Walk 7 (r9.1): Tell it's bar (BLD-C283), the recording row (BLD-C284), the earlier draft's card (BLD-C285) ---------

const ASK = "Clear this draft? You won’t be able to open it again.";
const BAR_WORDS =
  "Synthetic: the branch prints the SIP mandate form twice because the scanner rejects the first copy, every Monday morning.";

const isFocused = (l: Locator) => l.evaluate((el) => el === document.activeElement).catch(() => false);

/** No dock on the page and no room kept for one. */
const noDock = (page: Page) =>
  page.evaluate(() => ({
    docks: document.querySelectorAll(".dock").length,
    flagged: document.documentElement.hasAttribute("data-dock"),
  }));

/** Where Tell it's bar is, what the page measured for it, and where the box and the buttons are. */
const barSizes = (page: Page) =>
  page.evaluate(() => {
    const r = (el: Element | null | undefined) => {
      if (!el) return null;
      const b = el.getBoundingClientRect();
      return { top: b.top, bottom: b.bottom, left: b.left, right: b.right, width: b.width, height: b.height };
    };
    const named = (name: string) =>
      Array.from(document.querySelectorAll(".dock.cbar a, .dock.cbar button")).find(
        (b) => (b.textContent ?? "").trim() === name,
      );
    const html = document.documentElement;
    return {
      bar: r(document.querySelector(".dock.cbar")),
      win: { width: html.clientWidth, height: window.innerHeight, scroll: html.scrollWidth },
      dockH: html.style.getPropertyValue("--dock-h"),
      flagged: html.hasAttribute("data-dock"),
      clear: r(named("Clear")),
      move: r(named("Move to Review")),
      line: (document.querySelector(".dock.cbar .cbar-l")?.textContent ?? "").trim(),
      box: r(document.querySelector(".cz .cdock .prompt")),
      main: r(document.querySelector("main#main")),
      capture: Boolean(document.querySelector(".cz.capture")),
    };
  });

/** The bar on the screen's foot from the sidebar's edge to the right edge, Clear on the left, Move to Review on the right,
 * the box above it before and after the page scrolls to its end, and nothing sideways. */
async function barAt(w: Walk, page: Page, desk: boolean, where: string) {
  await expect
    .poll(
      async () => {
        const m = await barSizes(page);
        return Boolean(m.bar) && m.flagged && m.dockH === `${Math.ceil(m.bar!.height)}px`;
      },
      { timeout: 15_000 },
    )
    .toBe(true);
  for (const when of ["", " at the page's end"]) {
    if (when) {
      await page.mouse.wheel(0, 4_000);
      await page.waitForTimeout(400);
    }
    const m = await barSizes(page);
    const b = m.bar!;
    const seen = JSON.stringify(m);
    w.ok(`${where}${when}: the bar on the screen's foot`, Math.abs(b.bottom - m.win.height) <= 1, seen);
    w.ok(
      `${where}${when}: the bar from the sidebar's edge to the right edge`,
      Math.abs(b.right - m.win.width) <= 1 && !!m.main && Math.abs(b.left - m.main.left) <= 1,
      seen,
    );
    w.ok(
      `${where}${when}: Clear on the left, Move to Review on the right`,
      !!m.clear && !!m.move && m.clear.right < m.move.left && m.move.right > b.left + b.width / 2,
      seen,
    );
    w.ok(`${where}${when}: Clear's target is 44px tall`, !!m.clear && m.clear.height >= 44, seen);
    w.ok(`${where}${when}: the box ends above the bar`, !!m.box && m.box.bottom <= b.top + 1, seen);
    w.ok(`${where}${when}: nothing sideways`, m.win.scroll <= m.win.width, seen);
  }
  const m = await barSizes(page);
  w.ok(
    `${where}: the readiness line ${desk ? "beside Move to Review" : "not on a phone"}`,
    desk ? m.line.length > 0 : m.line === "",
    m.line,
  );
  w.ok(
    `${where}: Move to Review only in the bar, never in the box's row or the panel`,
    (await page.locator(".cz").getByText("Move to Review", { exact: true }).count()) === 0,
  );
}

/** At the page's end the thread's last message sits above the box and the bar; a focused box sits above the bar. */
async function boxAbove(w: Walk, page: Page, where: string) {
  await page.evaluate(() => {
    window.scrollTo(0, document.documentElement.scrollHeight);
    const c = document.querySelector(".cz .convo");
    if (c) c.scrollTop = c.scrollHeight;
  });
  await page.waitForTimeout(400);
  const end = await page.evaluate(() => {
    const msgs = document.querySelectorAll(".cz .msg");
    const last = msgs[msgs.length - 1];
    return {
      last: last ? last.getBoundingClientRect().bottom : null,
      box: document.querySelector(".cz .cdock .prompt")?.getBoundingClientRect().top ?? null,
      bar: document.querySelector(".dock.cbar")?.getBoundingClientRect().top ?? null,
    };
  });
  w.ok(
    `${where}: at the end, the thread's last message sits above the box and the bar`,
    end.last !== null && end.box !== null && end.bar !== null && end.last <= end.box + 1 && end.last <= end.bar + 1,
    JSON.stringify(end),
  );
  await addBox(page).focus();
  await page.waitForTimeout(500);
  const t = await addBox(page).boundingBox();
  const bar = (await barSizes(page)).bar;
  w.ok(
    `${where}: the focused box sits above the bar`,
    !!t && !!bar && t.y + t.height <= bar.top + 1,
    JSON.stringify({ box: t, bar }),
  );
}

/** Clear asks in place with Keep it focused; Escape keeps the draft and gives Clear the focus back; Clear goes Home and
 * the draft is not offered again. By keyboard, as a person without a mouse would. */
async function clearFlow(w: Walk, page: Page) {
  const bar = page.locator(".dock.cbar");
  const clear = bar.getByRole("button", { name: "Clear", exact: true });
  const ask = bar.getByRole("group", { name: ASK });
  await clear.focus();
  await page.keyboard.press("Enter");
  await expect(ask).toBeVisible();
  w.ok("the question opens with Keep it focused", await isFocused(ask.getByRole("button", { name: "Keep it" })), await ask.innerText());
  await w.shot(page, "clear-asks");
  await page.keyboard.press("Escape");
  await expect(ask).toHaveCount(0);
  w.ok("Escape keeps the draft and Clear has the focus again", await isFocused(clear));
  await w.shot(page, "kept");
  await page.keyboard.press("Enter");
  await expect(ask).toBeVisible();
  await ask.getByRole("button", { name: "Clear", exact: true }).click();
  await page.waitForURL((u) => u.pathname === "/" || u.pathname === "/home", { timeout: 20_000 });
  await page.waitForTimeout(800);
  const gone = await noDock(page);
  w.ok("Home has no bar and keeps no room for one", gone.docks === 0 && !gone.flagged, JSON.stringify(gone));
  w.note(
    "where the focus is on Home after Clear",
    await page.evaluate(() => {
      const a = document.activeElement;
      return `${a?.tagName ?? "none"} ${(a?.getAttribute("aria-label") ?? a?.textContent ?? "").trim().slice(0, 60)}`;
    }),
  );
  await w.shot(page, "home-after-clear");
  await page.goto("/share");
  await expect(firstBox(page)).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(2_000);
  w.ok(
    "the cleared draft is not offered again",
    (await page.getByRole("region", { name: "Your earlier draft" }).count()) === 0,
  );
  await w.shot(page, "share-after-clear");
}

/** BLD-C285: the earlier draft's card under the box, after it in the DOM, on its edges, saying "start a new one above";
 * at a desk's 1440 and 1100 (Capture first's layout when the assistant is off) and a phone's 360 and 320. */
async function cardOnBox(w: Walk, page: Page, form: Form, assistant: "on" | "off") {
  const sizes: Array<[string, { width: number; height: number }]> =
    form === "desk"
      ? [
          ["1440", SIZE.desk],
          ["1100", { width: 1100, height: 900 }],
        ]
      : [
          ["360", SIZE.phone],
          ["320", { width: 320, height: 640 }],
        ];
  for (const [name, size] of sizes) {
    await resizeTo(page, size);
    await page.waitForTimeout(400);
    const m = await page.evaluate(() => {
      const card = document.querySelector('.cz .stage2 > .ban[aria-label="Your earlier draft"]');
      const box = document.querySelector(".cz .stage2 > .prompt");
      if (!card || !box) return null;
      const c = card.getBoundingClientRect();
      const b = box.getBoundingClientRect();
      return {
        card: { left: c.left, top: c.top, right: c.right },
        box: { left: b.left, bottom: b.bottom, right: b.right },
        after: Boolean(box.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING),
        capture: Boolean(document.querySelector(".cz.capture")),
        line: card.textContent ?? "",
        sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      };
    });
    const seen = JSON.stringify(m);
    w.ok(`${name}: the earlier draft's card comes after the box, under it`, !!m && m.after && m.card.top >= m.box.bottom, seen);
    w.ok(
      `${name}: the card's edges on the box's`,
      !!m && Math.abs(m.card.left - m.box.left) <= 1 && Math.abs(m.card.right - m.box.right) <= 1,
      seen,
    );
    w.ok(`${name}: the card says "start a new one above"`, !!m && /start a new one above\./.test(m.line), seen);
    w.ok(`${name}: nothing sideways`, !!m && !m.sideways, seen);
    if (form === "desk")
      w.ok(
        `${name}: ${assistant === "off" ? "Capture first's layout, the assistant off" : "the assistant's layout"}`,
        !!m && m.capture === (assistant === "off"),
        seen,
      );
    await w.shot(page, `card-${name}`);
  }
  await resizeTo(page, SIZE[form]);
  await page.waitForTimeout(400);
}

/** BLD-C284: while recording, Stop leads the box's row and the screen's send button keeps the right, on one line, both 44px
 * targets, the send button on, no mic and no "+"; Stop is named "Stop" (found by that exact name), its time seen. */
async function recordingRow(w: Walk, page: Page, send: string, where: string): Promise<Locator> {
  const foot = page.locator(".prompt .cfoot").first();
  const stop = foot.getByRole("button", { name: "Stop", exact: true });
  const go = foot.getByRole("button", { name: send, exact: true });
  await expect(stop).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(1_200); // the clock has counted
  const s = (await stop.boundingBox())!;
  const g = (await go.boundingBox())!;
  const seen = JSON.stringify({ stop: s, send: g, says: one(await stop.innerText()) });
  w.ok(
    `${where}: Stop leads the row and the send button keeps the right, on one line`,
    s.x + s.width < g.x && Math.abs(s.y + s.height / 2 - (g.y + g.height / 2)) <= 4,
    seen,
  );
  w.ok(`${where}: Stop and the send button are 44px targets`, s.width >= 44 && s.height >= 44 && g.width >= 44 && g.height >= 44, seen);
  w.ok(`${where}: Stop shows its time`, /^Stop, \d+:\d\d$/.test(one(await stop.innerText())), seen);
  w.ok(`${where}: the send button is on while recording`, (await go.getAttribute("aria-disabled")) !== "true", seen);
  w.ok(`${where}: no mic and no "+" while recording`, (await foot.locator(".mic2, .attach-btn").count()) === 0, seen);
  w.ok(
    `${where}: nothing sideways`,
    await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth),
  );
  return stop;
}

/** Stop by keyboard when it has the focus (by a press when it has not, after the fault is written), then the box. */
async function stopAndType(w: Walk, page: Page, stop: Locator, where: string) {
  if (await isFocused(stop)) await page.keyboard.press("Enter");
  else await stop.click();
  await expect(page.locator(".prompt .cfoot .vstop")).toHaveCount(0, { timeout: 30_000 });
  await page.waitForTimeout(600);
  const box = page.locator(".prompt textarea").first();
  w.ok(
    `${where}: after Stop the box has the focus`,
    await isFocused(box),
    await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 160) ?? "none"),
  );
  w.note(`${where}: the box after Stop`, await box.inputValue());
  await w.shot(page, `${where.toLowerCase()}-after-stop`);
  await box.press("End");
  await page.keyboard.type(" Synthetic: typed after Stop.");
  w.ok(`${where}: the box takes words after Stop`, (await box.inputValue()).endsWith("Synthetic: typed after Stop."), await box.inputValue());
}

/** Walk 7's bar, with the assistant as the walk's switch has it: S-04 has none; S-04B has it at every size; Clear. */
async function barWalk(w: Walk, browser: Browser, form: Form, assistant: "on" | "off") {
  const ctx = await context(browser, form);
  const page = await ctx.newPage();
  const p = person();
  await signIn(page, p.id, p.claims);
  const began = await w.step(page, "S-04: no Move to Review and no bar", async () => {
    await page.goto("/share?new=1");
    await expect(firstBox(page)).toBeVisible({ timeout: 15_000 });
    await firstBox(page).fill(BAR_WORDS);
    await page.waitForTimeout(1_000);
    const moves =
      (await page.getByRole("link", { name: "Move to Review" }).count()) +
      (await page.getByRole("button", { name: "Move to Review" }).count());
    w.ok("S-04 has no Move to Review, with words in the box", moves === 0);
    const s = await noDock(page);
    w.ok("S-04 has no bar and keeps no room for one", s.docks === 0 && !s.flagged, JSON.stringify(s));
    await w.shot(page, "s04-no-bar");
    await page.getByRole("button", { name: "Start my draft" }).click();
    await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
    await expect(addBox(page)).toBeVisible({ timeout: 30_000 });
  });
  if (began) {
    await w.step(page, "S-04B: the bar", async () => {
      await page.waitForTimeout(1_500);
      await barAt(w, page, form === "desk", "S-04B");
      if (form === "desk")
        w.ok(
          assistant === "off" ? "the assistant off: Capture first's layout" : "the assistant on: the panel's layout",
          (await barSizes(page)).capture === (assistant === "off"),
        );
      await w.shot(page, "bar");
      await boxAbove(w, page, "S-04B");
      await w.shot(page, "box-focused");
    });
    await w.step(page, "the bar at other sizes", async () => {
      const sizes: Array<[string, { width: number; height: number }]> =
        form === "desk"
          ? [
              ["zoom-200", { width: 720, height: 450 }],
              ["1024", { width: 1024, height: 600 }],
            ]
          : [["320", { width: 320, height: 640 }]];
      for (const [name, size] of sizes) {
        await resizeTo(page, size);
        await page.waitForTimeout(600);
        await barAt(w, page, size.width > 640, name);
        await w.shot(page, `bar-${name}`);
        await boxAbove(w, page, name);
        await w.shot(page, `box-focused-${name}`);
      }
      await resizeTo(page, SIZE[form]);
      await page.waitForTimeout(400);
    });
    await w.step(page, "Clear", async () => {
      await clearFlow(w, page);
    });
  }
  await ctx.close();
  say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
}

// --- The switch ----------------------------------------------------------------------------------------------------------

test("SWITCH OFF", async ({ browser }) => {
  say(`SWITCH ai.all was ${await setSwitch(browser, "ai.all", "off")}, now off`);
  await new Promise((r) => setTimeout(r, 11_000));
});
test("SWITCH ON", async ({ browser }) => {
  say(`SWITCH ai.all was ${await setSwitch(browser, "ai.all", "on")}, now on`);
  await new Promise((r) => setTimeout(r, 11_000));
});

// --- Walk 1: the assistant off (lane E's steps 1 to 4 and 7) ---------------------------------------------------------------

const OFF: Record<Form, Customer> = {
  desk: { name: "Sunita Verma", folio: "41255577/89", phone: "9800000012" },
  phone: { name: "Ramesh Gupta", folio: "41255578/63", phone: "9800000023" },
};
for (const form of FORMS)
  test(`OFF ${form}`, async ({ browser }) => {
    const w = new Walk("1off", form);
    const c = OFF[form];
    const story = `${c.name} with folio ${c.folio} called the branch from ${c.phone} because the redemption form came back twice. The branch had to call again.`;
    const alone = `${c.name} came back on Tuesday with the same form.`;
    const ctx = await context(browser, form);
    const page = await ctx.newPage();
    const p = person();
    await signIn(page, p.id, p.claims);
    let draft = "";
    await w.step(page, "the empty box", async () => {
      await page.goto("/share");
      await expect(firstBox(page)).toBeVisible();
      await page.waitForTimeout(1_000);
      if (form === "desk") w.ok("the assistant is off: no draft panel on a desk", (await page.locator(".cz.capture").count()) === 1);
      await w.shot(page, "empty-box");
    });
    const began = await w.step(page, "tell the story", async () => {
      await start(w, page, story);
      draft = new URL(page.url()).pathname;
      await built(page);
      await page.waitForTimeout(800);
      await sharerReads(w, page, story, "story told");
      w.note("what the page says it hid", await receipts(page));
      const r = await receipts(page);
      w.ok("the receipt has the three masked forms and none of the words", r.includes(masked(c)) && /Folio ••••/.test(r) && /Phone ••••/.test(r) && !raws(c).some((x) => r.includes(x)), r);
      await talk(w, page, form, "story-told");
    });
    if (began) {
      if (form === "phone")
        await w.step(page, "the draft's sheet", async () => {
          await sheet(page, form, true);
          await page.locator(".hidb").click();
          await page.waitForTimeout(400);
          w.note("the sheet", await page.locator(".dsheet-b").innerText());
          await w.shot(page, "sheet-with-hidden-details");
          await sheet(page, form, false);
        });
      await w.step(page, "typing while the window changes", () => typingStays(w, page, form));
      await w.step(page, "the same name alone in the next message", async () => {
        await addBox(page).fill(alone);
        await page.getByRole("button", { name: "Add to your draft" }).click();
        await expect(page.locator(".msg.me").filter({ hasText: alone })).toBeVisible();
        await built(page);
        await page.waitForTimeout(800);
        await sharerReads(w, page, alone, "second message");
        const r = await receipts(page);
        w.ok("the name typed alone is hidden from everyone else", r.split(masked(c)).length > 2, r);
        await talk(w, page, form, "name-alone");
      });
      await w.step(page, "Save and close, then come back", async () => {
        await page.getByRole("link", { name: "Save and close" }).click();
        await page.waitForURL((u) => !u.pathname.startsWith("/share"));
        await page.waitForTimeout(1_500);
        await w.shot(page, "saved-and-closed");
        const left = await noDock(page);
        w.ok("walk 7: Tell it's bar leaves with Tell it", left.docks === 0 && !left.flagged, JSON.stringify(left));
        await page.goto("/share");
        const back = page.getByRole("button", { name: form === "phone" ? "Continue it" : "Continue that draft" });
        await expect(back).toBeVisible();
        await w.shot(page, "you-have-a-draft");
        await cardOnBox(w, page, form, "off");
        await back.click();
        await page.waitForURL((u) => u.pathname === draft);
        await expect(page.locator(".msg.me").first()).toBeVisible();
        await page.waitForTimeout(800);
        await sharerReads(w, page, story, "picked up again");
        await sharerReads(w, page, alone, "picked up again");
        await talk(w, page, form, "picked-up");
      });
      const there = await w.step(page, "Move to Review", async () => {
        await expect(move(page)).toBeVisible({ timeout: 20_000 });
        await move(page).click();
        await page.waitForURL((u) => u.pathname === `${draft}/check`);
        await page.waitForTimeout(1_500);
        w.note("Check it opens with", await page.locator(".ck").innerText());
        await w.shot(page, "check-opens", { full: true });
      });
      if (!there) await page.goto(`${draft}/check`);
      await showChangeHide(w, page, form, c, "check");
      let idea = "";
      await w.step(page, "sort it and send it", async () => {
        idea = await sortAndSend(w, page, form);
      });
      if (idea) await afterSending(w, browser, page, form, c, idea);
    }
    await ctx.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });

// --- Walk 6: names from the South and the East, the assistant off (BLD-C274, train 67) -------------------------------------

const MORE_NAMES: Record<Form, [string, string]> = {
  desk: ["Kanagavel Arumugam", "Bijoy Hazarika"],
  phone: ["Thangavel Palanisamy", "Lalrinpuii Ralte"],
};
for (const form of FORMS)
  test(`OFF names ${form}`, async ({ browser }) => {
    const w = new Walk("6name", form);
    const [south, east] = MORE_NAMES[form];
    const all = [south, east, "9800000067", "9800000078"];
    const story = `${south} called from 9800000067 to ask where the nominee form is. ${east}, phone 9800000078, asked the same a day later.`;
    // "Kanagavel" is in no list of ours, so only the other name is carried into the next message (DEC-161).
    const alone = `${form === "desk" ? east : south} wrote again on Friday.`;
    const ctx = await context(browser, form);
    const page = await ctx.newPage();
    const p = person();
    await signIn(page, p.id, p.claims);
    await w.step(page, "two customers' names typed beside their phone numbers", async () => {
      await page.goto("/share?new=1");
      await start(w, page, story);
      await built(page);
      await page.waitForTimeout(800);
      await sharerReads(w, page, story, "story told");
      const r = await receipts(page);
      w.ok("both names and both phones are hidden", /^Hid 4 personal details/.test(r) && !all.some((x) => r.includes(x)), r);
      await talk(w, page, form, "two-names");
      await addBox(page).fill(alone);
      await page.getByRole("button", { name: "Add to your draft" }).click();
      await expect(page.locator(".msg.me").filter({ hasText: alone })).toBeVisible();
      await built(page);
      await page.waitForTimeout(800);
      await sharerReads(w, page, alone, "second message");
      w.ok("the name typed alone is hidden too", (await receipts(page)).includes("Hid 1 personal detail"), await receipts(page));
      await talk(w, page, form, "one-name-alone");
      if (form === "desk") {
        const unknown = `${south} sent the form on Monday.`;
        await addBox(page).fill(unknown);
        await page.getByRole("button", { name: "Add to your draft" }).click();
        await expect(page.locator(".msg.me").filter({ hasText: unknown })).toBeVisible();
        await built(page);
        await page.waitForTimeout(800);
        w.note("a name with one part in no list of ours, typed alone: known limit, it stays readable (DEC-161)", (await receipts(page)).split(" // ").slice(-2).join(" // "));
        await w.shot(page, "a-name-in-no-list-alone");
      }
      await move(page).click();
      await page.waitForURL(/\/check$/);
      await page.waitForTimeout(1_200);
      const text = await page.locator(".ck").innerText();
      w.ok("Check it has none of the raw values", !all.some((x) => text.includes(x)), text);
      await w.shot(page, "check-opens", { full: true });
    });
    await ctx.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });

// --- Walk 2: the assistant on (lane E's steps 2, 3, 5 and 6, and lane A's) ---------------------------------------------------

const ON: Record<Form, Customer> = {
  desk: { name: "Kavita Sharma", folio: "52266688/41", phone: "9800000034" },
  phone: { name: "Deepak Yadav", folio: "52266689/57", phone: "9800000045" },
};
for (const form of FORMS)
  test(`ON story ${form}`, async ({ browser }) => {
    const w = new Walk("2on", form);
    const c = ON[form];
    const story = `Folio ${c.folio} belongs to ${c.name}. The form came back twice and the branch had to call ${c.phone} again, about 10 times a week.`;
    const alone = `${c.name} came back on Tuesday with the same form.`;
    const ctx = await context(browser, form);
    const page = await ctx.newPage();
    const p = person();
    await signIn(page, p.id, p.claims);
    let draft = "";
    const began = await w.step(page, "tell the story", async () => {
      await page.goto("/share?new=1");
      await start(w, page, story);
      draft = new URL(page.url()).pathname;
      await page.waitForTimeout(250);
      w.note("just after the press", one(await page.locator(".cdock > .phint").innerText().catch(() => "")));
      await w.shot(page, "building");
      await built(page);
      await page.waitForTimeout(800);
      await sharerReads(w, page, story, "story told");
      const r = await receipts(page);
      w.ok("the receipt has the three masked forms and none of the words", r.includes(masked(c)) && /Folio ••••/.test(r) && /Phone ••••/.test(r) && !raws(c).some((x) => r.includes(x)), r);
      await talk(w, page, form, "built");
    });
    if (began) {
      const panel = page.locator(form === "phone" ? ".dsheet" : ".canvas");
      const draftTitle = async () => one(await panel.locator(".dt").innerText());
      await w.step(page, "the draft the assistant made", async () => {
        await sheet(page, form, true);
        const text = await panel.innerText();
        w.ok("the draft's title and parts have none of the raw values", !raws(c).some((x) => text.includes(x)), text);
        await w.shot(page, "the-draft");
      });
      const details = page.locator(".hidl li").filter({ hasText: masked(c) });
      await w.step(page, "Tell it: Show it with a reason", async () => {
        await page.locator(".hidb").click();
        await details.getByRole("button", { name: "Show it", exact: true }).first().click();
        await page.locator(".hask .hopt").filter({ hasText: "made up for the example" }).click();
        await page.locator(".hask").scrollIntoViewIfNeeded();
        await w.shot(page, "tell-show-it-asks-why");
        await page.locator(".hask").getByRole("button", { name: "Show it", exact: true }).click();
        await expect(page.locator(".hidl").getByText("Shown, because it's made up for the example.").first()).toBeVisible();
        await w.shot(page, "tell-shown");
      });
      await w.step(page, "Tell it: a title with the name in it", async () => {
        await panel.getByRole("button", { name: "Change the title", exact: true }).first().click();
        const box = page.getByRole("textbox", { name: "Title", exact: true });
        await box.fill(`Refunds for ${c.name} are late`);
        await page.locator(".tslot").getByRole("button", { name: "Done", exact: true }).click();
        await expect(box).toHaveCount(0);
        await page.waitForTimeout(800);
        w.ok("Tell it: while it is shown, the title has the name", (await draftTitle()) === `Refunds for ${c.name} are late`, await draftTitle());
        await w.shot(page, "tell-title-with-the-name");
      });
      await w.step(page, "Tell it: Hide it, and the title is masked without a reload", async () => {
        const opened = await page.evaluate(() => performance.timeOrigin);
        await page.locator(".hidl").getByRole("button", { name: "Hide it", exact: true }).first().click();
        await expect.poll(draftTitle, { timeout: 10_000 }).toBe(`Refunds for ${masked(c)} are late`);
        w.ok('Tell it: "Hide it" masks the title without a reload', (await page.evaluate(() => performance.timeOrigin)) === opened, await draftTitle());
        w.ok("Tell it: nothing in the draft has the name", !(await panel.innerText()).includes(c.name));
        await w.shot(page, "tell-hidden-again");
        await sheet(page, form, false);
        await sharerReads(w, page, story, "after Hide it");
      });
      await w.step(page, "the same name alone in the next message", async () => {
        await addBox(page).fill(alone);
        await page.getByRole("button", { name: "Add to your draft" }).click();
        await expect(page.locator(".msg.me").filter({ hasText: alone })).toBeVisible();
        await built(page);
        await page.waitForTimeout(800);
        await sharerReads(w, page, alone, "second message");
        w.note("what the page says it hid", await receipts(page));
        await sheet(page, form, true);
        const text = await panel.innerText();
        w.ok("the draft built again has the masked name only", !raws(c).some((x) => text.includes(x)), text);
        await w.shot(page, "name-alone");
        await sheet(page, form, false);
      });
      await w.step(page, "change a part while the draft builds", async () => {
        const detail = "The branch keeps a paper list of these calls and reads it out every Friday.";
        // The stream is held back, so the build is still on when the part is saved.
        await page.route(/\/api\/drafts\/[^/]+\/stream/, async (route) => {
          await new Promise((r) => setTimeout(r, 2_500));
          await route.continue();
        });
        await addBox(page).fill(detail);
        await sheet(page, form, true);
        await page.getByRole("button", { name: "Change How often", exact: true }).first().click();
        const box = page.getByRole("textbox", { name: "How often", exact: true });
        await box.fill("Twelve times a week at one branch");
        for (const [what, size] of [["changed", form === "phone" ? { width: 780, height: 360 } : { width: 600, height: 900 }], ["back", SIZE[form]]] as const) {
          await resizeTo(page, size);
          await page.waitForTimeout(500);
          w.ok(`the half-typed part stays, window ${what}`, (await box.inputValue()) === "Twelve times a week at one branch");
          w.ok(`the cursor is still in it, window ${what}`, await box.evaluate((el) => el === document.activeElement));
          await w.shot(page, `part-half-typed-window-${what}`);
        }
        await sheet(page, form, false);
        w.ok("the message being typed is still in the box", (await addBox(page).inputValue()) === detail);
        await page.getByRole("button", { name: "Add to your draft" }).click();
        await expect(page.locator(".cdock > .phint")).toHaveText("Working through your words. You can already add more.");
        await sheet(page, form, true);
        w.ok("the part being changed keeps its words while the draft builds", (await box.inputValue()) === "Twelve times a week at one branch");
        await w.shot(page, "changing-a-part-while-it-builds");
        await box.press("Enter");
        await expect(box).toHaveCount(0);
        await w.shot(page, "part-changed-while-it-builds");
        await built(page);
        await page.waitForTimeout(800);
        await page.unroute(/\/api\/drafts\/[^/]+\/stream/);
        const often = one(await panel.locator(".row").filter({ hasText: "How often" }).innerText());
        w.ok("the part keeps what the person wrote", often.includes("Twelve times a week at one branch"), often);
        await w.shot(page, "built-after-the-change");
        await sheet(page, form, false);
        await sharerReads(w, page, detail, "added while a part was open");
      });
      await w.step(page, "a message while the reply is late, then Move to Review", async () => {
        await sheet(page, form, false);
        const first = "We tried a shared sheet last year and nobody kept it up.";
        const typing = "The regional office asks for the same list by email";
        await page.route(/\/api\/drafts\/[^/]+\/messages$/, async (route) => {
          if (route.request().method() === "POST") await new Promise((r) => setTimeout(r, 4_000));
          await route.continue();
        });
        await addBox(page).fill(first);
        await page.getByRole("button", { name: "Add to your draft" }).click();
        await addBox(page).fill(typing);
        await page.waitForTimeout(500);
        w.note("while the reply is late", await page.locator(".cdock").innerText());
        await w.shot(page, "reply-is-late");
        await expect(page.locator(".msg.me:not(.queued)").filter({ hasText: first })).toBeVisible({ timeout: 20_000 });
        await page.unroute(/\/api\/drafts\/[^/]+\/messages$/);
        await built(page);
        await expect(move(page)).toBeVisible({ timeout: 15_000 });
        w.ok('"Move to Review" is on again', true);
        w.ok("what was being typed is still in the box", (await addBox(page).inputValue()) === typing);
        await sharerReads(w, page, first, "after the late reply");
        await talk(w, page, form, "reply-came");
        await page.getByRole("button", { name: "Add to your draft" }).click();
        await expect(page.locator(".msg.me").filter({ hasText: typing })).toBeVisible();
        await built(page);
      });
      await w.step(page, "Save and close, then come back", async () => {
        await page.getByRole("link", { name: "Save and close" }).click();
        await page.waitForURL((u) => !u.pathname.startsWith("/share"));
        await page.waitForTimeout(1_500);
        await w.shot(page, "saved-and-closed");
        const left = await noDock(page);
        w.ok("walk 7: Tell it's bar leaves with Tell it", left.docks === 0 && !left.flagged, JSON.stringify(left));
        await page.goto("/share");
        const back = page.getByRole("button", { name: form === "phone" ? "Continue it" : "Continue that draft" });
        await expect(back).toBeVisible();
        const offer = await page.locator(".ban").innerText();
        w.ok("the offer names the draft by its masked title", offer.includes(masked(c)) && !offer.includes(c.name), offer);
        await w.shot(page, "you-have-a-draft");
        await cardOnBox(w, page, form, "on");
        await back.click();
        await page.waitForURL((u) => u.pathname === draft);
        await expect(page.locator(".msg.me").first()).toBeVisible();
        await page.waitForTimeout(800);
        await sharerReads(w, page, story, "picked up again");
        await talk(w, page, form, "picked-up");
      });
      const there = await w.step(page, "Move to Review", async () => {
        await expect(move(page)).toBeVisible({ timeout: 20_000 });
        await move(page).click();
        await page.waitForURL((u) => u.pathname === `${draft}/check`);
        await page.waitForTimeout(1_500);
        const text = await page.locator(".ck").innerText();
        w.ok("Check it opens with nothing of the customer readable", !raws(c).some((x) => text.includes(x)), text);
        await w.shot(page, "check-opens", { full: true });
      });
      if (!there) await page.goto(`${draft}/check`);
      await showChangeHide(w, page, form, c, "check");
      let idea = "";
      await w.step(page, "sort it and send it", async () => {
        idea = await sortAndSend(w, page, form);
      });
      if (idea) await afterSending(w, browser, page, form, c, idea);
    }
    await ctx.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });

// --- Walk 3: the same draft in two browsers, "Continue that draft" (lane C's walk 1, BLD-C260) --------------------------------

const TWO: Record<Form, [string, string, string]> = {
  desk: [
    "Distributors ring the help desk to ask which of their empanelment papers are still missing.",
    "The list sits in a mailbox that three people share.",
    "Around thirty calls a week come to the Indore branch, and each one takes eight minutes to answer.",
  ],
  phone: [
    "Walk-in investors ask the counter whether their bank change has gone through yet.",
    "The counter has no screen that shows it.",
    "Around fifteen people ask each day in the Nagpur branch, and each answer takes six minutes to find.",
  ],
};
for (const form of FORMS)
  test(`ON two browsers ${form}`, async ({ browser }) => {
    const w = new Walk("3two", form);
    const [first, held, theirs] = TWO[form];
    const ctxA = await context(browser, form);
    const ctxB = await context(browser, "desk");
    const a = await ctxA.newPage();
    const b = await ctxB.newPage();
    const p = person();
    await signIn(a, p.id, p.claims);
    await signIn(b, p.id, p.claims);
    await w.step(a, "two browsers, one draft", async () => {
      await a.goto("/share?new=1");
      await start(w, a, first);
      await built(a);
      await b.goto(new URL(a.url()).pathname);
      await expect(b.locator(".msg.me").filter({ hasText: first })).toBeVisible();
      await b.waitForTimeout(1_000);
      await addBox(a).fill(held);
      await a.getByRole("button", { name: "Add to your draft" }).click();
      await expect(a.getByText(/^This draft is open on your laptop\. Carry on here\?$/)).toBeVisible();
      w.ok("the words go back in the box", (await addBox(a).inputValue()) === held);
      await w.shot(a, "open-on-your-laptop");
      const card = a.locator(".ban").filter({ hasText: "Carry on here?" });
      const [cb, bb, tb] = [await card.boundingBox(), await card.getByRole("button").boundingBox(), await card.locator(".bt").boundingBox()];
      const sizes = JSON.stringify({ card: cb, button: bb, words: tb }, (_, v) => (typeof v === "number" ? Math.round(v) : v));
      w.ok('the button "Continue that draft" is on one line', !!bb && bb.height <= 52 && bb.width >= 120, sizes);
      w.ok("the button is inside its card", !!cb && !!bb && bb.x >= cb.x && bb.x + bb.width <= cb.x + cb.width && bb.y + bb.height <= cb.y + cb.height, sizes);
      w.ok("the button is under the words, from the same edge", !!bb && !!tb && bb.y >= tb.y + tb.height - 1 && Math.abs(bb.x - tb.x) <= 1, sizes);
      await addBox(b).fill(theirs);
      await b.getByRole("button", { name: "Add to your draft" }).click();
      await expect(b.locator(".msg.me:not(.queued)").filter({ hasText: theirs })).toBeVisible();
      await w.shot(b, "the-other-browser");
      await a.getByRole("button", { name: "Continue that draft" }).click();
      await expect(a.locator(".msg.me").filter({ hasText: theirs })).toBeVisible();
      const line = one(await a.locator(".cdock > .phint").innerText().catch(() => ""));
      const on = await move(a).count();
      w.note(on ? "the build was over before A carried on: this try proves nothing" : "A carried on while the draft was building", line);
      await w.shot(a, "carried-on-while-it-builds");
      await built(a);
      await expect(move(a)).toBeVisible({ timeout: 20_000 });
      w.ok('"Move to Review" turns on by itself when the build ends', true);
      w.ok("the words held back are still in the box", (await addBox(a).inputValue()) === held);
      await w.shot(a, "build-over");
      await a.getByRole("button", { name: "Add to your draft" }).click();
      await expect(a.locator(".msg.me").filter({ hasText: held })).toBeVisible();
      await built(a);
      await a.waitForTimeout(800);
      for (const words of [first, theirs, held]) await sharerReads(w, a, words, "all three messages");
      await talk(w, a, form, "all-three-messages");
      await expect(move(a)).toBeVisible({ timeout: 20_000 });
      await move(a).click();
      await a.waitForURL(/\/check$/);
      await a.waitForTimeout(1_200);
      w.note("Check it", await lines(a));
      await w.shot(a, "check-opens");
    });
    await w.shot(b, "the-other-browser-at-the-end");
    await ctxA.close();
    await ctxB.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });

// --- Walk 4: the three questions (flag S1), answered while a reply is late ------------------------------------------------------

for (const form of FORMS)
  test(`ON questions ${form}`, async ({ browser }, info) => {
    const w = new Walk("4ask", form);
    const ctx = await context(browser, form);
    const page = await ctx.newPage();
    await personWithFlag(page, "s1", info);
    await w.step(page, "answer a question while a reply is late", async () => {
      await page.goto("/share?new=1");
      await start(w, page, `Nominee forms are sent back when one box is left empty, and the investor hears of it a week later (${form}).`);
      await page.waitForTimeout(1_500);
      await sheet(page, form, true);
      const ask = (name: string) => page.getByRole("group", { name });
      await expect(ask("How often does it happen, roughly?")).toBeVisible({ timeout: 20_000 });
      await w.shot(page, "question-1");
      const answer = "About twenty times a week";
      const box = ask("How often does it happen, roughly?").getByRole("textbox");
      await box.fill(answer);
      await page.route(/\/api\/drafts\/[^/]+\/(messages|interview)/, async (route) => {
        if (route.request().method() !== "GET") await new Promise((r) => setTimeout(r, 4_000));
        await route.continue();
      });
      await ask("How often does it happen, roughly?").getByRole("button", { name: "Next question" }).click();
      await page.waitForTimeout(800);
      await w.shot(page, "answer-on-its-way");
      await expect(ask("Who feels it most?")).toBeVisible({ timeout: 30_000 });
      await page.unroute(/\/api\/drafts\/[^/]+\/(messages|interview)/);
      await w.shot(page, "question-2");
      await ask("Who feels it most?").getByRole("textbox").fill("Investors, and the staff at the counter");
      await ask("Who feels it most?").getByRole("button", { name: "Next question" }).click();
      await expect(ask("Any rough size?")).toBeVisible({ timeout: 30_000 });
      await ask("Any rough size?").getByRole("button", { name: "Skip this one" }).click();
      await expect(page.getByRole("group", { name: "Any rough size?" })).toHaveCount(0);
      await built(page);
      await page.waitForTimeout(800);
      const text = await page.locator(form === "phone" ? ".dsheet" : ".canvas").innerText();
      w.note("the draft after the questions", text);
      await w.shot(page, "the-draft");
      await sheet(page, form, false);
      await sharerReads(w, page, answer, "the answer");
      await expect(move(page)).toBeVisible({ timeout: 20_000 });
      w.ok('"Move to Review" is on after the questions', true);
      await w.shot(page, "move-is-on");
      await move(page).click();
      await page.waitForURL(/\/check$/);
      await page.waitForTimeout(1_200);
      await w.shot(page, "check-opens");
    });
    await ctx.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });

// --- Walk 5: "Team up" from the draft -------------------------------------------------------------------------------------------

for (const form of FORMS)
  test(`ON team up ${form}`, async ({ browser }) => {
    const w = new Walk("5team", form);
    const ctx = await context(browser, form);
    const page = await ctx.newPage();
    const p = person();
    await signIn(page, p.id, p.claims);
    await w.step(page, "team up from the draft", async () => {
      await page.goto("/share?new=1");
      await start(
        w,
        page,
        `Investors get no reason when a SIP debit fails. A failed SIP debit reaches the investor without a reason, and the branch looks it up by hand for every call${form === "phone" ? " it takes" : ""}.`,
      );
      await built(page);
      await page.waitForTimeout(1_000);
      await sheet(page, form, true);
      const similar = page.getByRole("button", { name: /^\d+ similar ideas? Colleagues raised something close$/ });
      await expect(similar).toBeVisible({ timeout: 20_000 });
      await similar.click();
      await similar.scrollIntoViewIfNeeded();
      await page.waitForTimeout(400);
      w.note("the similar ideas", await page.locator(".siml").innerText());
      await w.shot(page, "similar-ideas");
      await page.locator(".siml li").first().getByRole("button", { name: /^Preview/ }).click();
      const preview = page.getByRole("dialog");
      await expect(preview).toBeVisible();
      await page.waitForTimeout(600);
      await w.shot(page, "preview");
      await preview.getByRole("button", { name: /^Team up/ }).click();
      const teamUp = page.getByRole("dialog", { name: /^Team up with / });
      await expect(teamUp).toBeVisible();
      await page.waitForTimeout(1_000);
      await w.shot(page, "team-up-sheet");
      const note = "I see the same failed SIP calls at the Indore branch and can share how many we take each day.";
      const box = teamUp.getByRole("textbox").first();
      await box.fill(note);
      const turned = form === "phone" ? { width: 780, height: 360 } : { width: 720, height: 450 };
      await resizeTo(page, turned);
      await page.waitForTimeout(500);
      w.ok("the note stays when the page changes", (await page.getByRole("dialog", { name: /^Team up with / }).getByRole("textbox").first().inputValue()) === note);
      await w.shot(page, "team-up-sheet-turned");
      await resizeTo(page, SIZE[form]);
      await page.waitForTimeout(500);
      await page.getByRole("button", { name: /^Send to / }).click();
      await page.waitForTimeout(1_500);
      w.note("after Send", await page.getByRole("dialog").first().innerText().catch(() => "no sheet"));
      await w.shot(page, "team-up-sent");
      await page.getByRole("button", { name: "Done", exact: true }).filter({ visible: true }).last().click();
      await page.waitForTimeout(800);
      await w.shot(page, "back-on-the-draft");
      await sheet(page, form, false);
      await expect(move(page)).toBeVisible();
      w.ok('"Move to Review" is still on after the team-up', true);
    });
    await ctx.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });

// --- Walk 7 (r9.1): the bar with the assistant off and on, and the recording row -------------------------------------------

for (const form of FORMS)
  test(`OFF bar ${form}`, async ({ browser }) => {
    await barWalk(new Walk("7bar-off", form), browser, form, "off");
  });

for (const form of FORMS)
  test(`ON bar ${form}`, async ({ browser }) => {
    await barWalk(new Walk("7bar-on", form), browser, form, "on");
  });

for (const form of FORMS)
  test(`ON voice ${form}`, async ({ browser }) => {
    const w = new Walk("7voice", form);
    // Chromium's fake microphone (walk.config.ts), granted for this person's browser only
    const ctx = await context(browser, form, { permissions: ["microphone"] });
    const page = await ctx.newPage();
    const p = person();
    await signIn(page, p.id, p.claims);
    const recorded = await w.step(page, "Home: speaking", async () => {
      await page.goto("/");
      await page.getByRole("button", { name: "Tap to start speaking", exact: true }).click();
      const stop = await recordingRow(w, page, "Continue to Share a problem", "Home");
      w.ok("Home: Stop has the focus once recording starts", await isFocused(stop));
      await w.shot(page, "home-recording");
      if (form === "phone") {
        await resizeTo(page, { width: 320, height: 640 });
        await page.waitForTimeout(500);
        await recordingRow(w, page, "Continue to Share a problem", "Home at 320");
        await w.shot(page, "home-recording-320");
        await resizeTo(page, SIZE.phone);
        await page.waitForTimeout(500);
      }
    });
    if (recorded)
      await w.step(page, "Home: Stop, and the words wait in the box", async () => {
        const stop = page.locator(".prompt .cfoot").first().getByRole("button", { name: "Stop", exact: true });
        await stopAndType(w, page, stop, "Home");
        w.ok("Home: Stop sends nothing", new URL(page.url()).pathname === "/", page.url());
        await w.shot(page, "home-typed-after-stop");
      });
    if (form === "desk")
      await w.step(page, "S-04: speaking", async () => {
        await page.goto("/share?new=1");
        await page.getByRole("button", { name: "Tap to start speaking", exact: true }).click();
        const stop = await recordingRow(w, page, "Start my draft", "S-04");
        w.ok("S-04: Stop has the focus once recording starts", await isFocused(stop));
        await w.shot(page, "s04-recording");
        await stopAndType(w, page, stop, "S-04");
        w.note("S-04: where the page is after Stop", page.url());
        await w.shot(page, "s04-typed-after-stop");
      });
    await ctx.close();
    say(`END   ${w.id} pictures=${w.n} faults=${w.faults}`);
  });
