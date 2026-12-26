---
title: ADR 0616 — A face counts for everything Ranyar asks until the person turns it off
description: Ranyar takes a Class 2 face or fingerprint for agent actions as well, and one switch on the phone leaves faces out of the unlock, shares and agent actions.
---

- Status: Superseded
- Date: 2026-12-25
- Scope: the Android app, Istaryo Ranyar
- Superseded by: [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md)
- Amends: [ADR 0615](0615-a-class-2-face-or-fingerprint-unlocks-ranyar-and-agent-actions-keep-the-strong-one.md) — what an agent action takes
- Related: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the unlock), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (the laptop's own switch), [threat model](../threat-model.md#a-satellite-device)

## Context

ADR 0615 let a Class 2 face open Ranyar and send a share, and kept Class 3 or the screen lock for actions on a laptop's agent.
It left the last part for the owner to choose.
The owner chose on 2026-12-25: "use face as well but allow disabling in settings" (T-b8tnb).

Android's prompt takes a class of reader, never a kind: an app can ask for Class 3, or for Class 2 and 3, and cannot ask for "a fingerprint, not a face".

## Decision

- **Every prompt of Ranyar takes any biometric Android offers to apps, or the screen lock.**
  A face still needs a tap on **Confirm** for a share and for an agent action.
- **One switch, Use your face, turns that off for all three.**
  Then a prompt takes Class 3 or the screen lock, and the screen lock alone where the device has a face reader and no fingerprint sensor.
- **Turning it on again takes proof without a face.** Turning it off asks for nothing, since less counts afterwards.
- **The app keeps the choice in its own preferences,** because the unlock needs it before Python runs.
  The page asks the Android host for it and never holds it.
- **The page says when Android offers no face reader,** instead of leaving the switch out.

## Rejected alternatives

- **A switch for agent actions alone:** a person who distrusts the reader distrusts it for the unlock too, and one switch says what it does in a line.
- **A phone setting in `config.json`, like the theme:** the unlock comes before Python starts, so it could not read it.
- **The screen lock alone whenever faces are off:** exact, but it takes the fingerprint away from the many devices that have both readers.

## Consequences

- With the default, someone who can fool a Class 2 reader can act on a laptop's agents that this phone may answer. The laptop's own switch for this phone still decides whether it may at all.
- With faces off on a device that has both readers, a face of Class 3 still counts. Android's own face settings can take it out of apps.
- A maker's own face unlock, which Android does not offer to apps, cannot be used at all. The Legion Tab Y700 (TB321FU, Android 16) is one: it has a face enrolled for its lock screen, no `android.hardware.biometrics.face` feature and no face service.

## Invalidation conditions

- If Android lets an app name the kind of reader, then faces off leaves out every face, and this record is amended.
- If agent actions gain a grant that lasts, then what a face may do is decided again.

## Validation

- `ProofTest` covers what each choice accepts on each pair of readers, that every prompt uses it, and that only a proof without a face turns faces on.
- Playwright covers the switch, its change from the host, and a device without a reader.
- `dumpsys` on the tablet above confirmed the missing service. Not run on a device whose face reader Android offers to apps.
