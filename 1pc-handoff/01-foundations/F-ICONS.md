---
id: F-ICONS
title: Icons and the logo
rev: 2
status: changed
source: reference/icons/INDEX.md
depends_on: [F-COLOR]
last_delta: D-0004
---

# Icons and the logo

## `F-ICONS.style` Icon style

1. Line icons on a 24×24 grid, `fill: none`, `stroke: currentColor`, round caps and joins.
2. Stroke width 1.8 for navigation and informational icons, 2 for actions, 2.2 for small close and tick marks (so they hold at 14 to 18px). The current phone tab thickens to 2.2.
3. Drawn sizes: 20px in the sidebar, 24px in the phone tab bar, 16 to 18px inside buttons and rows, 14px inside pills and chips.
4. Icons take the colour of their text. The only coloured icons are file-type badges (`C-FILE`); the logo keeps its own colours (`F-ICONS.mark`).
5. Every decorative icon is `aria-hidden="true"`. An icon-only button carries the label.
6. The set matches Lucide closely. Use the project's icon library where an equivalent exists; where it does not, take the SVG from `reference/icons/`. `reference/icons/INDEX.md` lists all 169 distinct SVGs on the boards with how often and where each is used.

## `F-ICONS.mark` The logo: the Balance Mark

The logo is "1 % CLUB": the numeral 1, the mark, then CLUB. The mark is a black crescent and an orange crescent either side of a broken slash, orange above and black below. It replaced the Spark mark (two rings and a slash with a dot) on 7 December 2026 (DEC-172, `D-0004`). The files are the designer's, in `apps/web/public/brand/`, pinned by `1pc-logo-handoff/checks/brand.sha256`. Use them; never redraw them.

| Lock-up | File | Width to height | Smallest height | Where |
|---|---|---|---|---|
| Horizontal | `logo-horizontal-<tone>.svg` | 3.40 | 20px | The sidebar open (24px, `C-SIDEBAR.anatomy/1`); the top row of `S-01` and `S-02` and the phone's top row (24px; 22px on a phone) |
| Stacked | `logo-stacked-<tone>.svg` | 0.84 | 40px | `S-02`'s lit panel |
| Symbol | `logo-symbol-<tone>.svg` | 0.61 | 16px | The sidebar folded (28px); `S-01`'s figure; `S-02` on a phone; the system's avatar (`C-AVATAR.crew/3`); `S-06`'s first-share moment |

1. Tone, by the ground: `on-light` on paper, white or glass; `on-dark` on ink or the dark slab; `on-orange` on spark orange; `mono-black` or `mono-white` on a gradient, a photograph or any other colour. The lit card of `S-02` on a phone takes `mono-white`.
2. Set the height and let the width follow. Never set both: the shapes stretch.
3. Keep a quarter of the height clear on every side (an eighth for the stacked lock-up). The files carry no margin.
4. One logo per view, and never the name typed beside it: the lock-up already says "1% Club". In running text the name stays "1% Club"; the capitals belong to the artwork.
5. Names (`F-A11Y.rules/16`): inside a link that already carries the name, such as the sidebar's "1% Club, Home", the image is decorative (`alt=""`); where the image is a link's only content, its `alt` is "1% Club".
6. Never recolour it, and put no fill, filter, blend, opacity or tint on it; do not rotate, flip or stretch it, or add shadows, glows or gradients. Its orange, `#FF6A00`, lives inside the files and is not a token (`F-COLOR.principles/3`).
7. Only `S-01`'s figure and `S-06`'s first-share moment move it. Both draw the symbol's four strokes inline, with the files' paths unchanged: the lower slash rises, the upper slash carries on in orange, then the black crescent and the orange crescent draw. On `S-01` that runs from 0.50s to 1.78s; on `S-06` it fits inside 1.6s (`L-SUBMIT.send/2`). Under reduced motion the mark is simply there.
8. Outside the screens: the tab icon is the symbol at 80% of a rounded black tile (`favicon.svg`, `favicon.ico`); the home-screen icon is the app icon on black (180, 192 and 512px); email shows the horizontal lock-up as a PNG, 82×24 with alt "1% Club", never SVG; the Teams package takes `teams-color-192.png` and `teams-outline-32.png`.
9. Not the logo, and staying: the small slash-and-dot spark icon (the "why" line on crew cards, the match badge, the area chip), the burst of slashes on Send (`F-MOTION.inside`, "The 1% spark") and the tagline "1% spark. 99% sweat.". `S-LAUNCH` and the office screen (`S-OFFICE`, `L-DISPLAY`) keep the Spark mark, as their boards draw it; nothing else draws it. In `reference/icons/`, `icon-004`, `icon-098`, `icon-128`, `icon-131`, `icon-138` and `icon-162` are the Spark mark: take none of them for any other screen.

## `F-ICONS.avatars` Avatars

Initials on a neutral disc: 44px in bars, 36px small, 32px in crews (overlapping by 8px with a 2px white ring), 28px in tight rows. Font 600, 11 to 14px. Tier rings follow `F-COLOR.tiers`. No photos in draft 0.
