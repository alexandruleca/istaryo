---
title: ADR 0539 — The phone and tablet app opens each agent session as a chat read over the live link
description: The satellite Agents page lists the sessions running on every paired device and opens one as a conversation read on its own device over the live link, with the permission request inline at its end, Stop and a message box behind Android's confirmation; Home counts Needs you as the laptop does, and an agent's notification opens its session.
---

- Status: Amended
- Date: 2026-12-20
- Scope: Checked in Playwright on mocked phone-host replies at 1500×900, 900×1500 and 412×915, light and dark, in Python against the phone's host and over a relay between two devices; on the Lenovo tablet the WebView and the biometric prompt passed against a stand-in laptop (Task T-9e9cw), so not with a real laptop's counts.
- Amends: [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) — a tapped agent notification opens its session instead of Needs you, and Home counts Needs you as the laptop does
- Amended by: [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) — its actions, each confirmed by Android: one confirmation turns on automode on a device, which then answers its agents' permission requests without the phone
- Related: [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md), [ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md), [ADR 0248](0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md), [ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md), [ADR 0540](0540-the-phone-keeps-the-agent-sessions-it-saw-without-their-conversations-for-history.md), [Android](../android.md#what-the-phone-does)

## Context

The Android app's Agents page showed each paired laptop's agents as cards, with a message box, Stop and the prompt's buttons on each card, and no conversation ([ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) gave the live link a `trail` op, which only the laptop's Live panel used).
Needs you listed the agents with a pending prompt beside the Board's requests, and a tapped agent notification opened Needs you.

Feature T-3r3y2 asked for the tablet UI to show chats "very much like the chat gpt ui" and to be "as easy to use as possible".
Task T-hh9tz made one conversation component for Chat, Live's panel, hosted sessions and this app, and [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) left the session view to Task T-yqjw8, with Needs-you cards on Home and the phone's bar hidden inside an open session.

Two counts disagreed: the laptop counts its Needs-you entries as one per Task, else one per agent or request, and counts an agent while it waits for an answer, with or without a prompt ([ADR 0248](0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md)); the phone counted agents with prompts plus every request.

## Decision

**Agents lists the sessions running on every paired device** under Running, those that need an answer first, each with its state (Needs your answer, Waiting for you, Working, Idle), client, project and device, and a note for each offline device; History follows ([ADR 0540](0540-the-phone-keeps-the-agent-sessions-it-saw-without-their-conversations-for-history.md)).
The tablet's sidebar lists the same sessions and marks the open one.

**A session opens as one conversation**, on T-hh9tz's component, read on the agent's own device:

- The phone's host answers `read/conversation` by calling the live link's `trail` op, which reads and redacts the page on that device as its own panel does, and the page polls it every 2.5 seconds while the session is open, as Live's panel does.
  The phone keeps none of it; an offline device leaves what was loaded on screen with a note, and a session that ends stops being read and keeps what was loaded, without the failed read's note.
- The permission request sits at the end of the conversation, with **Allow** and **Deny** and an optional reason, and a question shows its options there; a session waiting for an answer without a prompt says so there.
- The message box sends a terminal session a message, shown with Live's delivery states, and a session Istaryo hosts a prompt, its next turn ([ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
  **Stop** stops a hosted session's running turn, or a Dispatched run.
- Each action still goes through Android's own biometric or screen-lock confirmation, which now also takes the hosted session's `prompt` and `cancel`, and still needs the laptop's **Let … answer my agents** switch ([ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)); without it the box and the buttons say where to turn it on.
- The header opens a details sheet, at the side on a tablet and from the bottom on a phone: the device and whether it is online, the project and folder, the branch from the held Task's last checkpoint, how it runs (Dispatched with its role, hosted by Istaryo, or in a terminal) and its model, when it started, how full its context is, its Task with **Open**, the files it changed with their line counts and the checkpoint's files, and **Stop** or where to stop it.
- On a phone the bottom bar leaves the screen inside an open session, and **Back** in the top bar returns.

**Home counts Needs you as the laptop does**: one entry per Task, else per agent or request, and an agent while its state is waiting for an answer.
Each entry is a card: an agent's prompt is answered in place, with **Open session**, and a request opens its Task.
The bar's, the rail's and the sidebar's counts are that number, and Needs you lists the same cards with **Dismiss** on requests.

**An agent's notification opens its session at its prompt**, once the next Live report names the agent; a prompt answered elsewhere leaves the session open without it.
Board notifications open the Board at their Task as before ([ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md)).

## Rejected alternatives

- **Keep the cards and add a conversation dialog:** one session would have two places to act, and the cards' buttons crowd a phone; a chat column keeps the prompt where the conversation ends.
- **Copy conversations to the phone through sync:** they would rest on a device that keeps no memories; the live link reads them on their device, redacted there, only while shown.
- **An always-open Needs-you pane beside the session:** [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) rejected it; the prompt shows inline and on Home's cards.
- **Count only agents with a pending prompt:** an agent that asked in plain text waits as long and the laptop counts it, so the two counts differed.
- **Read the branch and mode from the Live report:** it carries neither, and changing it would need every laptop updated; the Task's checkpoint has the branch, and the report already says whether a session is Dispatched or hosted.

## Consequences

- An open session costs a live-link request every 2.5 seconds; nothing is read while none is open.
- Live's panel and the phone poll the trail through one shared hook, so a fix to one reaches the other.
- With one laptop the counts match for agents, Questions, comments and assigned Tasks; the phone cannot see the laptop's other rows (a workspace's requests, Mend and landing), and with several laptops it adds their agents together.
- The branch shows only for an agent that holds a Task with a checkpoint.
- An agent notification now says to open its session.

## Invalidation conditions

- If the Live report gains the branch or the run mode, then read them there instead of from the Task.
- If polling an open session drains the phone or the link, then push trail changes over the link.
- If the laptop's other Needs-you rows become portable, then the phone counts them too.

## Validation

- Playwright (`imprint/ui/tests/satellite-agents.spec.ts`) at 1500×900 and 412×915 checks the list with Running and History, the conversation read for one agent then after its last entry, Allow through the native confirmation, Deny with a reason, Stop on a Dispatched run and on a hosted turn, a prompt to a hosted session, a message's delivery states, the withheld grant, an ended session that stops being read, the bar hidden in a session, the details sheet, Home's five entries from `tests/fixtures/satellite-needs-you.json`, and a notification opening the session at its prompt; `satellite.spec.ts`, `satellite-shell.spec.ts` and `satellite-ask.spec.ts` still pass, and so do Live's and the hosted pages' specs.
- `test_android_satellite` checks the host's conversation path and its offline answer, the confirmed `prompt` and `cancel`, and the laptop's own count of the same fixture (five entries).
- `test_live_link` has a phone on one device read a session hosted on another over a relay: refused before the grant, then its prompt, conversation, an answer, a message and a stopped turn, each named in the trail.
- Task T-9e9cw's Playwright run on 2026-12-20, on the Feature branch at 3e481bb4, took every page of the app at 1500×900, 900×1500 and 412×915, light and dark, on invented data (Artifact A-610d6): Agents' list, an open session with its permission card, Needs you and Home passed with no sideways scroll and no target under 44 px.
  On a phone a waiting session's line in the list cuts its device ("… · Works…"), filed as T-9xpmw.
- Not verified on the Lenovo tablet: the WebView, the biometric prompt and a real laptop's counts (T-9e9cw).
