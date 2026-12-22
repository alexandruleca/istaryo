---
title: ADR 0572 — Ranyar keeps recent pictures for Chat with the phone's key
description: A phone chat retains pictures from its three latest turns with pictures for follow-ups and keeps only names for older images and other files.
---

- Status: Accepted
- Date: 2026-12-22
- Scope: Ranyar's phone-kept chats
- Amends: [ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md) — attachments in a provider request and Gemini's native stream for them
- Related: [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md), [ADR 0570](0570-chat-keeps-attachments-with-the-message.md), [Ask](../android.md#chat-without-a-laptop)

## Context

A phone already keeps up to 50 chats and rewrites their messages in one JSON file on each turn.
The person may ask about the same picture again while the laptop is away.
A batch can approach 16 MiB including base64.
The phone has no document extractor.

## Decision

Keep redacted display names and file metadata with the question in `phone-chats.json`.
Keep pictures from the latest three user turns with pictures, including the current turn, under random IDs in the private `phone-chats.images` directory beside it.
Prune older pictures and pictures of evicted chats after saving the updated history.
Neither store syncs.

The phone checks file signatures and sizes with the shared Chat code.
For its own connection the phone sends pictures unchanged and text files as named blocks with the names and text redacted.
It refuses documents before saving the turn.
Anthropic takes image blocks and OpenAI-compatible servers take image URLs.
Gemini turns carrying files use [streamGenerateContent](https://ai.google.dev/api/generate-content) with inline parts, with the key still in a header.
Older pictures appear as `[image: name]` and other files by name.
When the laptop answers a phone-kept chat, the live link accepts text history only, so all earlier pictures go by name and only the current files go with the question.

## Rejected alternatives

- Putting base64 in the chat file would require loading and rewriting every chat's pictures for each new message.
- Keeping just the latest picture would lose the comparison when someone asks about two pictures sent in different turns.

## Consequences

Recent pictures take space on the phone and can reach the phone's configured provider on a later turn.
Text files and documents must be attached again if the page retries without supplying them.
The existing rule for choosing a laptop or the phone's connection stays in force.

## Invalidation conditions

If the phone gains document readers, reassess which documents it can safely send as redacted text.
If the live link accepts pictures in a phone's history, revisit the use of names for recent pictures there.

## Validation

On Linux, the phone dashboard tests used stand-in providers for each request shape, redaction, document refusal, picture retries, the three-turn boundary and eviction.
Real provider accounts and a physical phone remain unverified.
