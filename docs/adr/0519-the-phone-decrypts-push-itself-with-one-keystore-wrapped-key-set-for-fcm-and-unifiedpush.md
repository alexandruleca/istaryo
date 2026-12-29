---
title: ADR 0519 — The phone decrypts push itself with one Keystore-wrapped key set for FCM and UnifiedPush
description: The Android app keeps one RFC 8291 key set sealed by the Android Keystore, registers through FCM when its build carries the Firebase configuration and Google Play services are present and through a UnifiedPush distributor otherwise, decrypts each message itself and shows a notification that opens the page it names.
---

- Status: Amended
- Date: 2026-12-19
- Scope: The Android satellite app
- Amended by: [ADR 0682](0682-ranyars-private-notifications-are-secret-ones-under-a-short-line.md) — what a locked device shows of a notification
- Related: [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md) (the laptop side and the gateway), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the unlocked dashboard), [ADR 0520](0520-the-fcm-client-configuration-enters-the-build-from-a-git-ignored-file-or-a-ci-secret.md) (the Firebase configuration), [sync](../sync.md#on-the-android-phone)

## Context

[ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md) decided how a laptop encrypts and sends a push message and how the relay's gateway forwards it.
Task T-sc9dn needs the phone's half: where the keys live, which transport the phone registers with, what it does with a message, and how it behaves when a transport fails.
The UnifiedPush connector 3.x generates its own Web Push keys and decrypts in its own receiver, while the FCM path delivers raw ciphertext that the app has to decrypt itself.
The gateway seals a token with a fresh nonce on every registration, so every registration produces a different endpoint, and the pairs hear of each new endpoint at an exchange.

## Decision

**One key set, sealed by the Keystore.**
The app makes one P-256 key pair and a 16-byte authentication secret on first use.
It keeps them in its private preferences, sealed with an AES key in the Android Keystore (`istaryo.push.v1`), as it seals the pair secrets.
FCM and UnifiedPush use the same key set: the app gives the connector its own key manager and receiver, and the manifest removes the connector's receiver.
The endpoint names the token, not the keys, so a new key set keeps the endpoint; every subscription handed to sync carries the keys as they are.

**The transport is chosen at each unlock and when FCM rotates the token.**
- FCM, when the APK carries the Firebase configuration and Google Play services report themselves available.
  The app asks the gateway its build names (`-PistaryoPushGateway`, `https://push.quentistaryo.com` by default; `BuildConfig.PUSH_GATEWAY`) to seal its token, and registers a token again only when it changed, the endpoint is missing or seven days have passed.
  If the gateway cannot be reached, the worker retries later and keeps the previous endpoint.
- UnifiedPush otherwise, through the distributor the person chose, or the first one installed.
- Neither: the app withdraws its endpoint and relies on WorkManager polling.

The app records which transport the registration chose, and it ignores an endpoint that arrives from the other one.
The subscription travels in every exchange; a change asks the pairs for an exchange at once.

**The phone decrypts, shows and catches up.**
A message must be a single `aes128gcm` record whose sender key is a valid P-256 point and whose padding ends the record. Anything else is dropped and logged without its content.
The plaintext must be one of the four notices (`agent`, `question`, `review`, `comment`), with identifiers that match a strict pattern and a title of at most 200 characters with control characters removed.
The notification's lock-screen version says only "Something needs you".
Tapping it opens the app, which unlocks ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)) and then opens Needs you at the agent's prompt, or the Board at the Task.
Each message also starts a short expedited sync, which brings the details over the pair.
On Android 13 and later, the app asks for the notification permission after the first unlock.

## Rejected alternatives

- **The connector's own keys for UnifiedPush.** That would mean two key sets and two decryption paths, and the FCM path needs the app's own keys anyway.
- **A visible FCM notification payload.** Google would see the text, which [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md) rules out.
- **Falling back to UnifiedPush when the gateway fails.** A passing network error would withdraw a working FCM endpoint from every pair.
- **Registering on every unlock.** Each registration seals the token anew, so every unlock would hand each pair a new endpoint and start an exchange for nothing.

## Consequences

