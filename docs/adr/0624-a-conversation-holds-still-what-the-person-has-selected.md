---
title: ADR 0624 — A conversation holds still what the person has selected
description: While part of a reply is selected its words stay as they are and the view does not scroll; what is written meanwhile shows once the selection goes, and Markdown's components are made once so a render replaces no text.
---

- Status: Accepted
- Date: 2026-12-26
- Scope: the conversation view shared by the dashboard's Chat, Live's panel and Ranyar's Ask and agent sessions; checked in Chromium with real long presses, not yet on an Android device; Task T-ejd1s
- Related: [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md), [ADR 0625](0625-a-long-press-on-a-link-in-ranyar-offers-to-open-copy-or-share-it.md), [Android](../android.md#page-by-page), [dashboard](../dashboard.md)

## Context

The owner could not select text in Ranyar's chats.
A long press did select a word, and the next render took the selection away:

- `Markdown` gave `react-markdown` a new map of component functions on each render.
  To React each new function is a new component type, so it removed every paragraph, list and link of every message and made them again.
  A selection goes with the nodes it is in.
- A session polls its trail every 2.5 seconds and renders after each poll; a reply being written renders at each token.
- In a reply being written, React also sets a growing text node's whole value, which moves a selection's ends in that node to its start.
  Stable components alone do not help there.
- A view that follows the latest words scrolls the selected ones away from the finger.

On the unfixed page, a browser test that holds a word down saw it selected and then gone, both in a session and in Ask.

## Decision

- **Markdown's components are made once**, for the module.
  A link maker such as the Board's Task links reaches them through a React context.
- **A reply's text holds while part of it is selected.**
  It keeps the words it had, says below them that more was written, and shows the rest once nothing in it is selected.
  Other replies, tool calls and messages go on.
  Words that do not continue the held ones, such as another chat's in the same place, show at once.
- **The view does not follow the latest words while something in it is selected**, and goes to them once the selection goes, if the reader was there.
  The person's own send still goes to the latest turn.

This holds on every device, since the view is shared.

## Rejected alternatives

- **Stable components alone:** they keep a selection in a finished message, not in the words being written, where the Task asks for it too.
- **Setting the selection again after each render:** the Markdown around it can change as text arrives (a closing `**`, a list that loosens), so its ends would have to be found again in new nodes at each token.
- **Holding the whole conversation:** an agent's request or a finished tool call would wait behind a forgotten selection.

## Consequences

- A selection left in a reply on the desktop holds that reply until the person clicks elsewhere; the line below it says so.
- **Copy** under a reply takes the whole text, held or not.
- A render keeps the elements of the text that did not change.

## Invalidation conditions

- If React or the Markdown renderer appends to a text node in place, then a selection survives a growing text and the hold can go.
- If people report replies that seem stuck, then narrow the hold to the paragraph selected.

## Validation

`imprint/ui/tests/satellite-select.spec.ts` holds a word down with Chromium's own long press, in a session whose agent writes on and in a reply being written, and checks that the selection stays, the view stays, and the rest shows afterwards.
The first two failed on the page before this change.
They pass in Playwright's headless shell and in full Chromium.
Android's selection handles and its floating **Copy** were not checked: no device was connected.
