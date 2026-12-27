---
title: ADR 0667 — A Task carries the issue it is for, and the same issue finds the same Task
description: A Task can name an issue in another tracker by source, repository and issue id; creating for the same issue returns the Task that exists, and two made apart show as possible duplicates.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0209](0209-a-tasks-history-is-a-log-of-events-that-devices-merge-by-union.md) (events that devices merge), [ADR 0438](0438-tasks-carry-a-platform-that-next-and-the-dispatcher-honour.md) (a field earlier releases leave out), [ADR 0326](0326-every-gh-call-goes-through-one-gate-inside-the-accounts-github-budget.md) (GitHub's budget), [ADR 0256](0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md) (Questions)

## Context

Work often starts from an issue in another tracker.
The same issue can reach the Board more than once: two agents are given its address, a script delivers it again, or two devices each make a Task before they sync.
The Board then held two Tasks with different titles, and nothing told either agent of the other.

A title cannot tell them apart, and an address alone does not last: a repository can be renamed, and its old name can go to another one.

## Decision

- **A Task can carry the issue it is for,** as `external`: the tracker (`source`), the repository, the issue's id and, where known, the repository's numeric id and the tracker's host.
  It comes from an issue's address on GitHub or GitLab, or from `source:repository#issue`.
  The address is made again from these parts to show it; its user, query and fragment are never kept.
- **It is the same issue** when source, host and issue id agree in the same repository: by numeric id when both sides know it, else by name.
- **Creating for the same issue creates nothing.** The Task that exists in the workspace comes back with its latest state, an open one first.
- **The person decides about a reopened issue.** When every Task for it is Done or Cancelled, `new_work` makes another.
  The reply tells an agent to ask first, the dashboard's dialog offers it as a button, and a Dispatched session is refused it.
  The new Task records which ones it was made knowing of, so they are no duplicates.
- **Two Tasks made apart show as possible duplicates,** each with a link to the other, on every device once they have synced.
  Nothing is merged, closed or deleted. The mark goes when the person cancels one.
- **GitHub is asked for the number once,** when a Task is created with an issue or given one, through the gate that keeps the hourly budget.
  No page read asks it. Without an answer, the name decides.
- **Earlier releases keep the Task.** The field is a key of the `created` event and of an edit, which they store and pass on but do not show; a Task without an issue is written as before. After an upgrade, the Tasks that carry one are read again once.

## Rejected alternatives

- **Matching by title or description.** It would join different work and miss the same work in other words.
- **Making the Task's id from the issue,** so that two devices make the same one. The two then differ in title, criteria and status from the first moment, and the merge would pick between them without the person.
- **Merging duplicates by itself.** Both may have an agent, a branch and comments, and the Board cannot know which one is right.
- **Following the issue's state,** closing or reopening the Task with it. It needs polling or a webhook for each tracker, and a Task's status is the work's, not the report's.

## Consequences

- An agent that is given an issue can create a Task without first searching the Board.
- A renamed repository is recognised only when GitHub gave its number for both, or the caller did. For GitLab and other trackers, a rename makes a new reference until the Task is edited.
- On an earlier release, a device can still create a second Task for the same issue; it shows as a possible duplicate on the devices that know the field.
- Pull request addresses are not issues and are refused.

## Invalidation conditions

- If trackers besides GitHub are used often and rename their repositories, then their numeric ids have to be read too.
- If issues are to arrive on the Board by themselves, then that import uses this reference and needs a decision of its own.

## Validation

- `tests/test_task_external.py`: the forms of an address, malformed references, repeated creation, a renamed repository and a reused name, no GitHub call while the Board is read, closed Tasks and new work, two stores that sync, a store an earlier release folded, the tool, the API and the terminal.
- `imprint/ui/tests/board.spec.ts`: the dialog, the card's mark and the links in both drawers.
- Not run: a real call to GitHub, and a sync with an installed earlier release.
