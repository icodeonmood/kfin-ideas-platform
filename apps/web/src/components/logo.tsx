/**
 * The 1% Club logo, the Balance Mark "1 % CLUB" (DEC-172, which supersedes DEC-029 and DEC-052; BLD-D058; the
 * lead's pack 1pc-logo-handoff, DELTA.md). One artwork: 1, the mark, CLUB. The supplied files in /public/brand are
 * used as they are (DELTA §5):
 *
 * - Pick the tone for the ground: `on-light` on a light surface, `on-dark` on Club Black or Zed, `on-orange` on Spark
 *   Orange, `mono-white` or `mono-black` on a gradient, a photograph or any other colour. Never recolour: no fill,
 *   filter, blend or opacity on the logo. Its orange (#FF6A00) lives in its files, whatever the product's is.
 * - Size by height and let the width follow. The `height` attribute sets the size; a placement's CSS may set another
 *   height (a phone's 22px, say) and the width still follows, because `.logo` keeps `width: auto`.
 * - The smallest heights it still reads at are in LOGO_MIN_HEIGHT; below them, use nothing.
 * - One logo per view: the lock-up already says "1% Club", so nothing types the name beside it.
 *
 * Decorative by default (alt ""), for a link that already carries its name ("1% Club, Home"). Pass `label` where the
 * logo is the link's only content, or stands alone.
 */
export type LogoLockup = "horizontal" | "stacked" | "symbol";
export type LogoTone = "on-light" | "on-dark" | "on-orange" | "mono-black" | "mono-white";

/** Width over height, from each file's viewBox. */
export const LOGO_RATIO: Record<LogoLockup, number> = {
  horizontal: 357 / 105,
  stacked: 200 / 237,
  symbol: 67.6 / 110,
};

/** The smallest height, in CSS pixels, at which each still reads on a standard screen (DELTA §5). */
export const LOGO_MIN_HEIGHT: Record<LogoLockup, number> = {
  horizontal: 20,
  stacked: 40,
  symbol: 16,
};

export function Logo({
  lockup = "horizontal",
  tone = "on-light",
  height,
  label = "",
  className,
}: {
  lockup?: LogoLockup;
  tone?: LogoTone;
  /** Rendered height in CSS pixels. The width follows. */
  height: number;
  /** Accessible name. Empty means decorative. */
  label?: string;
  className?: string;
}) {
  return (
    // A static SVG gains nothing from the image optimiser, so this is a plain <img> (DELTA §1).
    // eslint-disable-next-line @next/next/no-img-element
    <img
      className={className ? `logo ${className}` : "logo"}
      src={`/brand/logo-${lockup}-${tone}.svg`}
      alt={label}
      width={Math.round(height * LOGO_RATIO[lockup])}
      height={height}
      decoding="async"
    />
  );
}
