---
title: ADR 0682 — A branch that took its base in is numbered from its own earlier commits
description: When a review merged the base into a Task branch and both had taken one ADR number, Land and scripts/land-adrs.py still number the branch's record, and tell its mentions from the base's by link target and by the lines the branch had before that merge.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0305](0305-the-merge-path-numbers-a-branchs-adrs-and-merges-their-index.md) — a record is numbered at landing also when its branch already holds the base's record with the same number
- Related: [ADR 0321](0321-land-integrates-adrs-before-publication.md) (pull requests and stacked picks), [ADR 0254](0254-a-tasks-branch-takes-in-its-base-before-each-run-and-a-blocker-counts-once-its-work-is-in-the-base.md) (who takes a base in), [landing](../dispatcher/landing.md#landing-sessions)

## Context

[ADR 0305](0305-the-merge-path-numbers-a-branchs-adrs-and-merges-their-index.md) numbers the records a branch added since its merge base, and leaves alone a record whose number the merge base has too, because its mentions are ambiguous.
That rule assumed the two sides are still apart when the work lands.
On 2026-12-25 they were not: a worker's branch had added ADR 0611, dev gained its own 0611 and 0612, and the review then merged dev into the branch.
It resolved the index by hand and kept both files 0611, trusting Land to number them.
The merge had moved the merge base to a commit that holds dev's 0611, so `python scripts/land-adrs.py` numbered nothing and stopped at the index, and `tests/test_adr_records.py` failed on the result.
The same script on the branch from before the review landed cleanly.

Sessions, reviewers and people all take a base in, with Istaryo's own merge or with `git merge`.
A merge like that is already in the history when Land sees the branch.

## Decision

**A record is numbered when its branch lands, whether or not the branch took its base in before.**
Two records of one number are told apart by the branch's history: when a commit of the branch from right before one of its merges has a record with that number and not the base's, the number was the branch's own, and its record moves after the base's highest as [ADR 0305](0305-the-merge-path-numbers-a-branchs-adrs-and-merges-their-index.md) says.
A branch that gave a record a number its base already had has no such commit, and is left alone as before: only its writer knows which record a mention means.

For such a number, each mention in the files the branch changed belongs to one of the two records:

- **A link** belongs to the record it opens, its label included.
- **A line the base has** in that file is the base's.
- **A line the branch had before that merge** is the branch's.
- **A line written in the merge or after it** is the branch's, unless it moves a line of the base's or replaces one that mentions the number.

A branch whose numbers the base never took is numbered exactly as before.

**Land does not fast-forward to a branch whose records still need a number.**
When the base has not moved since the branch took it in, Land makes a merge with the records numbered.

## Rejected alternatives

- **Number the records in the merge Istaryo starts for a review**, with the same helper a Feature's shared branch uses. It settles the number while both sides are apart. It does nothing for a base merged by hand or with plain `git merge`, which is what happened, nor for a branch that already holds such a merge. The number would also still change at landing whenever the base moves on once more.
- **Number the commit from before the merge and carry that change over with a three-way merge.** Lines written since would keep the old number, and the index, where the merge was resolved by hand beside the changed lines, would conflict again.
- **Tell sessions to renumber when they take a base in.** The number they pick can be taken again before the branch lands, which is why [ADR 0305](0305-the-merge-path-numbers-a-branchs-adrs-and-merges-their-index.md) moved numbering to the landing.

## Consequences

- A branch lands with contiguous numbers in either order of review and merge, and no landing session starts for it.
- Land reads the branch's merges and the changed files from before them only when a number is there twice.
- Known gaps:
  - A line written after the merge that names the base's record without a link, and neither moves nor replaces a line of the base's, is taken for the branch's.
  - A base brought in by a squash or a rebase leaves no merge to read. After a rebase the record is left alone, and after a squash the merge conflicts in the base's record. Either way it waits for a person or a landing session.
  - The branch's record is not recognized when it got another filename after the merge.

## Invalidation conditions

- If [ADR 0305](0305-the-merge-path-numbers-a-branchs-adrs-and-merges-their-index.md)'s numbering at landing is retired, then retire this with it.
- If reviews find published mentions with a wrong number after such a landing, then name the uncertain lines to the person instead of deciding them.

## Validation

- `tests/test_adr_landing.py` (22 tests, Linux, Git 2.53): two branches take ADR 0003, one lands, and the other takes that base in with `git merge` and resolves the index by hand. Its record lands as 0004, or as 0005 when the base moved on once more, with a consistent index. Mentions the branch wrote before and after the merge follow the record, and the base's own, edited or moved to another file by the branch, stay. A number the branch took although its base had it is left alone. `scripts/land-adrs.py` does the same from the command line. Four of these tests fail without the change.
- `tests/test_dispatch_deploy.py` `test_a_branch_whose_review_took_the_base_in_is_numbered_and_not_fast_forwarded`: Land pushes a merge with the Task's record as 0003 and starts no landing session. Without the check before the fast-forward it published both records 0002.
- The branch of 2026-12-25, in a throwaway clone: the helper numbered 0611 to 0613 and produced the same tree as the landing made then from the commit before the review, and `tests/test_adr_records.py` passed on it.
- Not run: macOS, and a Windows runtime.
