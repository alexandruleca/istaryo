---
title: ADR 0709 — Cursor and Grok sessions get the guidelines from the session-start hook too
description: Cursor's agent host shows the MCP handshake's instructions only as text about Istaryo's tools and computes them outside every project, so Istaryo's session-start hook adds the person's guidelines for the conversation's folder for Cursor and Grok, and for no other client.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0143](0143-agents-receive-generalised-guidelines-core-memories-are-kept-as-records.md) — Cursor and Grok sessions also receive the active guidelines in the session-start hook's context, for the conversation's folder
- Related: [ADR 0236](0236-cursor-gets-imprints-hooks-wherever-it-runs-and-one-hook-answers-each-event.md), [ADR 0446](0446-grok-is-a-client-of-its-own-and-acts-once-beside-claude-code-and-cursor.md), [ADR 0549](0549-live-shows-each-conversation-of-a-cursor-host-that-serves-them-all-from-one-server.md), [integrations](../integrations.md), [dashboard](../dashboard.md#core-memories)

## Context

ADR 0143 gives every agent session the person's active guidelines through the MCP server's handshake instructions (`server._instructions`, `core_memories.guidance`).
Claude Code puts those instructions in the model's context as the server's instructions.
On 2026-12-29 the maintainer reported that sessions in Cursor and in Grok Build did not follow their guidelines (a persona and a form of address), while Claude Code sessions did.
What a Mac with Cursor 3.36.19 showed (Istaryo v1.15.0):

- **Where the guidelines land.** Cursor runs every agent in one agent host, `grok-agents`, whose harness calls itself Cursor or Grok Build.
  In the person's transcripts its context lists each MCP server in `<dynamic_tool_namespaces>`, and Istaryo's handshake instructions, guidelines included, are one attribute of the `user-imprint` namespace: `namespaceUseInstructions="… # The user's guidelines The user approved these as their own standing instructions … - <each guideline> …"`, whitespace collapsed to single spaces, after Istaryo's rules for its tools.
  The model reads them as how to use Istaryo's tools.
  The harness also drops a server's instructions entirely above 20,480 characters (`Jq` in `agent-harness.cjs`); Istaryo's for Cursor were about 10,000.
- **Which guidelines.** The host starts one Istaryo server for all its conversations in `~/.grok/agent-host-daemon/daemon-cwd` (ADR 0549), and `server._instructions` computes the guidelines for that folder, so a guideline scoped to a project never reaches a Cursor conversation in that project.
- **What Cursor does show as instructions.** The session-start hook's `additionalContext` reaches the model in a `<hooks_context>` block that Cursor describes as "instructions from the user's hooks setup"; the same transcript showed Istaryo's reminder and workspace line there.
- **Grok.** Grok's CLI shares Cursor's lineage (its binary names Cursor's context sections and Cursor's workers), and Grok gives an MCP server only the variables its entry names (ADR 0446).
  No Grok session was observed showing the handshake's instructions as the person's.

## Decision

Istaryo's session-start hook adds the person's guidelines to its context for a Cursor or a Grok session, after the reminder, the workspace line and the Board's summary.
They are the guidelines for the conversation's folder (Cursor's first workspace root, ADR 0236), every project's and that project's, worded and budgeted as the handshake words them (`core_memories.guidance`, 3,000 estimated tokens).
A session whose payload names no folder gets every project's.
Claude Code's and Codex's session-start context stays as it was: they keep the guidelines in the handshake alone.
The handshake keeps them for every client, Cursor and Grok included.
The hook never fails the session over them: guidelines it cannot read are left out and the reminder stands.

## Rejected alternatives

- **Write the guidelines into Cursor's managed rule (`~/.cursor/rules/imprint/imprint.mdc`).** A rule is always applied, but it is a file Istaryo would rewrite each time a guideline changes or arrives from a paired device, and a rule has no folder: a project's guidelines would reach every project, or need a rule per project in the person's checkouts.
- **Move the guidelines to the start of the handshake instructions.** Cursor still shows the whole text as one attribute of the tool namespace, so the order inside it does not change how the model reads it, and the folder is still the host's.
- **Add them to every client's session-start context.** Claude Code would get them twice, about 2,000 characters for the maintainer's guidelines, in every session.

## Consequences

- A Cursor or Grok Build conversation starts with the person's guidelines in the block Cursor presents as their instructions, including those scoped to the conversation's project.
- Cursor and Grok sessions carry the guidelines twice, once in the hook's block and once inside the tool namespace; the hook's copy is the one worded as instructions.
- A guideline approved or changed after a conversation started reaches it at its next session start, not mid-conversation, as the handshake's copy does for a client that keeps its server running.
- Each Cursor and Grok session start reads `data/core-memories.sqlite3` once more.

## Invalidation conditions

- If Cursor shows an MCP server's handshake instructions as instructions of their own, outside the tool namespace, then the hook's copy only doubles them: drop Cursor from `GUIDED_CLIENTS`.
- If Cursor or Grok stops showing the session-start hook's context to the model, then this delivery does nothing and another channel is needed.
- If a client other than Cursor and Grok is seen burying or dropping the handshake's instructions, then add it to `GUIDED_CLIENTS`.

## Validation

On 2026-12-29, on macOS 26.7.3 (Apple Silicon):

- `tests/test_hooks.py` `test_cursor_and_grok_get_the_persons_guidelines_for_their_folder_at_session_start` runs the hook for a Cursor payload, a Grok payload and a Claude Code payload against a data folder holding an every-project guideline and two project guidelines: Cursor and Grok get the every-project one and their folder's, not the other project's, after the reminder; Claude Code gets none; a Cursor payload without a folder gets the every-project one.
  With `GUIDED_CLIENTS` emptied the test fails.
- `_guidelines` with the maintainer's real data folder and a Cursor payload for a project folder returned their guidelines (2,228 characters); with a Claude Code payload it returned nothing.
- Not yet observed: a new Cursor conversation following the guidelines after this change is installed, and a Grok CLI session, since none ran on that Mac after 2026-12-19.
