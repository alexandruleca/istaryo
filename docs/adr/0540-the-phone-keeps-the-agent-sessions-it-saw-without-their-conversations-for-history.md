---
title: ADR 0540 — The phone keeps the agent sessions it saw, without their conversations, for History
description: The phone's host notes each paired device's Live report while the app is open and keeps, in its data folder, the names of the newest 50 sessions of the last 7 days that stopped being reported, never a question, a prompt or a conversation.
---

- Status: Accepted
- Date: 2026-12-20
- Scope: Checked in Python against the phone's host and in Playwright on mocked replies at 1500×900, 900×1500 and 412×915; on the Lenovo tablet the Agents page passed in both orientations (Task T-9e9cw).
- Related: [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md), [Android](../android.md#what-the-phone-does)

## Context

Task T-yqjw8 asks the app's Agents page for Running and History, with each session's state and device.
A laptop's History reads its own records and transcripts, but a paired device's Live report over the live link lists only the agents running now ([ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md)), and no op reads another device's History.
The phone keeps no memories, facts or transcripts ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)).

## Decision

The phone's host notes each Live report it reads, which happens only while the app is open and unlocked ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)):

- A session moves to History once its device stops listing it, because it ended or the device went offline, and back to Running if listed again; an online device that has not reported yet keeps its sessions where they were.
- An entry holds only the agent's id, its device and fingerprint, client, name, project, title, whether Istaryo hosts it, its Task's id and title, when it started and when it was last seen; never a question, a prompt, a message or the conversation.
- The newest 50 entries of the last 7 days are kept in `agents-seen.json` in the app's data folder, written whole when they change and at least once a minute while sessions run, so a restart keeps their last seen time; no sync dataset reads it.
  A file that cannot be read or parsed starts History again.

History lists those entries, the last seen first, as "Ended" with the time, or "Last seen" while the device is offline.

## Rejected alternatives

- **A live-link op that reads the laptop's History:** every laptop would need the update, an offline laptop would show nothing, and its History lists sessions the phone may never have been shown; it can come later beside this.
- **A synced History dataset:** it would copy transcripts' names from every laptop to the phone, which keeps as little as it can.
- **No History:** the Task asks for it, and Running alone loses a session the moment it ends.

## Consequences

- History has only what the phone saw while open: a session that started and ended while the app was closed is not there.
- "Ended" can also mean the device stopped sharing the session's workspace; the time says when it was last seen.
- Opening a History entry is not offered, since its device no longer reports it and the live link reads only running agents.

## Invalidation conditions

- If the live link gains a History op, then read the laptop's History from it and keep this file only for offline devices, or drop it.
- If the phone ever keeps conversations, then this decision's privacy argument has to be made again.

## Validation

- `test_android_satellite` checks that a session stays running while its device has not reported yet, moves to History once its device stops listing it or goes offline, with the time last seen and none of its prompt, leaves it when listed again, and is gone after 7 days; that a restart keeps a running session's last seen time within a minute; and that an unreadable file starts again.
- `satellite-agents.spec.ts` checks History rendered beside Running at 1500×900.
- Task T-9e9cw's Playwright run on 2026-12-20, on the Feature branch at 3e481bb4, took every page of the app at 1500×900, 900×1500 and 412×915, light and dark, on invented data (Artifact A-610d6): History under Running passed at each size, with each entry's end time, client, project and device.
- Not verified on the Lenovo tablet (T-9e9cw).
