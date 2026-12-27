---
title: ADR 0660 — A Task shows what its review and checks rest on
description: The Task drawer and Waiting to land show a read-only summary in which every verdict and check names its revision, its source and when it was seen, with one next step and its owner.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0270](0270-a-shepherd-role-merges-reviewed-work-never-into-main-and-flags-the-rest.md) (approved pull requests), [ADR 0288](0288-landing-is-shown-on-done-tasks-and-needs-you-lists-what-waits-to-land.md) (Waiting to land), [ADR 0290](0290-where-deploy-may-not-push-imprint-opens-one-pull-request-per-reviewed-task.md) (Land's own pull request), [ADR 0326](0326-every-gh-call-goes-through-one-gate-inside-the-accounts-github-budget.md) (the GitHub budget), [ADR 0327](0327-failing-checks-on-task-pull-requests-are-symptoms-and-the-same-failure-on-several-is-one-on-the-base.md) (failing checks)

## Context

A person who decides on a merge has to know which revision was reviewed, which checks ran on it, and who says so.
The Board had each part in another place:

- The verdict was a move and a comment. Nothing said that a commit had come after it.
- The Dispatcher read each pull request's checks every five minutes, and kept only whether a head was red or green (`pr_heads`).
- A reviewer's "all tests pass" read the same as a result from CI, although the two prove different things.
- A pull request tested on Linux alone looked as complete as one tested on three systems.

Asking GitHub each time a page is read is no answer. The page is read every few seconds, and the account has one budget for every call (ADR 0326).

## Decision

**What GitHub answered is kept per revision.** [`seen_checks.py`](../../imprint/dispatch/seen_checks.py) records it where the Dispatcher already reads it: the list of open pull requests, the lookup of one branch, and the base branch's CI run.

- One row stands for one head on one base, in this device's `dispatch.sqlite3`, for 90 days. A new head or another base starts a new row and takes nothing over.
- Each check keeps its name, workflow, status, conclusion, times and link. Its system, architecture and emulation are kept only as far as its name states them, since GitHub's list names no runner. What started it is kept for base CI and unknown for a pull request.
- Skipped, missing, queued, running and unknown are five different results. A cancelled check is unknown.
- Pull requests from forks are left out: a fork can name its branch like a Task's.
- An answer a page read happened to get is kept by the next reader that is not a page.

**One module turns the records into a summary.** [`review_evidence.py`](../../imprint/review_evidence.py) reads the Task's events and these rows, and returns the parts in [Review evidence](../tasks.md#review-evidence) with one next step, its owner and its reason. These rules decide what it may say:

- **A verdict belongs to the commit last checkpointed before it.** When the Task's head is another, or the Task was reopened, the verdict is stale and keeps its own revision.
- **Land's pull request carries a reviewed revision only when Land's note says so.** Its head is Land's merge, not the reviewed commit. Any other head there counts as unreviewed.
- **An approval on GitHub belongs to the first revision it was seen on.** The list says only that a pull request is approved. If it was approved when this device first saw that revision, the summary says that it does not know which one was meant.
- **`passed` needs all of it**: a verdict or approval on the current revision, an answer from the last 15 minutes, at least one check that passed, and none that failed, runs, is missing or is unknown.
- **Head, base, integration, merge and landing commit have fields of their own.** GitHub may test a merge of head and base, and its list does not name that commit, so the field stays empty and the summary says why.
- **Who said it is part of the result**: `observed from CI`, `reported by reviewer`, `reported by worker`. A session reports a check on a line that starts `CHECK:`. A reported pass never fills in for CI.
- **The reviewer's client is compared with the worker's.** The provider stays unknown, because no record names it.

**Reading changes nothing.** The summary runs no git, asks GitHub nothing and writes nothing. No role reads it, and it has no button: Land, the reviewer and the person decide as before.

## Rejected alternatives

- **Ask GitHub when the drawer opens.** It would be fresher, but costs a call from the shared budget at each look, and shows nothing offline.
- **One combined score or a green badge.** It hides which part is missing, which is what the person has to see.
- **Keep the old verdict green when the diff looks unchanged.** Judging that needs git at read time, and a wrong guess is the one error this summary must not make.
- **Read the check results out of a reviewer's prose.** Words such as "all green" name neither the check nor the platform. A line with a fixed form does.
- **Read each run's jobs for the real runner.** It would settle system and architecture for every check, at one more call per run. Names answer it for the workflows in use.
- **Sync the rows to paired devices.** Every device with a Dispatcher reads its own, and a second copy would need rules for which is newer.

## Consequences

- A device whose Dispatcher never ran shows verdicts, reports and independence, and says that it has seen no pull request.
- A summary can call something missing that GitHub never meant to run, for example when a workflow's path filter leaves a check out on a later head. It then asks the person to look, and never the reverse.
- A check that runs only on a push after landing is not part of the pull request's checks. It shows with the landing commit.
- A worker who tests a commit without a checkpoint reports it for the earlier one.
- The store grows by one row per head of each open pull request, a few kilobytes each.

## Invalidation conditions

- GitHub's list starts to name a check's runner, its trigger, the tested merge commit or the approved commit. The guesses from names and first sightings then give way to it.
- A role is to act on this summary. It was made for reading, and its records can be 15 minutes old.
- Reviews record which model gave them. The provider can then be named.

## Validation

- `tests/test_review_evidence.py` covers running, failed, missing, skipped and unknown checks, a new head, a changed base, a withdrawn approval, a pull request tested on Linux alone, a branch without CI and an old answer. It also compares every row of every store before and after a read, and counts the calls to `gh`.
- `imprint/ui/tests/review-evidence.spec.ts` covers the drawer and Waiting to land in the four main states, with no button in the summary that acts.
- Not run: a live repository. The answers in the tests have the fields that `gh pr list` and the workflow runs API return.
