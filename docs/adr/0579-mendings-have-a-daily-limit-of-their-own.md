---
title: ADR 0579 — Mendings have a daily limit of their own
description: Mendings count toward dispatch.mend.daily_limit alone; dispatch.daily_limit counts and holds the other Dispatched sessions only.
---

- Status: Accepted
- Date: 2026-12-23
- Amends:
  - [ADR 0311](0311-the-mend-role-starts-mending-sessions-that-diagnose-symptoms.md) — mendings no longer count toward `dispatch.daily_limit`
  - [ADR 0314](0314-the-person-asks-for-a-mending-of-a-task-on-this-device.md) — `dispatch.daily_limit` no longer refuses a mending the person asks for
  - [ADR 0578](0578-mend-may-start-75-mendings-a-day.md) — `dispatch.daily_limit` no longer covers mendings
- Related: [ADR 0220](0220-a-dispatcher-starts-agent-sessions-for-board-tasks-when-the-person-switches-it-on.md), [ADR 0325](0325-the-dispatcher-starts-no-session-while-the-temp-disk-is-nearly-full.md), [Mending](../tasks.md#mending)

## Context

Mendings counted toward both `dispatch.mend.daily_limit` and `dispatch.daily_limit`.
With the first at 75 and the second at 10 by default ([ADR 0578](0578-mend-may-start-75-mendings-a-day.md)), Mend could never reach its own limit, and could use every session Work and Review had.
A day of much Work also stopped Mend, when stuck Tasks need it most.
The person asked on 2026-12-23: "Mend sessions should be separate setting from the dispatcher count".

## Decision

A mending counts toward `dispatch.mend.daily_limit` only.
`dispatch.daily_limit` counts the other Dispatched sessions, and reaching it holds those and leaves Mend going, both for due symptoms and for a mending the person asks for.

What protects the computer still covers both: `dispatch.concurrency`, the sessions that run at once, and `dispatch.min_free_percent`. One mending at a time holds as before.

The Board's strip shows Mend's count beside the other while Mend is on.

## Rejected alternatives

*No alternative evaluation was recorded.*

## Consequences

Mend and the other roles cannot use up each other's day.
A device may start up to the sum of both limits a day: 85 sessions by default, instead of 10. A person who set `dispatch.daily_limit` low to spare their plans must now lower `dispatch.mend.daily_limit` too, if Mend is on.
With `dispatch.concurrency` at 1, a mending still makes Work wait while it runs.

## Invalidation conditions

If mendings hold the only session slot often enough to delay Work, then give Mend a slot of its own.

## Validation

Tests on Linux: a pass at the Dispatcher's daily limit starts a mending and no Work; mendings leave that limit's count unchanged; a full temp disk and full concurrency still hold Mend.
