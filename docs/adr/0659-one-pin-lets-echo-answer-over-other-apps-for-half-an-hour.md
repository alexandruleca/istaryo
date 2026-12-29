---
title: ADR 0659 — One PIN lets Echo answer over other apps for half an hour
description: A right PIN covers Echo's window for 30 minutes, after the window closes and after Ranyar is left; locking the device ends it, and it opens nothing else.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, on Android 13 and later
- Amends:
  - [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) — an entry also covers Echo over other apps, after Ranyar is left
  - [ADR 0652](0652-echo-shows-over-other-apps-in-androids-assistant-window-without-a-server-or-a-credential.md) — what the PIN opens outlives the window
- Amended by: [ADR 0693](0693-the-person-chooses-how-long-ranyars-pin-counts.md) — how long an entry covers Echo over other apps
- Related: [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) (the half hour), [ADR 0649](0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md) (what Echo can do), [threat model](../threat-model.md#a-satellite-device)

## Context

Echo's window closes after ten seconds without a word, and what the PIN opened ended with it.
Each question about memories, agents or the Board, and each song, therefore took the PIN again.
The owner tried it on a tablet, found that annoying, and chose one PIN for half an hour from three options (T-m638w).

## Decision

- **Every right PIN also covers Echo over other apps for 30 minutes from its entry,** whether it was entered in Echo's window, in Ranyar or for a share.
- **It outlives the window and Ranyar.** Using Echo does not lengthen it.
- **Locking the device ends it.** Android says when the person comes back past the lock screen (`ACTION_USER_PRESENT`), and Echo's window never shows on a locked one.
- **It is held in memory only,** so it ends with the app's process.
- **It opens nothing else.** `AppPin` keeps it apart from the cover of ADR 0623: opening Ranyar, a share and an action on an agent ask as before, and a message to an agent is not sent as confirmed because of it.

## Rejected alternatives

- **No PIN for Echo while the device is unlocked,** as a switch. It asks least, but has no end on a device that stays unlocked. The owner chose the half hour as the compromise.
- **The PIN each time Echo comes,** as ADR 0652 had it. The owner found it too much.
- **Letting Echo's half hour open Ranyar too.** The owner asked for the PIN at each opening (ADR 0623), and agents can run commands.

## Consequences

- For half an hour after a PIN, whoever takes the unlocked device, or speaks near it, can ask Echo as the person: hear chats and memories, have a speaker play music, and add a Note, a reminder or a Task.
- Nothing said to Echo can answer, start or stop an agent (ADR 0649).
- A device whose screen is unlocked again asks once more, also after a minute.

## Invalidation conditions

- If Echo can act on agents one day, such an action asks for the PIN by itself.
- If a device does not send `ACTION_USER_PRESENT`, then its lock has to be read another way.

## Validation

- `AppPinTest` covers the half hour after Ranyar is left, its end, a locked device, that nothing else opens by it, and that it is not on disk.
- Not run: a physical phone or tablet.
