---
title: ADR 0706 — Ranyar's release APK may take 58 MiB
description: The release build accepts an APK of up to 58 MiB instead of 56, because the app's own code grew past the old budget; an installed app still refuses an update over 64 MiB.
---

- Status: Amended
- Date: 2026-12-29
- Scope: the release build of the Android app, Istaryo Ranyar
- Amends: [ADR 0653](0653-ranyar-makes-echos-own-voices-on-the-device-and-androids-voice-reads-the-rest.md) — the size budget of the APK
- Amended by: [ADR 0707](0707-ranyars-apk-leaves-out-python-the-phone-cannot-reach.md) — the APK leaves out the Python that the phone cannot reach, and is 55.3 MiB
- Related: [ADR 0646](0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md) (the first raise, for the model's engine)

## Context

`scripts/android_release.py check` stops a release whose APK is over a budget, so that a large file cannot slip in unseen.
An installed app refuses an update over 64 MiB, so a larger APK would leave every phone on its old version.
The budget was 56 MiB when the APK was 49.

The build of v1.15.0 stopped there: its APK is 58,794,086 bytes, 73,830 over.
v1.14.0 was already within 160 KB of the budget, at 58,560,531 bytes.
The 234 KB between them are ordinary code: about 112 KB of Istaryo's Python, 18 KB of dashboard pages, and most of the rest Android code.
No new library, model or picture came in.

## Decision

The budget is 58 MiB (60,817,408 bytes).
That is 1.9 MiB above v1.15.0 and 6 MiB below what an installed app accepts.

## Rejected alternatives

- **Leave out the Python the phone never runs,** such as most of the Dispatcher, about 700 KB. It is worth doing, but a module that is missing shows only when something on a device imports it, so it needs its own change and a check on a phone.
- **A reduced build of ONNX Runtime,** as ADR 0653 weighed it: up to 7 MB less, for a build of our own to keep.
- **A budget just above today's size.** It would stop the next release for the same reason.

## Consequences

- A release may add up to 1.9 MiB before the check stops it again.
- The download grows by 0.4% from v1.14.0.

## Invalidation conditions

- If the APK passes 58 MiB, then the unused Python is left out before the budget is raised again.
- If an installed app accepts larger updates, then the budget is weighed again.

## Validation

- `tests/test_android_release.py` holds the budget and that an APK over it fails.
- The sizes are those of the published v1.14.0 APK and of the stopped v1.15.0 build. The parts were compared from the two versions' sources, not from the new APK, which a stopped build does not keep.
