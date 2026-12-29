---
title: ADR 0622 — Ranyar asks for its own PIN, and one entry covers half an hour
description: Opening Ranyar, sending a share and acting on a laptop's agent take the app's own PIN of four digits or more on its lock screen, at most once every 30 minutes, in place of a biometric or screen-lock prompt each time.
---

- Status: Amended
- Date: 2026-12-25
- Scope: the Android app, Istaryo Ranyar
- Supersedes:
  - [ADR 0615](0615-a-class-2-face-or-fingerprint-unlocks-ranyar-and-agent-actions-keep-the-strong-one.md)
  - [ADR 0616](0616-a-face-counts-for-everything-ranyar-asks-until-the-person-turns-it-off.md)
- Amends:
  - [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) — what opens the dashboard, and the fresh system authentication of each agent action
  - [ADR 0526](0526-android-asks-the-person-to-confirm-each-share-before-it-goes-to-their-memory.md) — what confirms a share
  - [ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md) — what confirms a start
  - [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) — what confirms automode
- Amended by:
  - [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) — what ends the half hour, and what one entry covers
  - [ADR 0681](0681-the-person-chooses-how-long-ranyars-pin-counts.md) — how long one entry covers actions on agents
- Related: [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (the laptop's own switch), [ADR 0571](0571-ranyar-keeps-a-file-input-until-the-person-unlocks-again.md) and [ADR 0593](0593-ranyar-locks-at-once-and-removes-the-page-once-a-notes-last-words-are-saved.md) (what leaving the app does), [threat model](../threat-model.md#a-satellite-device)

## Context

Every opening of Ranyar, every share and every action on an agent opened Android's prompt for a biometric or the screen lock.
Someone who answers several agents in a row, or goes back and forth between two apps, proved themselves each time.
On a tablet whose face unlock Android does not offer to apps (ADR 0616), that meant the device's PIN every time.

The owner asked on 2026-12-25 for an app PIN of at least four digits on the new lock screen in place of those prompts, asked for every half hour instead of on each request (T-g71dy).

## Decision

- **Ranyar has a PIN of its own,** of 4 to 12 digits, entered on a keypad on its lock screen.
  No biometric counts for anything Ranyar asks.
- **One entry covers 30 minutes, counted from the entry.**
  Within them Ranyar opens by itself, and an agent action, a start and automode go out as soon as the person taps them.
  After them, the next of these asks for the PIN, and an action names itself on the lock screen with **Cancel** beside it.
  A page that is open when the time ends stays open until the person leaves it.
- **The half hour outlives the app's process and not a restart of the device.**
  It is kept as the time since the device started together with the count of starts, so a changed clock does not lengthen it.
- **A share still takes a tap on Send each time,** since any app can start one.
  Send ignores the first 0.7 seconds and any tap while another window lies over it.
- **Wrong PINs wait.** Four in a row are free, the fifth waits 30 seconds, and each further one twice as long, up to 30 minutes.
  The count is on disk before the person learns the PIN was wrong, and a restart starts the wait again.
- **The PIN is kept as an HMAC-SHA256 of a random salt and the PIN,** under a key that never leaves the Android Keystore.
  A copy of the app's files cannot be searched for the PIN elsewhere.
- **Android's screen lock proves the person before a PIN is chosen without the old one:** the first time, and after **Forgot PIN?**.
  It takes no fingerprint and no face there.
  **Devices → Unlocking → Change PIN** takes the old PIN, also within the half hour.

## Rejected alternatives

- **Let the half hour start again with each use:** the request was to be asked every half hour, and a phone in constant use would never ask.
- **Lock an open page when the half hour ends:** it would cover a message being written. The next action asks anyway.
- **Let a share go out without a tap within the half hour:** any app could then put text into the person's memory, which their agents read ([ADR 0526](0526-android-asks-the-person-to-confirm-each-share-before-it-goes-to-their-memory.md)).
- **Choose the first PIN without the screen lock:** after the update, whoever holds the phone first could choose it and act on the paired laptops.
- **Take the PIN as soon as its last digit is entered:** the lock screen would show how long it is.

## Consequences

- Someone who picks up the phone, unlocked, within half an hour of the last PIN can open Ranyar, answer agents and turn on automode where the laptop allows it. Before, each of these needed the person. The laptop's switches for the phone still decide whether it may at all ([ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)).
- A four-digit PIN has 10,000 values. With the wait, about 50 can be tried in a day.
- Someone who knows the device's screen lock can replace the PIN, as they could open Ranyar before.
- After the update, Ranyar asks once for the screen lock and a new PIN.
- **Use your face** and its setting are gone.
- On a device without a screen lock, a first PIN is chosen without proof, and a forgotten one needs a screen lock set in Android's settings first.

## Invalidation conditions

- If a phone that was picked up within the half hour is used to act on someone's agents, then agent actions ask on their own again, and this record is amended.
- If Ranyar's key in the Keystore turns out to be lost on some devices, so that the right PIN is refused, then the record of the PIN needs a second way to be read.
- If Android stops reporting its count of starts to apps, then the half hour ends with the app's process.

## Validation

- `AppPinTest` covers the PIN's length, the half hour from the entry, after the process ended and after a restart, the waits after wrong PINs, what is kept on disk, and each path to a new PIN.
- `LockScreenTest` checks that Android's prompt takes the screen lock alone and only where a PIN is chosen, and that the unlock, agent actions and shares go through the PIN.
- On an Android 16 x86_64 emulator, a debug build went through: the first PIN after the screen lock; two PINs that differ; opening again within the half hour, also after the process was stopped; the PIN after it and after a restart of the device; five wrong PINs, whose wait went on after the app was stopped; a new PIN from **Devices**; and a share within and after the half hour.
- There, an agent action was sent from the page to a device that is not paired: at once within the half hour, and after it only with the PIN, while **Cancel** and Back sent nothing and TalkBack's view of the screen left the page out.
- An independent review then found that a code scanned within the half hour was dropped, that a tap under another app's window reached the page behind the lock screen, and that a share could not take the PIN after the screen went off.
  On the same emulator each of the three failed in the build before the fix and passed in the one after it; a stand-in activity returned the scan, and the covered tap was made in the app.
- The end of the half hour was brought about by changing the kept time, not by waiting.
- Screenshots of the lock screen at 1080×2424 upright and sideways, 1600×2560 upright and sideways, and 720×1280 with text at 150%, in dark and light.
- Playwright covers **Change PIN** and a browser without the Android host.
- Not run: a physical phone or tablet, an action on a paired laptop's agent, **Forgot PIN?** through to a new PIN on a device (only its prompt and its cancel), and TalkBack itself.
