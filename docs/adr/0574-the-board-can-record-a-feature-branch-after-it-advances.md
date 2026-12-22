---
title: ADR 0574 — The Board can record a Feature branch after it advances
description: A manual checkpoint or the person can register a fetched Feature branch that shares history with the project base.
---

- Status: Accepted
- Date: 2026-12-22
- Amends: [ADR 0468](0468-manual-tasks-record-the-fetched-feature-base.md) — how a manual worker or the person registers a shared branch
- Related: [ADR 0287](0287-agent-checkpoints-record-local-git-observations.md) (local Git budget), [ADR 0453](0453-a-features-tasks-land-on-its-own-branch-before-the-feature-lands-whole.md) (branch mode), [manual work](../dispatcher/worktrees.md#manual-work-on-a-feature)

## Context

On T-qyb18 a hand merge advanced the shared branch before the first Task recorded a Git checkpoint.
Requiring the two tips to match prevented every sibling from registering the branch (T-kdmvk).
The project base can also advance independently.

On T-c12ep the Board already knew the Feature branch and the Task commit had its tip as its parent.
The same refusal occurs when optional publication checks use up the three-second Git budget before the required ancestry check.
The failed checkpoint left no record of which Git call failed.

## Decision

On first registration, require a common commit between the fetched project base and the fetched Feature branch on that base's remote.
Matching tips suffice, otherwise Git must find a merge base.
For a manual Task checkpoint the Board still chooses the shared name and requires the Task's own remote-tracking ref to match the checkpoint commit exactly and contain the fetched shared tip.
Check those refs and ancestry before spending the remaining Git budget on warnings.
Keep the system checkpoint that records the Task's base for older peers.

The person can also run `istaryo tasks branches FEATURE branch --name NAME --project PROJECT` after fetching the branches.
Use the same common history check and the Feature's own managed namespace.
Record the branch, base and mode together under the Board's existing rules for opting into shared work.
Preserve any pause and landing progress, refuse a change of destination and keep the command unavailable to Dispatched sessions.
Each Task still proves its own starting point.

## Rejected alternatives

Requiring the current project tip in the Feature would force a base merge even when only the project advanced.
A command alone would require the person to intervene after an ordinary hand merge.
Automatic registration alone would leave the person unable to record an existing branch before a Task is ready to checkpoint.

## Consequences

The Board can recover without rewriting shared history or changing the event format.
Common history establishes ancestry but cannot identify which branch a worker checked out when creating the Feature.
Tracking refs can be stale, and a shallow checkout can lack the common commit.
If the required Git reads themselves time out, the worker still has to retry.

## Invalidation conditions

If a branch from another line of development in the same repository passes these checks and diverts landing, require evidence of the original project commit before registration.

## Validation

On Linux under WSL, `tests/test_feature_branches.py` used disposable repositories for a hand merge, independent base advancement, a sibling checkpoint, recovery by the person and rejection of unrelated history.
The T-c12ep test charged simulated elapsed time for real Git reads on an already recorded Feature.
Native Windows and macOS execution remain unverified.
