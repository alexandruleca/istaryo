---
title: ADR 0647 — "Hey Echo" on Ranyar listens as Android's assistant while the device charges
description: Off by default; Android's own on-device recognizer reads the first words of each burst of speech that an energy gate finds, lights and timers need no PIN, and any other question waits in memory until Ranyar is unlocked.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, on Android 13 and later
- Amended by: [ADR 0652](0652-echo-shows-over-other-apps-in-androids-assistant-window-without-a-server-or-a-credential.md) — on an unlocked screen Echo answers over the app in use, and the gesture no longer opens Talk
- Amended by: [ADR 0656](0656-echo-wakes-on-listen-echo-instead-of-hey-echo.md) — the phrase is "Listen Echo", and "Echo" alone does not count
- Related: [ADR 0137](0137-echo-wakes-on-hey-echo-from-a-hidden-desktop-listener.md) (the desktop's listener), [ADR 0632](0632-ranyars-floating-button-is-an-overlay-that-only-opens-the-locked-app.md) (an app that only opens behind its PIN), [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) (the lights), [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) (the PIN)

## Context

The owner asked to say "Hey Echo" to a tablet as others say "Hey Google", so that Echo can turn the lights on and off from across the room (T-hw8he).

Android sets the limits:

- An app in the background may not open the microphone.
  One exception is the app that provides the `VoiceInteractionService`, which is the default digital assistant, and only the person chooses that, in Android's settings.
- The low-power chip that hears "Hey Google" is closed to other apps, so Ranyar must read the ordinary microphone, which costs power all the time.
- An assistant must name a recognition service, or Android does not list it.

A person in the room is not necessarily the owner, and a television talks too.

## Decision

- **Off until the person turns it on** in **Devices → Hey Echo**, which asks for the microphone and leads to Android's list of assistants.
  The card says what Ranyar replaces there.
- **It listens only while the device charges**, in a microphone foreground service whose notification says so and turns it off.
- **An energy gate finds speech, and Android's own on-device recognizer reads it.**
  Ranyar hands that recognizer the sound of one burst through a pipe, 0.7 s before its start included.
  The gate judges a pause against how loud the speaker was, so a rustle does not hold a burst open.
- **What does not begin with the phrase within three seconds is forgotten**, neither logged nor sent.
  The words may be "Hey Echo", the ways recognizers write it, or "Echo" as the very first word, since a soft "Hey" is often lost across a room.
- **Without the PIN, Echo changes the lights and sets timers, and nothing else.**
  The device's clock app keeps the timer.
- **Any other question waits in memory for two minutes** while Ranyar opens at its PIN, and goes to Chat as if the person had tapped **Talk**.
  It passes inside the app's process, so another app cannot put a question there.
- **The microphone is given up** whenever Android reports another recording: Talk, dictation, a meeting, a call or another app.
- **Ranyar asks Android for nothing on the screen**, which an assistant could, and its recognition service, which no app can find, only answers with an error.
  Speech recognition stays with the device's own service.

## Rejected alternatives

- **Whisper `tiny.en`, as on the desktop.** It is 75 MB more to download and a second runtime in the app, for what Android 13 already has on the device.
- **openWakeWord or sherpa-onnx's keyword spotter.** The first has no "hey echo" model, and the second heard less on the desktop's clips ([ADR 0137](0137-echo-wakes-on-hey-echo-from-a-hidden-desktop-listener.md)).
- **Listening on battery too.** The recognizer and an open microphone all day would show in the battery.
- **An accessibility service or an overlay to keep the microphone.** Neither is meant for it, and an overlay gives no microphone in the background.
- **Answering questions about memories or agents without the PIN.** Anyone in the room could ask.
- **Asking for the assistant role in a dialog.** Android does not let an app request that one.

## Consequences

- The assistant before Ranyar no longer hears its own phrase or answers its gesture; the gesture opens Ranyar's Talk.
- Becoming the assistant also lets an app show over other apps. Ranyar uses that only for the floating button, which has its own switch.
- Android shows its microphone sign for as long as Ranyar listens.
- Anyone the device hears can change the connected lights and set timers.
- It hears English only, and it needs Android's English speech pack.
- The phrase counts only after a pause; said in the middle of a sentence, or over a loud television, it is missed.

## Invalidation conditions

- If Android opens its low-power hotword detector to assistants that people choose, then Ranyar uses it and may listen on battery.
- If false wakes or missed phrases are common with real voices, then a model trained for the phrase is weighed again.
- If Echo gets more actions that are harmless for anyone to ask for, then each is added to the short list by name.

## Validation

- `HeyEchoTest` covers the gate, the phrase and what sounds like it, the decision for each burst, timers and the waiting question.
- Playwright covers the card's steps at phone and tablet width.
- Through the shipped code on a tablet with a Snapdragon 8 Gen 3, with sound from files in place of the microphone:
  of 80 commands in 8 synthetic voices, half of them as quiet as from across a room, 78 were heard; of 160 sentences that sound like the phrase, none was taken for it.
- Through the tablet's own speaker and microphone: a timer was set 0.9 s after the last word; a question opened Ranyar at its PIN and was asked after the unlock; the microphone was free 37 ms after Talk began.
- 183 minutes of ordinary read speech, played to it at four times the speed: no false wake.
- Listening while Ranyar was open took 1.33 s of processor time in 30 s, 4.4% of one core, read once.
- Not measured: real voices, other devices, the power it takes, and the lights by voice.
