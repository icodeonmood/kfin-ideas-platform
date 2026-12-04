import { expect, test, type Page } from "@playwright/test";

import { expectNoSeriousAxeIssues } from "./helpers";
import { events, personWithFlag, removeFlagRows, sql } from "./variants-lib";

/**
 * BLD-D046 (throwaway, never lands): why variants.spec.ts:40 sometimes shows question 2 with no answer in the
 * conversation. The same steps as that test up to its line 119, with the page's own order of events written down:
 * each call to /api/drafts and its reply, each stream event, where the question card is and whether its box holds the
 * words, and whether the answer is in the conversation. No product file is changed. Synthetic words only; IDs are cut
 * to 8 characters.
 */
const WORDS =
  "Synthetic: the redemption SMS only gives a code, so investors call the branch to ask what it means.";
const ANSWER = "About 20 times a week at one branch";
const QUESTION = "How often does it happen, roughly?";

/** plain: as variants.spec.ts. slow: the page's processor slowed 6 times from the axe check on. settled: slow, and
 * after the axe check the test waits until the page has its width back and has drawn two frames. */
const ARMS = [
  { name: "plain", rate: 1, settle: false },
  { name: "slow", rate: 6, settle: false },
  { name: "settled", rate: 6, settle: true },
] as const;

function watch(answer: string) {
  const say = (what: string, more: Record<string, unknown> = {}) =>
    console.debug(
      "S1LOG " + JSON.stringify({ t: Math.round(performance.timeOrigin + performance.now()), what, ...more }),
    );
  const short = (s: string) => s.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, (u) => u.slice(0, 8));

  // The calls to /api/drafts and their replies.
  type Body = { draft?: Body; messages?: { text: string }[]; run?: { id: string; state: string } | null } & Record<
    string,
    unknown
  >;
  const draftOf = (b: Body | null) => {
    const d = b?.draft ?? (Array.isArray(b?.messages) ? b : null);
    if (!d) return null;
    return {
      messages: d.messages?.length ?? 0,
      answer: (d.messages ?? []).some((m) => m.text === answer),
      run: d.run ? `${d.run.id.slice(0, 8)} ${d.run.state}` : null,
    };
  };
  let calls = 0;
  const real = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (!url.includes("/api/drafts")) return real(input, init);
    const call = ++calls;
    let action: string | null = null;
    try {
      const b = JSON.parse(String(init?.body ?? "null")) as { action?: string; question?: string } | null;
      action = b?.action ? `${b.action}${b.question ? ` ${b.question}` : ""}` : null;
    } catch {
      // not JSON
    }
    say("ask", { call, method: init?.method ?? "GET", path: short(url), action });
    const res = await real(input, init);
    void res
      .clone()
      .json()
      .then(
        (b: Body) => say("reply", { call, status: res.status, run_id: short(String(b?.run_id ?? "")), draft: draftOf(b) }),
        () => say("reply", { call, status: res.status }),
      );
    return res;
  };

  // The stream's events.
  const RealSource = window.EventSource;
  window.EventSource = class extends RealSource {
    constructor(url: string | URL, init?: EventSourceInit) {
      super(url, init);
      const run = String(url).split("run=")[1]?.slice(0, 8) ?? null;
      say("stream open", { run });
      for (const name of ["run", "hidden", "part", "receipt", "done", "end", "error"])
        this.addEventListener(name, (e) => {
          let key: unknown = null;
          try {
            key = (JSON.parse(String((e as MessageEvent).data)) as { key?: unknown }).key ?? null;
          } catch {
            // no data
          }
          say(`stream ${name}`, { run, key });
        });
    }
  };

  // The width, as the screen's own phone check sees it.
  const mq = window.matchMedia("(max-width: 640px)");
  mq.addEventListener("change", () => say("width", { phone: mq.matches, inner: window.innerWidth }));

  // The question card's box: which element, where, and whether it holds words; and the answer in the conversation.
  const ids = new WeakMap<Element, number>();
  let next = 0;
  const num = (el: Element) => {
    if (!ids.has(el)) ids.set(el, ++next);
    return ids.get(el);
  };
  const boxes = () =>
    [...document.querySelectorAll<HTMLInputElement>(".iv input")].map(
      (el) => `box ${num(el)} in ${el.closest(".thread") ? "conversation" : "sheet"}, ${el.value ? "words" : "empty"}`,
    );
  let last = "";
  const look = () => {
    const now = {
      question: document.querySelector(".iv .ivq")?.textContent ?? null,
      boxes: boxes(),
      answer: [...document.querySelectorAll(".thread .btx")].some((el) => el.textContent?.trim() === answer),
    };
    const text = JSON.stringify(now);
    if (text === last) return;
    last = text;
    say("screen", now);
  };
  new MutationObserver(look).observe(document, { childList: true, subtree: true, characterData: true });
  document.addEventListener(
    "input",
    (e) => {
      const el = e.target as Element;
      if (el.matches?.(".iv input")) say("typed", { boxes: boxes() });
    },
    true,
  );
  document.addEventListener(
    "click",
    (e) => {
      const b = (e.target as Element).closest?.(".iv button");
      if (b) say("press", { button: b.textContent, boxes: boxes() });
    },
    true,
  );
}

