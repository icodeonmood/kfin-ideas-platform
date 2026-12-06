# PhoneComposeResume: copy and controls per state

Generated from the prototype board `reference/prototype/PhoneComposeResume.dc.html`, rendered at 390px wide with reduced motion on.
Each state is one tweak option on the board, changed one at a time from the default. Text is exactly what the board shows.

## Changed since generation (D-0001, canvas v115; D-0002, canvas v116)

The states below were generated from the v106 board. Where they disagree with this table, this table wins (DEC-166, DEC-167, DEC-168, DEC-169).

| Where | Copy, exactly | Control |
|---|---|---|
| The dock | Clear, then Move to Review. "Say it instead" leaves the dock for the box's own row, at the right of the count line | button Clear; a Move to Review, href=PhoneReview.dc.html when ready, else button, aria-disabled=true; button Say it instead |
| The dock, after Clear | Clear this draft? You won’t be able to open it again. | text, labels the group |
| The dock, after Clear | Keep it | button, focused when the question opens |
| The dock, after Clear | Clear | a, href=PhoneHome.dc.html |
| State Speaking (S3 Type first), the box's row | Stop, 0:14 (the button's name is "Stop"), then Listening. Up to 3 minutes.; no words as heard in the box, and no mic; the dock stays as it was: empty on the first screen, Clear and Move to Review once the draft has its first message (DEC-166). With S3 Voice first the dock still reads Type instead and Stop, 0:14 | button Stop |
| After Stop (S3 Type first), the box's row | Typing it up in English… over a quiet moving bar (still under reduced motion), in Stop's and the count line's place. Then the words land in the box in English, editable | text; said once by the box's status (role=status, hidden) |
| After Stop (S3 Voice first), the dock | Typing it up in English… over the quiet bar, in place of Type instead and Stop. Then the words land in the box in English, editable; the dock is empty, as on the first screen, and Start my draft sends them (DEC-166) | text; said once by the box's status (role=status, hidden) |

## Default state

Screenshot: `reference/shots/PhoneComposeResume.jpg`

Headings: H1: What’s getting in your way?

### Text, top to bottom

```
Save and close
Saved at 1:40 pm
Step 1 of 3 Tell it
Next: check it
Picked up where you left off.
Last saved on your phone, Friday 8:42 pm.
Start a new one instead
What’s getting in your way?
What happens, who it affects, how often. Any language. At least 30 characters, and no fix needed.
Distributors ring the branch to ask why an SIP registration is stuck. IRIS shows Pending with no reason, so we raise a ticket and wait two or three days. This happens about 15 times a week at our branch.​
Describe the problem
Enough to work with
Already attached. You can add more on the next step.
sip-pending-screen.jpg
Checked
Nothing is shared until you send it. Saved as you go, here and on your computer.
Distributors can’t see why an SIP registration is stuck
3 sortings, 1 photo attached
Move to Review
```

### Controls

| Element | Label | Attributes |
|---|---|---|
| a | Save and close | href=PhoneHome.dc.html |
| button | Start a new one instead | type=button |
| textarea | For example: the rejection SMS only gives a code, so investors call the branch to ask what it means. |  |
| button | Distributors can’t see why an SIP registration is stuck 3 sortings, 1 photo attached | type=button, expanded=false |
| button | Say it instead | type=button |
| a | Move to Review | href=PhoneReview.dc.html |

## State: `simulatorS1=Interview`

Screenshot: `reference/shots/PhoneComposeResume__simulators1-interview.jpg`

Announced (role=alert or status): status: Saved at 1:40 pm

Text is the same as the default state (the difference is visual or in timing; see the screenshot).

## State: `simulatorS3=Voice first`

Screenshot: `reference/shots/PhoneComposeResume__simulators3-voice-first.jpg`

Announced (role=alert or status): status: Saved at 1:40 pm

Text is the same as the default state (the difference is visual or in timing; see the screenshot).

## State: `hidden=One`

Screenshot: `reference/shots/PhoneComposeResume__hidden-one.jpg`

Announced (role=alert or status): status: Saved at 1:40 pm

Text is the same as the default state (the difference is visual or in timing; see the screenshot).

## State: `loader=Slow similar ideas`

Screenshot: `reference/shots/PhoneComposeResume__loader-slow-similar-ideas.jpg`

Announced (role=alert or status): status: Saved at 1:40 pm

Text is the same as the default state (the difference is visual or in timing; see the screenshot).

## State: `loader=Held for review`

Screenshot: `reference/shots/PhoneComposeResume__loader-held-for-review.jpg`

Announced (role=alert or status): status: Saved at 1:40 pm

Text added:

```
Building your draft
2 of 6 ready, about 2 seconds left
```

Text removed:

```
Distributors can’t see why an SIP registration is stuck
3 sortings, 1 photo attached
```

Controls new or changed in this state:

| Element | Label | Attributes |
|---|---|---|
| button | Building your draft 2 of 6 ready, about 2 seconds left | type=button, expanded=false |
| button | Move to Review | type=button, disabled=true |
