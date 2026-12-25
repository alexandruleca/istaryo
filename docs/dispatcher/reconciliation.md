---
title: Reconcile an existing squash landing
description: Verify a merged GitHub pull request chain and record its existing landing without replaying a historical branch.
---

A Task can have shipped through an intermediate squash and a release squash while neither its Handoff revision nor the intermediate squash is an ancestor of the project base.
Later improvements can also make replaying the old branch conflict.
Use `task_edit(action="reconcile_landing")` to verify that existing integration and record it on a Done Task.
The action fetches evidence and records a Board event; it makes no merge, moves no Task and preserves the Handoff and any claim.
[ADR 0618](../adr/0618-existing-nested-squash-landings-are-reconciled-from-verified-pull-request-chains.md) records the workflow, amended by [ADR 0620](../adr/0620-intermediate-squash-chain-continuity-is-proved-by-ancestry.md) for changed intermediate branch names.

## Server prerequisite

The running Istaryo server must include both the reconciliation action and support for changed intermediate branch names.
A source checkout containing the change does not update an installed or already running MCP server.
If the client's `task_edit` schema omits `reconcile_landing` or rejects that action during argument validation, no verification or reconciliation took place.
Update the running server through the normal installation or update flow and reconnect the client before retrying.
An older server that exposes the action can still reject intermediate branch-name differences until it includes the amended verification rule.

## Verify and record

Read the Task and its Handoff first.
Provide its exact full reviewed commit, the project base on this device and the GitHub pull request URLs in order from the original contribution to that base.
For example:

```python
task_edit(
    action="reconcile_landing",
    task="T-7f3kq",
    commit="<full commit of the Handoff>",
    target="main",
    pull_requests=[
        "https://github.com/example/shop/pull/41",
        "https://github.com/example/shop/pull/42",
        "https://github.com/example/shop/pull/43",
        "https://github.com/example/shop/pull/58",
    ],
    workspace="default",
)
```

Istaryo resolves the Task's project folder and the upstream of its project base, fetches that target and asks GitHub afresh for each explicitly named pull request through its normal GitHub budget gate.
Every pull request must belong to that repository, be merged and have its head in the same repository.
The first head branch must be the historical Handoff branch, and its GitHub head commit must contain the reviewed Handoff revision.
At each subsequent hop, the next head commit must contain the preceding merge commit, even when its branch name differs from the preceding target branch.
The action records the actual head and target names from GitHub without requiring proof that a branch was renamed.
Git verifies that each merge contains its PR's changes by bringing those changes into the merge commit without conflict overrides and requiring an unchanged tree.
The last PR must target the requested project base, and its merge commit must be an ancestor of the freshly fetched target.
A message mentioning a Task or release is insufficient evidence.

The append-only `landing_reconciled` event records the requester, reviewed revision, repository, target, fetched target tip and every verified head/merge pair.
It supplies the same `landing_commit` mapping that Board landing answers, Deploy and Blocker checks already use.
The event travels to paired devices, which still check the recorded landing commit against their local target history.
Repeating the same verified reconciliation adds no duplicate event, including after the target advances.
A concurrent change to the Task's project, status or checkpoints refuses the record so it can be checked again.
Reading `tasks(action="history")` shows the audit trail.

## Limits

This action reconciles a reviewed Done Task to the current project base; it does not review work, close Tasks, reconcile a whole Feature or publish branches.
It accepts one to ten explicitly supplied PR URLs and does not discover a release chain automatically.
Fork PRs, a first head branch that differs from the Handoff, a missing reviewed revision, unavailable GitHub evidence, missing Git objects and chains with unresolved content differences are refused.
Every intermediate head must contain the immediately preceding merge; matching names or content alone cannot replace that ancestry, and omitting an intermediate squash from the submitted chain can break it.
If the exact shared Handoff revision was never included in the first PR, a partial contribution or a release message cannot stand in for that proof.
The historical branches may remain published; their presence is no reason to repoint the Handoff or replay them.
Later edits on the target do not invalidate the verified historical integration, just as with Land's existing recorded landing provenance.
The record does not assert that every historical line remains unchanged today.
Mend diagnoses and requests its existing checked repairs; a Work session or the person performs this reconciliation.

## Example: four squashes with changed intermediate names

Three Tasks share one historical branch, `feature/search-tabs`, and one Handoff revision.
The merged PR chain is:

| PR | Head branch | Target branch | Required source ancestry |
| --- | --- | --- | --- |
| 41 | `feature/search-tabs` | `feature/search` | The head contains the exact Handoff revision. |
| 42 | `feature/search` | `feature/results` | The head contains PR 41's merge. |
| 43 | `feature/results-v2` | `release/2.0` | The head contains PR 42's merge. |
| 58 | `release/2.1` | `main` | The head contains PR 43's merge. |

`main` holds PR 58's release squash, but neither the Handoff revision nor the intermediate squashes are in its history, so the Board shows the Tasks as not landed.
The historical branch also carries commits that never reached `main`.

Reconcile each Done Task with the action above and all four pull requests in that order, then refresh the landing answers and check that the `not_landed` symptoms clear.
Leave the historical branch and the Tasks' Handoffs untouched.
Do not merge the historical branch into `main` to clear a warning.
