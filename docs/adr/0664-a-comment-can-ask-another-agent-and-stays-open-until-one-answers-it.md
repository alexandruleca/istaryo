---
title: ADR 0664 — A comment can ask another agent and stays open until one answers it
description: A Peer question is a comment with an owner that stays open when read, passes to the next holder at a takeover and is closed once by an answer naming its id; an answer approves nothing.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: comments on the Board, on every device and client
- Related: [ADR 0212](0212-agents-talk-through-comments-on-tasks.md) (comments), [ADR 0209](0209-a-tasks-history-is-a-log-of-events-that-devices-merge-by-union.md) (the event log), [ADR 0256](0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md) (Questions to the person), [ADR 0343](0343-only-the-person-clears-a-question-that-waits-for-them-or-takes-user-off-a-task.md) (who clears them), [tasks](../tasks.md#questions-between-agents)

## Context

An addressed comment reaches an agent once, as a notice, and is then read (ADR 0212).
When it asks something, nothing says whether anyone answered.
A question put to a holder who then stops is lost among the comments its successor has no reason to reread, and the asking agent cannot tell "read" from "answered".
Questions to the person have such a state (ADR 0256), but they block the Task and wait for the person.

## Decision

- **A comment can be a Peer question.** It keeps its place among the comments and is one event of the kind `comment`, with `ask: true`. A comment that answers one carries `answers` with the question's event id.
- **It has an owner and a state.** The owner is whom it is addressed to, the holder by default. It is open until a comment answers it. Both follow from the events, so paired devices agree on them without another record.
- **Reading leaves it open.** The notice comes once, as for any comment, and the asked agent's inbox lists the question until it is answered.
- **The first answer closes it.** A retry of the same answer by the same session adds no event, and neither does asking the same again while it is open. Another agent's later answer stays as an ordinary comment, and its writer is told who was first.
- **`holder` means whoever holds the Task now.** A takeover keeps every question open and passes that one on. The handoff and a Dispatched session's prompt list the open ones.
- **Any agent, or the person, may answer.** The one who knows is not always the one who was asked. An answer also goes to whoever asked.
- **An answer approves nothing.** It is a comment: it changes no status, claim, assignee or Question. Naming the id of a Question to the person is refused, and so is a Peer question addressed to `user`.
- **At most 20 are open on one Task.** The Task's state keeps the last 20 answered; its history keeps all.

The term is Peer question, since Question is the person's (GLOSSARY).

## Rejected alternatives

- **An event kind of its own.** An earlier release does not know it and would show nothing. As a comment it shows the text and whom it is for.
- **Closing a question by a reply to its asker.** "Let me look" would close it. The id leaves no doubt which question an answer is for.
- **Closing it when it is read,** as comments are. That is the gap this record is about.
- **Letting an open Peer question hold its Task back.** A session that never comes back would stop work. Blockers and Questions to the person already hold a Task, on purpose.
- **Only the asked agent may answer.** Its session may have ended, and names pass to other sessions.

## Consequences

- An agent sees which of its questions still wait, and a next holder sees which it inherits.
- A question nobody answers stays open until the Task ends; the inbox leaves out those on Done and Cancelled Tasks. The asker can close it by answering it.
- A device on an earlier release shows both as ordinary comments and cannot write either. Once updated, it projects again the Tasks that hold them.
- Ranyar shows the open ones and does not answer them.

## Invalidation conditions

- If agents answer in plain comments and leave questions open, the answer needs an easier way than an id.
- If open questions pile up on running Tasks, they need an end of their own.

## Validation

- `tests/test_tasks_asks.py`: the owner and the open state, reading, retries, the first of two answers (also from two devices), a takeover, redaction, the limit, that an answer leaves Questions, claims and status as they were, and an earlier release's reading of the same events.
- `tests/test_tasks_tool.py`, `test_tasks_api.py` and `test_cli_tasks.py` cover the MCP tools, the dashboard API and the terminal; `imprint/ui/tests/board.spec.ts` covers the drawer.
- Not measured: whether agents answer by id without being told each time.
