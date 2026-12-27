---
title: ADR 0646 — Ranyar answers Chat with a model on the device, run by a program of its own
description: The person may download one pinned model that answers Chat while no laptop is reachable; llama.cpp's server runs it as a separate program on a private socket, with a window that grows with the chat and never takes the memory Android needs.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, and its release build
- Amended by: [ADR 0653](0653-ranyar-makes-echos-own-voices-on-the-device-and-androids-voice-reads-the-rest.md) — the size budget of the APK
- Related: [ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md) (the person's own provider for the same turns), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (a satellite holds no memories), [ADR 0517](0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md) (the release build), [threat model](../threat-model.md#a-satellite-device)

## Context

With no laptop reachable, Chat on a phone or tablet needed the person's own key for a provider, and a network.
The owner asked for a model on the device itself that can hold up to 262,144 tokens, so that a long chat or a long file loses nothing (T-e9cfy).

Measured on a tablet with a Snapdragon 8 Gen 3 and 12 GB of memory, with Qwen3.5 2B in 4 bits, which holds 262,144 tokens natively:

| Text held | Where its memory is | Time to read it | Written per second | Memory used | Facts recalled |
|---|---|---|---|---|---|
| 33k tokens | the AI chip | 17 s | 23 tokens | 2.6 GB | 5 of 5 |
| 65k | the AI chip | 49 s | 18 tokens | 3.2 GB | 5 of 5 |
| 65k | the processor | 72 s | 7 tokens | 3.1 GB | 5 of 5 |
| 122k | the processor | 213 s | 4.5 tokens | 3.6 GB | 5 of 5 |
| 236k | the processor | 672 s | 2.5 tokens | 5.6 GB | 5 of 5 |

The processor alone read 198 tokens a second and the graphics chip 355, against 1,300 to 4,500 on the AI chip.
A first try at the full window without a check of the free memory ended in a kernel panic, and the tablet restarted.

## Decision

- **One model, off until the person downloads it** under **Chat without a laptop**.
  The card shows its size, 1.3 GB with the small model of [ADR 0648](0648-a-long-chat-on-the-device-stays-whole-and-its-model-reads-what-fits-the-question.md); the file comes from a fixed revision over an unmetered network, resumes after a break, and is kept only when its SHA-256 matches the one in the app.
- **The engine is a program of its own.**
  llama.cpp's official Snapdragon build, pinned by its SHA-256, is packed in the arm64 APK, and Ranyar starts its server for a turn.
  When it stops, all its memory comes back, and a fault of the engine cannot take the app with it.
- **It listens on a socket in the app's private folder**, which other apps cannot open and which is not on the network.
- **The window grows with the chat:** 8k, 32k, 64k, 128k or 256k tokens, the smallest that holds the turn.
  Up to 64k the AI chip keeps the text's memory; beyond that the processor does, since the chip runs out of its own.
- **Android keeps its memory.**
  A window opens only when 2.5 GB stay free beside its measured need, and the engine is stopped at once when less than 1.2 GB is left.
  The answer then says to close other apps.
  The engine also stops when Ranyar closes, when Android asks for memory, and after five idle minutes.
- **The AI chip is tried first, then the processor.**
  A device without the processor instructions the engine is built with, or without the graphics library it links to, is not offered the model at all.
- **A laptop that is reachable still answers**, with the person's memory.
  Without one, the model answers once it is there; a person who also has a provider chooses which of the two comes first, and pictures go to the provider.
- **Every message is redacted first**, as for any other model, and the reply says it came from this device without the person's memory.

## Rejected alternatives

- **The engine inside the app's process, through JNI.** A crash or a full memory would end Ranyar, and the memory of a large window comes back reliably only when a process ends.
- **A server on a loopback port with a key.** Any app on the device can reach a loopback port.
- **Always opening the full window.** It takes 5.6 GB and slows every answer; most chats need a hundredth of it.
- **An 8-bit memory for the text**, which would halve what a window needs. With that memory on the processor the model wrote nonsense.
- **MediaPipe or LiteRT with Gemma.** Its models hold 128k tokens at most.
- **Qwen3.5 4B.** Its file alone takes 2.7 GB instead of 1.2 GB, which leaves no room for the full window on a 12 GB tablet.
- **Fetching the engine with the model**, to keep the APK small. Android does not let an app run a program it downloaded.

## Consequences

- The release APK grows from 32 to 42 MiB, so its budget is now 50 MiB.
  An installed app refuses an update over 64 MiB, so it must stay below that.
- Android unpacks the native libraries as it installs the app, since a program cannot start from inside an APK.
- The build image has Android's NDK, whose `llvm-strip` takes the engine's debug symbols out.
- A small model is often wrong about facts, and it cannot search the person's memory; the card says so.
- Reading a very long text takes minutes and warms the device; the page shows how far it is, and the screen stays on.
- The chat kept on the device stays the record; what the engine holds is lost when it stops, and the next question reads the chat again.

## Invalidation conditions

- If llama.cpp's AI chip support keeps the text's memory beyond 64k tokens, then the long windows move there and the measurements are taken again.
- If a model that holds as much answers better in the same memory, then the pinned file is replaced.
- If Android offers apps a system model with a window this long, then the engine is weighed against it.
- If a long chat should not grow the window past 64k, then its older messages reach the model in another way: they do, by [ADR 0648](0648-a-long-chat-on-the-device-stays-whole-and-its-model-reads-what-fits-the-question.md).

## Validation

- `LocalModelTest` checks that each window's need covers what was measured, that a window leaves Android its memory, and the settings for each size.
- `tests/test_android_satellite_local.py` runs the turn against a stand-in engine on a Unix socket: redaction, the larger window, the file text a second question still finds, a stopped reply, an engine that breaks off, and who answers.
- Playwright covers the card at phone and tablet width.
- The table above was measured on the tablet; the rows up to 65k on the AI chip ran inside an app, the others from a shell.
- In a test copy of Ranyar on the tablet, the file downloaded, paused and resumed, a question and a follow-up were answered on the AI chip, and 2.2 GB came back on leaving Ranyar.
- Not measured: another Snapdragon, a device without an AI chip the engine knows, and an 8 GB phone.
