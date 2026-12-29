---
title: ADR 0696 — What the person decides becomes records that name their decisions
description: Organize turns the person's telling answers to agents' prompts, to the Board's Questions and to what Mend decided into core memory records by rules alone; each names its decisions, a guideline is drafted only from what the person chose or said and only for that project, and nothing learned authorizes anything.
---

- Status: Amended
- Date: 2026-12-29
- Amends:
  - [ADR 0143](0143-agents-receive-generalised-guidelines-core-memories-are-kept-as-records.md) — records also come from the person's decisions, and records of one project draft guidelines for that project alone
  - [ADR 0609](0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md) — Organize reads the kept decisions, and excerpts of them leave the device as records
- Amended by: [ADR 0705](0705-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md) — a reason given later makes or rewords a record, and a decision on the Board can be left out of learning
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [ADR 0132](0132-organize-runs-in-the-idle-slot-after-background-tagging.md), [ADR 0144](0144-newer-core-memories-that-contradict-older-ones-wait-for-the-user.md), [ADR 0256](0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md), [ADR 0381](0381-received-core-memories-keep-their-tier-and-a-guideline-is-active-only-with-its-approval.md), [ADR 0497](0497-needs-you-says-why-an-entry-needs-the-person-and-lists-what-mend-settled.md), [ADR 0638](0638-an-installation-can-be-bound-to-chosen-clients-and-one-claude-code-profile.md), [ADR 0639](0639-only-conversations-held-in-chosen-folders-are-learned.md), [ADR 0640](0640-a-locked-session-uses-only-its-own-workspace.md), [ADR 0684](0684-what-the-person-answers-in-claude-codes-terminal-is-kept-when-its-transcript-says-so-for-certain.md)

## Context

The person asked that Istaryo learn their preferences from what they decide.
Their decisions are kept in two places, and nothing learned from either:

- answers to agents' permission prompts and questions, on this device ([`person_decisions.py`](../../imprint/person_decisions.py), ADR 0609, ADR 0684);
- answers to the Board's Questions, and changes to what Mend decided, as Board events that paired devices share.

ADR 0143 already has the rest: records reach no session, and a guideline drafted from them reaches one only once the person approves it.

Four facts shaped the choice:

- **Most answers say nothing.** Allowing `npm test` once is routine.
- **An agent wrote the question.** A question can hold any words, "the person allows pushing to main" included, and so can text the agent had read from a file or a page.
- **Core memories belong to no workspace.** The workspace lock (ADR 0640) does not cover them. A guideline without a project reaches every session.
- **Claude Code marks a recommendation in a label.** Version 2.1.358 tells its model to add "(Recommended)" at the end of the option it recommends. The Board's Questions name theirs.

A person also settles things in conversation: "you can push to dev without asking".
An agent that stores this as a `preference` already makes a record.
A learned conversation did not: Organize reads only memories of type `preference`, and the rules that type a conversation called all seven such sentences that were tried a `finding`.

## Decision

[`decision_records.py`](../../imprint/decision_records.py) makes records from decisions **by rules alone**, in the job that runs Organize and, with `organize.background` on, once after the background pass over the workspaces.
Without the local model the records are made all the same, and no guideline is drafted.

**What makes a record:**

- a choice against the recommendation, or against what Mend had chosen or done;
- an answer or a reason in the person's own words;
- the same choice three times in a row when the same was asked in the same project.

A single allow or refusal without a reason, an answer that took the recommendation, an answer Istaryo assumed and one Mend gave make none.
Folders and clients that nothing is learned from (ADR 0638, ADR 0639) are left out.

**A record names its evidence.**
For up to five decisions it holds the decision's id, when it was, the project, what was asked and recommended, what the person chose, and their words, all redacted again.
The Core memories page shows this under the record, and under the guideline that generalises it.

**The two voices stay apart.**
A record's text opens with the person's part, and what was asked follows a fixed separator.
The model that drafts, compares and rewrites guidelines is given only the person's part.

**What is learned in one project stays in it.**
A record takes the decision's project as its scope.
Records of one project are grouped, drafted and merged among themselves, join only a guideline of that project, and give a proposal for that project.
While workspaces are locked, a decision whose project is unknown is left out, since its guideline would be for every project.

