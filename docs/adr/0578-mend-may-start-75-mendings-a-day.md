---
title: ADR 0578 — Mend may start 75 mendings a day
description: dispatch.mend.daily_limit defaults to 75 instead of 6, still within dispatch.daily_limit.
---

- Status: Amended
- Date: 2026-12-23
- Amends: [ADR 0311](0311-the-mend-role-starts-mending-sessions-that-diagnose-symptoms.md) — the default of `dispatch.mend.daily_limit`
- Amended by: [ADR 0579](0579-mendings-have-a-daily-limit-of-their-own.md) — `dispatch.daily_limit` no longer covers mendings
- Related: [ADR 0576](0576-one-mending-diagnoses-lands-queue-for-a-project.md), [ADR 0577](0577-mend-moves-a-task-from-backlog-to-ready.md), [Mending](../tasks.md#mending)

## Context

A device started at most six mendings a day by default. On 2026-12-23 the Windows PC had used them by 01:24, and Mend did nothing for the rest of the night while reviewed Tasks piled up.
The person asked that day to "increase the default mend session count to 75".

## Decision

`dispatch.mend.daily_limit` defaults to 75. A value the person set stays. One mending at a time, and `dispatch.daily_limit` for all Dispatched sessions, hold as before.

## Rejected alternatives

*No alternative evaluation was recorded.*

## Consequences

Mend can answer symptoms all day, at the cost of more agent usage.
`dispatch.daily_limit` defaults to 10 and mendings start first in a pass, so on a device that keeps that default a busy Mend can use all ten and leave none for Work and Review. Before, it could use six.
The Windows PC allows 200 sessions a day, so its Mend reaches its own limit first.

## Invalidation conditions

If mendings leave Work or Review without sessions on devices with the default `dispatch.daily_limit`, then keep a share of it for them or raise it.

## Validation

The setting's tests on Linux. A day with more than six mendings has not been observed yet.
