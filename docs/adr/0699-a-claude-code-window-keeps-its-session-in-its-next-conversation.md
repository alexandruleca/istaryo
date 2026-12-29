---
title: ADR 0699 — A Claude Code window keeps its session in its next conversation
description: After /clear, /branch or /resume a Claude Code window is in another conversation in the same process, which only its hooks are told, so the SessionStart hook leaves the new id for the server of that very process; the card, the name, claims, unread messages and Remote control go along when the same agent goes on, and the switch goes off, and says so, where Istaryo is not sure.
---

- Status: Accepted
- Date: 2026-12-29
- Amends:
  - [ADR 0210](0210-claims-are-leases-held-by-the-agent-session.md) — its "Who holds a claim": a claim passes to the next conversation of the holder's Claude Code window without the agent presenting its token
  - [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md) — a Claude Code window keeps its switch in its next conversation, and it goes off where Istaryo is not sure of that conversation
  - [ADR 0692](0692-claude-codes-terminal-asks-soon-for-a-subagent-in-the-background.md) — the switch counts for a background subagent's prompt after `/clear` too
- Related: [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md), [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md), [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md), [ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md) (Grok's `/new`), [threat model](../threat-model.md#remote-control), Task T-s9pnn

## Context

Istaryo takes a Claude Code session's conversation from `CLAUDE_CODE_SESSION_ID` in the environment of its MCP server (ADR 0210).
Claude Code 2.1.358 was run in a pty with a throwaway configuration and a stand-in for its API, to see what its hooks and MCP servers are given:

| In the window | Conversation id | Hooks | Process and MCP servers |
| --- | --- | --- | --- |
| `/clear` | a new one, with a new transcript | SessionEnd (old id, `clear`), SessionStart (new id, `clear`) | go on; the servers' environment keeps the old id |
| `/branch` | a new one | SessionEnd (old id, `resume`), SessionStart (new id, `fork`) | the same |
| `/resume` in the window | the chosen one | SessionEnd (old id, `resume`), SessionStart (chosen id, `resume`) | the same |
| `/compact` | the same | PreCompact, SessionStart (`compact`), PostCompact | go on |
| `/fork <prompt>` | the window's stays | SessionStart (new id, `fork`) for the copy | the copy has a process and servers of its own |
| Reconnect in `/mcp` after `/clear` | the same | none | a new server, whose environment has the current id |

Claude Code's documentation says the same: an MCP server keeps the id it was started with.
Nothing in a tool call names the conversation.
Each hook gets the current id, in its input and its environment, and since 2.1.214 the client's process in `CLAUDE_PID`.

With Istaryo as it was, a window after `/clear` stayed on Live under the conversation it had left, with that transcript.
A message to it went to the inbox and was never confirmed, since Istaryo watched the old transcript.
The hooks looked for notices under the new id, where the server prepared none.
The window's claims stayed with the old conversation, and its Remote control no longer counted for its prompts (ADR 0692).

## Decision

**Claude Code's SessionStart hook tells the window's server.**
It runs on `clear` and `fork` too, as a hook group of its own, and leaves the conversation in `data/prompt-notices/window-<Claude Code's process>`.
The server looks there every two seconds and at each call ([`claude_window.py`](../../imprint/claude_window.py)).

**The process is the only link.**
- The hook must be of the conversation its environment names, and have the process in `CLAUDE_PID` right above the shell that ran it; the server is that process's child.
- Both compare when the process started, so a later one with the same id is another window.
- Where any of this does not hold, nothing is written or read, and the server stays with the conversation it knows.
- Dispatched and hosted sessions are left alone, since Istaryo follows those itself.

**The same agent goes on** after `/clear` and `/branch`, and when `/resume` goes back to a conversation the window was in before.
Its name, its claims with their tokens, its messages and comments not yet told, what it was told already and the files it announced go to the new conversation.
A claim passes on as one taken back with its token does, so nobody is told of a takeover.
What it did under the former name stays its own: it does not mark the Task it submitted Done.
The conversation it left goes on under its own name if another window opens it later.

**Another conversation is another agent.**
After `/resume` of any other one, claims and messages stay with the conversation the window left, and the server goes on renewing them for a day.
They also stay when another running session has the left conversation open, since they may be that one's.

**Remote control stays on its window**, on or off, as after Grok's `/new` (ADR 0527), and never passes to another process.
It goes off, and Claude Code shows a line that says so, when
- the conversation is kept in another project's folder;
- another running session has that conversation open;
- Istaryo did not see which conversation the window came from, or could not check.

Who may answer a prompt does not change.

## Rejected alternatives

- **Finding the window by its folder and the time.** Two windows in one folder can both be cleared within seconds, and a wrong guess would show one window's conversation to a controller switched on for the other.
- **A hook before each call of an Istaryo tool, as for Cursor and Grok (ADR 0475).** An idle window would stay under the former conversation until its next call, and messages with it.
- **Claude Code's own `sessions/<process>.json`.** It holds the current id, but it is not documented.
- **Turning the switch off at every `/clear`.** The person chose it for the window they work in, the process shows that it is the same window, and they would have to notice and turn it on each time.
- **One hook group for `startup|resume|clear|fork`.** Setup adds a hook under a matcher it does not find, so an installation would keep its former group beside the new one and run the hook twice at each start.

## Consequences

- After `/clear` the session is one card on Live, takes messages, keeps its claims and hears what it had not heard.
- `/clear` runs Istaryo's hook, so the new conversation also starts with the reminder and the Board's summary, as a new window does.
- `agent_activity.sqlite3` has a new table, `conversation_moves`, kept as long as the sessions. Today's tokens and the days before count the transcripts a window left.
- An installation gets the hook once `istaryo setup` or an update has run, and a window follows from its next start.
- A Claude Code before 2.1.214 names no process, so there nothing changes.
- On other devices the Board shows the claim under the new conversation, and does not know that both are one agent.
- An idle window can take up to a minute to hear a comment on an Artifact it published before `/clear`.
- After `/resume` into another project the server keeps the workspace it was started with.

## Invalidation conditions

- If Claude Code tells its MCP servers the current conversation, or names it in each call, then the server should read that and the window's file can go.
- If `CLAUDE_PID` stops naming the process that starts the MCP servers, then no window is followed any more, and this record needs another certain link.
- If a switch is found on in a window the person did not turn it on for, then the switch goes off at every step until the cause is known.

## Validation

On Linux (WSL2) with Claude Code 2.1.358 in a pty, a throwaway configuration, a stand-in for its API, no network, and this branch's server and hooks on temporary data:

- **Before the change:** after `/clear` the card kept the old conversation and transcript, the old conversation held the claim, and a message was never confirmed.
- **After it:** one card with the new conversation and transcript, the name, the claim and the switch; a message arrived through the inbox; the same after `/branch`; `/compact` changed nothing; a second window in the same folder, cleared too, was untouched.
- **`/resume`:** back to the first conversation, everything followed. Into one that another window had open, the terminal showed that Remote control went off, and the claim stayed.
- **Windows:** under Git Bash's `bin\bash.exe` two shells stood between a program and what started it, one with `usr\bin\bash.exe`.

`tests/test_claude_window.py` covers each rule above, with another window, a later process with the same id and a client started inside the window among the cases that must move nothing.
`TestClaudeCodeHooksFollowAWindowToItsNextConversation` and `TestWSLClaudeCodeHooksFollowAWindowToItsNextConversation` in `cmd/setup_hooks_test.go` cover the hook group.

Not verified: Claude Code on Windows itself and on macOS, a window inside WSL with Istaryo on Windows (its environment and process reading are covered by tests alone), `/resume` into another project, which Claude Code did not offer in one window here, and a real controller.