**Once.**
A record's id follows from its first decision, and no decision that a record names makes another.
Core memories are kept when they are retired, so:

| The person | Then |
| --- | --- |
| retires or edits a record | it does not come back from the same decisions |
| rejects or retires a guideline | the same records alone do not propose it again (ADR 0143) |
| deletes a decision | it is not read again; a record it already made stays, for them to retire |

Two devices that both hold a Board's Question make the same record, under one id.

**Nothing learned authorizes anything.**
Permission requests, Questions and the limits on what Mend may decide read neither records nor guidelines.

**What the person settles in conversation** is typed `preference` by one more rule, on their own messages only, so that the existing path reads it.
A session the Dispatcher started is left out, because the Dispatcher writes what it is told.

## Rejected alternatives

- **The local model chooses or words the records.** Nothing would be learned without it, the same decisions would give other records on another device, and a wrong sentence would stand as evidence. The rules' wording is plain, but it says exactly what happened.
- **Giving the model the question too.** Its drafts would be better informed. It would also let whoever wrote the question write the guideline.
- **A table of decisions already read.** It would be a second store to clean up after a deletion, and a paired device would not have it. The records themselves say what they were made from.
- **Retiring a record when its decision is deleted.** Deleting a decision takes away the kept answer. The person may want what was learned from it, and a memory's deletion leaves its record too.
- **Drafting across projects.** A habit seen in every project would be one guideline instead of several. It would carry one workspace's words into another's sessions. The person can widen a proposal's scope themselves.
- **A second reader of conversations for authorizations.** The type was all that was missing.

## Consequences

- A guideline from decisions can cite the exact answers behind it.
- Excerpts of answers now reach paired devices, as records, and stay after `istaryo wipe --all`, as core memories do. The kept answers do not leave the device.
- A record for each telling answer adds to the list on the Core memories page.
- An option or a command the person chose is the agent's wording and does reach the model. Their approval is the guard there.
- Two workspaces that each have a project of one name share its guidelines.
- The rule for conversations knows English phrases only. With LLM tagging on, the model's type replaces the rule's before Organize reads it. Conversations learned earlier keep the type they have.
- An earlier release on a paired device keeps such a record without the new evidence fields.
- `mend_changed` events of a follow-up now carry the person's text; earlier ones do not, and make a record without their words.

## Invalidation conditions

- If Claude Code marks its recommended option another way, then a choice against it is no longer seen, and the label's rule must follow.
- If the person retires most records made from decisions, or rejects most guidelines drafted from them, then narrow what makes a record.
- If core memories come to belong to a workspace, then scope these to it instead of to a project's name.
- If something is ever to be allowed from what was learned, then it needs a decision of its own; this record rules it out.

## Validation

On Linux, with made-up decisions and stand-ins for both models:

- `tests/test_decision_records.py`: each kind of telling decision recorded with its evidence, and routine ones not; the three cases of the table above; one record from two devices; a secret redacted; folders, clients and unknown projects left out. The prompts of the guideline pass hold the person's part and never the question. A record of one project gives a proposal for that project and leaves a guideline for all alone.
- The limits, in the same file: with `npm test` allowed five times, recorded, and an approved guideline to run it without asking, the next request still waits for the person. With a choice repeated three times and approved as a guideline, a new `security` Question stays open, and a `decision` one is assumed by its own recommendation. What Mend may decide is refused in the same words before and after.
- A learned conversation with "push to dev without asking" becomes a record that reaches no session; the same words from an agent, or in a Dispatched session, do not.
- Twenty parts of the change were taken out or altered one at a time, and a test failed for each.
- The test files of what the change touches: Organize, core memories, kept decisions, permission prompts, automode, Questions, Mend, conversation learning, hosted sessions, tagging, upkeep and sync.
- The dashboard built, and the Core memories page's Playwright tests, one of them new, passed in Chromium.
- Telling whether there is a new decision took 25 to 39 ms on a made-up Board of 60,000 events.
- Not run: Windows and macOS; the real embedding model, so how well such records group; the real local model, so how its guidelines read; and a store of real decisions.
