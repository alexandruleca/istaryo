---
title: ADR 0705 — The person sees, explains and deletes their decisions on one page
description: A dashboard page joins the kept answers to agents' prompts with what the person decided on the Boards; they can say why at any time, a late reason is learned from as if it had been given then, and reasons and deletions stay on the device.
---

- Status: Accepted
- Date: 2026-12-29
- Amends:
  - [ADR 0609](0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md) — an answer of any kind can have a reason, also later, and the route that lists the answers lists the Boards' too
  - [ADR 0696](0696-what-the-person-decides-becomes-records-that-name-their-decisions.md) — a reason given later makes or rewords a record, and a decision on the Board can be left out of learning
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [ADR 0143](0143-agents-receive-generalised-guidelines-core-memories-are-kept-as-records.md), [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md), [ADR 0256](0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md), [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md), [ADR 0445](0445-dashboard-pages-read-their-stores-in-one-go-and-once.md), [ADR 0497](0497-needs-you-says-why-an-entry-needs-the-person-and-lists-what-mend-settled.md), [ADR 0683](0683-wiping-all-workspaces-removes-memories-and-answers-and-names-what-stays.md)

## Context

Istaryo keeps what the person decides (ADR 0609) and learns from it (ADR 0696), but showed them neither the decisions nor what came of them.
Only an API route could list and delete the answers to prompts, and nothing could delete a Board answer from what is learned.

A reason is what learning can use best, and it was asked for only when the person denied a request.
Asking for one with every answer would slow the answers, and an agent waits for each.

The person chose between three layouts tried on the same made-up decisions: a diary by day, a list beside the open decision, and a page grouped by what was learned.
They chose the diary.
They also settled three things: decisions stay on the device that kept them; deleting a Board answer takes it off the page and out of learning while the Task keeps it; and "Why?" is kept with the decision and read by the agent only when they deny.

## Decision

**One page, Decisions,** shows both places that hold the person's decisions: their answers to prompts (`person_decisions`), and their answers and changes to Mend's decisions on every workspace's Board ([`tasks/decided.py`](../../imprint/tasks/decided.py)).
What Istaryo assumed, Mend answered or automode allowed is not theirs and is not in it.
Each decision is a sentence, with the reason and what was learned from it under it; the plain allows of a day are one line.
[`decision_diary.py`](../../imprint/decision_diary.py) joins the two when the page is read, and learning reads the same two readers.
A page ends at a time and an id, so several decisions of one moment are each shown once.

**A reason is always optional.**
"Why?" stands after the buttons that answer an agent, and its field opens below them, so no button moves.
Enter in the field answers nothing.
After an answer without a reason, the notice offers to add one on the page.

**Who reads it:**

| The reason is given | Kept | Read by the agent |
| --- | --- | --- |
| with a refusal | with the decision | yes, as the refusal's reason; a hosted session's client takes none |
| with any other answer to a prompt | with the decision | no |
| with a Board Question's answer | beside the Board, on this device | no |
| later, on the page | in the same place | no |

It is redacted before it is written, as every memory is.

**A late reason counts as if it had been given with the decision.**
The next pass that records decisions finds the reason, and then:

- a decision that no record names yet makes a record, which a single allow, a refusal or an answer as recommended does not without a reason;
- a record of that one decision takes the reason in, under the same id, and is looked at for a guideline again;
- a record of the same choice made several times stays, and the explained one makes a record of its own;
- a record the person edited or retired stays as they left it.

A request with a reason is quoted by the reason and not by the command, so the model that drafts a guideline reads the person's words rather than the agent's.

**What was learned is not unlearned by itself.**
Taking a reason away, or deleting a decision, leaves the record and the guideline that came of it, as ADR 0696 has it for a deletion.
The page says so before it deletes, links to what was learned, and the person can retire that.

**Reasons and deletions of Board decisions are rows beside the Board, not events.**
The Board's events belong to every device and every agent that has the Board.
A table of its own in the Board's file is not synced or exported, and it goes with the Board when its workspace is wiped or deleted, and with the Task when the Task is deleted.

**Only the person's dashboard** may list, explain and delete decisions: each route needs its secret (ADR 0320).
Nothing here is sent to a paired device, over the live link or to the phone app.

## Rejected alternatives

- **The list beside the open decision, and the page by what was learned.** Both were built as prototypes and shown to the person, who chose the diary.
- **A reason as a Board event, or a comment on the Task.** It would sync by itself. It would also reach every agent on the Task and every paired device, and deleting it would leave it in the history.
- **Copying the Board's decisions into the store of answers.** One table would be simpler to page. ADR 0609 had already left it out: the Board has them, and two copies would have to be kept alike.
- **A second record for every late reason.** The first record would stay without it, and the same decision would count twice when alike records are grouped.
- **Rewording a record of several times with one time's reason.** It would say the reason of all of them.
- **Undoing what was learned when a decision or a reason goes.** The person may want what they learned from it, and a guideline may rest on other records as well.
- **Asking for the reason before the answer is sent.** The agent would wait for it.

## Consequences

- The person can see what each decision led to, and correct it at either end.
- `GET /api/agents/decisions` answers with another shape than before; the dashboard is its only reader in this repository.
- A deletion or a reason holds on one device. A paired device that has the same Board still shows the answer and can still record it. Its record then syncs back, as every record does.
- A record that quotes a reason reaches paired devices, though the reason itself does not. When two devices each hold a reason for one Board answer, the later one's record stands.
- Every read of the page reads all decisions. With 10,000 kept answers and 300 on a Board of 3,000 Tasks that took about half a second on Linux, 790 ms the first time; with 2,000 answers about 150 ms.
- A Task that quotes the answer, and a comment that carries it, keep it after the deletion.
- A deleted Board reason is overwritten in the database file, but can stay in its write-ahead log until the log is next written back.
- An older release on the same data ignores the new column and table.

## Invalidation conditions

- If the store of answers grows until the page is slow to open, then page in the database, or bound the store by age.
- If the person wants their reasons on every device, then sync them as a dataset of their own, and not as Board events.
- If hosted clients come to take a refusal's reason, then give it to them too, and drop the exception.
- If most records from late reasons are retired, then narrow what a reason makes a record of.

## Validation

On Linux, with made-up decisions and stand-ins for both models:

- `tests/test_decision_diary.py`: both places in one list, without an assumed answer on a Task that also has one of theirs; several decisions of one moment each on one page once, at page sizes from one to four; the filters and the search; a reason added, changed and taken away for either kind, with a secret in it redacted; a Board answer that stands when its reason cannot be kept; both deletions, with the Task's answer kept, and the reasons gone from the file of kept answers, from the sync export and with a deleted Task; every route refused without the secret.
- `tests/test_decision_records.py`: each case of a late reason above, an edited and a retired record left alone, two devices with a reason each, and a reworded record looked at for a guideline again.
- `tests/test_person_decisions.py`: "Why?" beside an allow kept and never in what the agent reads, and beside a refusal read by the agent.
- Nineteen parts of the change were taken out or altered one at a time, and a test failed for each but one: a check that a record is of one decision, which the comparison with the record's text already covers.
- The dashboard built, and Playwright passed in Chromium: the page at 1280 and 390 pixels, in both dashboards, by keyboard, empty, loading, failed and read-only; the place of every answer button before and after "Why?" opens, at both widths; and the tests of the pages that share the controls.
- Not run: Windows and macOS; a screen reader, only the names and roles it reads; a real store of decisions; and the real models, so how a guideline from a late reason reads.
