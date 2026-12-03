/**
 * BLD-D038 checks shared by the S-R1 desk and S-WALL tests (F-MOTION.rules/5, J-BROWSE/4): a re-sort glide never
 * moves a row out from under a press. A press holds the glide where it is drawn and the click opens the row; a key or
 * the wheel ends the glide at once. Only the glide `lib/motion/flip.ts` starts is read: a row's CSS transitions and
 * animations (a hover colour) are not glides.
 */
import { expect, type Page } from "@playwright/test";

/** A row gliding now: its key (data-flip, the idea's reference) and the centre of its link where it is drawn. */
export type Gliding = { id: string; x: number; y: number };

/** The playback rate of a glide that waits for the test's press: all but still (BLD-D043). */
const WAITING = 0.001;

/**
 * Slows every animation on the page tenfold, as DevTools' animation speed does, so a step taken while a glide runs
 * finds it still running. Both projects are Chrome. Call it before the sort: a press gives the glides `glidingRow`
 * left waiting their own rate back, and this listener must hear that press before the page's own, which is added when
 * a glide starts. So from the press on, the page and the checks meet the glide as it was before BLD-D043.
 */
export async function slowGlides(page: Page): Promise<(rate: number) => Promise<void>> {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Animation.enable");
  await cdp.send("Animation.setPlaybackRate", { playbackRate: 0.1 });
  await page.evaluate((waiting) => {
    const onPress = () => {
      for (const a of document.getAnimations()) if (a.playbackRate === waiting) a.playbackRate = 1;
    };
    window.addEventListener("pointerdown", onPress, { capture: true });
    // Throwaway probe, heard after the rates are back and before the page's own listener
    const w = window as any;
    const name = (t: EventTarget | null) =>
      t instanceof Element ? `${t.tagName}.${t.className} in ${t.closest("[data-flip]")?.getAttribute("data-flip") ?? "-"}` : "none";
    const snap = () => {
      const at = w.__at;
      const row = document.querySelector<HTMLElement>(`${at.list} [data-flip="${CSS.escape(at.id)}"]`);
      const link = row?.querySelector("a");
      const b = link?.getClientRects()[0];
      const u = document.elementFromPoint(at.x, at.y);
      const a = row?.getAnimations().filter((x) => !(x instanceof CSSTransition) && !(x instanceof CSSAnimation))[0];
      return { t: performance.now(), y: b ? b.top + b.height / 2 : null, hit: !!u && !!link?.contains(u), cur: a ? Number(a.currentTime) : null, state: a?.playState ?? "none", rate: a?.playbackRate };
    };
    w.__log = {};
    for (const ev of ["pointerdown", "pointerup", "click"])
      window.addEventListener(ev, (e) => void (w.__at && (w.__log[ev] = { ...snap(), target: name(e.target) })), { capture: true });
  }, WAITING);
  return async (rate) => void (await cdp.send("Animation.setPlaybackRate", { playbackRate: rate }));
}

/**
 * Waits until a row of `list` glides at least 20 px from its place and says which one moves furthest. With `hit`, only
 * a row whose link is the element under its own centre counts, and from the frame it is read in the list's glides wait
 * for the press: the press comes a few round trips later, and on a busy machine the row had left the pointer by then,
 * even slowed tenfold (BLD-D043). So a press there lands on the link, however late it comes.
 */
export async function glidingRow(page: Page, list: string, { hit = true, from = 0 } = {}): Promise<Gliding> {
  const found = await page.waitForFunction(
    ({ list, hit, waiting, from }) => {
      const rows = Array.from(document.querySelectorAll<HTMLElement>(`${list} [data-flip]`));
      let best: { id: string; x: number; y: number; d: number } | null = null;
      for (const row of rows) {
        const gliding = row
          .getAnimations()
          .some(
            (a) =>
              !(a instanceof CSSTransition) &&
              !(a instanceof CSSAnimation) &&
              a.playState === "running" &&
              Number(a.currentTime) >= from,
          );
        const link = row.querySelector("a");
        const box = link?.getClientRects()[0];
        if (!gliding || !link || !box) continue;
        const m = new DOMMatrixReadOnly(getComputedStyle(row).transform);
        const d = Math.hypot(m.m41, m.m42);
        const x = box.left + box.width / 2;
        const y = box.top + box.height / 2;
        const under = document.elementFromPoint(x, y);
        if (d < 20 || (hit && !(under && link.contains(under))) || (best && best.d >= d)) continue;
        best = { id: row.dataset.flip ?? "", x, y, d };
      }
      if (best && hit) {
        for (const a of rows.flatMap((r) => r.getAnimations())) {
          if (!(a instanceof CSSTransition) && !(a instanceof CSSAnimation)) a.playbackRate = waiting;
        }
      }
      if (best) {
        const el = document.querySelector<HTMLElement>(`${list} [data-flip="${CSS.escape(best.id)}"] a`)!;
        (window as any).__at = { ...best, list, h: el.getClientRects()[0]!.height };
      }
      return best;
    },
    { list, hit, waiting: WAITING, from },
    { timeout: 15_000 },
  );
  const row = await found.jsonValue();
  expect(row, `a row of ${list} glides`).not.toBeNull();
  return { id: row!.id, x: row!.x, y: row!.y };
}

