---
title: ADR 0576 — One mending diagnoses Land's queue for a project
description: Once a mending has looked at one Task that waits for Land, the project's other Tasks waiting alike start none for a day, and such Tasks are not offered as waiting for the person.
---

- Status: Accepted
- Date: 2026-12-23
- Amends:
  - [ADR 0311](0311-the-mend-role-starts-mending-sessions-that-diagnose-symptoms.md) — one mending for the Tasks of a project that wait for Land alike
  - [ADR 0494](0494-what-waits-for-the-person-wakes-mend-in-batches.md) — work that only waits for Land is not offered
- Related: [ADR 0574](0574-land-asks-again-in-the-same-pass-when-a-green-answer-has-expired.md), [Mending](../tasks.md#mending)

## Context

A device starts six mendings a day by default. On 2026-12-23 the Windows PC had started all six by 01:24, and Mend did nothing for the rest of the night while reviewed Tasks piled up behind Land.
Two of the six looked at Tasks with the same facts, "waiting for Land", and found the same cause (T-d25m7). Each further Task in the queue would have started another.
A batch of ten entries waiting for the person held five such Tasks. The mending left each with the person, saying that nothing was needed from them (T-hrdqk).

## Decision

A Task that waits for Land starts no mending when, within a day, one diagnosed another Task of the same project with the same facts, or is looking at one now. A failed or stopped mending does not count.
Work that only waits for Land is not offered in a batch of what waits for the person, and Needs you does not say that Mend looks at it first. It stays listed under Waiting to land, and its symptom still shows after two hours.

## Rejected alternatives

- **Raise the daily limit.** More mendings would have repeated the same diagnosis. The person can still raise it.
- **Group every symptom by its facts.** Conflicts, stacked work and pass-overs have causes of their own on each Task.

## Consequences

One stuck queue costs one mending a day for each project and device. A second cause behind the same words is found a day later, or when the person asks for a mending.
Paired devices do not share this: each may diagnose the queue once.

## Invalidation conditions

If Land gives a Task its own reason for waiting, then its facts differ and it starts a mending of its own again.

## Validation

`tests/test_dispatch_mend.py` and `tests/test_dispatch_waiting.py` on Linux.
