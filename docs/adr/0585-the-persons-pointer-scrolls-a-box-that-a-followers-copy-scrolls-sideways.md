---
title: ADR 0585 — The person's pointer scrolls a box that a follower's copy scrolls sideways
description: While a following visitor's copy is kept at the person's place, the person's pointer inside a box that scrolls sideways in that copy, such as a wide table on a phone, scrolls that box so the pointer is in its visible part; the view itself never moves for it, and once the visitor moves on their own nothing does.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0426](0426-presentation-followers-see-their-own-copy-at-the-persons-place.md) — what of the person's input reaches the copy: their pointer may scroll a box sideways
- Related: [ADR 0584](0584-a-spot-in-a-boxs-gap-names-the-content-beside-it.md) (the spots the place and pointer name)

## Context

On 2026-12-23 the owner reported that a phone following their desktop Presentation was "off".
Besides the place landing on other content ([ADR 0584](0584-a-spot-in-a-boxs-gap-names-the-content-beside-it.md)), the person's pointer was often not on the phone at all: a table wider than a phone sits in a box of its own that scrolls sideways (`overflow-x: auto`), as the pages agents publish lay their tables out.
At 1280 pixels the person points at a cell of the fourth column, and in the visitor's 390-pixel copy that cell lies past the box's visible part.
The viewer draws the person's pointer at the cell, which is at or past the phone's right edge, over other content of the table.

Measured with the person at 1280 by 800 and the visitor at 390 by 844 on pages the owner shared: of the person's pointer positions sampled over their view, 10% on A-vqzz5, 19% on A-h26zc and 3% on A-j6r25 fell past the phone's edge, every one in such a box (`cmd/share/testdata/measure-follow.mjs`).
ADR 0426 replays no input in the copy: only the place and the pointer reach it, as spots of content, and the pin tool keeps the place at the top of the view until the visitor's own wheel, touch, key or click.

## Decision

- **The pointer reveals itself in a box that scrolls sideways.**
  On each move of the person's pointer, while the viewer holds the person's place in the visitor's copy, it sends the pin tool `{type: "reveal", pin}` with the pointer's element spot.
  The pin tool scrolls each box around that element that scrolls sideways, from the innermost out, when the spot is within 48 pixels of the box's visible edge or past it, so that the spot is in the middle of what the box shows, gliding there.
  A right-to-left box is scrolled within its own range, from 0 down to minus its overflow.
  An outer box is judged while an inner one may still glide, and the next move of the pointer settles it.
- **Never the view, never against the visitor.**
  `reveal` scrolls only boxes inside the page, sideways; the view's place is `top`'s alone.
  The pin tool acts on `reveal` only while it keeps the person's place: once the visitor's own wheel, touch, key or click ends the hold, it does nothing until the person's next place brings them back.
- **Old and new meet without harm.**
  A pin tool from before ignores `reveal`, and the pointer is drawn where it was before; the dashboard and the wire do not change.

## Rejected alternatives

- **Drawing the pointer at the box's edge**, as the viewer draws a pointer above or below the view as a tag at that edge (ADR 0426).
  Measured with the viewer's `reveal` removed: the pointer sat at x = 390, the phone's edge, over another column, and the visitor could not see the cell the person was talking about.
- **Scrolling the box for every visitor following, also one looking around.**
  ADR 0426 gives a visitor who moved on their own their view until the person moves the place; scrolling a table under their finger would take it back. The check below fails when the pin tool ignores the hold.
- **Revealing the pointer in boxes that scroll up and down as well.**
  The place's own hold already scrolls every box around the place (`top`), and a second scroll of the same box toward the pointer could pull the place out of view; no measured miss was in such a box.

## Consequences

The person's pointer on a column past a phone's width is on the phone, and the table glides to it as the person points.
A visitor sees the table move by itself while they follow and have not touched the page; it stops once they do.
The viewer sends one `reveal` for each pointer move it draws, at most ten a second; the pin tool reads the computed style of each box around the pointer's element.

## Invalidation conditions

- If visitors find the table moving under them unwelcome (feedback, or Follow switched off right after a reveal), reveal only when the person dwells on a spot, or ask before scrolling.
- If pointer misses appear inside boxes that scroll up and down, extend `reveal` to them with the place's hold taking precedence.

## Validation

Built under Task T-73e82 on `task/73e82-follow-content-anchors` and checked on 2026-12-23 in WSL2 (Linux), Chromium 1248 headless:

- `cmd/share/testdata/follow-checks.mjs` (`--only follow`): the person at 1280 by 800 points at a cell of a table's last column, found by the bridge's own code; in a 390 by 844 visitor's copy the table scrolls sideways (from 0 to 548 pixels), the view does not move, and the person's pointer is drawn on the cell inside the phone. After the visitor scrolls the table back with their own wheel, the person's pointer on another cell of that column leaves it at 0.
- Mutations, each failing one of those checks and reverted: the viewer sending no `reveal` (the pointer drawn at x = 390) and the pin tool revealing without the hold (the table scrolled to 548 after the visitor's wheel).
- All 37 follow checks, and the presence (36), presentations (119), decks (33) and canvas (34) checks of the share browser suite passed; `go test ./cmd` for the relay's comment, share, pin and viewer tests passed, the two copies of `pin.js` byte-identical.
- On A-vqzz5, A-h26zc and A-j6r25, `cmd/share/testdata/measure-follow.mjs`, which applies the pin tool's `reveal`, found no pointer past the phone's edge (before: 10%, 19% and 3%).
- Not run: a right-to-left table (an independent review found the first version clamped its scroll to 0 there; it now keeps to the box's own range).

Not verified: Safari and Firefox, a real phone's touch scrolling of the table, and the desktop app's dashboard.
