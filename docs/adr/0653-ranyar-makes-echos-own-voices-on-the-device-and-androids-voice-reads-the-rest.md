---
title: ADR 0653 — Ranyar makes Echo's own voices on the device, and Android's voice reads the rest
description: The person may download Supertonic 3, and Echo, Iris and Kai speak with it on the phone or tablet through ONNX Runtime 1.23.2, in English and Romanian by sentence; Android's text-to-speech reads whatever that cannot.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, and its release build
- Amends: [ADR 0646](0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md) — the size budget of the APK
- Amended by: [ADR 0706](0706-ranyars-release-apk-may-take-58-mib.md) — the size budget of the APK
- Related: [ADR 0071](0071-each-look-speaks-in-its-own-voice.md) (the three looks and their voices), [ADR 0400](0400-echo-can-speak-with-an-optional-cpu-model.md) (the same voices on a computer), [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) (what else reads aloud), [threat model](../threat-model.md#a-satellite-device)

## Context

Ranyar read answers in Android's text-to-speech, whose voice differs from device to device and is never Echo's.
The owner wants Echo, Iris and Kai to sound as they do on a computer, also where no laptop is reachable (T-vjaeh).

On a computer they can speak with Supertonic 3, four ONNX models of 399 MB together, whose Python package turns text into numbers and numbers into sound (ADR 0400).
ONNX Runtime has the same Java library for Android and for a computer, so the pipeline can be written once in Kotlin and tested without a device.

Measured on a desktop's processor (Ryzen AI Max) with other work running, from Kotlin:

| Threads | Time for a second of speech | Words a second | Loading | First sound, engine loaded | First sound, engine not loaded |
|---|---|---|---|---|---|
| 1 | 0.42 to 0.51 s | 5 to 6 | 1.5 s | 1.1 s | 2.3 s |
| 2 | 0.24 to 0.33 s | 8 to 9 | 1.0 s | 0.6 s | 2.2 s |
| 4 | 0.23 to 0.29 s | 9 to 10 | 1.0 s | 0.6 s | 2.1 s |

The engine takes about 480 MB of memory while it is loaded.
The phrases the model spoke in Romanian were written back word for word by a speech recognizer, with ș, ț, ă, â and î.
It misheard a word where the text had the old letters ş and ţ, and one where it had no diacritics.

## Decision

- **The voices are an optional download on Devices,** as the model on the device is: 399 MB over an unmetered network, each file from a fixed revision, resumed after a break and kept only when its SHA-256 matches the one in the app, which is the desktop's.
  The card names the maker and links the licence, OpenRAIL-M, before the download.
- **The look is one choice, kept on the device:** Echo, Iris or Kai, for the voice and for the face.
- **The pipeline is Kotlin with ONNX Runtime, inside the app.**
  It does what the Python package does: the same clean-up of the text, 8 steps, speed 1.05 and Echo's robotic effect.
  With the same noise both give the same sound: the difference is 75 dB below the speech.
- **ONNX Runtime stays at 1.23.2.**
  From 1.29 on, its Android package starts with the app by itself, adds the network permissions and reports to Microsoft.
  1.23.2 has none of that, and is the smallest of those that fit.
- **Each sentence is read in its own language,** English or Romanian, found by letters and common words; a sentence without either keeps the language before it.
  Old Romanian letters become the present ones first.
- **Android's voice reads the rest:** a sentence in another script or language, one that fails, and everything while the voices are not there or less than 700 MB of memory is free for them.
- **The first sentence is heard while the next is made,** at most two ahead.
  A long first sentence is cut at a comma, so that the first sound comes sooner.
- **One answer at a time in the whole app.**
  It is played as Android's assistant sound and lowers other audio; a call or another assistant ends it, and stopping empties the buffer at once.
- **The faster processor cores make it,** four at most, since each step waits for all its threads and the slow cores of a phone would hold it up.
- **The memory comes back** after three idle minutes, when Android asks for it, and when Ranyar closes.

## Rejected alternatives

- **The newest ONNX Runtime**, 1.32: the reports to Microsoft, and 7 MB more in the APK.
  What starts them can be taken out of the app's manifest, but every update would have to be checked for other ways.
- **A reduced build of ONNX Runtime** with only the parts these models need. It would save most of the 7 MB, but we would have to build it from source and host it for every release.
- **Fetching the library with the voices.** Android does not let an app run code it downloaded.
- **A program of its own**, as the model on the device has. The memory is a fifth of that model's and closing the engine gives it back, so a second program is not worth its upkeep.
- **Speech from a paired laptop.** It would work only while one is reachable.
- **Letting the voices guess the language** with the language-neutral mark, as a computer does by default. Naming the language costs nothing here and reads numbers and short words in the right one.
- **Android's own language finder.** Its answer may differ between devices and Android versions, so its mistakes could not be tested for here; two languages need no more than their letters and common words.

## Consequences

- The release APK grows from 42 to 49 MiB, of which ONNX Runtime is 7 MiB, so its budget is now 56 MiB.
  An installed app still refuses an update over 64 MiB.
- Answers in other languages than English and Romanian sound as before, and an answer that mixes languages may change its voice.
- The weights forbid some uses, which bind the person who downloads them; the app only links and names them.
- Echo's first words after a pause wait for the engine to load, unless the app loads it when the person begins to ask.
- An update of ONNX Runtime has to be checked for the reports before it enters.

## Invalidation conditions

- If ONNX Runtime for Android can be had without the reports, then the newest is weighed again.
- If the first sound on a phone takes longer than two seconds with the engine loaded, then fewer steps or a smaller model is tried.
- If the APK comes near 64 MiB, then the reduced build is worth its upkeep.
- If the desktop moves to another revision or voice, then the app and the fixture follow.

## Validation

- `SupertonicTest` compares the numbers for 14 phrases and the sound of a stand-in model with the Python package's, and with the real model given, its speech as well.
- `VoiceTest` covers order, no two voices at once, what goes to Android's voice, stopping, and the loudness a mouth moves by; `SentencesTest` the cutting and the languages; `OptionalDownloadTest` resuming, a wrong checksum and removal.
- Playwright covers the card at phone and tablet width.
- The table above comes from `SupertonicTest` with the real model, and the Romanian check from Whisper large-v3-turbo on phrases of the voices of Iris and Echo.
- Not measured yet: a phone or tablet. `VoiceBench` in debug builds measures the time to the first sound, speed by threads, memory and heat there.
