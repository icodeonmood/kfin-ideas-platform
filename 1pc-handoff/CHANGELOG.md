# Changelog

Every change to the design since draft 0, newest first, as old → new. How to read and apply an entry: `README.md`, section 6.

Rules for whoever writes an entry:

1. One entry per publish of the canvas that changes behaviour, look or copy. Give it the next `D-` number, the date and the canvas version.
2. One row per change. Name the smallest thing that changed: a numbered line (`S-R2.panel/3`), else an anchor (`S-R2.panel`), else a module.
3. **Old** says what the code does today, in words Claude Code can search for (a label, a state name, a value). **New** says what it must do instead. Keep each to one line; the module file carries the detail.
4. Update the module files in the same change, so they always describe the current state. Bump `rev` and set `last_delta` in each touched file's header, then rebuild `manifest.json`.
5. End the entry with **Read** (the files and anchors to open) and the acceptance tests to run. Do not list anything unchanged.
6. If a change settles an `OPEN:` or `NOT DRAWN:` line, say so in the row and remove the marker from the module.
7. If a change renames a term, add a `RENAME` row and update `F-COPY.vocabulary`.
8. Never edit a past entry. Correct it with a new one.

To find what changed between two canvas versions, run `tools/changed_boards.py` against the new prototype folder: it compares each board's hash with `manifest.json` and lists the screens, components and journeys that depend on the boards that moved.

---

## D-0005 · 2026-12-09 · canvas v119 · The boards draw the Balance Mark; the phone dock waits for a draft

Summary: The canvas catches up with D-0004 and with the Tell it copy tables. The 34 drawings of the Spark mark on 29 boards are now the logo's supplied files, and on the two phone Tell it boards the dock is empty until there is a draft. The code already does this (BLD-D058 in train T78; BLD-C283 and BLD-C286), except two placements it has no place for yet, the white symbol on the phone sign-in and the symbol on My ideas' empty card, which wait in `P-GAPS.build` (D-0004). No module changes here: **Old** is what the boards drew, **New** is what they draw now. D-0004's note that the boards still draw the Spark mark no longer holds.

