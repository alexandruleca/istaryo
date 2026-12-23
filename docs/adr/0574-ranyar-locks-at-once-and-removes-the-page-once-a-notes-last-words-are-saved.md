---
title: ADR 0574 — Ranyar locks at once and removes the page once a note's last words are saved
description: As Ranyar leaves the screen it hides and locks the page at once, asks it to save its Notes, and removes it and its loopback server when the page says so or after one second.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: Checked by JVM tests of the wait and Playwright tests of the page's hook; the Activity and WebView together still need the tablet check in Task T-vbhfc.
- Amends: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) — when a stopped Activity destroys the WebView and closes its server
- Related: [ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md) (Notes on the phone), [ADR 0571](0571-ranyar-keeps-a-file-input-until-the-person-unlocks-again.md) (the page kept for a file picker), [Android](../android.md#unlock)

## Context

A Note is saved 800 ms after the last key, and when its page goes away.
Android's `onStop` destroyed the WebView and closed the loopback server that takes the save in the same step, so words typed in the last second could be lost ([ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md) recorded this).
ADR 0518 requires that the dashboard is not seen again without an unlock.

## Decision

Leaving the screen still locks Ranyar at once: the page is hidden, the unlock button is back, and the Activity lets go of the page, so its prompts, pickers and downloads are refused and no unlock can bring it back.
Only the removal of that hidden WebView, and of its server, waits.

- The app calls the page's `window.ranyarSaveNotes()` through `evaluateJavascript`.
  It saves every Note with unsaved words, as leaving the page does, and ends when each is saved or refused.
- The page then answers with a `notes-saved` prompt, the one prompt a page being removed may send, and the app removes the page.
- A page without the hook, as before Notes was opened, is removed at once.
- After one second the page is removed whatever it did, also when it hangs.
- A page kept for a file picker (ADR 0571) that is then closed is removed at once, because its server already refuses it.

## Rejected alternatives

- **Rely on the save the page sends with `keepalive` as it goes away:** the server that takes it closes in the same step, which is how words were lost.

## Consequences

- Words typed just before Home are saved when the phone's store answers within a second.
  A slower store or a hung page can still lose them.
- For up to a second after the app leaves the screen, the hidden page keeps running and its server answers it.
  An unlock in that second opens a new page on a new server beside it.

## Invalidation conditions

- If saves on a device take longer than a second, then measure them and reconsider the limit.
- If Android stops running a hidden WebView's scripts at `onStop`, then ask for the save in `onPause`.

## Validation

- The JVM tests ran the wait on a fake clock: answered, never answered, hung before taking the request, and nothing to wait for.
- On Linux, headless Chromium ran the hook with words typed just before it, with the save held back, and with a save the store refused.
- Not run: `onStop`, the prompt from a hidden WebView and the removal on Android hardware or an emulator (T-vbhfc).
