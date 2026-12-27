---
title: ADR 0525 — A phone keeps its own cloud key in the Android Keystore for Chat while no laptop is reachable
description: The Android app may hold one model connection of the person's own, sealed by a Keystore key outside the synced data, and uses it for a Chat turn only when no paired laptop serves Chat at that moment; the key never syncs, is never logged and never reaches the laptop.
---

- Status: Amended
- Date: 2026-12-19
- Amended by:
  - [ADR 0572](0572-ranyar-keeps-recent-pictures-for-chat-with-the-phones-key.md) — attachments in a provider request and Gemini's native stream for them
  - [ADR 0670](0670-the-persons-own-server-answers-ranyars-chat-first-with-what-a-laptop-finds-in-their-memory.md) — a server of the person's own answers before a laptop does, with the memories a laptop finds
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (the home device and a phone's own connection), [ADR 0502](0502-the-person-adds-model-connections-with-their-own-address-and-key.md) (model connections), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the unlocked dashboard and the Keystore-wrapped pair secret), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (a satellite holds no memories), [Android app](../../android/README.md#chat-without-a-laptop)

## Context

On the phone, Chat replies come from the home device over the live link ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)).
With every laptop asleep or offline, the phone has no model: a satellite holds no memories and runs no model ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)).
ADR 0512 lets the person add a connection on the phone whose key stays in the Android Keystore and never syncs; Task T-w8s8s asks that it be used only when no laptop is reachable, and that keys are never logged and never sent to the laptop.

A laptop keeps a connection's key in the system keychain or an owner-only file, never in `connections.json` ([`connections.py`](../../imprint/connections.py)).
The phone's data folder (`files/istaryo`) is what its Python sync core reads and exchanges.
The app already seals each pair secret with a non-exportable AES-GCM key in the Keystore ([`PairKeys.kt`](../../android/app/src/main/kotlin/com/istaryo/satellite/PairKeys.kt)).
The phone's Python has only the packages the sync core needs (cryptography, spake2, websockets, PyYAML in [`build.gradle.kts`](../../android/app/build.gradle.kts)), not the `openai` client a laptop's Chat uses.

## Decision

**One connection, sealed apart from everything that syncs.**
The phone keeps at most one connection: a kind (Anthropic, OpenAI, Google Gemini, or the person's own server), a model, the server's address for the last kind, and a key.
The Android host seals these as one JSON value with AES-256-GCM under its own non-exportable Keystore key, `istaryo.cloud.v1`, bound to its entry name.
It keeps the sealed value in the app's private preferences, outside the synced data folder, and backups exclude it as they exclude all app data.
A server of the person's own needs `https://` unless its address is on their own network.

**Only the unlocked dashboard reads it.**
The host hands the key's holder only to the dashboard it opens after an unlock ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)); background sync, the periodic worker and the Share target never get it.
The page sees the provider, model and host and whether a key is saved, never the key.
A value the Keystore can no longer open counts as none, and the person enters the key again.

**Used only when no laptop serves Chat.**
A turn goes to the phone's connection only when, as it starts, the live link has no home device for Chat.
A laptop that is reachable but refuses, fails or stops answering ends the turn with its error, and the turn does not move to the cloud.

**What the provider receives.**
The turn carries the conversation the phone holds and the new message, each passed through [`redaction.py`](../../imprint/redaction.py), with a short instruction saying that it cannot reach the person's memory.
It carries no tools, memories, Notes or other local data.
The phone streams it with Python's standard library: Anthropic's Messages API for Anthropic (asking for the server-side refusal fallback on the models that take it), and the chat completions API for the other kinds.
A redirect is an error, so the key is sent only to the connection's own address.
Errors name the HTTP status and the provider's message with the key removed and redacted; a refused key gets a fixed message.
The page labels these answers as coming from the provider, without the person's memory.

## Rejected alternatives

- **Keep the connection in the data folder, as `connections.json` and an owner-only key file.** The sync core reads that folder, and the key must never sync.
- **Send the phone's key to the laptop, or the laptop's key to the phone.** The task forbids the first. The second would copy a key to a device that did not need it, while the laptop already answers whenever it is online.
- **Move a turn to the cloud whenever the laptop fails or is slow.** A laptop that missed a deadline may still be writing its reply, the person would get an answer without their memory while expecting their laptop, and their cloud budget would be spent without a choice.
- **A Keystore key that needs a fresh authentication within a short time.** The dashboard opens only after an authentication already; a time-bound key fails in a long session, and a new screen lock invalidates it. It can be added later without changing where the value lives.
- **Bundle the `openai` or `anthropic` Python package in the APK.** Either brings its HTTP and validation stack into Chaquopy for two streamed requests that the standard library makes.

## Consequences

- Chat works on the phone with no laptop online, at the cost of the person's own provider account, and without their memory, which the page says.
- A key lives only on the phone that holds it: it does not follow the person to a new phone or a restored backup.
- One connection only; a second one, or choosing a provider per turn, is later work.
- The phone's two request formats must follow the providers' APIs; the laptop's Chat code is not shared.

## Invalidation conditions

- If a satellite starts holding memories or a model of its own, then this fallback is weighed against it and this record may be superseded.
- If the person wants the cloud to answer while a laptop is reachable, then the choice becomes a setting and this record is amended.
- If Chaquopy can install a provider's official client at a reasonable size, then the standard-library requests may be replaced; the storage and the rule for when the key is used stay.

## Validation

Built by Task T-w8s8s.
`tests/test_android_satellite_home.py` runs the phone's dashboard against a stand-in provider on loopback: an Anthropic turn sends the key only in its header with the conversation redacted, an OpenAI-compatible server streams, a refused key, a redirect and a mid-stream error give errors without the key, the key is not used while a laptop serves Chat, and the page never receives the key.
`EchoShareTest.kt` checks that the sealed value is bound to its entry.
On 2026-12-19 the arm64 debug APK ran on an Android 16 x86_64 emulator through ARM translation, paired with a scratch laptop of this branch on a local relay.
With the laptop online the page said answers come from it and its Chat reply arrived with the earlier turns.
With the laptop stopped, the page offered a cloud key; a stand-in OpenAI-compatible server on a private address took the saved connection, received the question with the key in its header, and its reply showed as coming from that server without memory.
On a real phone, a provider over the internet and a Keystore after a screen-lock change are unverified (Task T-6w904).