| # | Type | ID | Old | New | Build impact |
|---|---|---|---|---|---|
| 1 | CHANGE | `C-SIDEBAR.anatomy/1`, `C-SIDEBAR.fold/1` | On 21 boards, the Spark mark, 22×26px, beside the typed word "1% Club" | The horizontal lock-up, 24px, `alt=""` inside the link "1% Club, Home"; folded, the symbol, 28px; no word typed beside it | none |
| 2 | CHANGE | `S-01.layout/1`, `S-02.layout`, `F-ICONS.mark` (the phone's top row) | On Landing, SignIn, PhoneLanding, PhoneHome, PhoneInbox, PhoneMyIdeas and PhoneWall, the Spark mark beside the typed "1% Club" | The horizontal lock-up alone, `alt` "1% Club", 24px; 22px on a phone | none |
| 3 | CHANGE | `S-01.layout/3` | Two rings and a slash; the slash grows and the dot fades in; the legend keyed ring, slash, ring | The symbol inline, named "The 1% Club mark: two crescents either side of a split slash", drawn stroke by stroke from 0.50s to 1.78s and simply there under reduced motion; 360px tall, 140px on a phone; the legend keyed by `key-problem.svg`, `key-share.svg` and `key-fix.svg`, 24px (20px on a phone) | none |
| 4 | CHANGE | `S-02.layout` | The Spark mark in white and orange on the lit panel; on a phone, in white and peach on the colour card and in the sheet's head | The stacked lock-up on dark, 38% of the panel's width and 220px at most; on a phone, the symbol in white, 46px tall (38px in the sheet's head) | none now; the phone's symbol is in `P-GAPS.build` |
| 5 | CHANGE | `S-07.states` `view` Empty (first time) | The Spark mark, its second ring dashed, above "Nothing shared yet" | The logo's symbol on light, 48px tall, nothing dashed (the logo pack's L6) | none now; in `P-GAPS.build` |
| 6 | CHANGE | `S-04.phone` | The dock showed Clear and Move to Review on the first screen, and again once S3 "Voice first"'s note had landed in the box | The dock is empty on the first screen and after the note lands, as rows 16 and 18 of the phone copy tables say; Clear and Move to Review once there is a draft (`S-04B.bar`, DEC-166) | none |

Kept: Launch keeps the Spark mark, and so do the nine small slash-and-dot spark icons on Crew, Home, PhoneCrew and PhoneHome (the "why" line on crew cards, the match badge, the area chip; `F-ICONS.mark/9`). No other board draws a logo.

Boards: Answer, Committee, Compose, ComposeResume, Crew, CrewRequest, Desk, DeskIdea, Edit, Home, How, Idea, Inbox, Landing, Messages, MyIdeas, OneDashboard, PhoneCompose, PhoneComposeResume, PhoneHome, PhoneInbox, PhoneLanding, PhoneMyIdeas, PhoneSignIn, PhoneWall, Profile, Review, SignIn, Status, Wall and Ways changed on the canvas (v117; MyIdeas also in v118 and v119). The boards load the logo's files as uploads to the canvas, the same files as `apps/web/public/brand/`. `reference/prototype/` still holds the v106 boards and `manifest.json` their hashes, as D-0001 says; refreshing them is its own entry.

Read: nothing; no module changed.
Tests: none new. `V-ACC.visual/13` and `V-ACC.visual/14` already hold the code to these boards.

---

## D-0004 · 2026-12-09 · canvas v116, boards in the next entry · The Balance Mark replaces the Spark mark

Summary: The logo is the Balance Mark, "1 % CLUB" (DEC-172, which supersedes DEC-029 and DEC-052): the designer's files, three lock-ups, sized by height, never with the name typed beside it. Already built (BLD-D058, train T78), so **Old** is what the pack said before, not what the code does, except four placements the code does not show yet: the white symbol on `S-02`'s phone band, the symbol on My ideas' empty card, the symbol's draw on `S-06`'s first share and the symbol in the Inbox's system avatar, where main types "1%". `P-GAPS.build` lists them with their defaults, after launch. The boards still draw the Spark mark in 34 places on 29 boards, and the next entry redraws them on the canvas. Until then this entry and `F-ICONS.mark` win over any board, its screenshot and `reference/icons/`.

| # | Type | ID | Old | New | Build impact |
|---|---|---|---|---|---|
| 1 | CHANGE | `F-ICONS.mark` | The Spark mark: two rings and a slash with a dot, drawn inline (`viewBox="0 0 200 240"`), 22×26px beside the word "1% Club" | The Balance Mark from the supplied files: horizontal (3.40 wide to 1 tall, 20px at least), stacked (0.84, 40px), symbol (0.61, 16px), five tones by the ground, sized by height, no name typed beside it | FE |
| 2 | CHANGE | `F-ICONS.style/4` | "The only coloured icons are file-type badges (`C-FILE`) and the brand mark" | File-type badges; the logo keeps its own colours | doc |
| 3 | CHANGE | `F-COLOR.principles/3`, `F-COLOR.core` `--spark` | "Spark orange belongs to the brand mark"; `--spark` "Brand mark only" | `--spark` is the product's orange: the spark icons, one colour of the Send burst, one ambient glow and the small accents `F-COLOR.principles/3` lists. The logo's `#FF6A00` stays in its files and is never a token | FE |
| 4 | CHANGE | `F-A11Y.rules/16` | "The brand mark has the accessible name "1% Club"" | Decorative inside a link that carries the name or a panel named by other words; `alt` "1% Club" where it is a link's only content or stands alone (the constellation); Landing's figure is named "The 1% Club mark: two crescents either side of a split slash" | FE |
| 5 | CHANGE | `F-TYPE.faces/5` | 600 "for the brand word, badges, avatar initials and the current phone tab" | 600 for badges, avatar initials and the current phone tab; the name is artwork | FE |
| 6 | CHANGE | `C-SIDEBAR.anatomy/1`, `C-SIDEBAR.fold/1` | "the brand (mark + "1% Club", links to Home)" | The horizontal lock-up, 24px; folded, the symbol, 28px; the link is named "1% Club, Home" | FE |
| 7 | CHANGE | `S-01.layout/1`, `S-01.layout/3` | "the mark drawn large … a ring, … the slash, … a ring" | The symbol, 360px tall (140px on a phone), drawn stroke by stroke and tilting toward the pointer; the legend keyed by colour: black crescent, two-tone slash, orange crescent (`key-*.svg`, 24px; 20px on a phone) | FE |
| 8 | CHANGE | `S-02.layout` | Desktop "a lit panel with the mark"; phone "holding the logo and title" | Desktop: the top row's horizontal lock-up (`alt` "1% Club"); the lit panel, read and named by its tagline, holds the stacked lock-up on dark, decorative, min(260px, 32vh) tall, and is hidden at 1000px and below. Phone: the top row's lock-up, 22px, over a colour band with the title | doc; the band's white symbol is in `P-GAPS.build` |
| 9 | CHANGE | `S-06.states` Just shared, `L-SUBMIT.send/2`, `J-SHARE.steps` 12 | "the mark draws once in the header" | Not built: the page shows "Done in 40 seconds", and the symbol's draw in the header waits in `P-GAPS.build` with its default | none now |
| 10 | CHANGE | `C-AVATAR.crew/3`, `C-INBOX-READER.row`, `L-INBOX.kinds` | System senders "use the mark" | The logo's symbol, `on-dark` on the ink disc, half the disc's height and 16px at least | none for `C-AVATAR` (its system form is built, BLD-D058); the Inbox still types "1%" on the ink disc, in `P-GAPS.build` |
| 11 | ADD | `V-ACC.visual/13`, `V-ACC.visual/14` | none | The supplied files at their ratios and smallest heights, and no Spark mark outside Launch and the office screen; "1% Club, Home" on the links of the side bar, the phone's top row and the signed-out top bar, "1% Club" on the top rows of `S-01` and `S-02` and on the constellation; no name typed beside a logo; Landing's figure still under reduced motion | test |
| 12 | ADD | `P-GAPS.build` | none | Four logo placements the code does not show yet, each with its default for after launch: `S-02`'s phone band (the symbol in white), `S-07`'s first-time empty card (the symbol on light), `S-06`'s first-share draw and the Inbox's system and desk avatars (`C-AVATAR`'s system form in place of the typed "1%") | doc |

Kept: `S-LAUNCH` and the office screen (`S-OFFICE`, `L-DISPLAY`) keep the Spark mark, as their boards draw it. The spark icon, the burst of slashes on Send, "1% spark. 99% sweat." and every token are unchanged. The email header, the tab and home-screen icons and the Teams icons have no module of their own; `F-ICONS.mark/8` records them. Boards: none changed in this entry.

Read: 01-foundations/F-ICONS.md#mark, #style; F-COLOR.md#principles, #core; F-A11Y.md#rules; F-TYPE.md#faces; 02-components/C-SIDEBAR.md#anatomy, #fold; C-AVATAR.md#crew; C-INBOX-READER.md#row; 04-screens/S-01.md#layout; S-02.md#layout; S-06.md#states; 05-logic/L-SUBMIT.md#send; L-INBOX.md#kinds; 03-journeys/J-SHARE.md#steps; 00-overview/GAPS.md#build
Tests: `V-ACC.visual/13`, `V-ACC.visual/14`, `V-ACC.visual/4`, `V-ACC.visual/6`

---

## D-0003 · 2026-12-07 · canvas v116, no board change · The crew see the idea's own checked files on S-09

Summary: On a colleague's idea (`S-09`), the idea's crew see the files the sharer attached to the idea itself, each once it has passed its checks, under "Attached", drawn as `S-06` draws them. That is the exception to `S-09.rules/1` that `P-PRODUCT.privacy` already gives the crew (DEC-104), and it holds only while the idea is open for team-up (DEC-170). Everyone else still sees no files; DEC-107 holds. Already built (BLD-F125), so **Old** is what the pack said before, not what the code does.

| # | Type | ID | Old | New | Build impact |
|---|---|---|---|---|---|
| 1 | CHANGE | `S-09.rules/1` | "Nothing private is shown: no raw words, no answers, no files …", for every colleague | The same for everyone not on the crew; the crew, while the idea is open for team-up, see under "Attached" the idea's own files that passed their checks; never a file with a customer detail found, one being checked or looked at again (DEC-107), an answer's files or links | FE, BE |
| 2 | CHANGE | `S-09.rules/2` | Closed, withdrawn or merged: one line in place of Team up | The same, and the crew see no files | FE, BE |
| 3 | ADD | `S-09.layout/7` | none | "Attached" after "About this idea", the crew only, with `S-06`'s tiles (`C-FILE`): badge, name, size, "Checked" and what was hidden, "View"; `NOT DRAWN:` (listed in `P-GAPS.notdrawn`) | FE |
| 4 | CHANGE | `S-09.states` On the crew | "You're on the crew. You'll get its updates." and "Say hello" | The same, and the page shows "Attached" when the idea has a checked file | FE |
| 5 | ADD | `V-ACC.teamup/10` | none | On the crew of an open idea: "Attached" lists the checked file only; none once the idea is merged, withdrawn or not picked | test |

Boards: none changed. `Idea` and `PhoneIdea` do not draw "Attached"; `S-09.layout/7` is `NOT DRAWN:` and its default is `S-06`'s tile. `reference/copy/Idea.md` and `PhoneIdea.md` start with a "Changed since generation (D-0003)" table for its words. Whether the crew see links is the product lead's question; until it is answered they see none. `S-09` now depends on `C-FILE`.

Read: 04-screens/S-09.md#layout, #states, #rules; 00-overview/GAPS.md#notdrawn; reference/copy/Idea.md, PhoneIdea.md (the D-0003 table at the top)
Tests: `V-ACC.teamup/10`, `V-ACC.visual/4`

---

## D-0002 · 2026-12-07 · canvas v116 · The voice row: the recording bar only, then the note typed up in English

Summary: While recording, the box's row is the recording bar only: "Stop" with its clock, then "Listening. Up to 3 minutes."; no send, no mic, no "+" and no words in the box. After Stop the row reads "Typing it up in English…" over a quiet bar, and the whole note lands in the box in English, editable (DEC-169, the product lead's decision P19). It ends D-0001's send while recording (DEC-167). Built for r9.2 (BLD-C286), so **Old** is what r9.1 does, as D-0001 drew it.

| # | Type | ID | Old | New | Build impact |
|---|---|---|---|---|---|
| 1 | CHANGE | `C-PROMPT.voice` | Listening: "Stop, 0:14", "Listening. Up to 3 minutes." and the send button, on; words appear as recognised; send while listening stops, then sends | Listening: the recording bar only, "Stop" with its clock from 0:00 and "Listening. Up to 3 minutes."; no send, no mic, no "+", no words in the box. New state Typing it up: "Typing it up in English…", said once, over a quiet moving bar that stands still under reduced motion; then the English words land in the box, editable, the cursor at their end | FE |
| 2 | CHANGE | `S-04.states` Speaking | The transcript growing in the box; the row of `C-PROMPT.voice` with the send button, on | No words in the box until Stop; then "Typing it up in English…" and the English words land in the box | FE |
| 3 | CHANGE | `S-04.phone` | After Stop the words are in the box at once | After Stop, where "Stop, 0:14" was (the dock with S3 "Voice first", the box's row typing first), "Typing it up in English…" until the English words land in the box | FE |
| 4 | CHANGE | `S-04B.layout/3` | While recording: "Stop, 0:14", the words as heard, then "Add to your draft", on | "Stop, 0:14" and "Listening. Up to 3 minutes." only; after Stop "Typing it up in English…", then the English words in the box, and "Add to your draft" sends them | FE, copy |
| 5 | CHANGE | `S-03.hero/7` | A finished note waits in the box after any typed words | The same, in English; no "Continue" while recording or while the note is typed up | FE |
| 6 | CHANGE | `L-DRAFT.voice/2` | Words appear in the box as recognised; the final transcript replaces the interim text | Nothing shows while recording; after Stop the whole note is typed up in English in one pass and put in the box, editable | FE, BE |
| 7 | CHANGE | `L-DRAFT.voice/4` | A note in another language is kept as transcribed in that language as "your words" | A draft's note in any language comes back in English, and that English is "your words"; no copy in the spoken language and no fallback; an answer to the review desk keeps its language | BE |
| 8 | CHANGE | `V-ACC.share/18` | The row reads "Stop" with its time, the listening line and the send button, on; after Stop the words wait in the box | No send while recording; after Stop "Typing it up in English…", then the English words wait in the box with the cursor at their end | test |

Boards: `Compose`, `ComposeResume`, `PhoneCompose` and `PhoneComposeResume` changed on the canvas (v116); `reference/prototype/` still holds the v106 boards, as D-0001 says. The "Changed since generation" table at the top of each Tell it copy file carries the new voice rows and wins over its generated states. The Home boards do not draw recording on Home (BLD-C220), so `S-03.hero/7` has no board. "Typing it up in English…" is new copy under "To confirm later".

Read: 02-components/C-PROMPT.md#voice; 04-screens/S-04.md#states, #phone; 04-screens/S-04B.md#layout; 04-screens/S-03.md#hero; 05-logic/L-DRAFT.md#voice; reference/copy/Compose.md, ComposeResume.md, PhoneCompose.md, PhoneComposeResume.md (the voice rows of the table at the top)
Tests: `V-ACC.share/18`, `V-ACC.visual/4`, `V-ACC.visual/6`

---

## D-0001 · 2026-12-07 · canvas v115 · Tell it's bar, Stop while recording, the earlier draft under the box

Summary: Tell it gets a bar on the screen's foot, "Clear" on the left and "Move to Review" on the right, and the first screen has none (DEC-166). While recording, the box's row reads "Stop" with its time, the listening line and the send button, and after Stop the words wait in the box (DEC-167). The card about an earlier draft stands under the box (DEC-168). Already built in r9.1 (BLD-C283, C284, C285), so **Old** is what the pack said before, not what the code does.

| # | Type | ID | Old | New | Build impact |
|---|---|---|---|---|---|
| 1 | CHANGE | `S-04.rules/2` | "Move to Review" at the bottom right of the draft panel, on every Tell it screen | Never on the first screen, and Ctrl/⌘+Enter does nothing there; on `S-04B` it is on the right of Tell it's bar | FE |
| 2 | CHANGE | `S-04.empty/2` | The draft's preview ends with "Your draft needs a little more first." and a disabled "Move to Review" | The preview has neither | FE |
| 3 | ADD | `S-04B.bar/1–2` | none | A bar fixed to the screen's foot at every width (a desk: from the side bar's edge, 73px, the dock's fill; a phone: the dock): "Clear" left; the readiness line (desk only) and "Move to Review" right | FE |
| 4 | ADD | `S-04B.bar/3–4` | none | "Clear" asks in place: "Clear this draft? You won’t be able to open it again." with "Keep it" and "Clear"; focus to "Keep it", back to "Clear" on Keep it or Escape; "Clear" archives the draft and goes Home | FE, BE |
| 5 | CHANGE | `C-DRAFT-PANEL.anatomy` | Footer: a full-width "Move to Review" (56px) with its readiness line | No footer | FE |
| 6 | CHANGE | `C-PROMPT.keys/2` | Ctrl/⌘+Enter moves to Check it when the draft is ready, in Tell it | Only in the conversation (`S-04B`); nothing on `S-04` or Home. `F-A11Y.shortcuts` says the same | FE |
| 7 | CHANGE | `C-PROMPT.anatomy/2` | Silent on it; Capture first had put "Move to Review" there (DEC-125) | "Move to Review" is never in the tool row | FE |
| 8 | CHANGE | `C-PROMPT.voice` | Listening: "the mic pulses"; "a stop control replaces send"; Stopped: the transcript stays | "Stop, 0:14" on the left (named "Stop"), "Listening. Up to 3 minutes.", the send button on at the right; no mic, no "+"; Stop leaves the words in the box with the cursor at their end; send while listening stops, then sends; no pause | FE |
| 9 | CHANGE | `S-04.states` Speaking | The transcript growing in the box; "Listening. Up to 3 minutes." | The same, with the row of `C-PROMPT.voice` | FE |
| 10 | CHANGE | `S-04B.layout/3` | While listening, the conversation's box showed a wave, the words and "Cancel"; help "Listening. Tap the mic again to stop. You can check the words before adding them." | "Stop, 0:14", the words, "Add to your draft" on; help "Listening. Up to 3 minutes." | FE, copy |
| 11 | ADD | `S-03.hero/7` | A finished note on Home went at once | It waits in the box after any typed words; "Continue" sends the typed words and each note as its own message, then opens Tell it | FE |
| 12 | CHANGE | `S-04.phone` | The dock holds the mic and "Move to Review" | The dock is Tell it's bar ("Clear", "Move to Review"); the mic is in the box's own row; typing first, a recording's Stop leads that row. S3 "Voice first" keeps "Type instead" and "Stop, 0:14" in the dock | FE |
| 13 | CHANGE | `S-04.states` Existing draft prompt | A note above the box: "… or start a new one below." | A card under the box and its lines, on the box's edges: "… or start a new one above." Also `L-DRAFT.autosave/6`, `J-RESUME/4` | FE, copy |
| 14 | ADD | `S-04B.layout/5` | none | The banner of `L-DRAFT.autosave/5` keeps 20px from the row under it | FE |
| 15 | CHANGE | `L-DRAFT.autosave/8` | Drafts are archived only after 30 untouched days | "Clear" on Tell it's bar archives a draft at once | BE |
| 16 | ADD | `P-ROUTES.graph` | none | `S-04B` "Clear", then "Clear" → `S-03`, the draft archived | FE |
| 17 | CHANGE | `V-ACC.share/4` | "They look at the draft panel" | "They look at Tell it's bar" | test |
| 18 | ADD | `V-ACC.share/16–19` | none | No "Move to Review" or Ctrl/⌘+Enter on the first screen; the Clear question; the recording row; Home's note waits | test |
| 19 | CHANGE | `V-ACC.resume/3` | Offered "Continue that draft" or "Start a new one" | The same, in a card under the box and its lines | test |

Boards: `Compose`, `ComposeResume`, `PhoneCompose` and `PhoneComposeResume` changed on the canvas (v115). `reference/prototype/` still holds the v106 boards and `manifest.json` their hashes: 21 boards moved on the canvas after v106 with no entry, and refreshing them is its own entry. Each Tell it copy file starts with a "Changed since generation (D-0001)" table that wins over its generated states. The Home boards do not draw recording on Home (BLD-C220), so `S-03.hero/7` has no board.

Read: 04-screens/S-04.md#empty, #states, #rules, #phone; 04-screens/S-04B.md#layout, #bar; 02-components/C-PROMPT.md#anatomy, #keys, #voice; 02-components/C-DRAFT-PANEL.md#anatomy; 04-screens/S-03.md#hero; 05-logic/L-DRAFT.md#autosave; 01-foundations/F-A11Y.md#shortcuts; 00-overview/ROUTES.md#graph; reference/copy/Compose.md, ComposeResume.md, PhoneCompose.md, PhoneComposeResume.md (the D-0001 table at the top)
Tests: `V-ACC.share/4`, `V-ACC.share/16–19`, `V-ACC.resume/3`, `V-ACC.visual/4`, `V-ACC.visual/12`

---

## D-0000 · 2026-11-16 · canvas v106 · Baseline (draft 0)

Summary: the whole pack. Everything in `manifest.json` is at `rev: 1`.

| # | Type | ID | Old | New | Build impact |
|---|---|---|---|---|---|
| 1 | ADD | every module | nothing | as written | FE, BE, contract, test |

Read: `README.md`, then the build order in its section 7.
Tests: all of `V-ACC`.

Design history that shaped this baseline (already folded into the modules; listed so the reasons are not lost):

| Canvas version | What changed | Where it lives now |
|---|---|---|
| v93 | Sending from Home's prompt goes to the conversation, never the empty Tell it | `S-03.hero/3`, `P-ROUTES.graph` |
| v94 | Draft loader: skeletons plus one bar weighted across six services, never pausing | `C-DRAFT-LOADER`, `L-DRAFT.parts` |
| v95 | No coloured side stripes; accents conditioned to 87% chroma; contrast raised; four radii; sidebar navigation; labels above headings removed | `F-COLOR.principles`, `F-SPACE.radius`, `C-CARD.rules/1`, `F-TYPE.rules/2` |
| v96 to v97 | Sorting sections made uniform; similar ideas as a grid three across with yours first | `S-05.parts/2–3`, `C-SIMGRID.grid` |
| v98 | Snackbars and Undo removed; field messages sit under their field | `C-FIELD-MSG`, `P-DECISIONS.taken/12` |
| v99 | Merging is a request to the other lead; the review desk can merge and team sharers up | `L-MERGE`, `S-H2B`, `C-SHEET-MERGE` |
| v100 | Team-up sheet: one button; "Bring your ideas along" is a collapsed multi-select with nothing chosen. The Ones on Home move with the wheel | `C-SHEET-TEAMUP`, `C-DROPDOWN`, `C-ONES-FAN.behaviour/4` |
| v101 | Ones cards 12px apart when spread; crew cards move like a pack of cards; "Find your crew" on one line | `C-ONES-FAN.behaviour/2`, `C-CREW-DECK.behaviour`, `S-H2.title` |
| v102 | Wall impact tiles share one build; Just in can be sorted four ways and pages 5 at a time | `S-WALL.impact`, `S-WALL.justin`, `L-WALL.justin` |
| v103 | Reviewer can preview a similar idea in a pop-up; merge sheet has one button | `C-PREVIEW`, `C-SHEET-MERGE` |
| v104 | Reviewer's panel scrolls on its own with its button pinned | `S-R2.panel` |
| v105 | Reviewer's main path is to decide; asking first is optional and collapsed | `S-R2.panel/1–2`, `L-REVIEW.panel` |
| v106 | Reviewer's panel starts level with "Listen to the whole idea" | `S-R2.layout/3` |
