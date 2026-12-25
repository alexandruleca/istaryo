---
title: ADR 0581 — Land keeps settled pull request answers across restarts
description: Land checks the pull request before a Task’s Blockers and holds when only a pull request could land it, and remembers missing, merged and closed answers on the device.
---

- Status: Accepted
- Date: 2026-12-22
- Amends:
  - [ADR 0280](0280-deploy-skips-settled-prs-and-lasting-refusals-until-the-task-changes.md) — a settled answer survives a dashboard restart
  - [ADR 0282](0282-deploy-waits-for-a-tasks-blockers-to-land.md) — Land may ask about a pull request before checking the Task’s Blockers
- Related: [ADR 0318](0318-a-tasks-own-block-holds-landing.md), [ADR 0326](0326-every-gh-call-goes-through-one-gate-inside-the-accounts-github-budget.md)

## Context

T-z0vry reports a Land pass of over ten minutes for 530 Done Tasks on the Windows PC, where each Git check of a WSL project starts a process across the Windows boundary.
Land could skip a Task once it had settled the pull request, but a missing Blocker commit, a failed deployment or a lasting refusal could stop the pass before that lookup.
Restarting the dashboard also lost every answer the previous process had settled.

## Decision

When only an approved pull request could land a Task, Land first respects the Task’s own block or Question, then looks for an open pull request before checking Blockers and deployment holds.
An open pull request keeps its short refresh interval and goes through the usual checks, including a fresh approval check before merging.
Tasks approved by a Dispatched review or moved to Done by the person still take the review path.

Land reads settled answers for one workspace from the device’s `dispatch.sqlite3` at the start of each pass that considers pull requests.
Each row holds the workspace, stable Task uid, change stamp, branch and just the answer (`NONE`, `MERGED` or `CLOSED`).
The stamp tracks checkpoints, moves and the person’s actions as in ADR 0280.
Only a matching stamp and branch let Land skip the lookup.
Land writes changes together at the end of the pass, dropping obsolete answers and rows for Tasks that left the lookup set, including deleted Tasks.
An unavailable remote, a missing GitHub client for a GitHub remote or a lookup the GitHub gate defers or fails leaves the Task eligible for a later lookup.

## Rejected alternatives

- Keeping the result of a Blocker check until the Task changes would miss a Blocker landing independently.
- Keeping answers only in the dashboard process would still repeat Git and pull request lookups after a restart.

## Consequences

Existing stores gain an empty table on first use.
The first lookup for a waiting Task can now use GitHub’s polling budget before its Blockers land.
Later passes skip Git, GitHub, Blockers and holds for settled answers, even in a new process.
These answers stay local to the device and carry no pull request body or approval.
Reopening a closed pull request outside Istaryo still requires a Task change for Land to notice it.

## Invalidation conditions

If Land must detect a reopened pull request without a Board event, give settled answers a refresh trigger.
If checking waiting Tasks exhausts the GitHub polling budget, revisit the order or batching of the first lookups.

## Validation

On Linux in WSL, the Blocker and restart regressions in `tests/test_dispatch_deploy.py` failed on the original dev revision and passed after the change.
The restart test uses two Python processes and counts Git and pull request calls for all three settled answers.
Tests also exercise branch changes at the same stamp, a change by the person, deletion, a lasting refusal and a deferred GitHub lookup.
These checks do not measure Windows process startup time.
