---
title: ADR 0613 — Read-only sessions start from the fetched branch tip
description: Refinements, mendings and hand-back reviews use the project branch's fetched tip while a combined Feature review keeps its verified head.
---

- Status: Accepted
- Date: 2026-12-24
- Amends: [ADR 0230](0230-the-dispatcher-refines-backlog-tasks-when-the-person-switches-refinement-on.md) — which commit the throwaway copy reads
- Related: [Dispatcher worktrees](../dispatcher/worktrees.md)

## Context

On 2026-12-24 the refinement of T-65vx3 read a five-day-old local `dev` and wrote a deleted file's path into the acceptance criteria (T-jw74v).
Land can advance the remote while the person's checkout stays at the same commit.
Work fetched the new tip, but `worktrees.scratch` still copied the checkout's commit.

## Decision

For a refinement, a mending or a hand-back review, resolve the branch checked out in the project folder before claiming or reserving the work.
Apply the fetch policy of [ADR 0603](0603-a-new-task-never-starts-from-the-checkouts-commit-when-a-fetch-fails.md) to that branch.
Use the tip fetched now, or the tip Istaryo itself last fetched if the fetch fails.
If neither is available, pass over the start.
Use the folder's commit for a branch without a remote or a detached HEAD.

Make the throwaway worktree detached at that exact commit and leave the person's checkout alone.
A combined Feature review already has a commit to judge and keeps its verified head.
Record the commit and the reason in the first checkpoint or, for sessions without a checkpoint, the first log line.

## Rejected alternatives

- Keeping the folder's commit as a fallback lets the same stale criteria through whenever a fetch fails.
- Pulling the branch in the project folder would move the person's checkout and could disturb local work.

## Consequences

A read-only session can read recently landed changes while the person has unfinished edits.
On a tracked branch it excludes unpublished local commits and needs a successful fetch on this device at least once.
A cached tip may itself be old, so the prompt reports a failed fetch.

## Invalidation conditions

If the Board pins a specific commit for another read-only role, use that commit for the role as combined Feature review does.

## Validation

On Linux x64 in WSL, the refinement regression in `tests/test_dispatch_remote.py` failed on the previous implementation and passed with this change.
The tests checked the detached copy against a newer remote, verified the local branches and unfinished edits stayed intact, and exercised Mend online and offline with a changed remote-tracking ref.
They also covered a detached HEAD and a first fetch that failed.
`tests/test_dispatch_refine.py` checked a local branch without an upstream.
`tests/test_dispatch_feature_review.py` verified the review's HEAD even when a local branch with the Feature's name tracked a different commit.
These tests used local Git repositories and a test client.
Native Windows and macOS were not tested.
