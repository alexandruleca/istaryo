---
title: ADR 0526 — Android asks the person to confirm each share before it goes to their memory
description: The Android Share target accepts text and URLs from any app but keeps one only after the person confirms it with a biometric or their screen lock, then sends it once to the home device's ingest or keeps it in an outbox on the phone.
---

- Status: Amended
- Date: 2026-12-19
- Amended by: [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) — what confirms a share
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (the home device's `ingest`), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the unlocked dashboard), [Android app](../../android/README.md#share-to-istaryo)

## Context

Task T-w8s8s adds Istaryo to Android's share sheet: a URL or text shared from another app goes to the home device, which fetches, redacts and stores it in the person's memory ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)).
A share target must be an exported Activity with an `ACTION_SEND` filter, and any installed app can start it with an intent the person never sees.
What it stores reaches the person's agents through search, so text injected there could instruct them.
The dashboard opens only after an authentication ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)), but a share should not need the whole app to open.

## Decision

The Share target shows Android's biometric prompt, with the screen lock as the alternative, before it keeps anything.
The prompt shows the start of the shared text, so the person confirms what goes to their memory.
Cancelling or failing the prompt drops the share.

A confirmed share goes into an outbox file in the phone's data folder, which no sync dataset reads.
While sync runs (the app is open, the Share target waits up to 20 seconds, or the periodic worker runs), the outbox sends each waiting share to the home device's `ingest` once.
A text that is a single `http(s)` URL goes as a URL for the laptop to fetch; anything else goes as text.
A refusal marks the share failed.
A lost answer marks it unconfirmed, because the laptop may have stored it; it is not sent again, to that device or another, until the person chooses Send again.
The Ask page lists the outbox and also accepts a URL or text typed there.

## Rejected alternatives

- **Accept shares without a confirmation, as most share targets do.** Any app could then write into the person's memory without their knowledge.
- **Open the full dashboard for each share.** It shows the person's data to confirm one write and needs the WebView and the loopback server for a single request.
- **Retry a share that got no answer, on the same or another laptop.** A capture would be stored twice ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) sends each request to one device only).

## Consequences

- Each share costs one confirmation.
- A share made while every laptop is offline waits on the phone; Android runs the periodic worker at most every 15 minutes, so it may arrive later than the next time the laptop comes online.
- Files and images are not shared yet: `ingest` takes a file, but the filter accepts `text/plain` only.

## Invalidation conditions

- If Android offers a way to know that the person, not an app, started a share, then the confirmation may be dropped and this record amended.
- If shares of files are added, then their size and confirmation are decided in an amendment.

## Validation

Built by Task T-w8s8s.
`tests/test_android_satellite_home.py` covers the outbox: waiting while offline, sending once, a refusal, a lost answer that waits for the person, and the Share target's wait for sync.
`EchoShareTest.kt` covers which intents are accepted and what the person is told.
On 2026-12-19, on an Android 16 x86_64 emulator running the arm64 APK, a text share started with `am start -a android.intent.action.SEND` showed the screen-lock prompt with its preview, and after the PIN the paired scratch laptop received one `ingest` and the phone's Shared list said it was saved there.
A real phone and sharing from other apps' share sheets are Task T-6w904.
