---
title: ADR 0670 — The person's own server answers Ranyar's Chat first, with what a laptop finds in their memory
description: A model server of the person's own, connected in Ranyar, writes the answers in Chat and Echo while a laptop only searches the memory for it; requests to do something and documents stay with the laptop, which also answers when the server is away.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, and the laptop's search over the live link
- Amends: [ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md) — when a turn uses the phone's connection, and that it carries no memories, for a server of the person's own
- Related: [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md) (where a chat is kept), [ADR 0558](0558-a-satellite-gets-search-results-as-memory-nodes-and-opens-one-memory-at-a-time.md) (what a search gives a satellite), [ADR 0649](0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md) (Echo's own lookups), [Android](../android.md#a-server-of-your-own)

## Context

ADR 0525 uses the phone's own connection only while no laptop serves Chat, and gives it no memories.
That fits a cloud provider: the laptop knows more, and each answer costs money.

A server of the person's own is different.
It costs nothing per answer, often runs a larger model than the laptop, and stays on when the laptop sleeps.
The owner asked for it to answer in Ranyar too, chose "my server, with memory", and wants the laptop to answer when the server is away (T-af6q1).

Such a server writes text and has no tools.
Asked to add a reminder, a model says that it did.

## Decision

- **The server writes the answer, a laptop searches.**
  As a turn starts, Ranyar asks the laptop's search for up to 8 memories that fit the question, with up to 1200 characters of each around the words asked for, and puts them before it.
  The laptop redacts them first, as for any search from a phone.
  Ranyar waits up to 6 seconds for them, and then the server answers without, which the reply says.
- **Only a server of the person's own does this, and only while its switch is on.**
  The switch is on by itself for an address on a private network.
  For any other address the person turns it on, beside a line that says their memories go there.
  A company's provider still answers only without a laptop, and never gets a memory.
- **What the server cannot do goes to the laptop:** requests to add, change, send or start something, and documents.
  Fixed rules on the device decide, as for Echo.
  The server is also told that it only answers and must not say that it did something.
- **What Echo looks up itself stays first,** such as the agents, the Board and the time.
- **The laptop answers when the server is away or asleep, or fails before its first word.**
  The reply says so. A server that sleeps is woken meanwhile.
  A reply that has begun ends with the server's error, so two answers never mix.
- **Such a chat is kept on the phone,** as every chat that a laptop does not write.
  One kept on a laptop goes on there.

## Rejected alternatives

- **The laptop answers through its own connection to the server.** That exists on the laptop, and gives the tools too. But a phone whose laptop sleeps would lose the server, and the owner chose the server on the phone.
- **Give the server the laptop's search as a tool.** Many models that people run at home use tools badly, and each call is another round over the network. One search before the question gives most of it.
- **Give the server tools that write.** What a memory says could then make the model act. A laptop's Chat already has its rules for that.
- **Turn it on for every address.** A rented server is a third party, and memories should not go there without a word.

## Consequences

- Chat no longer needs the laptop's model, only its search, which is quick on a small laptop.
- Memories leave the laptop for the server without the laptop's owner choosing it there: whoever holds the paired, unlocked phone could read them in Search already.
- A private address means another machine on another network. A phone away from home sends the question, the memories and the server's key to whatever answers there; the switch and an `https` address avoid it.
- The rules may miss a request to do something. The server then says that it cannot, instead of doing it.
- A laptop with an earlier release sends short snippets only, so answers know less until it is updated.

## Invalidation conditions

- The models people run at home use tools reliably, so that the server can search by itself.
- Satellites get tools of their own, so that a request to do something needs no laptop.

## Validation

- `test_android_satellite_home.py` covers the server with memories, away, asleep and failing, what goes to the laptop, and the switch by address.
- `test_live_link_home.py` covers the longer, redacted excerpts.
- `satellite-ask.spec.ts` covers the switch, its warning and what a reply says about its source.
