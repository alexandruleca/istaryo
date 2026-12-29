---
title: ADR 0695 — Android's Back runs the page's own Back before it leaves Ranyar
description: The page tells the app whether it shows something to go back from, and on Android's Back closes the dialog on top or presses its own visible Back button; only a page without one leaves the app, with Android's own preview of the home screen.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: the Android app, Istaryo Ranyar, and the pages it shows
- Related: [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) (how the pages are reached), [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) (the desktop's components in the app), [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) (coming back takes the PIN), [ADR 0672](0672-ranyars-settings-are-one-page-whose-list-says-how-each-stands.md) (Settings), [Android](../android.md#how-it-fits-the-screen)

## Context

Ranyar's pages have their own Back: an open chat, an agent's session, a part of Settings on a phone.
Android's Back left the app from any of them, because the activity took it only while its lock screen asked for the PIN (T-pc4cd).
Leaving costs the PIN on the way back and closes the page, so a gesture people make without thinking lost their place.

The page is one document. Which part is open is React state in many components, some of them the desktop dashboard's own, and there is no browser history to step through.

From Android 13 the system asks an app ahead of time whether it takes Back.
Only where no callback is enabled does it preview the home screen during the gesture, so the app has to know before the person swipes, not after.

## Decision

- **A button that goes back carries `data-back`.** On Back, the page presses the innermost one that shows, exactly as a tap on it would.
- **What lies on top goes first.** In the dialog or menu on top, its own `data-back` is pressed, and without one it gets Escape, which closes it if it may be closed. The page under it stays as it is.
- **The page tells the app whether it can go back,** with a `back` prompt, `on` or `off`, each time that changes.
  `back.ts` watches the document for it, so no page has to report anything.
- **The app's callback is enabled only while the page can go back and no lock lies over it.**
  On Back it sends the page a cancelable `ranyar-back` event; a page that had nothing left to go back to leaves the event alone, and the app is left as before.
- **The lock screen stays first.** Back cancels a PIN asked over the open page, and leaves Ranyar from the PIN that opens it.
- **Each window keeps this for itself.** Android opens Ranyar in a second window when its assistant is called over it, and the first one locks behind it.
- **Echo's windows over other apps are not touched:** Back closes them, as before.

## Rejected alternatives

- **An entry in the browser's history for each step, and `WebView.goBack()`.** Every component with its own Back, the desktop's too, would have to push an entry and take it out again when its own button is pressed. A step forgotten in either direction would make Back do nothing or go twice.
- **A callback that is always on and asks the page at each Back.** Simpler, but Android would then never preview the home screen, also not on Home.
- **Each page registers what Back does.** The buttons already say it, are already right for each width, and are what the tests press.
- **From a page without a Back, go to Home before leaving.** The task keeps leaving for a page that has none, and the bottom bar already leads to Home.

## Consequences

- Back from a page never costs the PIN while that page has somewhere to go back to.
- A new page with a Back button needs `data-back` on it, or Android's Back leaves the app from there as it did before.
- On a tablet, where a session shows no Back because the rail leads on from it, Back leaves the app.
- An element that shows as a dialog but does not close on Escape swallows Back, as it does the Escape key.
- The app watches its page's changes; it looks at most every 50 ms and prompts only when the answer changed.

## Invalidation conditions

- If the app's pages get addresses of their own in the browser's history, then Back steps through that history and `data-back` goes.
- If the page's watching shows up as slow scrolling or typing on a device, then the pages report their state themselves.

## Validation

- `satellite-shell.spec.ts` goes back from a chat, a session, a Task and a part of Settings on a phone, closes a sheet before the session under it, closes a tablet's menu, leaves from the pages under each, and checks that an ordinary browser is never asked.
  `satellite-artifact-viewer.spec.ts` leaves the full screen, a screen opened alone, the sheet and the Artifact in that order, and `satellite-notes.spec.ts` an open note.
  Without the page's half, the six tests that go back failed.
- `LockScreenTest` reads that the app's callback is off under a lock and off for a page that did not say it can go back.
- On an Android 16 x86_64 emulator with gesture navigation: Back went from a part of Settings to the list, closed the keyboard, then a dialog, went from a note to the list with its text kept, cancelled a PIN asked over the page, and left Ranyar from Settings, Reminders, Notes and the opening PIN.
  Held halfway, the gesture previewed the home screen from the list of settings and not from a part of it.
  Echo's window over the home screen closed on Back. Called over Ranyar, Echo listened in a second window, where Back ended the talk first and then the window.
- Not run: a physical phone or tablet, an agent's session in the app itself, and three-button navigation.
