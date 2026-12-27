---
title: ADR 0665 — A Handoff offers up to three decisions of its own project and never waits for them
description: An agent reading a Handoff gets up to three notes agents stored on purpose in the same project, with source, date, id and a later note that names them; a slow or failed search costs three seconds and one line.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: `tasks(action="handoff")` of the MCP server
- Related: [ADR 0372](0372-each-memory-carries-the-write-path-that-stored-it.md) (what stored a memory), [ADR 0364](0364-a-search-result-is-shown-only-when-it-is-similar-enough-or-an-exact-match.md) (the cut-off), [ADR 0223](0223-dispatched-sessions-work-in-a-worktree-outside-the-project-and-never-push-or-merge.md) (what a Handoff holds), [tasks](../tasks.md#decisions-in-the-handoff)

## Context

A Handoff says where the work stands, and not why the code around it is the way it is.
The next agent finds that only when it searches the memory itself, and an agent that does not know a decision exists has no reason to look for it.
A Handoff must also stay quick and must work when the memory does not: it is how stopped work goes on.

## Decision

- **Up to three notes, beside the checkpoint.** The search takes the Task's title, the start of its description and the names of the files its checkpoints list. Notes that name one of those files come first, then the most similar.
- **Only what an agent stored on purpose, in this project.** The types are `decision`, `bug`, `pattern` and `architecture`; the origin is `agent-store` (ADR 0372); project and workspace are the Task's own. This leaves out connector returns, learned conversations, captured pages, indexed files, and what another project shares with this one. A `finding` stays out: it may still be a guess.
- **Each names its type, date, source and id,** with the first 220 characters. The heading says to check them against the current branch. `get_memory` reads the whole.
- **A later note that names the id of an earlier one is shown beneath it,** as one that may correct it. Memory keeps no link between two notes, so the id in the text is what tells. The built-in `imprint` skill asks agents to name the id when they correct a note.
- **It never holds the Handoff up.** The search runs beside it for at most three seconds, one search at a time. When it is late or fails, one line says so and names the search to run. When nothing passes the cut-off of ADR 0364, there is no section.
- **Only an agent's own request searches.** The dashboard asks for a Task's details every five seconds, and the Dispatcher builds a prompt before its session starts; the session can read the Handoff itself.

## Rejected alternatives

- **All types, or every origin.** Conversations and files outnumber decisions and are found by an ordinary search. What a connector returned belongs to its account and stays out of other work.
- **Notes from every project.** A pattern can help elsewhere, but names of one project would then show in the work of another. An agent can still search without a project.
- **Waiting for the search.** The first search after a restart loads the embedding model, which can take longer than the rest of the Handoff together.
- **Preparing the notes with each checkpoint.** It would search for Handoffs nobody reads, and the notes would be old when somebody does.
- **A stricter cut-off for this place.** ADR 0364 found that similarity says "about this project" rather than "answers this", and no measured value separates the two. Three short notes, those naming a touched file first, limit the cost instead.
- **A field for the note that replaces another.** It would need every client, sync and an older peer to know it, for what the text can say.

## Consequences

- A next agent sees a past decision it did not know to ask for, for about 1,500 characters, or 2,500 with a correction under each.
- A note can be shown that has little to do with the Task, since most notes of a project are similar to its Tasks.
- A correction that does not name the note it corrects is not recognised. Both can still be listed, each with its date.
- The first Handoff after a start may say the search took too long. It goes on in the background, so the next one is quick.

## Invalidation conditions

- If agents follow outdated notes shown here, or ignore the section, its value is not worth the text.
- If memory gets a link between a note and its replacement, that link replaces the id in the text.

## Validation

- `tests/test_handoff_decisions.py`: project, workspace, types and origins; source, date and id; a later correction; the order, the limit of three and the size; a slow search, one still running and a failed one.
- Those tests use a stand-in for the search, and an in-memory collection for the two reads it makes. Not measured: the time on a real store, and how often the three notes are useful.
