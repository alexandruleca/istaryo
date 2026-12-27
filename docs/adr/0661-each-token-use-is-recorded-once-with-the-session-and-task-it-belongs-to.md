---
title: ADR 0661 — Each token use is recorded once, with the session and Task it belongs to
description: A device keeps each use its agents' transcripts report under one identity, which session the client says started which, and the Task and role only where nothing else fits.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: this device's own agents; nothing here is synced or sent to a paired device except who started a session and its sub-agents' totals on Live
- Related: [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md), [ADR 0569](0569-devices-keep-daily-token-use-and-share-it-over-the-live-link.md) (the daily totals, which stay as they are), [ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md)

## Context

Live and History showed a session's tokens and nothing about the sub-agents it started, though the clients write these to transcripts of their own.
The daily totals say how much a day used, and not what for (T-ewh4m).
The transcripts repeat themselves: Claude Code writes one reply on several lines with the same counts, a Codex fork begins with a copy of its parent's records, and Codex counts upward and begins again after a compaction.

## Decision

**Who started whom is what the client reports, and nothing else.**

- Claude Code keeps sub-agents in a folder of the session's own, Codex names a parent or a forked thread in the first record, and OpenCode has a parent id. A Dispatched session was started by its run.
- A child whose client names no parent has an *unknown* parent. A client that never says (Cursor, Grok) is *unreported*. A shared folder, time or Task is not evidence.
- The relation is for reading. It moves no claim, answers no prompt and stops nothing.
- Live and History put a listed child after its parent and show how many sub-agents a session started, with their tokens. `children_of(session)` in `imprint/session_children.py` gives the same to other parts.

**Each use is kept once, in `data/usage.sqlite3`.**

- Its identity is the client's: the message id for Claude Code and OpenCode, and the running total within its counting for Codex, so a repeated or copied record adds nothing. A later line of the same reply can only raise its counts.
- It keeps input, cache reads, cache writes for 5 minutes and for 1 hour (or unsplit, where the client does not say), output, thinking, model, provider, and whether it was one request.
- Reading is incremental: each file has its offset and the reader's state, and a pass reads at most 64 MB. It runs after the meter of ADR 0569, once a minute.
- Uses are kept for 400 days, as the daily totals are.

## Rejected alternatives

- **Pairing sessions by folder and time.** Two people's agents, or two of one person, work in one folder at once; a wrong parent is worse than none.
- **Adding sub-agents to the daily totals of ADR 0569.** Their past days would change under the person's eyes, and an older release on another device would not count them. The new record stands beside them, and the page says which includes what.
- **Deriving uses from the daily totals.** They have no identity, so a repeated read or a compaction cannot be told from new use.

## Consequences

- A second small database grows with each reply. It holds counts and ids, no text.
- A transcript that was deleted before it was read has no uses here.
- An OpenCode fork copies its messages under new ids, so what it copied counts for both.

## Invalidation conditions

- If a client begins to report its sub-agents another way, its reader in `usage_log.py` changes, and until then its sessions show as unreported.
- If a client reuses a message id for another reply, the identity needs the session as well.

## Validation

- `tests/test_session_children.py`: sub-agents of Claude Code, Codex and OpenCode, an unknown and an unreported parent, two conversations and a child of one server after a reconnect, no claim moved, a paired device's card.
- `imprint/ui/tests/live.spec.ts` and `history.spec.ts`: the order, the words and the sub-agent list.
- All with made-up transcripts. Not run: a real client's sessions.
