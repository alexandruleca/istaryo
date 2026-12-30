---
title: ADR 0583 — Shared Cursor hosts route each MCP call by conversation
description: On a shared Cursor server, each request carries one-use hook evidence and the conversation's recorded folder selects the workspace unless the caller names one explicitly.
---

- Status: Amended
- Date: 2026-12-22
- Scope: T-w2f3p, Cursor's agent host and the editor's server in the home folder
- Amends:
  - [ADR 0072](0072-projects-name-their-workspace-and-each-device-approves-it.md) — how the server selects a workspace when several projects share the process
  - [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md) — how a shared Cursor server identifies the caller and prepares notices
  - [ADR 0549](0549-live-shows-each-conversation-of-a-cursor-host-that-serves-them-all-from-one-server.md) — where the host looks up a conversation's Board name
  - [ADR 0551](0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md) — when the host can tell a conversation about a message after its folder changes workspace
- Amended by: [ADR 0709](0709-the-cursor-apps-calls-are-named-by-the-hook-before-an-mcp-call.md) — the Cursor app's calls are named by beforeMCPExecution, matched by tool and arguments
- Related: [ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md) (Grok and OpenCode), [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md) (Cursor approval prompts), [ADR 0386](0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md) (root approval)

## Context

The agent host starts one Istaryo server in `agent-host-daemon/daemon-cwd` and `cursor-vscode` can start one in the home folder.
Live can show a conversation in its own workspace while its MCP writes still go to the server's startup workspace.
In a reproduction with a server pinned to `default`, both host layouts returned `default` for the first conversation assigned to `alpha`.
A Task creation with no caller evidence also succeeded on the default Board.
A hook announcement can survive a cancelled call, and two conversations can call the same tool with identical arguments.
Cursor gives a subagent its own conversation id before its first call has a transcript path (ADR 0475).
In a [Cursor Desktop 3.18.25 report](https://forum.cursor.com/t/support-additional-context-in-subagentstart-hooks/170918), the child triggered `subagentStart` and only the main conversation triggered `sessionStart`.
Accepting that first id alone let a child claim a Task that its later calls, acting for the parent, could never checkpoint.

## Decision

Use the shared host classification from ADR 0549 after applying the client identity from the MCP entry.
Keep the startup rules for Dispatched runs, ordinary Cursor CLI sessions and editor servers in a project.
Grok can announce itself as Cursor and OpenCode also shares a process, but each keeps its own identity and workspace rules under ADR 0478.

On these two hosts the [preToolUse hook](https://cursor.com/docs/agent/hooks#pretooluse) returns a random one-use ticket in `updated_input`.
This hook allows the request to continue to Cursor's own permission checks.
A short-lived file beside the hook stamps binds it to this server instance, the conversation, transcript path if supplied, tool name and a digest of the arguments.
The middleware removes the private argument and consumes the matching file before calling the tool.
Only the reader that removes the file can use it, within 30 seconds.
Missing, stale, reused or conflicting evidence leaves the caller unknown.
A transcript must name the caller under `agent-transcripts/<id>/<id>.jsonl` or identify its parent under `agent-transcripts/<parent>/subagents/<id>.jsonl`.
In the latter case the call acts for the parent.
Without a transcript path, accept the ticket's id only when Istaryo has a Cursor record for that main conversation, including a `sessionStart` record with no path yet.
A notice stamp alone cannot establish that the caller is a main conversation.
An unidentified child may still read or create a Task with an explicit workspace, but never holds a claim or enters the server's renewal list.
If the lookup fails, use the ticket's id only to withdraw any prepared notice before the post-call hook can take it.

These are local hooks running as the same user as the server.
The ticket correlates a call with its hook and provides no protection against another process acting as that user.

For a workspace tool, a valid explicit workspace wins once.
Otherwise look up the caller's recorded absolute Cursor folder on this call, even when session start has recorded no transcript path yet.
Apply ADR 0072's approved project file rule, then the unique most specific approved root.
Stop with guidance if either the caller or owner is unclear, or the supplied name is invalid or unknown.
Never consult the host pin, active workspace or unassigned default to fill the gap.
The caller and project folder last only for the request, and the workspace travels as an ordinary tool argument.
Keep the explicit choice separately for purge confirmation.
Board and Artifact projects default from the folder without granting any new file access.
On this server `use_workspace` can create the workspace and directs the person to assign the folder.

Only an identified conversation can name itself, comment or claim work.
Keep served conversations for lease renewal independently of the current caller.
Deliver automatic notices for that conversation in its owning workspace only.
Refresh against the current assignment even on a background poke, and settle delivered keys in the workspace that prepared them.
A dashboard message addressed to a workspace waits while another workspace owns the conversation.
A local message addressed to the conversation while its folder was unassigned waits for an owner.
Live looks up the Board name in the card's workspace.

## Rejected alternatives

- The last caller or the active Live card can belong to a different project when requests overlap.
- Matching a pending announcement by tool name or input alone cannot distinguish a retry from an abandoned call.
- Switching the process environment for each call would let a concurrent request or a renewal read another conversation's default.

## Consequences

The hook starts a local Python interpreter to handle the full JSON input on these hosts.
Clients that do not forward the rewritten MCP arguments, including installations without the hook, need an explicit workspace on each call.
That choice cannot prove identity or claim work.
Folder assignment changes apply on the next call.
Existing data and conversation learning are unchanged.

## Invalidation conditions

- If Cursor supplies a reliable per-call conversation and parent in MCP metadata, then replace the hook ticket with that evidence.
- If Cursor starts sending `sessionStart` for subagents too, require separate evidence of the parent before accepting a call without a transcript.
- If a supported host stops forwarding rewritten inputs, then revisit the integration and keep requiring an explicit workspace until the caller can be established.

## Validation

On Ubuntu in WSL, `tests/test_cursor_host.py` exercised the shell hook, simulated Cursor handshakes including a stdio server, alternating and overlapping calls, explicit overrides, rejected calls, memory, Board and Artifact isolation, notices and renewal.
It also checked the main conversation's first call before a transcript exists, refusal of a child's first claim and the later claim, checkpoint and renewal under its parent.
The memory tests used in-memory Qdrant with a test embedding.
The Go hook tests exercised the installed interpreter with a minimal search path.
No native Cursor, Grok or OpenCode client, macOS, native Windows or Windows-to-WSL bridge was exercised.
