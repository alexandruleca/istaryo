---
title: ADR 0609 — Istaryo keeps what the person decided when an agent asked
description: Each answer the person gives from Istaryo to a permission prompt or question is kept on the device with what was asked, as evidence of their preferences and never as an authorization.
---

- Status: Amended
- Date: 2026-12-23
- Amends: [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md) — the person's answer is kept after the prompt's record goes
- Amended by:
  - [ADR 0684](0684-what-the-person-answers-in-claude-codes-terminal-is-kept-when-its-transcript-says-so-for-certain.md) — answers given in Claude Code's own dialog are kept too, and each decision says where it was given
  - [ADR 0696](0696-what-the-person-decides-becomes-records-that-name-their-decisions.md) — Organize reads the kept decisions, and excerpts of them leave the device as records
  - [ADR 0705](0705-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md) — an answer of any kind can have a reason, also later, and the route that lists the answers lists the Boards' too
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [ADR 0143](0143-agents-receive-generalised-guidelines-core-memories-are-kept-as-records.md), [ADR 0256](0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md), [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md), [ADR 0497](0497-needs-you-says-why-an-entry-needs-the-person-and-lists-what-mend-settled.md), [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md)

## Context

The person asked on 2026-12-23 that Istaryo "record my decisions on questions and authorizations so we can learn my preference and thinking".

Answers to a Board Question and changes to what Mend decided are Board events, and stay.
An answer to an agent's permission prompt or question did not: its record, and the answer, were deleted once the client had it (ADR 0249).

Automode (ADR 0554) answers through the same files as the person, so a store that took every answer would record as theirs what a timer allowed.

## Decision

`permission_prompts.take`, which every client's answer goes through, keeps the person's answer in `data/person-decisions.sqlite3` ([`person_decisions.py`](../../imprint/person_decisions.py)): what was asked as the dashboard showed it, the options, the choice, their own words, the client, session, folder and time.

- **Theirs only.** Automode marks its answers `automatic`, and they are not kept. "Ask in the terminal now" decides nothing, and is not kept either.
- **Redacted** by the rules, what they typed included.
- **After the answer is taken.** Keeping it waits at most half a second for another writer, and a failure is printed and changes nothing for the agent.
- **Read and deleted by the person only**, through routes that need the dashboard's secret (ADR 0320). It stays on this device.
- **Evidence, not authorization.** No prompt is answered from it. What is learned from it goes through records and guidelines the person approves (ADR 0143).

## Rejected alternatives

- **Storing each as a memory.** Routine allows would crowd search results, and any agent could read them.
- **Copying the Board's answers into it.** The Board has them already, synced; a reader can join the two.

## Consequences

Istaryo has what it needs to learn from, from now on; earlier answers are gone.
An answer given in the client's own terminal is not kept yet (T-yxg6z), nothing learns from the store yet (T-4s4jq), and the dashboard does not show it yet (T-523fz).
The store holds redacted commands and grows until the person deletes from it.

## Invalidation conditions

- If a client's answers stop going through `permission_prompts.take`, then keep them where they are taken instead.
- If the store grows enough to slow a hook, then bound it by age.

## Validation

Tests on Linux: each kind of answer kept once, for Claude Code, Codex, Cursor and hosted records; automode's answers and "ask in the terminal" not kept; typed secrets redacted; a store that cannot be written leaves the answer as it was; the routes refuse a request without the secret.
