"use client";

import { useEffect, useRef } from "react";

const still = () =>
  typeof window === "undefined" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * S-01.rules/4 and F-MOTION.arrive/5: sections marked `data-reveal` rise in once as they enter the viewport. Plain
 * IntersectionObserver and CSS, no animation library (BLD-E005). Without scripts, or with reduced motion, nothing
 * is ever hidden: only this code marks a section "pending", and only below the fold.
 */
export function LandingMotion() {
  useEffect(() => {
    if (still() || !("IntersectionObserver" in window)) return;
    const sections = [...document.querySelectorAll<HTMLElement>(".ld [data-reveal]")];
    const below = sections.filter((el) => el.getBoundingClientRect().top > window.innerHeight);
    below.forEach((el) => (el.dataset.reveal = "pending"));
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (!e.isIntersecting) continue;
          (e.target as HTMLElement).dataset.reveal = "in";
          io.unobserve(e.target);
        }
      },
      { rootMargin: "0px 0px -8% 0px" },
    );
    below.forEach((el) => io.observe(el));
    return () => {
      io.disconnect();
      below.forEach((el) => (el.dataset.reveal = ""));
    };
  }, []);
  return null;
}

/**
 * The logo's symbol drawn large (L3; DEC-172, 1pc-logo-handoff/code/landing-mark.html): the same four strokes as
 * `/brand/logo-symbol-on-light.svg`, inline so they can draw once on arrival (landing.css), tilting a little toward
 * the pointer (S-01.layout/3). Still with reduced motion. Its colours are the logo's own and never change.
 */
/** Each stroke as the supplied file draws it, plus a unit path length so it can draw from 0 to 1. */
const STROKE = {
  pathLength: 1,
  strokeDasharray: 1,
  strokeWidth: 12,
  strokeLinecap: "round",
  fill: "none",
} as const;

export function TiltMark() {
  const ref = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || still() || !window.matchMedia("(pointer: fine)").matches) return;
    let frame = 0;
    const onMove = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect();
        const x = (e.clientX - (r.left + r.width / 2)) / window.innerWidth;
        const y = (e.clientY - (r.top + r.height / 2)) / window.innerHeight;
        el.style.transform = `perspective(900px) rotateY(${(x * 10).toFixed(2)}deg) rotateX(${(-y * 10).toFixed(2)}deg)`;
      });
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
    };
  }, []);
  return (
    <svg
      ref={ref}
      className="ld-mark"
      viewBox="27 5 67.6 110"
      role="img"
      aria-label="The 1% Club mark: two crescents either side of a split slash"
    >
      <path className="s-up" {...STROKE} d="M87.60 23.20L66.00 52.00" stroke="#FF6A00" />
      <path className="s-lo" {...STROKE} d="M54.00 68.00L32.40 96.80" stroke="#111111" />
      <path className="h-top" {...STROKE} d="M56.40 14.80A14 14 0 0 0 39.60 37.20" stroke="#111111" />
      <path className="h-bot" {...STROKE} d="M63.60 105.20A14 14 0 0 0 80.40 82.80" stroke="#FF6A00" />
    </svg>
  );
}
