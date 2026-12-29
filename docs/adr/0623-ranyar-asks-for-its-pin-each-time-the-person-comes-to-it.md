---
title: ADR 0623 — Ranyar asks for its PIN each time the person comes to it
description: What one entry of Ranyar's PIN covers ends when the app leaves the screen, so opening it, coming back to it and a share from another app take the PIN each time; the half hour counts only for agent actions while Ranyar stays on screen.
---

- Status: Amended
- Date: 2026-12-25
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) — what ends the half hour, and what one entry covers
- Amended by:
  - [ADR 0659](0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md) — an entry also covers Echo over other apps, after Ranyar is left
  - [ADR 0693](0693-the-person-chooses-how-long-ranyars-pin-counts.md) — the half hour is the time the person chose
- Related: [ADR 0571](0571-ranyar-keeps-a-file-input-until-the-person-unlocks-again.md) (a file picker), [ADR 0593](0593-ranyar-locks-at-once-and-removes-the-page-once-a-notes-last-words-are-saved.md) (what leaving the app does), [threat model](../threat-model.md#a-satellite-device)

## Context

ADR 0622 let one PIN cover opening Ranyar, shares and agent actions for half an hour, also after the person left the app or Android ended it.
Whoever picked up the unlocked device within that time could open Ranyar and act on agents.

The owner asked the same evening, before a release had it, that the app ask for the PIN every time it comes from the background, is opened again, or is on screen when the device is unlocked (T-g71dy).

## Decision

- **Leaving Ranyar ends what the last PIN covers.**
  Ranyar is left once none of its screens shows: the person went to another app or the home screen, or the screen went off.
  The next opening asks for the PIN.
- **The half hour is for agent actions, starts and automode while Ranyar stays on screen.**
  After it, the next of these asks, as in ADR 0622.
- **It is never written to disk,** so it ends with the app's process and with a restart.
- **Ranyar's own camera for a share code is part of Ranyar.** Coming back from it does not ask, and Android making the screen anew, as when the theme changes, does not either.
  Android's file picker and camera app are other apps: coming back from them asks, and the draft is kept (ADR 0571).
- **A share from another app asks after Send,** since Ranyar is not on screen then.
  That entry is for the share alone.
  Beside an open Ranyar in a split screen the last PIN counts for it too.

## Rejected alternatives

- **Ask for each agent action as well:** the first request was to stop that, and the owner did not take it back.
- **Allow a few seconds away without the PIN:** the request says every time.

## Consequences

- Someone who picks up the unlocked device meets the PIN, unless Ranyar is on screen at that moment. Then they can act on agents until half an hour after the last PIN.
- Someone who goes back and forth between Ranyar and another app enters the PIN each time.
- Sending several shares in a row takes the PIN for each.

## Invalidation conditions

- If a device keeps Ranyar running on screen while it is locked, then the lock of the device must end the entry by itself.
- If entering the PIN after each file or picture for a message turns out to be too much, then the picker Ranyar opened itself may count as part of Ranyar.

## Validation

- `AppPinTest` covers the half hour within one run of the app, its end when Ranyar is left and when the app ended, that it is not kept on disk, and what counts as left: the camera and a screen made anew do not.
- `LockScreenTest` checks that the whole app shares one PIN and that leaving ends what it covers.
- On an Android 16 x86_64 emulator, a debug build asked after the home screen, after another app, after the screen went off, after leaving from the scanner, for a share right after the PIN, for Ranyar after that share, and after the process was stopped.
  There it did not ask for an agent action while Ranyar stayed on screen, after a theme change, or after a scan, which a stand-in activity returned and which then went on to pair.
- Playwright covers what **Devices → Unlocking** says.
- There, a file picked for a message arrived in the kept page after the PIN, and Ranyar opened while a share was on its way asked for itself.
- Not run: a physical phone or tablet, a split screen and the camera app.
