---
title: ADR 0688 — A review whose tests could not run goes to another client
description: A Dispatched review that could not run the tests covering the change decides nothing and leaves its Task in Review; the next review goes to a client or device that has not failed at it, no Work session starts for that reason, and the person gets the Task when nobody is left. Later work on the Task, and the review of a whole Feature, go by the same knowledge.
---

- Status: Accepted
- Date: 2026-12-29
- Amends:
  - [ADR 0221](0221-dispatched-sessions-review-tasks-in-review-with-another-client.md) — its reviewer and its Fail: a review that could not run the change's tests neither passes nor fails, and its client is left out of the next choice
  - [ADR 0255](0255-four-review-rounds-before-the-person-and-failures-that-are-not-the-tasks-do-not-count.md) — what hands a Task to the person: also reviews that could not run its tests, once no client is left or as many of them as `dispatch.review_rounds` allows
  - [ADR 0261](0261-the-dispatcher-hands-new-work-to-its-clients-in-turn.md) — whose turn Work is: a client that could not run the Task's tests comes after the others
  - [ADR 0465](0465-review-and-ci-must-pass-on-the-same-feature-commit.md) — the combined review's verdict: it can also say that its checks could not run
- Related: [ADR 0234](0234-the-dispatcher-counts-review-rounds-and-failures-across-paired-devices.md) (the tag on a run's note), [ADR 0304](0304-a-review-run-that-returned-or-passed-finishes-even-when-the-task-moved-on.md) (a decided review), [ADR 0449](0449-istaryo-starts-grok-and-opencode-only-where-its-sandbox-holds.md) (Istaryo's sandbox), [ADR 0547](0547-cursor-cli-is-available-only-where-a-command-in-its-sandbox-runs-and-writes.md) (Cursor CLI's helper)

## Context

A review passes a Task only when the tests covering the change ran in its own session.
Many of this repository's tests make Git repositories in a temporary folder, and some clients' sandboxes refuse part of that.
The built-in skill told such a review to return the Task to Ready.
A Work session then started on finished work, repeated its validation, and the next review could go to the same client again, because `choose_reviewer` knew only which client did the work.

This was seen twice on 2026-12-25:

- In WSL, a Grok review found no fault and returned its Task because 18 test modules stopped in `setUp`. `git push` to a local bare repository, `git branch -m` and `git worktree move` had failed with "Invalid cross-device link". The same modules passed on that computer outside a sandbox.
- On macOS, two Cursor CLI reviews of one Task found no fault and could not run `git init` under their temp folder (`.git/info/: Operation not permitted`). A Codex Work session between them ran all five modules, and another one repeated them on the unchanged commit.

The cause of the first refusal is Landlock, not a second filesystem.
A Landlock ruleset that does not grant `LANDLOCK_ACCESS_FS_REFER` answers every rename or link between two folders with `EXDEV`, also inside a folder where it allows every other write.
`LandlockTests` in [`tests/test_sandbox.py`](../../tests/test_sandbox.py) shows it with a ruleset of its own: without that right a commit succeeds while the push and the branch rename fail with Git's same messages, and with it every step succeeds.
Istaryo's own bubblewrap sandbox runs every step (`test_git_backed_tests_run_in_the_temp_folder`).

Which layer refused the shell commands of that Grok session was not found.
On 2026-12-29 the sandbox Grok 2.0.21 and 2.0.25 put around a command, tried without a session, granted the right, alone and inside Istaryo's.

## Decision

**A third answer.** A review that finds nothing to fix and could not run the tests comments, starting with "checks could not run here", and ends with the Task still in Review.
The run's outcome is `unchecked`: neither a pass nor a returned round, and not a failed session.
A session that moves such a Task to Ready all the same, as older copies of the skill say, is recorded the same way when it gave the holder nothing else to fix, and Istaryo moves the Task back to Review in the same step that sees nobody took it.
A review that found a defect still fails the Task.

**Who is next.** Istaryo's note at the run's end carries the client, its system and whether another client there has yet to try, so every paired device reads it.
A client that could not run the tests on this device is left out of the Task's later reviews here.
One that could not on another device with the same system comes after the others, because its sandbox is the same there.
The list starts again when the person takes themselves off the Task.

**When nobody is left.** The Task is assigned to the person, stays in Review, and a comment names each client and device that could not.
Another paired device with Review on gets two hours to take it first, unless its own clients have all failed.
`dispatch.review_rounds` reviews that could not run the tests end it as well.
Mend is not offered such a Task: handing it back changes no sandbox.

**Work on such a Task.** Another review can still return it with a defect.
Work then goes to a client that has not failed at the Task's tests, in the order above, and a client that has yields its turn and its Work pin.
When no such client is left on this device, another paired device with Work on gets the same two hours to take the Task.
After that a client that cannot run the tests works it all the same: it can fix what the review found, and the built-in skill already has a worker name the tests its sandbox refused and move the Task to Review.
The review after it has no client left, so the person gets the Task with the reason, once, and with the defect worked on.
A client the Task is assigned to works it whatever its sandbox refuses.

**The review of a whole Feature.** Its verdict has a third answer too: beside no findings, `unchecked` names the checks that could not run and the refusal.
The run's outcome is `unchecked`, so it counts toward no failure limit and no round.
The client is kept with the Feature's review evidence on the Board, also when a new commit needs a new review, and the choice of the next reviewer and device is the one above.
When nobody is left, the person gets one Task in the Feature with that reason, as for the findings at the round limit, and every client may try again once it is Done.

No sandbox is loosened.

## Rejected alternatives

- **A fixed list of clients that cannot run Git-backed tests, by system.** Clients change it with their versions: the Cursor CLI helper of 2026.12.14 ran every step in WSL and that of 2026.12.23 starts no command there, and the Grok versions installed four days later did not show the refusal. A list in code would keep a client out after it was fixed, and in after it broke. The documentation says what was seen and when.
- **An hourly check that renames a file between folders in each client's sandbox.** The part of Grok's sandbox that can be tried without a session granted the rename, so this check would have passed the client that failed.
- **Returning the Task to Ready and holding Work back from it.** Ready means that work is left, for agents outside the Dispatcher too, and every reader of Ready would need the exception.
- **Giving the person a Ready Task when no client can run its tests.** They would get a defect that an agent can fix, only because the fix has to be tested elsewhere.
- **Counting a worker's own words about tests it could not run.** Its Task goes to Review, where the next session finds out by running them.
- **Granting the moves in a sandbox.** Istaryo's sandbox already allows them, and a client's own sandbox is not Istaryo's to loosen.

## Consequences

- Finished work is not repeated because a reviewer's sandbox refused a test.
- A client is tried once for each Task before it is left out, so a client that never runs these tests costs one review for each such Task. Untick it for the workspace, or pin Review to another client, to avoid that.
- With one client allowed, or when only the client that did the work can run the tests, a fresh session of that client reviews, as ADR 0221 already allows.
- A device on an earlier version still returns such a Task to Ready, and does not write the tag.
- The person sees "No client could run its tests, so its review is yours." under Needs you.
- A Ready Task that waits for another device's Work is not in this device's list of next Tasks for up to two hours.
- A Feature whose tests the person ran themselves is finished by merging its branch by hand ([ADR 0605](0605-a-feature-merged-by-hand-is-recorded-as-landed-without-a-review.md)): marking the Task Done asks for another review.
- A device on an earlier version drops the list from a Feature's evidence when it writes it, and a client may then be tried again.

## Invalidation conditions

- If a client can report before a session starts whether its commands may move files between folders, then use that instead of spending a review on it.
- If reviews regularly end `unchecked` for reasons that have nothing to do with the client, such as a tool missing from every device, then ask the person after the first one.
- If the phrase at the start of the comment is found to be missed or misread, then give the review a structured way to say it.

## Validation

- `tests/test_dispatch_unchecked.py` runs Dispatched reviews with fake clients: the next review goes to another client and no Work session starts, a Task moved to Ready for this comes back, a review with a defect still returns the Task, the person gets the Task with the reason when no client is left or the rounds are used up, and another device gets its turn first. The tests of the choice fail when the reviewer ignores the earlier review, and seven fail when the comment is not read.
  Its `WorkerTests` cover Work: whose turn it is, a Work pin, an assigned client, another device's turn, and the person hearing the reason once.
- `tests/test_dispatch_feature_review.py` runs combined reviews with a fake client that answers `unchecked`: no failure is counted, the next review goes to another client also after the base moved, a paired device gets its turn first, and the person gets one Task when nobody is left.
- `LandlockTests` and `test_git_backed_tests_run_in_the_temp_folder` ran on Linux in WSL (kernel 6.18, Git 2.53, bubblewrap 0.11).
- Not run: a real review session of any client, and macOS and Windows.
