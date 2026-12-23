---
title: ADR 0577 — Mend moves a Task from Backlog to Ready
description: With "Decides for you" on, a mending may move a Task from Backlog to Ready, except one the person moved to Backlog, and the person can undo it until work begins.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0491](0491-mend-decides-for-the-person-within-a-boundary-istaryo-checks.md) — a ninth decision, `make_ready`
  - [ADR 0494](0494-what-waits-for-the-person-wakes-mend-in-batches.md) — a batch may make a Task Ready that is not in it
  - [ADR 0496](0496-mend-sends-a-task-that-needs-work-to-a-work-session.md) — Backlog is no longer the person's alone
- Related: [ADR 0259](0259-work-a-dispatched-session-creates-is-dispatched-for-one-generation.md), [ADR 0578](0578-mend-may-start-75-mendings-a-day.md), [the Board](../tasks.md#deciding-for-you)

## Context

A mending files what it finds in Backlog, and only the person could take a Task out of there.
On 2026-12-23 at 01:22 Mend filed the cause of a stalled Land (T-d25m7, P1) in Backlog. It was still there at 06:00, with 30 reviewed Tasks waiting behind it.
The same night a mending left T-nxm5g with the person only because the two Tasks it waited for were in Backlog.
The person said that day: "We can let [Mend] move tasks to ready it doesn't need me".

## Decision

With "Decides for you" on, a mending may decide `make_ready` on a Task in Backlog. Istaryo moves it to Ready as Mend, with the reason, and Work takes it like any Ready Task, after its Blockers.
The Task needs acceptance criteria and no Blocked mark. The boundary of ADR 0491 holds: not a Task the person took, one a live session holds, or one that waits on a `security`, `data-loss` or `spending` Question, and at most twice for a Task.
A Task the person moved to Backlog stays there. One they created there and never moved may be made Ready.
Work the person has not let the Dispatcher take stays out of reach: a workspace whose autonomy is not `ready`, a Feature that is not dispatched, and a follow-up of a follow-up until it is released.
A batch of what waits for the person may decide this on Tasks outside the batch, since what waits often waits for one of those.
The person can undo it from Needs you until someone takes the Task.

## Rejected alternatives

- **Let `start_work` take Tasks from Backlog.** It starts a session at once and refuses a Task with open Blockers, so it could not prepare a chain of Tasks.
- **Let a mending create Tasks in Ready.** Istaryo would make no check, and nothing would list it for the person or let them undo it.

## Consequences

A fix Mend files can be worked, reviewed and landed with nobody at the keyboard. More sessions start, within `dispatch.daily_limit`.
Which Backlog Tasks are clear enough is the mending's judgement: the skill tells it to leave ideas, plans and open scope in Backlog.
A device on an earlier release shows the decision by its name in Settled by Mend and offers no undo.

## Invalidation conditions

If the person often undoes these moves, then narrow them to Tasks a mending filed.

## Validation

`tests/test_dispatch_decisions.py` on Linux covers the move, each refusal, a batch and the undo. No live mending has made this decision yet.
