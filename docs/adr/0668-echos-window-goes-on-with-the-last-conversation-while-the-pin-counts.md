---
title: ADR 0668 — Echo's window goes on with the last conversation while the PIN counts
description: The next window over other apps joins the same chat and shows its last question and answer, for half an hour after the last words; locking the device or asking for a new conversation ends it.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, on Android 13 and later
- Amends: [ADR 0652](0652-echo-shows-over-other-apps-in-androids-assistant-window-without-a-server-or-a-credential.md) — the chat outlives the window
- Amended by: [ADR 0693](0693-the-person-chooses-how-long-ranyars-pin-counts.md) — after how long a pause another conversation begins
- Related: [ADR 0659](0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md) (how long the PIN counts), [threat model](../threat-model.md#a-satellite-device)

## Context

Echo's window closes after ten seconds without a word, and each window began a chat of its own.
Whoever looked away and came back had to explain everything again.
Asked what Ranyar loses, the owner named only this (T-w3hnq).

## Decision

- **The next window joins the chat of the one before,** until half an hour has passed since the last words.
- **It shows the last question and its answer,** dimmed and not read aloud, and only while the PIN counts.
- **"Start over" or "new conversation" begins another one,** and locking the device does too.
- **It is held in memory only.** The chat itself stays with the other chats, as before.
- **When the laptop that keeps the chat is away, the question begins a new chat** with whoever answers.
  Ranyar's own page still says that the laptop is away, since the person opened that chat there.

## Rejected alternatives

- **A window that stays open longer.** It would listen to a room in which nobody talks to it.
- **Ending the conversation at "goodbye".** People say it to close the window, and would lose the conversation again.
- **Showing the whole conversation.** It covers the app in use; Ranyar's Ask has the chat.

## Consequences

- For as long as the PIN counts, whoever takes the unlocked device sees the last question and answer. They could already ask for them (ADR 0659).
- A question about something else joins the same chat, unless the person asks for a new conversation.

## Invalidation conditions

- If people often start over by hand, then a pause shorter than half an hour ends the conversation.

## Validation

- `EchoSessionTest` covers the half hour, the PIN, a locked device, a failed answer and the words that start over.
- `test_android_satellite_home.py` covers a chat whose laptop is there, coming or away.
- `satellite-echo.spec.ts` covers what the next window shows, in each layout.
- Not run: a physical phone or tablet.
