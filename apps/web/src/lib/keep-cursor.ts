/**
 * The cursor stays in a text box that one layout takes away and the other draws again (BLD-D047, WCAG 2.4.3).
 *
 * Tell it's panel and Check it draw one layout for a phone and one for a desk. A window that crosses the width where they
 * change (a phone turned on its side, a zoom, a window made narrow) takes the box being typed in off the page and puts a
 * new one up in the same update. The page keeps the words, so they are in the new box. This keeps the cursor: if it was
 * in the old box it is in the new one, at the same place in the words; if it was anywhere else, it stays there.
 */
import { useLayoutEffect, type RefObject } from "react";

type Cursor = { start: number | null; end: number | null };

/** The boxes that went in this update, by name, with where the cursor was (null: not in the box). Never any words. */
const gone = new Map<string, Cursor | null>();

/** `box` names the box, the same in both layouts. `onOpen`: the person has just opened this box, so the cursor goes in it.
 * (`autoFocus` would also put it there each time the layout changes.) */
export function useKeepCursor(
  ref: RefObject<HTMLInputElement | HTMLTextAreaElement | null>,
  box: string,
  onOpen = false,
): void {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const before = gone.get(box);
    gone.delete(box);
    if (before) {
      el.focus();
      // An address box (`type="url"`) does not say where its cursor is, and refuses to be told.
      if (before.start !== null) el.setSelectionRange(before.start, before.end);
    } else if (before === undefined && onOpen) el.focus();
    return () => {
      const here = document.activeElement === el;
      gone.set(box, here ? { start: el.selectionStart, end: el.selectionEnd } : null);
      // The new box is drawn in this same update. A box that closed for good leaves nothing behind.
      queueMicrotask(() => gone.delete(box));
    };
  }, [ref, box, onOpen]);
}
