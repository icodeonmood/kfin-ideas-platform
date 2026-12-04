/**
 * The last look (S-05 part 7, "Ready to send?") on a phone, where it stands on the same page as what it lists
 * (BLD-C280). It is asked for again after each saved change, so its rows and the button's words are never from before
 * one. On a desk it is read when the part opens, as before.
 *
 * - Every question has a number: an answer older than the one on screen is dropped, however late it lands.
 * - While it reads again, the list on screen stays. A read the network or the server failed is tried again, a few
 *   times at most, and once more when the connection is back or something else is saved.
 *
 * No screen here: the page gives it the read and what to do with the answer.
 */
import type { SendViewResponse } from "@/lib/contracts";

import type { Call } from "./client";
import { POLL, pollDelay } from "./model";

export interface LastLook {
  /** Asks now: part 7 opened on a desk, "Try again", a refusal from Submit. */
  ask(): Promise<void>;
  /** The first look on a page that shows it at once; nothing when one is on screen or on its way. */
  open(): void;
  /** Something it lists was saved, or may have been. */
  changed(): void;
  /** True while it stands beside what it lists and can be read: a change is asked about at once, and one that came
   * before is asked about now. */
  follow(on: boolean): void;
}

export function lastLook(
  read: () => Promise<Call<SendViewResponse>>,
  show: (r: Call<SendViewResponse>) => void,
): LastLook {
  let asked = 0; // the newest question
  let shown = 0; // the question whose answer is on screen
  let out = 0; // questions without an answer yet
  let behind = false; // something changed that no question asks about
  let following = false;
  let fails = 0;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const stop = () => {
    if (timer) clearTimeout(timer);
    timer = null;
  };
  const later = (): void => {
    if (!behind || !following || !shown || timer || fails >= POLL.tries) return;
    timer = setTimeout(() => void ask(), pollDelay(fails));
  };
  const ask = async (): Promise<void> => {
    stop();
    behind = false;
    const mine = (asked += 1);
    out += 1;
    const r = await read();
    out -= 1;
    if (r.ok) {
      if (mine < shown) return;
      shown = mine;
      if (mine === asked) fails = 0;
      show(r);
    } else {
      if (mine !== asked) return; // a newer question's answer counts
      show(r);
      if (r.status > 0 && r.status < 500) return; // refused: asking again would only meet the same answer
      behind = true;
      fails += 1;
    }
    later();
  };
  const now = () => {
    if (!behind || !following || !asked) return;
    fails = 0;
    void ask();
  };

  return {
    ask,
    open: () => {
      if (!shown && !out) void ask();
    },
    changed: () => {
      behind = true;
      now();
    },
    follow: (on) => {
      following = on;
      if (on) now();
      else stop();
    },
  };
}
