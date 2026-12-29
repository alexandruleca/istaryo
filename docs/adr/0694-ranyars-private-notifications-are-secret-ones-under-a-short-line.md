---
title: ADR 0694 — Ranyar's private notifications are secret ones beside a short line
description: Each notification with text of the person's own is posted as one that Android always keeps off the lock screen, beside a public one that says only that something needs them; so a locked device shows no text, whatever Android's settings allow and whether or not Ranyar still runs.
---

- Status: Amended
- Date: 2026-12-29
- Scope: the Android app, Istaryo Ranyar
- Amends:
  - [ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md) — how a decrypted message shows while the device is locked
  - [ADR 0524](0524-the-android-app-rings-synced-reminders-with-one-exact-alarm.md) — the same for a reminder, whose Done and Snooze now stand in a group
- Amended by: [ADR 0697](0697-a-visitors-comment-notifies-the-phone-once-for-each-artifact.md) — the short line opens Artifacts when only visitors' Comments wait
- Related: [ADR 0632](0632-ranyars-floating-button-is-an-overlay-that-only-opens-the-locked-app.md) (counts the notifications that wait), [what the lock screen shows](../android.md#what-the-lock-screen-shows), [threat model](../threat-model.md#a-satellite-device)

## Context

The docs promise that a notification reads only "Something needs you" on the lock screen, and that a reminder's text shows only while the phone is unlocked.
A phone showed the text of both on its lock screen (T-ep5xs).

Ranyar posted them with `VISIBILITY_PRIVATE` and a public version.
Android puts the public version in place of the text only where the person turned "Show sensitive content" on the lock screen off (`lock_screen_allow_private_notifications` is 0).
Where it is on, the text itself shows.
An app cannot change that setting, and Android ignores a lock-screen visibility that an app sets on its own channel.

`VISIBILITY_SECRET` does not depend on that setting: Android's own system UI leaves such a notification off a locked screen and shows it again after the unlock.
On its own it would leave the person with no sign that anything waits.

## Decision

- **A notification whose text comes from the person's work is secret.** This holds for what needs the person (`Push.kt`) and for reminders (`Alarms.kt`).
- **One public notification for each of the two kinds stands beside them,** "Something needs you" or "Reminder", from the first text to the last.
  It names neither what waits nor how much.
- **Both share a group,** so an unlocked device shows one entry with the short line first and the texts under it.
- **The one that can be read now sounds.** Ranyar asks `isDeviceLocked` as it posts: over a locked screen the short line sounds, otherwise the text.
- **A tap on the short line** opens the item when only one waits, and Needs you when several do.
- **When the device locks again,** Android hides the texts and the short line stays. Ranyar does nothing at that moment.
- **The short line goes with the last text,** also when the person swipes that away: Android starts Ranyar for it if need be.
- `Notices.kt` alone posts these two kinds, and a test holds every other notification to fixed text.

## Rejected alternatives

- **Keep the private notification and correct the docs.** The owner chose that the app does what the docs promise.
- **Secret notifications under a public group summary alone.** Tried first: on Android 16 the lock screen then showed nothing at all, because Android drops a group whose children are all hidden.
- **Post the text at the unlock and take it back at the lock.** From Android 14 a cached app gets neither broadcast until it is active again, and an app that Android ended gets none. The text would stay on a locked screen.
- **Never put the text in a notification.** Safest, but the person would have to open Ranyar and enter the PIN to see what each one is about.

## Consequences

- With the device unlocked, "Something needs you" or "Reminder" stands above the texts although they say more.
- A reminder's **Done** and **Snooze** take one more tap, to open the group.
- Swiping the closed group clears all of that kind from Android's notifications. They stay in Needs you and Reminders.
- Swiping the short line on the lock screen leaves the texts for the unlock, and the next notification brings the line back.
- Without a PIN, pattern or password on the device there is no locked state to hide anything from.

## Invalidation conditions

- If a version of Android shows a secret notification on a locked screen, or a maker's system UI does, then the text leaves the notification.
- If Android tells an app reliably of the lock and the unlock, or lets one notification have a public version for every setting, then one notification does and the short line beside it goes.

## Validation

- `NoticesTest` covers that the text and the short line stand together, which one sounds, and that the line goes with the last text, also after Ranyar started anew.
  It also reads the sources: no private visibility or public version anywhere, a secret text and a public short line, and only fixed text in the other notifications.
  With the visibility, the sound and the last cancel broken, all three tests failed.
- On an Android 16 x86_64 emulator with a screen lock and "Show sensitive content" on: unlocked, the texts showed; locked, only the short line did, for one and for two notifications, for those posted before the lock and during it, for a reminder that rang while locked, and after Ranyar's process was ended.
  With the setting off, a reminder that showed when the device locked left only the short line too.
  Android's own event log named the short line as the one that sounded over the locked screen, and the text otherwise.
  Snooze from the open group, swipes on one text, on the last text and on the short line, a tap on one text, and a tap on the short line with one and with two waiting did what is written above.
- On an Android 12L x86_64 emulator with "Show sensitive content" on, the same held for notifications posted before the lock and during it.
- Not run: a physical phone or tablet, and the system UI of a device maker.
