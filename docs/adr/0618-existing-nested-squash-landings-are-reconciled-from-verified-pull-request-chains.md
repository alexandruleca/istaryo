---
title: ADR 0618 — Existing nested squash landings are reconciled from verified pull request chains
description: A supported Board action verifies GitHub and Git evidence before recording an existing landing, preserving the Task's historical Handoff, status and claim.
---

- Status: Amended
- Date: 2026-12-25
- Amended by: [ADR 0621](0621-intermediate-squash-chain-continuity-is-proved-by-ancestry.md) — intermediate branch-name continuity
- Related: [ADR 0286](0286-squash-merged-cherry-picked-and-pr-merged-work-counts-as-landed.md), [ADR 0306](0306-landing-judges-a-tasks-own-changes-and-only-a-fresh-copy-says-what-waits.md), [ADR 0326](0326-every-gh-call-goes-through-one-gate-inside-the-accounts-github-budget.md)

## Context

T-hbjk3 records a nested release where three Tasks of another project retain a shared historical Handoff while their contribution shipped through one pull request into an intermediate branch and a release pull request.
The release squash is on `main`, but neither the original revision nor the intermediate squash is in its ancestry.
The existing single-PR evidence lookup cannot establish that chain, and subsequent edits make historical branch content comparisons unsuitable.
The old branch also carries hundreds of commits that never reached `main`.
The shared landing predicates already accept a reviewed-revision/landing-commit mapping from trusted Land provenance, but agents have no supported way to verify and record an existing nested landing without changing Handoffs or fabricating a deployment note.

## Decision

Expose `task_edit(action="reconcile_landing")` for a Done Task, with its exact full Handoff commit, the current project base and one to ten explicitly ordered GitHub PR URLs.
Resolve the Task's project repository and fetch the target through its upstream remote.
Read fresh GitHub metadata through the existing budget gate, requiring merged same-repository PRs.
Verify the historical head branch and source revision, branch continuity and merge ancestry at each hop, each merge's preservation of the corresponding PR changes without conflict overrides, and final merge ancestry on the fetched target.
Refuse unavailable or inconsistent evidence and any concurrent change of project, status or checkpoints before recording it.

Append a dedicated system `landing_reconciled` event containing `reconciled_landing` and the requesting actor.
The record carries the reviewed revision, final landing commit, repository, target, fetched target tip and verified PR head/merge pairs.
Projection version 7 folds this event into the existing `landing_commit` state, including events a previous release retained without understanding them.
The event changes neither the Handoff nor the claim nor the Task status and does not masquerade as an automated deployment.
Repeated verification of the same chain adds no duplicate event, even when the target advances.
Board, Deploy, Blockers and Mend continue to consume the shared recorded-landing predicate.
Mend's existing repair interface is unchanged; Work or the person performs reconciliation.

## Rejected alternatives

- Replay the obsolete shared branch: that changes the repository and carries historical work beyond the contribution being reconciled.
- Rewrite the Handoff or fabricate Land's system comment: that loses historical work context or creates false deployment provenance.
- Trust a release message or a caller-supplied landing OID alone: neither verifies the reviewed revision or continuity through intermediate squashes.
- Require equality with today's target tree: later improvements would reject an otherwise verified historical landing.

## Consequences

Verified nested squashes gain an audited path into the same landing answer all consumers already share.
The action performs bounded explicit network reads and Git verification before taking the Board write lock.
It fetches objects and remote-tracking state but creates no repository merge, moves no local branch and pushes nothing.
The record proves historical integration and remains valid after later target edits, consistent with existing recorded Land provenance.
Forks, renamed heads, partial shared revisions, unsupported hosts, missing objects and unresolved differences at a squash boundary remain outside this workflow.
Paired devices need this projection version to show the new evidence; their local target history still has to contain the recorded landing commit.

## Invalidation conditions

- If supported repositories routinely remove or rename PR heads or use fork release chains, extend the evidence model and its regression cases before accepting those chains.
- If GitHub stops exposing the merged PR's original head OID, refuse reconciliation until an equally verifiable immutable source is available.
- If recorded landing must describe current content after an explicit revert rather than historical integration, change the shared predicate for both Land provenance and reconciled records in a separate decision.

## Validation

Local disposable Git repositories on macOS arm64 and Linux x64 cover an historical shared branch, two squash boundaries, later incompatible file edits, idempotency, invalid source/repository/target evidence, unchanged Handoff/status/claim, shared Board and Blocker answers and cleared Mend symptoms.
MCP routing and paired-device event replay are covered separately.
Final executed check results are recorded on T-hbjk3; Windows and the live repository of that release are not validated by these local fixtures.