/**
 * The press holds: the row's glide is "paused" as soon as a pause can have taken hold, and over the next ten frames it
 * stays so at its own rate, and its link moves less than 0.5 px and is still the element under the pointer. Ten frames,
 * not three (BLD-D043): the press now comes nearer the start of the glide, where a row that is not held moves slowest.
 */
export async function expectHeld(page: Page, list: string, at: Gliding): Promise<void> {
  const held = await page.evaluate(
    async ({ list, at }) => {
      const row = document.querySelector<HTMLElement>(`${list} [data-flip="${CSS.escape(at.id)}"]`);
      const link = row?.querySelector("a");
      if (!row || !link) return null;
      // pause() takes hold on the next frame (the Web Animations pending pause); `ready` says when it has
      await Promise.all(
        row
          .getAnimations()
          .filter((a) => !(a instanceof CSSTransition) && !(a instanceof CSSAnimation))
          .map((a) => a.ready),
      );
      const states = () =>
        row
          .getAnimations()
          .filter((a) => !(a instanceof CSSTransition) && !(a instanceof CSSAnimation))
          .map((a) => a.playState);
      const atOnce = states(); // before the frames: a hold that comes late is "paused" by the end of them
      const box = () => link.getClientRects()[0]!;
      const was = box();
      for (let i = 0; i < 10; i += 1) await new Promise((r) => requestAnimationFrame(r));
      const now = box();
      const under = document.elementFromPoint(at.x, at.y);
      return {
        atOnce,
        states: states(),
        rates: row
          .getAnimations()
          .filter((a) => !(a instanceof CSSTransition) && !(a instanceof CSSAnimation))
          .map((a) => a.playbackRate),
        moved: Math.hypot(now.left - was.left, now.top - was.top),
        under: !!under && link.contains(under),
      };
    },
    { list, at },
  );
  expect(held, `the row ${at.id} is in ${list}`).not.toBeNull();
  expect(held!.states.length, "the row has its glide").toBeGreaterThan(0);
  expect(held!.atOnce, "the press pauses the glide at once").toEqual(held!.atOnce.map(() => "paused"));
  expect(held!.states, "the press pauses the glide; it does not finish it").toEqual(
    held!.states.map(() => "paused"),
  );
  expect(held!.rates, "the press gave the glide its own rate back").toEqual(held!.rates.map(() => 1));
  expect(held!.moved, "the held link stays where it is drawn").toBeLessThan(0.5);
  expect(held!.under, "the link is still under the pointer").toBe(true);
}

/** On the next frame no row of `list` has a glide still running. */
export async function expectNoGlideRunning(page: Page, list: string): Promise<void> {
  const running = await page.evaluate(async (list) => {
    await new Promise((r) => requestAnimationFrame(r));
    return Array.from(document.querySelectorAll<HTMLElement>(`${list} [data-flip]`))
      .flatMap((r) => r.getAnimations())
      .filter(
        (a) => !(a instanceof CSSTransition) && !(a instanceof CSSAnimation) && a.playState === "running",
      ).length;
  }, list);
  expect(running, "a key or the wheel ends the glide at once").toBe(0);
}

/** Throwaway: presses `row` at full speed for 80 ms, as a person's click, and says what the click reached. */
export async function pressAtFullSpeed(page: Page, row: Gliding, speed: (rate: number) => Promise<void>, at: number, opens: RegExp, fix = true) {
  await page.evaluate((off) => void ((window as any).__glideOff = off), !fix);
  await speed(1);
  await page.mouse.move(row.x, row.y);
  await page.mouse.down();
  await page.waitForTimeout(80);
  await page.mouse.up();
  const opened = await page.waitForURL(opens, { timeout: 4_000 }).then(
    () => true,
    () => false,
  );
  const got = (await page.evaluate(() => ({ at: (window as any).__at, log: (window as any).__log }))) as any;
  const n = (v: number) => Math.round(v * 10) / 10;
  const { pointerdown: d, pointerup: u, click: c } = got.log;
  console.log(
    `GLIDE-FULL ${JSON.stringify({ fix, width: page.viewportSize()!.width, at, list: got.at.list, left: n(got.at.d), halfH: n(got.at.h / 2), glideMsAtPress: n(d.cur), hitAtPress: d.hit, pressOn: d.target, glideMsHeld: u.cur === null ? null : n(u.cur), movedAfterPress: u.y === null ? null : n(u.y - d.y), hitAtRelease: u.hit, stateAtRelease: u.state, clickOn: c?.target ?? "no click", opened })}`,
  );
  expect(opened, "the click opens the row").toBe(true);
}

