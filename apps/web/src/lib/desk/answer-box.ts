/**
 * S-R3's answer box grows with its words (C-PROMPT.anatomy/1, "a multi-line input that grows with its content";
 * BLD-B290), from its five-line start up to its CSS `max-height`, then scrolls; it never shows a resize grip. The
 * same measure as S-08's box (lane F's `grow`), kept here so S-R3 does not load S-08's module.
 */
export function growToFit(box: HTMLTextAreaElement | null): void {
  if (!box) return;
  box.style.height = "auto";
  const h = box.scrollHeight;
  box.style.height = h ? `${h}px` : "";
}
