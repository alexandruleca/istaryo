---
title: ADR 0625 — A long press on a link in Ranyar offers to open, copy or share it
description: Ranyar's page answers the WebView's contextmenu event on a link with its own menu; Open does what a tap does, Copy copies the address as written, and Share asks the app through a share-link prompt to open Android's share sheet for one web address.
---

- Status: Accepted
- Date: 2026-12-26
- Scope: every link of Ranyar's page, outside Artifact frames; the menu is checked in Chromium, Android's share sheet not yet on a device; Task T-ejd1s
- Related: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md), [ADR 0553](0553-the-phone-serves-an-artifacts-files-to-its-frames-under-a-per-version-key-at-an-opaque-origin.md), [ADR 0624](0624-a-conversation-holds-still-what-the-person-has-selected.md), [Android](../android.md#page-by-page)

## Context

The owner asked to select "text and links etc" in Ranyar's chats.
Chromium selects no text when a link is held down: it sends the page a `contextmenu` event, and where links can be dragged by touch it first starts a drag and sends the event only after it.
A browser then shows its own menu; an Android WebView has none.
The page cannot reach Android's share sheet: the WebView has no `navigator.share`, and the page's one way to the app is the prompt that `MainActivity` answers for its own address only (ADRs 0518, 0553).

## Decision

- **One menu for every link of the page**, at the finger, with the link's address and **Open link**, **Copy link** and **Share link**.
  The page listens for `contextmenu` and stops the drag of a link.
  A place in the page itself and a file to save get no menu.
- **Open does what a tap does.**
  It clicks the link, so one place decides where links go.
- **Copy** copies the address as the message has it.
- **Share asks the app** with `window.prompt("share-link", address)`.
  `PageLoads.shares` takes one `http` or `https` address of at most 8192 characters and nothing else; the app then opens Android's share sheet, where the person picks who gets it.
  Another kind of link has no Share.

## Rejected alternatives

- **A long-press timer in the page:** Chromium already times the press, tells it from a scroll and reports it.
- **Android's own context menu for the WebView:** it would need its own way to open Ranyar's pages, while the page already decides that for a tap.

## Consequences

- The app answers one more prompt, and through it the page can put a web address in front of the person to share; nothing leaves until they pick an app.
- Picking an app covers Ranyar, which locks as it does whenever it leaves the screen.

## Invalidation conditions

- If a WebView release stops sending `contextmenu` for a held link, then time the press in the page or take it from the WebView's own long click.
- If WebView gains `navigator.share`, then use it and drop the prompt.

## Validation

`imprint/ui/tests/satellite-select.spec.ts` holds a link down in Playwright's headless shell and in full Chromium, whose touch drag starts first, and checks the three choices, the clipboard, the prompt's address and that Open is a tap.
`SatelliteTest.onlyAWebAddressIsShared` checks what the app shares.
The menu and the share sheet were not checked on an Android device: none was connected.
