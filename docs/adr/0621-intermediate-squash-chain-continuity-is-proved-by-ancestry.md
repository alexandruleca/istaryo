---
title: ADR 0621 — Intermediate squash chain continuity is proved by ancestry
description: Reconciliation accepts changed intermediate PR head names when immutable source ancestry and squash contents verify the explicit chain.
---

- Status: Accepted
- Date: 2026-12-25
- Amends: [ADR 0618](0618-existing-nested-squash-landings-are-reconciled-from-verified-pull-request-chains.md) — intermediate branch-name continuity

## Context

T-n9b0v records an existing four-PR release chain with two differences between a preceding PR's target name and the next PR's head name.
Each next head contains the preceding merge, but the original reconciliation workflow rejects the branch-name difference before checking that ancestry.
Branch metadata alone does not establish whether a branch was renamed, and that history is unnecessary to prove that the source commit continued into the next PR.

## Decision

Keep the first PR head name equal to the historical Handoff branch and require its head commit to contain the exact reviewed Handoff commit.
For subsequent PRs, require the immediately preceding merge commit to be an ancestor of the next immutable head commit, regardless of the intermediate branch names.
Require nonempty head and target names and retain the actual GitHub names in the existing audit evidence.
Keep same-repository merged PR checks, per-hop source ancestry and squash content verification, exact final project target and final merge ancestry on the freshly fetched target.
No additional action, caller override or event schema is needed.

## Rejected alternatives

- Require matching intermediate names: this rejects a chain whose immutable commit ancestry and contents already prove continuity.
- Accept a changed label or matching tree as continuity evidence: neither proves that the next head contains the preceding merge, so unrelated work could be recorded as integrated.

## Consequences

The supported action can reconcile existing nested squash chains across changed intermediate names without merging repository work or changing a Task's Handoff, status or claim.
It proves historical integration and does not assert a branch rename or preservation of every historical line after later target edits.
Missing intermediate squash hops, absent source ancestry and altered squash contents remain rejected.
The running server must contain this verification rule; updating a source checkout alone neither exposes the action in an installed MCP server nor changes an older verifier.
Existing event projection and paired-device consumers need no schema migration.

## Invalidation conditions

- If a host stops providing the immutable head and merge commits required for ancestry and content verification, refuse the affected chain until equivalent evidence is available.
- If partial contributions or fork chains must be reconciled, extend the evidence policy and its regressions in a separate decision rather than relaxing these source checks.

## Validation

Disposable local Git repositories on macOS arm64 exercise four PR hops, two intermediate name changes, nested squashes and later incompatible target edits, alongside the original two-hop fixture.
The reconciliation module's 24 tests passed before this record was written, covering invalid evidence, unchanged Handoff/status/claim, idempotent audit events, shared landing consumers, sync replay and freshly fetched final ancestry.
Final executed check results are recorded on T-n9b0v.
Windows, Linux and live GitHub release chains were not executed here.
