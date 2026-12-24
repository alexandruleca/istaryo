---
title: ADR 0603 — A new Task never starts from the checkout's commit when a fetch fails
description: When the fetch of a base that tracks a remote fails, a new Task starts from the tip Istaryo itself last fetched, even when the project's folder has that base checked out; with no such tip, the Task is passed over before it is claimed.
---

- Status: Accepted
- Date: 2026-12-24
- Amends: [ADR 0380](0380-a-failed-fetch-starts-work-from-the-tip-imprint-last-fetched.md) — its exception that let a base the main checkout has checked out start from the checkout's own commit
- Related: [ADR 0228](0228-a-dispatched-session-that-fails-to-start-ends-the-pass-and-counts-toward-switching-off.md) (failed starts), [ADR 0268](0268-new-task-branches-start-from-the-projects-main-branch-never-a-tasks-own.md) (which branch is the base), [Dispatcher worktrees](../dispatcher/worktrees.md)

## Context

ADR 0380 made a failed fetch fall back to the tip Istaryo itself last fetched, but kept one exception: a base the project's folder had checked out started from that folder's commit.
Most projects have their base checked out, so the exception was the usual case for a new Task, and it won even when Istaryo had a newer fetched tip.

On 2026-12-22 the Dispatcher on Outland could not fetch `origin`.
Two new Tasks (T-z9prf, T-6780k) started from the checkout's `dev`, a commit of November 30, which lacked the code they were to change.
Both runs failed without a source change, a third failure followed, and every role but Mend was switched off (T-mw5pn).

## Decision

A base that tracks a remote has one policy, whether or not the project's folder has it checked out:

- When the fetch fails, a new Task starts from the tip Istaryo last fetched.
- With no such tip, nothing starts. The Dispatcher fetches the base before the claim, so the Task is passed over unclaimed, no client starts and no failure is counted.
- `istaryo tasks dispatch status` lists each Task the Dispatcher passed over with the reason, here Git's own, from the first pass.

A base that tracks no remote still starts from the folder's commit, and a detached HEAD from its commit.
The checkout is only read.

## Rejected alternatives

- **Use the checkout's commit when no fetched tip is recorded.**
  Its age is unknown, and a run on an old base spends a session and counts as a failure; waiting for the remote costs neither.
- **Move the checkout to the remote's tip.**
  The checkout is the person's, and moving it needs the same fetch that failed.

## Consequences

- A device that has never fetched a base starts no new Task on it while its remote cannot be reached, even when the checkout is current.
- Commits made in the checkout and not pushed are never in a new Task's start when the base tracks a remote; before, a failed fetch let them in.
- A session Istaryo hosts for a Task follows the same rule, and refuses with Git's reason when there is no fetched tip.
- A Task that continues its branch is also passed over before the claim, instead of being claimed and released.

## Invalidation conditions

- If Istaryo can verify how far a checkout's commit is behind the remote without reaching it, the checkout can be a fallback again.

## Validation

On 2026-12-24, in WSL on Linux x64, with the repository's virtual environment:

- `tests/test_dispatch_remote.py`'s `FreshBaseTests`: a failed fetch starts from the recorded tip while the checkout is older and holds a commit of its own; with no recorded tip, repeated passes claim nothing, start no client, count no failure, and status gives Git's reason; a continuing branch takes in the recorded tip, or is not claimed without one.
  The checkout is unchanged in each.
  All of these except the continuing branch that takes in the recorded tip fail on the code before this change.
- `tests/test_dispatch_base.py`: a base with no upstream and a detached HEAD start from the folder's commit as before.

Not verified: native Windows and macOS runtimes, and a live Dispatcher.
