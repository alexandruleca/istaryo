---
title: ADR 0645 — Echo on Ranyar turns Google Home lights through Google's Home APIs, with its own matching
description: Lights and light switches only, off until the person connects a home; fixed rules on the device match the words to a light, and Google's library stays out of the public repository and optional in a build.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, and its release build
- Amended by:
  - [ADR 0650](0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md) — a command without a value, or that fits several lights, asks for what is missing
  - [ADR 0654](0654-echo-on-ranyar-sets-the-heating-of-a-google-home.md) — thermostats too
  - [ADR 0655](0655-echo-on-ranyar-asks-a-speaker-for-music-with-an-automation-that-runs-once.md) — speakers too
  - [ADR 0671](0671-echo-on-ranyar-works-the-other-devices-of-a-google-home-but-nothing-that-opens-a-way-in.md) — most other devices too, but nothing that opens a way in
  - [ADR 0673](0673-echo-on-ranyar-tells-how-locks-and-alarm-systems-are-and-may-secure-but-never-open-them.md) — locks, doors and alarm systems, to tell and to secure
  - [ADR 0674](0674-a-plug-that-is-named-a-lamp-is-one-of-the-lights-for-echo-on-ranyar.md) — a plug that is named a lamp, and all the lights of a room
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (Talk), [ADR 0520](0520-the-fcm-client-configuration-enters-the-build-from-a-git-ignored-file-or-a-ci-secret.md) (a private file in the build), [ADR 0632](0632-ranyars-floating-button-is-an-overlay-that-only-opens-the-locked-app.md) (quick actions), [threat model](../threat-model.md#a-satellite-device)

## Context

The owner wants to control the lights of a Google home by talking to Echo on a tablet (T-jmzqg).

Google's Home APIs for Android are the supported way for an app.
They come with conditions:

- The library is downloaded behind a Google sign-in and is on no public repository, while this repository is public.
- It is built with Kotlin 2.4, newer than the one the Android plugin brings.
- An app asks for the kinds of devices it wants, and the person consents in Google's own screen, which must be registered while an activity is created.
- Until Google approves an app, only accounts on its test list can use it.

A light has to answer at once, also while no laptop is reachable, and nothing may be turned on by mistake.

## Decision

- **Lights and light switches only.**
  Ranyar registers those device types and the on/off and brightness traits, and nothing else, so the library never shows it a lock, a door, a camera or a plug.
- **Off until the person connects a home** in **Devices → Lights**.
  Nothing of Google's library runs before that.
  A small activity of its own holds the consent screen, then returns to Devices behind the PIN.
- **Fixed rules match the words, on the device.**
  After Talk has heard a sentence, native code checks whether it has the form of a command about a light.
  It looks for a light of that name, then a room, then the one light all the words fit.
  No match, or several, changes nothing and says so.
  Every other sentence goes to Chat, as before.
- **The page never asks for a change.**
  It gets what Echo said, to show and read aloud; no chat keeps it.
- **The library is optional in a build.**
  `src/home`, the one file that uses it, is compiled when a build names a folder with the library; otherwise `src/nohome` leaves the lights out.
  The release job reads the library from a Docker volume on its host and checks each file against sums kept in the repository.

## Rejected alternatives

- **Let a model choose the light.**
  It would take looser wording, but a model can pick the wrong light with confidence, and it needs a laptop or a large download.
  Rules answer at once and can be tested sentence by sentence.
  A model can still turn loose wording into one of these commands later.
- **The unofficial Google Assistant interfaces.**
  They need no approval, but they take the person's whole Google session and can stop working any day.
- **Home Assistant.**
  A good way for people who run it, but it needs a server at home.
- **Commit the library.**
  Its download is behind a sign-in, so it is not ours to publish.
- **Suppress Kotlin's version check** instead of raising Kotlin.
  Google names both ways; the check exists to catch code the older compiler misreads.

## Consequences

- Until Google approves Ranyar, the lights work for accounts on the test list only, and the card says so.
- A release built on a host without the volume has no lights; the job warns.
- The app is built with Kotlin 2.4.0 in every build.
- Commands are in English.
- Google's library adds to the size of the APK.

## Invalidation conditions

- Google publishes the library on a public repository, or withdraws the Home APIs for Android.
- Google refuses to approve Ranyar, or its terms no longer allow an app installed outside Google Play.
- A model on the device proves as exact as these rules on the same sentences.

## Validation

- `LightsTest` covers the sentences: names, rooms, brightness in digits and words, what matches none or several, and what is left to Chat.
  It also checks that nothing is asked of Google before a home is connected, or for other words.
- Playwright covers the card on Devices, and that Echo's answer shows, is read aloud and never reaches Chat.
- The app compiles, and its unit tests pass, with the library and without it.
- Not run yet: a real Google home on a real tablet.
