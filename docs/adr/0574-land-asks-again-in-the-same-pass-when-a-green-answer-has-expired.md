---
title: ADR 0574 — Land asks again in the same pass when a green answer has expired
description: A green base CI answer older than 30 seconds is asked for again and waited for, up to 20 seconds, within the pass that wants to land, so passes minutes apart still land.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0308](0308-land-waits-for-the-remote-bases-ci.md) — how a green answer that has expired is renewed
- Related: [ADR 0575](0575-a-deploy-whose-connection-failed-is-tried-again-after-a-growing-wait.md), [ADR 0576](0576-one-mending-diagnoses-lands-queue-for-a-project.md), [landing](../dispatcher/landing.md#base-ci-before-landing)

## Context

A green answer counts for 30 seconds. An expired one was asked for again in the background, and the pass gave up on that base.
The next pass found the new answer expired too, unless it came within 30 seconds, so nothing landed.
On 2026-12-22 from 21:56 to 2026-12-23 05:59, the Windows PC merged none of about 28 reviewed Tasks onto a `dev` whose CI was green throughout (T-d25m7).
Nothing recorded why: such a pass leaves no run, and each expiry restarted `dispatch.ci_wait_minutes`.

## Decision

When the answer for the current base commit was green and has expired, the pass that wants to land asks again and waits for the answer, up to 20 seconds (`RECHECK_WITHIN`).
A green answer lets it land. A red one holds the base. Without an answer in time it lands nothing, the Dispatcher's status says Land waits for CI, and a later pass goes on.
A commit not yet known to be green is still asked about in the background.

## Rejected alternatives

- **Use the answer the last pass asked for, however old it is.** A run that turned red on a rerun since would be landed on, which `test_an_expired_green_verdict_is_refreshed_before_landing` forbids.
- **Wake a pass when the answer arrives.** A pass can take longer than 30 seconds before it reaches a Task, so the answer could still expire.
- **Let a green answer count for longer.** Any fixed time is shorter than some pass, and longer times land on older answers.

## Consequences

Land never pushes on an answer older than 30 seconds, and the time between passes no longer matters.
A pass that lands waits a few seconds more, at most 20 for each base, and only when a Task is ready to land there.

## Invalidation conditions

If GitHub often takes longer than 20 seconds to answer, then Land defers again and the wait needs another place than the pass.

## Validation

`tests/test_dispatch_base_ci.py` on Linux, with a disposable remote and a mocked GitHub: passes 31 seconds, 3 minutes and 10 minutes apart land, and each failed before this change; an expired answer that turned red, or is not renewed in time, lands nothing.
Not run against GitHub, on Windows or on macOS before landing.
