---
title: ADR 0649 — Echo on Ranyar picks its own answers by fixed rules, and only adds what can be deleted
description: Asked by voice, Echo says which agents work or wait, what is on the Board and what is due, and adds a Note, a reminder or a Task, from what the device holds; fixed rules choose the action, since they beat both models on the device.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar
- Amended by: [ADR 0651](0651-echo-itself-refuses-an-order-that-nothing-in-istaryo-can-carry-out.md) — an order that nothing here can carry out is answered by Echo, not Chat
- Related: [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) (lights by fixed rules), [ADR 0646](0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md) (the model on the device), [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) (what needs the PIN), [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (a laptop's Chat and search)

## Context

The owner wants to ask Echo on a phone or tablet about agents, the Board and memories, to manage things faster (T-s7e50).
Until now every such question went to a laptop's Chat, which takes seconds, and without a laptop to a model that knows none of it and makes something up.
The device already holds what most of these questions need: the Board, reminders, Notes, and what each reachable laptop reports about its agents.

The first plan was a second model under one billion parameters that turns a sentence into one of a fixed list of actions.
Measured on 120 sentences that nobody had looked at while writing the rules or the prompts, 24 of them questions that must go to Chat:

| Who chooses | Right | Left to Chat though an action fits | Wrong action | Time for each, on a desktop's processor |
|---|---|---|---|---|
| Fixed rules | 96 | 19 | 5 | none to speak of |
| Qwen3.5 2B, the model Ranyar already downloads | 93 | 22 | 5 | 0.82 s |
| Qwen3.5 0.8B | 77 | 35 | 8 | 0.38 s |

## Decision

- **Fixed rules choose the action,** in plain code: agents, what needs the person, the Board, what is due, a search of memories, or adding a Note, a reminder or a Task.
  A sentence no rule is sure of goes to Chat as before.
- **Echo answers in a sentence or two from what the device has,** with at most three names and the count of the rest, since the answer is heard.
  When it cannot know, such as about agents while no laptop is reachable, it says so.
- **A search of memories goes to a laptop's Chat,** which holds them.
  Without a laptop Echo looks in the Notes, Tasks and Artifacts on the device and says that it looked only there.
- **What Echo adds, the person can delete again:** a Note, a reminder, or a Task in the Backlog of the project used last.
  It says what it added, and it asks again when the time or the text is missing.
- **Echo never acts on an agent.**
  An answer, a message, a start or a stop stay on their pages, behind the PIN and their own confirmation.
- **Typed questions are only looked up, and only when this device's model would answer them.**
  "Write down three ideas for dinner" typed in Chat asks the model; a laptop's Chat has tools of its own.
- **All of it waits for Ranyar's PIN,** also after "Hey Echo": the Board and the agents are not for everyone in the room.

## Rejected alternatives

- **A second, smaller model that picks the action.** It was wrong more often than the rules, takes a second at the tablet's speed, half a gigabyte to download and as much memory while it is held.
- **The 2B model as the picker.** As good as the rules at first sight, but it has to be loaded, and a wrong choice cannot be explained or corrected by a line of code.
- **The nearest example sentence by meaning,** with the model that searches long chats: 40 of 89 right.
- **Letting Echo answer agents by voice.** A misheard word could approve a command.
- **Guessing when two actions fit.** Chat answers instead, or Echo asks again.

## Consequences

- The rules know English only, as Talk's commands do.
- A new way to ask is a new line in the rules, with a sentence in the tests.
- Echo hears "task" and "note" as orders to write something down; what it wrote is one tap away on its page.
- Reminders by voice are Istaryo's own and reach every device; a timer stays in the device's clock app.

## Invalidation conditions

- If a model small enough to stay loaded chooses better than the rules on sentences neither has seen, then it chooses and the rules check it.
- If Talk takes other languages, then the rules are not translated but weighed against such a model again.
- If people miss an action on agents by voice, then it is added with the PIN and a spoken confirmation, each action by name.

## Validation

- `tests/test_android_satellite_echo.py` holds sentences for each action and for Chat, the times people say, each spoken answer, and that typed words add nothing.
- Playwright covers Talk: what Echo looks up or adds on the device, and what still goes to Chat.