/**
 * Throwaway: the pointer rests where a row's link is, the list re-sorts at a person's speed, and the pointer presses for
 * 80 ms and lets go. Nothing is slowed, stopped or aimed. A press on a moving row's link counts; the click is read and
 * not followed, so one page gives many presses.
 */
export async function naturalPresses(page: Page, list: string, fix: boolean, labels: string[] = []) {
  await page.evaluate(
    ({ list, fix }) => {
      const w = window as any;
      w.__glideOff = !fix;
      w.__glides = (row: Element) =>
        row.getAnimations().filter((x) => !(x instanceof CSSTransition) && !(x instanceof CSSAnimation) && "transform" in ((x.effect as KeyframeEffect).getKeyframes()[0] ?? {}));
      const linkAt = (t: EventTarget | null) => {
        const a = t instanceof Element ? t.closest("a") : null;
        return a?.closest(`${list} [data-flip]`) ? a : null;
      };
      const id = (a: Element | null) => a?.closest("[data-flip]")?.getAttribute("data-flip") ?? null;
      const tag = (t: EventTarget | null) => (t instanceof Element ? t.tagName : "none");
      for (const ev of ["pointerdown", "pointerup", "click"])
        window.addEventListener(
          ev,
          (e) => {
            if (!e.isTrusted || !w.__on) return;
            const a = linkAt(e.target);
            if (ev === "pointerdown") {
              w.__link = a;
              // The glide's own time only: no box is read here, so the press is the page's as a person makes it
              const g = a ? w.__glides(a.closest("[data-flip]"))[0] : null;
              w.__log.down = { id: id(a), cur: g && g.playState === "running" ? Number(g.currentTime) : null };
            } else {
              const b = w.__link?.getClientRects()[0];
              const y = (e as MouseEvent).clientY;
              w.__log[ev] = { id: id(a), same: !!a && a === w.__link, tag: tag(e.target), off: b ? (y < b.top ? b.top - y : y > b.bottom ? y - b.bottom : 0) : null, h: b?.height };
            }
            if (ev === "click") {
              e.preventDefault();
              e.stopPropagation();
            }
          },
          { capture: true },
        );
    },
    { list, fix },
  );
  const ats = [0, 30, 60, 100, 150, 210];
  for (let i = 0; i < 60; i += 1) {
    const at = ats[Math.floor(i / 2) % ats.length]!;
    const spot = await page.evaluate(
      ({ list, i }) => {
        const w = window as any;
        w.__on = true;
        w.__link = null;
        w.__log = {};
        const boxes = Array.from(document.querySelectorAll(`${list} [data-flip]`))
          .map((r) => r.querySelector("a")?.getClientRects()[0])
          .filter((b): b is DOMRect => !!b && b.top > 90 && b.bottom < innerHeight - 90);
        const b = boxes[(i * 7) % Math.max(1, boxes.length)];
        return b ? { x: b.left + Math.min(b.width / 2, 60), y: b.top + b.height / 2, n: boxes.length } : null;
      },
      { list, i },
    );
    if (!spot) {
      console.log(`GLIDE-NAT-SKIP ${list} no link in view`);
      return;
    }
    await page.mouse.move(spot.x, spot.y);
    await page.evaluate(
      ({ i, labels }) => {
        const seen = (s: string) => Array.from(document.querySelectorAll<HTMLElement>(s)).filter((b) => b.getClientRects().length > 0);
        const wide = seen(".sorts-wide button");
        const off = wide.filter((b) => b.getAttribute("aria-pressed") === "false" && (labels.length === 0 || labels.includes(b.textContent!.trim())));
        (wide.length ? off[i % off.length] : seen(".sorts-cycle")[0])!.click();
      },
      { i, labels },
    );
    const ran = await page
      .waitForFunction(
        ({ list, at }) => Array.from(document.querySelectorAll(`${list} [data-flip]`)).some((r) => (window as any).__glides(r).some((a: Animation) => a.playState === "running" && Number(a.currentTime) >= at)),
        { list, at },
        { timeout: 2_000, polling: "raf" },
      )
      .then(
        () => true,
        () => false,
      );
    if (!ran) continue;
    await page.mouse.down();
    await page.waitForTimeout(80);
    await page.mouse.up();
    await page.waitForTimeout(400);
    const log = await page.evaluate(() => (window as any).__log);
    console.log(`GLIDE-NAT ${JSON.stringify({ list, width: page.viewportSize()!.width, fix, at, links: spot.n, ...log })}`);
  }
}