type Line = { t: number; what: string; action?: string | null; answer?: boolean; boxes?: string[] } & Record<string, unknown>;

/** Every line the page wrote, kept on this side so a reload cannot lose it. */
function keep(page: Page): Line[] {
  const lines: Line[] = [];
  page.on("console", (m) => {
    if (m.text().startsWith("S1LOG ")) lines.push(JSON.parse(m.text().slice(6)) as Line);
  });
  return lines;
}

async function toQuestionOne(page: Page) {
  await page.goto("/share?new=1");
  const box = page.getByRole("textbox", { name: /^(Describe the problem|For example: )/ });
  await box.fill(WORDS);
  await expect(page.getByText("Enter starts your draft. Shift and Enter for a new line.")).toBeVisible();
  await box.press("Enter");
  await page.waitForURL(/\/share\/[0-9a-f-]{36}$/);
  const card = page.getByRole("group", { name: QUESTION });
  await expect(card).toBeVisible();
  return card;
}

test.describe("S1DIAG", () => {
  let userId: string | null = null;
  test.afterEach(async () => {
    await removeFlagRows(userId);
    userId = null;
  });

  for (const arm of ARMS)
    test(`S1DIAG ${arm.name}`, async ({ page }, info) => {
      test.setTimeout(120_000);
      userId = await personWithFlag(page, "s1", info);
      const lines = keep(page);
      await page.addInitScript(watch, ANSWER);
      const card = await toQuestionOne(page);
      const draftId = new URL(page.url()).pathname.split("/").pop()!;
      const cdp = await page.context().newCDPSession(page);
      if (arm.rate > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: arm.rate });
      await expectNoSeriousAxeIssues(page);
      if (arm.settle) {
        const width = page.viewportSize()!.width;
        await page.evaluate(
          (want) =>
            new Promise<void>((done) => {
              const frame = () => {
                if (window.innerWidth !== want) requestAnimationFrame(frame);
                else requestAnimationFrame(() => requestAnimationFrame(() => done()));
              };
              frame();
            }),
          width,
        );
      }
      await card.getByRole("textbox", { name: QUESTION }).fill(ANSWER);
      await card.getByRole("button", { name: "Next question" }).click();
      const who = page.getByRole("group", { name: "Who feels it most?" });
      await expect(who.getByText("Question 2 of 3. Skip any of them.")).toBeVisible();
      await expect(who.getByRole("textbox", { name: "Who feels it most?" })).toBeFocused();

      let failure: unknown = null;
      try {
        await expect(page.getByText(ANSWER, { exact: true })).toBeVisible();
      } catch (err) {
        failure = err;
      }
      await page.waitForTimeout(300);
      const saved = await sql<{ n: number }>(
        "SELECT count(*)::int AS n FROM idea_messages WHERE idea_uuid = $1",
        [draftId],
      );
      const onScreen = lines.filter((l) => l.what === "screen").map((l) => Boolean(l.answer));
      const firstShown = onScreen.indexOf(true);
      const typed = lines.filter((l) => l.what === "typed").pop()?.boxes ?? null;
      const pressed = lines.filter((l) => l.what === "press").pop()?.boxes ?? null;
      console.log(
        `S1SUM ${JSON.stringify({
          arm: arm.name,
          i: info.repeatEachIndex,
          ok: !failure,
          sent: lines.filter((l) => l.what === "ask" && l.action && l.action !== "start").map((l) => l.action),
          typed,
          pressed,
          answerEverShown: firstShown >= 0,
          thenTakenAway: firstShown >= 0 && onScreen.slice(firstShown).includes(false),
          messagesSaved: saved[0]?.n,
          events: await events(userId, "s1"),
        })}`,
      );
      if (failure || info.repeatEachIndex === 0) {
        const from = lines[0]?.t ?? 0;
        for (const { t, ...rest } of lines)
          console.log(`S1LINE ${arm.name} ${info.repeatEachIndex} ${t - from} ${JSON.stringify(rest)}`);
      }
      if (failure) throw failure;
    });

  // What a person would meet: words typed in the answer box, then the window crosses 640 px (a phone turned on its
  // side, or zoom), both ways, with nothing else going on.
  test("S1DIAG words kept when the width crosses 640", async ({ page }, info) => {
    test.skip(info.repeatEachIndex > 2, "three times is enough");
    userId = await personWithFlag(page, "s1", info);
    const card = await toQuestionOne(page);
    await page.waitForTimeout(1_000);
    const input = page.locator(".iv input");
    await card.getByRole("textbox", { name: QUESTION }).fill(ANSWER);
    const wide = await input.inputValue();
    await page.setViewportSize({ width: 600, height: 740 });
    await page.waitForTimeout(1_000);
    const narrow = await input.inputValue();
    await input.fill(ANSWER);
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.waitForTimeout(1_000);
    const back = await input.inputValue();
    console.log(`S1WIDTH ${JSON.stringify({ i: info.repeatEachIndex, wide, narrow, back })}`);
  });
});
