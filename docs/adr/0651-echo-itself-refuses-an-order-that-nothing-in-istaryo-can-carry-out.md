---
title: ADR 0651 — Echo itself refuses an order that nothing in Istaryo can carry out
description: Fixed rules recognise a short order about something outside a chat, such as "set the study" or "call my sister", and Echo says that nothing has changed, because the model on the device claims that it did it.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0649](0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md) — an order that fits no action and that nothing here can carry out is answered by Echo, and no longer goes to Chat
- Related: [ADR 0646](0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md) (the model on the device), [ADR 0650](0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md) (Talk)

## Context

Told "set the study", Chat on a tablet answered "Understood, I have set the study" (T-6g3gy).
A false claim about a door or an alarm is worse than no answer.

Measured with the model on the device, on 30 orders in English and Romanian, and on 40 facts told in a chat and asked for later:

| What the model is told | Orders of 20 in English answered as if done | Facts given back, of 40 |
|---|---|---|
| Its instructions as they were | 14 | 31 |
| Also that it can only talk and must not say that something is done | 1 | 28 |
| Also to answer an order with "I cannot do that from this chat" | 0 | 29 |
| A note after the message, when the message is an order | 2 to 3 | 31 |

Its refusals spread to questions about what it had been told, and in Romanian it still claimed calls and messages.

## Decision

- **Fixed rules recognise the order,** in the same place as Echo's other rules: a short sentence that begins with a verb such as "turn", "lock", "play", "call" or "book" and names something outside a chat.
- **Echo answers it:** it cannot do that, nothing has changed, and what it can do by voice.
  For an order to an agent it names the Agents page.
- **It holds for every spoken order, and for a typed one when the model on this device would answer.**
  A spoken alarm still goes to a reachable laptop, whose Chat can set a reminder.
- **The model is no longer told to repeat everything it hears,** only what the person says about themselves, their people or their plans.

## Rejected alternatives

- **Instructions alone,** in four wordings: see the table.
- **A second pass of the model that checks its own answer.** Twice the wait, by the model that made the claim.

## Consequences

- The first version of the rules, on sentences written before it, found 49 of 51 orders and took 1 of 55 requests for words for one. That one is fixed, and the two orders it misses go to Chat.
- A new kind of order needs a line in the rules.

## Invalidation conditions

- If Istaryo learns to do one of these things, then its rule comes first and the order leaves this list.
- If the model on the device answers the 30 orders without a false claim and still gives back 31 facts, then the rules go.

## Validation

- `tests/test_android_satellite_echo.py` holds the orders and the requests for words.
