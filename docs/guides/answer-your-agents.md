---
title: Follow your agents and answer them
description: See what each AI agent is doing right now, and answer its questions and permission requests from one place.
---

Agents stop when they need a decision or your permission.
**Live** shows what each one is doing, and **Needs you** collects everything that waits for you, so you do not have to look through terminal windows.

![Ada's conversation opened from Live: what it did, then a question with two answers to choose from and a box for your own](../../site/src/assets/shots/agent.png)

## Steps

1. Open **Forge** at the top of the window and choose **Live**.
   Each card is one running agent, with its project and what it is doing.
   Those that need your answer come first.
2. Press **Conversation** on a card to read what the agent said and did, or **Message** to write to it.
3. Choose **Needs you** beside Live to see everything that waits for you, one entry per Task.
   Home shows the first of them too.
4. For a permission request, read what the agent wants to do, then choose **Allow** or **Deny**.
   With **Deny** you can add why, or what to do instead.
   A session you started from Istaryo shows its agent's own buttons instead, such as **Allow once** and **Reject**, and either one is sent as soon as you press it.
5. For a question, choose one of the answers or type your own, then press **Answer**.
   A session you started from Istaryo takes only the answers it offers, or **Skip** to go on without one.
   For a question on a Task, one click on an option answers it, and the recommended one is marked.
   Where an entry has no buttons, answer in the agent's own window: a message does not answer it.
6. Dismiss what you do not want to act on with the **×** at the end of its entry.

## What you can answer here

| Agent | Permission requests | Questions |
|---|---|---|
| Any agent in a session you started from Istaryo | Its own buttons, such as **Allow once** and **Reject** | One of its options, or **Skip**; OpenCode asks in its reply |
| Claude Code | **Allow** or **Deny** | One of its options, or your own words |
| Codex | **Allow** or **Deny**, for 15 seconds | In its own window |
| Cursor's command-line agent | **Deny** only, for 10 seconds | In its own window |
| Grok and OpenCode | In their own window | In their own window |

Every row but the first is about an agent you opened in its own window.

When an agent simply ends its turn with a question, Live shows the question without buttons: answer it in the agent's own window, where the agent waits for your next prompt.

To answer from your phone, see [Answer your agents from your phone](answer-from-your-phone.md).

## If it does not work

- **Live is empty.**
  An agent shows only while it is open and connected: see [Install Istaryo and connect your agents](connect-your-agents.md).
  A project whose agents all wait for their next prompt is under **Idle projects**.
- **There is only Deny.**
  Cursor's command-line agent takes only a refusal from here, so allow its request in its own window.
- **The request is gone.**
  Codex and Cursor take it back after a few seconds and ask in their own window instead.
  With Claude Code, somebody has answered there already; the first answer counts.
- **Codex's requests never show here.**
  Codex has to trust Istaryo's hooks first: see step 8 of [Install Istaryo and connect your agents](connect-your-agents.md#steps).
- **An agent on another computer cannot be answered.**
  That computer has to allow it: open **Devices** there (**Devices and sync** in the advanced dashboard), find this computer under **Paired devices**, open **What … may do here** and switch on **Let … answer my agents**.

## More

[Live](../agents/live.md) and [Needs you](../agents/needs-you.md) describe both pages in full.
