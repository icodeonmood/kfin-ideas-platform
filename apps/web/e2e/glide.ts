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
 * a glide starts. So from the press on, the page and the checks meet the glide as it was before BLD-D043. What it
 * returns sets the page's speed again: 1 is a person's (BLD-D044).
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
  }, WAITING);
  return async (playbackRate) => {
    await cdp.send("Animation.setPlaybackRate", { playbackRate });
  };
}

/**
 * Waits until a row of `list` glides at least 20 px from its place and says which one moves furthest. With `hit`, only
 * a row whose link is the element under its own centre counts, and from the frame it is read in the list's glides wait
 * for the press: the press comes a few round trips later, and on a busy machine the row had left the pointer by then,
 * even slowed tenfold (BLD-D043). So a press there lands on the link, however late it comes. With `from`, only a glide
 * that many of its own milliseconds in counts.
 */
export async function glidingRow(page: Page, list: string, { hit = true, from = 0 } = {}): Promise<Gliding> {
  const found = await page.waitForFunction(
    ({ list, hit, from, waiting }) => {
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
      return best;
    },
    { list, hit, from, waiting: WAITING },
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

/**
 * Throwaway (BLD-D045 measurement, never lands): presses in a glide's first frames at a person's speed. Nothing is
 * slowed, stopped or aimed, and the page's press is main's. The probe reads no box before the page's own listener
 * has held the glide. After the release, with the hold in place, it seeks the held glides through the times around
 * the hold, notes which put the pressed link under the pointer, and puts them back where they were held.
 */
export async function firstFramePresses(page: Page, list: string, labels: string[] = [], tries = 90) {
  await page.evaluate((list) => {
    const w = window as any;
    const isGlide = (x: Animation) =>
      !(x instanceof CSSTransition) &&
      !(x instanceof CSSAnimation) &&
      "transform" in ((x.effect as KeyframeEffect | null)?.getKeyframes()[0] ?? {});
    w.__glides = (row: Element) => row.getAnimations().filter(isGlide);
    const num = (v: unknown) => (v === null || v === undefined ? null : Math.round(Number(v) * 100) / 100);
    // Every animation the page starts carries the time it was made; while one runs, each frame notes its time
    const made: any[] = [];
    w.__made = made;
    const animate = Element.prototype.animate;
    let loop = false;
    const tick = () => {
      let live = false;
      for (const a of made) {
        if (a.playState !== "running") continue;
        a.__frames += 1;
        a.__raf = { cur: num(a.currentTime), t: num(performance.now()), pending: a.pending, tl: num(document.timeline.currentTime) };
        live = true;
      }
      loop = live;
      if (live) requestAnimationFrame(tick);
    };
    Element.prototype.animate = function (this: Element, ...args: any[]) {
      const a = (animate as any).apply(this, args);
      a.__born = performance.now();
      a.__frames = 0;
      a.__raf = null;
      made.push(a);
      if (!loop) {
        loop = true;
        requestAnimationFrame(tick);
      }
      return a;
    } as any;
    const linkAt = (t: EventTarget | null) => {
      const a = t instanceof Element ? t.closest("a") : null;
      return a?.closest(`${list} [data-flip]`) ? a : null;
    };
    const id = (a: Element | null) => a?.closest("[data-flip]")?.getAttribute("data-flip") ?? null;
    const tag = (t: EventTarget | null) => (t instanceof Element ? `${t.tagName}.${t.className}` : "none");
    window.addEventListener(
      "pointerdown",
      (e) => {
        if (!e.isTrusted || !w.__on) return;
        const a = linkAt(e.target);
        w.__link = a;
        // The glide's own times only: no box is read here, so the press is the page's as a person makes it
        const g = a ? w.__glides(a.closest("[data-flip]"))[0] : null;
        w.__g = g;
        w.__log.down = {
          id: id(a),
          tag: tag(e.target),
          glide: !!g,
          state: g?.playState ?? null,
          pending: g?.pending ?? null,
          cur: num(g?.currentTime),
          start: num(g?.startTime),
          tl: num(document.timeline.currentTime),
          now: num(performance.now()),
          ts: num(e.timeStamp),
          born: num(g?.__born),
          frames: g?.__frames ?? null,
          raf: g?.__raf ?? null,
        };
      },
      { capture: true },
    );
    window.addEventListener(
      "pointerup",
      (e) => {
        if (!e.isTrusted || !w.__on) return;
        const g = w.__g;
        const link: Element | null = w.__link;
        const a = linkAt(e.target);
        const up: any = { same: !!a && a === link, tag: tag(e.target), held: num(g?.currentTime), state: g?.playState ?? null };
        if (g && link && g.playState === "paused") {
          // The glides the same sort started, held together: seek them together, then put each back
          const batch = made.filter((m) => m.playState === "paused" && Math.abs(m.__born - g.__born) < 50);
          const kept = batch.map((m) => m.currentTime);
          const h = Number(g.currentTime);
          const on = (t: number) => {
            for (const m of batch) m.currentTime = t;
            const u = document.elementFromPoint(e.clientX, e.clientY);
            return !!u && link.contains(u);
          };
          up.onHeld = on(h);
          const runs: [number, number][] = [];
          for (let t = Math.max(0, Math.floor(h) - 90); t <= Math.floor(h) + 40; t += 1) {
            if (!on(t)) continue;
            const last = runs[runs.length - 1];
            if (last && last[1] === t - 1) last[1] = t;
            else runs.push([t, t]);
          }
          up.on = runs;
          batch.forEach((m, k) => (m.currentTime = kept[k]));
          up.batch = batch.length;
        }
        w.__log.up = up;
      },
      { capture: true },
    );
    window.addEventListener(
      "click",
      (e) => {
        if (!e.isTrusted || !w.__on) return;
        const a = linkAt(e.target);
        w.__log.click = { same: !!a && a === w.__link, tag: tag(e.target) };
        e.preventDefault();
        e.stopPropagation();
      },
      { capture: true },
    );
  }, list);

  const waits = [0, 0, 1, 1, 2, 3];
  for (let i = 0; i < tries; i += 1) {
    const spot = await page.evaluate(
      ({ list, i }) => {
        const w = window as any;
        w.__on = false;
        w.__link = null;
        w.__g = null;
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
      console.log(`GLIDE-FIRST-SKIP ${list} no link in view`);
      return;
    }
    await page.mouse.move(spot.x, spot.y);
    const frames = waits[i % waits.length]!;
    const extra = (i * 5) % 13;
    // The sort, then the press as soon as its glides are made, or that many frames and milliseconds later
    const made = await page.evaluate(
      async ({ i, labels, frames, extra }) => {
        const w = window as any;
        const seen = (s: string) =>
          Array.from(document.querySelectorAll<HTMLElement>(s)).filter((b) => b.getClientRects().length > 0);
        const wide = seen(".sorts-wide button");
        const off = wide.filter(
          (b) =>
            b.getAttribute("aria-pressed") === "false" &&
            (labels.length === 0 || labels.includes(b.textContent!.trim())),
        );
        const n0 = w.__made.length;
        w.__on = true;
        (wide.length ? off[i % off.length] : seen(".sorts-cycle")[0])!.click();
        const t0 = performance.now();
        while (w.__made.length === n0) {
          if (performance.now() - t0 > 3_000) return false;
          await new Promise((r) => setTimeout(r, 0));
        }
        for (let k = 0; k < frames; k += 1) await new Promise((r) => requestAnimationFrame(r));
        if (extra) await new Promise((r) => setTimeout(r, extra));
        return true;
      },
      { i, labels, frames, extra },
    );
    if (!made) {
      console.log(`GLIDE-FIRST-NONE ${JSON.stringify({ list, i })}`);
      await page.waitForTimeout(700);
      continue;
    }
    await page.mouse.down();
    await page.waitForTimeout(80);
    await page.mouse.up();
    await page.waitForTimeout(700);
    const log = await page.evaluate(() => (window as any).__log);
    console.log(
      `GLIDE-FIRST ${JSON.stringify({ list, width: page.viewportSize()!.width, i, frames, extra, links: spot.n, ...log })}`,
    );
  }
}
