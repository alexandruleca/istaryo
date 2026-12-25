---
title: ADR 0615 — A Class 2 face or fingerprint unlocks Ranyar, and agent actions keep the strong one
description: Ranyar's unlock and shares accept any biometric Android offers to apps, face readers of Class 2 among them, while an action on a laptop's agent still needs a Class 3 biometric or the screen lock.
---

- Status: Superseded
- Date: 2026-12-25
- Scope: the Android app, Istaryo Ranyar
- Superseded by: [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md)
- Amends: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) — which biometric opens the dashboard
- Amended by: [ADR 0616](0616-a-face-counts-for-everything-ranyar-asks-until-the-person-turns-it-off.md) — a Class 2 face also counts for agent actions, and the person can turn faces off
- Related: [ADR 0526](0526-android-asks-the-person-to-confirm-each-share-before-it-goes-to-their-memory.md) (shares), [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) (automode), [threat model](../threat-model.md#a-satellite-device)

## Context

The owner asked for face recognition beside the fingerprint, with a tablet in mind that has a face reader and no fingerprint sensor (T-b8tnb).
Every prompt of Ranyar asked for `BIOMETRIC_STRONG` or the screen lock.
Android sorts biometric readers into [three classes](https://source.android.com/docs/security/features/biometric): Class 3 is strong, Class 2 is weak and Class 1 is for convenience.
A camera that recognizes a face is often Class 2 or Class 1, so such a device offered only the PIN, pattern or password.

The prompts do not guard the same thing.
Unlocking shows the Board, Notes and Artifacts on the phone.
An agent action can approve a command on a laptop.

## Decision

- **Unlocking Ranyar takes any biometric Android offers to apps** (`BIOMETRIC_WEAK`, which is Class 2 and Class 3), or the screen lock.
  A recognized face opens it without a further tap.
- **Sending a share takes the same,** with a tap on **Confirm** after a face.
  Any app can open that prompt, and a face may be in view when it does.
- **An action on a laptop's agent still takes a Class 3 biometric or the screen lock.**
  That covers answers, messages, prompts, stops, starts and automode.
- One type, `Proof`, holds the three, and a test keeps every prompt on it.

## Rejected alternatives

- **Accept a Class 2 face for agent actions as well:** The owner's request was about opening the app. A Class 2 reader is easier to fool, and these actions run commands on another computer. The owner can still choose it.
- **Offer Class 1 readers:** Android gives apps no access to them.

## Consequences

- A device whose face reader is Class 2 opens Ranyar at a glance, and asks for the PIN, pattern or password before each agent action.
- A device whose face unlock is Class 1 behaves as before: Ranyar shows the screen lock. Its lock screen on Android itself may still open by face.
- Someone who can fool a Class 2 reader can read what the phone holds. The screen lock gives them the same today if they know it.

## Invalidation conditions

- If Android stops offering Class 2 readers to apps, then unlocking falls back to Class 3 and the screen lock, and this record is amended.
- If the unlock starts to release a Keystore key bound to the person, then it needs Class 3, since Android binds such keys to nothing weaker.

## Validation

- `ProofTest` covers what each prompt accepts, which one skips the tap, and that no prompt asks for anything else.
- Not checked on a device with a face reader.
