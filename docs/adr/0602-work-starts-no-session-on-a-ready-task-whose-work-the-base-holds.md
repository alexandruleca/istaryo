---
title: ADR 0602 — Work starts no session on a Ready Task whose work the base holds
description: Before Work starts on a Ready Task that was reviewed before, the Dispatcher fetches its remote base; when that holds the Task's own work, it comments to the person instead of starting a session.
---

- Status: Accepted
- Date: 2026-12-24
- Amends:
  - [ADR 0220](0220-a-dispatcher-starts-agent-sessions-for-board-tasks-when-the-person-switches-it-on.md) — Work passes over a Ready Task whose work its base already holds
  - [ADR 0496](0496-mend-sends-a-task-that-needs-work-to-a-work-session.md) — `start_work` is refused for such a Task
- Related: [ADR 0286](0286-squash-merged-cherry-picked-and-pr-merged-work-counts-as-landed.md) and [ADR 0306](0306-landing-judges-a-tasks-own-changes-and-only-a-fresh-copy-says-what-waits.md) (the landing check this uses), [ADR 0299](0299-mend-symptoms-are-detected-and-shown-whether-or-not-mend-is-on.md), Task T-8eqj8, [Dispatcher roles](../dispatcher/roles.md#work-that-already-landed)

## Context

On 2026-12-23 the work of T-90vqp was landed by hand while a Dispatched review of it ran.
The review found the change sound, but returned the Task to Ready because its branch no longer took in the base cleanly.
A minute later the Dispatcher started a Work session to merge a base that already held the work.
T-6780k was returned over a base conflict the same night while its landing was being pushed.

## Decision

A review checks the remote base before it returns a Task over that base, and judges the landed changes when the base holds them.

Before Work starts on a Ready Task, the Dispatcher makes the same check with `guards.landing` against the remote base fetched then.
It applies to a Task that was in Review or Done before: until then, a landed checkpoint can be one part of unfinished work.
The base must hold commits of the Task's own.
A checkpoint that names only the base commit a session started from does not count, nor does work a later commit reverts.

When the base holds the work, no session starts, and the person gets one comment each time the Task becomes Ready.
It says where the work landed and what they can do.
A Task the person moves to Ready themselves is not held: that move asks for more work.
Nor is a session the person starts with `istaryo tasks dispatch run`.
Mend's `start_work` is refused with the same reason, so it cannot promise a session that would not start.

The check fails open.
Without a folder, a remote or a work commit, or when the fetch or the check fails, Work starts as before.
Stale takeovers, Reviews and Land are not affected.

## Rejected alternatives

- **Skip every Ready Task whose last checkpoint is in the base.** Each Dispatched start checkpoints the commit it starts from, so a session that ended before its first commit would stop its Task for good.
- **Start Work when a review found a defect in landed work.** Nothing on the Board separates that return from one over the base, and the session would redo the merge again.

## Consequences

A landed Task that a session or Istaryo returns to Ready waits for the person, also when a review found a real defect in it.
Each pass that considers a Ready Task with earlier reviewed work fetches its base.
A fast-forward or a direct commit on the base whose messages do not name the Task cannot be told from commits its branch only took in, so Work starts on it as before.
With Mend on, a Task passed over for longer than `dispatch.mend.pass_over_minutes` starts a mending, as with any other reason.

## Invalidation conditions

If the Board records why a review returned a Task, then Work can start again on landed work with a real defect.
If people often run `istaryo tasks dispatch run` on such Tasks, then reopen the rule for work returned with findings.

## Validation

`tests/test_dispatch_base_holds.py` runs the Dispatcher against a local repository with a bare remote, on Linux.
It covers work landed by a merge and by a squash, a landing the Task branch took in since, a reverted landing, one comment per return to Ready, a Task the person moved back, and the cases that must still start Work.
It also covers the review prompt when the base merge conflicts with the Task's own landing, and checks that the review instructions name the Git commands.
Whether each client's reviewer follows those instructions was not run, nor were Windows and macOS.