- With Google Play services, a waiting agent reaches the phone in seconds, also in Doze, through a high-priority data message only the phone can read.
- Without Google services, the person installs a distributor such as ntfy. Devices names the push host and the `sync.push_hosts` command that lets the laptops post to it.
- Reinstalling the app makes a new key set, and the pairs learn it at the next exchange; until then, messages sealed for the old keys are dropped.
- A build without the Firebase configuration uses only UnifiedPush and polling ([ADR 0520](0520-the-fcm-client-configuration-enters-the-build-from-a-git-ignored-file-or-a-ci-secret.md)).

## Invalidation conditions

- If FCM starts requiring a visible notification payload for high priority, then the Doze promise needs another transport or a different message.
- If the UnifiedPush connector no longer allows its key manager and receiver to be replaced, then the app needs a second key set or its own distributor client.
- If notices need more than the four kinds or a longer text, then the plaintext validation and the 4096-byte record limit have to be revisited together.

## Validation

- JVM unit tests (`PushTest`): the RFC 8291 example message decrypts; a tampered record, another secret, a fresh key, bad framing and an off-curve sender key are refused; generated keys round-trip; notice parsing rejects unknown kinds, bad identifiers and control characters.
- Emulator (Pixel 9 image, Android 16, Google Play services, 2026-12-19): this branch's relay ran with the gateway and real FCM credentials, and a scratch laptop ran this branch's sender.
  With the phone in forced deep Doze, screen off and unplugged, the laptop's agent began waiting at 938.888 s; after the 15-second grace it posted 235 bytes of `aes128gcm` at 953.904; the gateway answered 201 at 954.158; and the phone showed "Claude Code asks for your permission" at about 954.27 (host clock), still in deep idle.
  Tapping the notification and unlocking opened Needs you at the Release agent's `make release-check` prompt.
  An earlier attempt on the same emulator took 127 seconds. GMS's own log showed that its connection to Google had gone silent after an emulator crash; the message came in a second after its heartbeat reconnected.
- The same emulator with a build without the Firebase configuration, and ntfy 1.25.2 from F-Droid installed: the app registered through UnifiedPush, and the laptop received an `ntfy.sh` endpoint.
  The laptop posted 235 bytes of `aes128gcm` to ntfy.sh at 866.927 s, which answered 200, and the phone showed the agent notification at about 867.8 s, 16 seconds after the agent began waiting.
  That image has Google Play services, so this was the fallback a build without FCM takes, not a phone without Google services.
- Emulator without Google services (`android-36;default;x86_64`, AOSP Android 16, no `com.google` package installed), 2026-12-19. It ran the x86_64 APK built from the Feature branch at 709bdea3 without the Firebase configuration, with ntfy 1.25.2 from F-Droid installed.
  The app registered through UnifiedPush, and Devices read "Through ntfy.sh, end-to-end encrypted". After pairing, the laptop received the `ntfy.sh` endpoint at 883.485 s.
  With the app in the background and the screen off, the laptop's agent began waiting at 911.550. The laptop posted 235 bytes of `aes128gcm` to ntfy.sh at 926.651, which answered 200 at 927.050, and the phone showed "Claude Code asks for your permission" at 927.14 (host clock), 15.6 seconds after the agent began waiting.
  Tapping the notification and unlocking opened Needs you at the Release agent's `make release-check` prompt.
- Every body the laptop sent was checked for the notice's text and the prompt identifier, and neither appeared. The gateway's test (`TestRelayPushSealedAcrossInstances`) shows that FCM receives only `ciphertext`, the body encoded as base64.
- The run found and fixed a bug: making the first key set had removed the endpoint just saved, so the pairs never received it.
- `assembleArm64Release` (R8 on): the mapping keeps every component in the merged manifest (the FCM service, both receivers, the Application, Firebase's registrars and the UnifiedPush connector's components) and the workers with their constructors, with no rule of the app's own.
  The push and update code hands Python only strings, so Chaquopy calls none of it by name. The release APK is 28.6 MiB.
- Not run: a physical arm64 phone, and the deployed gateway (Task T-679g4).
