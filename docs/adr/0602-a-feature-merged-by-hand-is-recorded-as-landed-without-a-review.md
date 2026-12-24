---
title: ADR 0602 — A Feature merged by hand is recorded as landed without a review
description: When a person or session merges a Feature branch into the project base, Land records the Feature and its Tasks as landed at that merge once every Task is Done and Git shows the work there; it claims no review and deletes no branch.
---

- Status: Accepted
- Date: 2026-12-24
- Amends: [ADR 0467](0467-features-land-one-at-a-time-on-the-tested-tree.md) — which merges on the project base count as the Feature's landing
- Related: [ADR 0453](0453-a-features-tasks-land-on-its-own-branch-before-the-feature-lands-whole.md) (Feature branches), [ADR 0468](0468-manual-tasks-record-the-fetched-feature-base.md) (manual work on a Feature), [landing](../dispatcher/landing.md#a-feature-merged-by-hand)

## Context

Land recognized a Feature on the project base only as the exact merge Land itself would have made.
A Feature merged by hand stayed open on the Board.
T-61pka's Feature branch was merged into `dev` by hand as f7a0a7de, and the Task's last checkpoint named that merge.
Land compared it only with the Feature branch, called the Task stacked on other Tasks' `dev` commits, and told the person that none of its own commits name it (T-6qmz3).

Ancestry alone cannot tell a merged branch from an empty one.
A new Feature branch points at a commit of the base, so it is in the base's history from the start.
Land also moves the base forward to Task branches that took the base in, and the old base is then a merge's second parent, just like a merged branch.
On 2026-12-24 this repository had eight Feature branches merged by hand and two new ones without work, and all ten were ancestors of `dev`.

## Decision

Land records a Feature as landed in a repository when all of these hold on freshly fetched refs:

- Every Task of the Feature there is Done, not blocked and not held.
- The project base holds the Feature branch's tip and the commit of each Task's work.
- The Feature branch holds work of at least one of those Tasks: a commit its worker checkpointed, or one naming the Task, made after the commit the Task started from.
- The merge that brought the branch in changed the base, and no later commit says it reverts that merge.

The Feature and its Tasks get that merge as their landing commit, or the branch's tip after a fast-forward.
The record claims no review, keeps an earlier verdict only for the same commit, and deletes no branch.
It applies to a paused Feature and to one that is not enabled for dispatch, since it states what Git already shows.

A Done Task is recorded on its own, while its Feature goes on, when its checkpoint commit and its Feature branch are in the project base and the branch holds that Task's own work.

Land's own merge is still looked for first, as ADR 0467 describes.

## Rejected alternatives

- **Take every Feature branch in the base's history as landed.**
  Both new Feature branches above would have been recorded as landed before any work.
- **Require the merge's second parent not to be in the first parent's history, and nothing more.**
  A test shows an empty branch passing that check after the base moves to a Task branch that took it in.
- **Require the merge to keep every change of the branch.**
  Tried on this repository's hand merges, it refused T-cm4yh's, whose merge had dropped five lines of one file.

## Consequences

- The Board shows a hand merge on a later Land pass, on a device with Land on.
- A merge that resolved conflicts by dropping part of the work counts as landed: the person who made it decided that.
- A Feature merged by hand as a squash or rebase is not recognized, because its branch is not in the base's history.
- A merge that was reverted and then restored is not recognized.
- When the Feature branch is gone from the remote, the tip this device last fetched is judged.

## Invalidation conditions

- If Istaryo records on the remote which merge published a Feature, use that record instead of the history.
- If Feature branches start with a commit of their own, the check for a Task's own work can go.

## Validation

On 2026-12-24, in WSL on Linux x64, with disposable remotes: `tests/test_dispatch_feature_by_hand.py` covers the T-61pka shape for the Task and for the Feature, a fast-forward, a Feature without dispatch and a deleted branch, and refuses an empty branch (also moved to a newer base, and as a merge's second parent), later work, open Tasks, a Done Task whose commit is not in the base, a merge that kept nothing and a reverted one.
The three empty-branch tests fail when the check for a Task's own work is removed.

Not verified: a live Board, native Windows and macOS runtimes.
