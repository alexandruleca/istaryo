---
title: ADR 0584 — A spot in a box's gap names the content beside it
description: When the person's place, their pointer, or a spot for a Comment, Annotation or ping falls in a gap of a box that holds no text of its own, the spot names the nearest content inside that box, at its edge, rather than a fraction of the box, so a visitor whose window lays the page out at another width lands on the same content.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0426](0426-presentation-followers-see-their-own-copy-at-the-persons-place.md) — which element the place and the pointer name when they fall between blocks
- Related: [ADR 0585](0585-the-persons-pointer-scrolls-a-box-that-a-followers-copy-scrolls-sideways.md) (the pointer in a box that scrolls sideways), [ADR 0425](0425-presentation-visitors-share-their-pointers-and-pings-through-the-persons-device.md) (content-anchored spots), [ADR 0417](0417-the-person-and-public-link-visitors-comment-on-artifact-versions.md) (the pin protocol's spots)

## Context

On 2026-12-23 the owner reported: "when i present on desktop and someone on mobile views the presentation everything is off because the content is different".

ADR 0426 keeps a following visitor's own copy at the person's place by content: the bridge (`imprint/artifacts/present.js`) sends the element at the top of the person's view, in the middle across, and the element under their pointer, each as a path from the body and a point as fractions of that element's box.
It takes the topmost element `elementsFromPoint` gives there.
When the point is in a margin between two paragraphs, a grid's gap or a card's padding, that element is the box around them, most often `main`, and the spot is a fraction of that box's whole height.
A phone lays `main` out about three times as tall, with its parts in other proportions, so the same fraction lands in another section.
ADR 0426's first invalidation condition foresaw this: "If following in the copy often leaves visitors at other content than the person's ..., anchor the place by more than the element at the top".

Measured on 2026-12-23 with `cmd/share/testdata/measure-follow.mjs`, with the person at 1280 by 800 and the visitor at 390 by 844 in headless Chromium, on pages the owner shared through Public links: the person scrolls through the page in 120-pixel steps, the visitor's copy is brought to the place as the pin tool brings it, and the place counts as off when the text at the top of the visitor's view is not under the same heading as the person's.
The pointer counts as off when the text nearest it in the copy is more than 250 characters from the text under it at the person's.
The pointer is sampled over a grid of 35 points in the person's view at each step.

| Page | Place under another heading | Pointer off by more than 250 characters | Pointer past the phone's edge |
| --- | --- | --- | --- |
| A-vqzz5 (presented 2026-12-23 13:25) | 1 of 100 | 8% | 10% |
| A-h26zc | 9 of 84 | 14% | 19% |
| A-j6r25 (a desktop-only sticky contents list) | 12 of 194 | 8% | 3% |

Every place that landed a whole section away named `main:nth-of-type(1)` and a fraction of it, for example `y=0.4433` at the person's heading "Sesiune nouă de pe telefon", which put the phone under "Prima dată: împerecherea telefonului".
Nearly every far pointer named `main` as well (252 of A-vqzz5's misses).
The pointer past the phone's edge is [ADR 0585](0585-the-persons-pointer-scrolls-a-box-that-a-followers-copy-scrolls-sideways.md)'s case.

## Decision

- **A point in a box's gap moves into the content nearest it.**
  When the element found at a point holds no text of its own (only elements) and the point lies in none of its children, the spot names a child instead, and then that child's child, until the element holds text of its own, has no children with a box, or is content whole.
  Content whole: a picture or a frame (`img`, `picture`, `svg` and any SVG or MathML element, `canvas`, `video`, `iframe`, `object`, `embed`) or a form control (`input`, `select`, `textarea`, `button`).
  The child is the one nearest the point. It skips children that are fixed or sticky, have no box, are hidden (`visibility: hidden`) or see-through (`opacity: 0`), or are empty: no element children and no text, such as a backdrop laid over its box. It also skips those that are never content (`script`, `style`, `template`, `noscript`, `link`, `meta`, `br`). The earlier child wins a tie.
  The point is brought to that child's box, so the spot's fractions say where along its edge it was.
- **The place takes the block below.**
  For the person's place at the top of the view, the child is the first in reading order of the nearest that reach below the top line: in a margin above a heading, the heading at its top; in the gap above a row of cards, the row's first card, which a phone that stacks them shows first.
- **One rule in each tool.**
  The bridge's place and pointer, and the pin tool's spots (a Comment's or an Annotation's spot, a visitor's pointer and ping), go through the same `settle` function in `present.js` and `pin.js`; `tests/test_artifacts_origin.py` keeps the two copies equal.
  Text in an element of its own, pictures, SVG and passages are anchored as before.
- **The wire is unchanged.**
  A spot is still `{type: "element", path, x, y}`; it names another element and its fractions are at the edge.
  A viewer, pin tool or server of any release reads it as before.

## Rejected alternatives

- **Following such pages in the Exact view**, the other remedy ADR 0426's invalidation condition names.
  At a phone's width the person's 1280-pixel window is drawn at 0.30 of its size (ADR 0426), which is what the owner asked to be rid of on 2026-12-13.
- **Passing a block of which only its last line is left at the top**, for what follows it.
  Tried and measured on the same pages: the place then fell under another heading more often (A-vqzz5 4 of 100, A-h26zc 2 of 84, A-j6r25 9 of 194, against 1, 1 and 2 without it), because it also passes the last line of a heading or paragraph that the person still shows.
- **Preferring, of two columns side by side, the one that reaches further below the top** when only the other's last line is left.
  Tried: it changed no measured place, because a grid lays its items out as tall as their row, so the short column's box reaches as far as the long one; only its text ends early. It was removed.
- **Anchoring the place and the pointer as a passage of text.**
  Weighed: `settle` already keeps the miss within one block (median distance of the pointer's text 0 to 7 characters in the measurements above), while a passage would need the pin tool to read the page's text for every pointer it locates. It would also need `top` and the viewer's pointer to take passages, which today's pin tools and viewers refuse.

## Consequences

Measured after the change on the same pages and in the same way, with [ADR 0585](0585-the-persons-pointer-scrolls-a-box-that-a-followers-copy-scrolls-sideways.md)'s scroll applied:

| Page | Place under another heading | Pointer off by more than 250 characters | Pointer past the phone's edge |
| --- | --- | --- | --- |
| A-vqzz5 | 1 of 100 | 0% | 0% |
| A-h26zc | 1 of 84 | 3% | 0% |
| A-j6r25 | 2 of 194 | 2% | 0% |

What is left is content the desktop shows side by side and a phone stacks.
The place is taken in the middle across, so a follower is brought to the item in the middle of a row of mock-ups, and to the long column when only the short column's last line is left beside it: the phone then shows the rest of the long one before the next section.
A spot in a gap is drawn at the edge of the content beside it, up to a gap's width from where the person clicked or pointed, also on the person's own page for a new Comment.
Comments made before keep their spots; one that names a box with a fraction is found where it was.
Finding the place or pointer looks at the children of each box it passes through, a box's rectangle and position for each nearer child, at most every 100 ms.

## Invalidation conditions

- If following still leaves visitors under another heading than the person's on more than one place in twenty, measured as above on pages people present, anchor the place by the text at the top (a passage) and make `top` take passages.
- If people point in gaps on purpose (a margin note beside a paragraph) and need the exact spot kept, keep the clicked point for Comments and settle only the place and pointer that visitors follow.
- If pages lay out content in columns that a phone reorders rather than stacks, choose the place by reading order across the row rather than in the middle across.

## Validation

Built under Task T-73e82 on `task/73e82-follow-content-anchors` and checked on 2026-12-23 in WSL2 (Linux), Chromium 1248 headless:

- `cmd/share/testdata/follow-checks.mjs` (`--only follow`): a page with margins between blocks, three cards in a row that a phone stacks and a table wider than a phone. The person's place and pointer are found by the bridge's own code in a 1280 by 800 window, and a 390 by 844 visitor is brought, through the viewer and pin tool, to the first card when the top of the person's view is in the gap above the row, and to the "Compare" heading when it is in the margin above it. The person's pointer in the gap between two cards is drawn on the nearer card. With origin/dev's bridge (52b42eeb) these checks failed: the place named `main:nth-of-type(1)`, and the phone showed "Paragraph 3" instead of the heading. All 37 follow checks passed with the change.
- `imprint/ui/tests/artifact-present.spec.ts`: the bridge in the dashboard names the heading below a margin, the first card below a grid's gap, and the nearer card at its edge for a pointer in the gap; with origin/dev's bridge the place named `main:nth-of-type(1)`. That file, `artifact-present-presence.spec.ts` and `artifact-comments.spec.ts` passed (47 tests).
- `tests/test_artifacts_origin.py`: `settle` and `ownText` are the same in the bridge and the pin tool, and so are `WHOLE` and `UNSEEN`; the present script holds no address.
- The share browser suite's presence (36), presentations (119), decks (33) and canvas (34) checks passed; `go test ./cmd` for the relay's comment, share, pin and viewer tests passed, the two copies of `pin.js` byte-identical.
- The measurements above came from `cmd/share/testdata/measure-follow.mjs`, which cuts the bridge's spot code out of `present.js` and the pin tool's `reveal` out of `pin.js` (those of origin/dev for the first table), run on the stored files of Versions A-vqzz5 v2, A-h26zc and A-j6r25.
- An independent review of the branch found that the child could be an empty backdrop or a hidden panel; the filter above came from it, and the dashboard spec's backdrop case fails without it (the pointer named the backdrop).

Not verified: Safari and Firefox, a real phone, and the desktop app's dashboard.
