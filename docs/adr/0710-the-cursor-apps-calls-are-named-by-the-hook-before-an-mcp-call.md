---
title: ADR 0710 — The Cursor app's calls are named by the hook before an MCP call
description: The Cursor app's preToolUse names no MCP server and refuses a rewritten MCP call, so beforeMCPExecution announces each call of Istaryo's and a shared host's server takes the one announcement of the same tool and arguments; calls that cannot be told apart name nobody.
---

- Status: Accepted
- Date: 2026-12-30
- Scope: T-p9mb8, the Cursor app on a shared host (Cursor's agent host and the editor's server in the home folder)
- Amends:
  - [ADR 0583](0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md) — a call without a ticket can be named by beforeMCPExecution, matched by tool and arguments
- Related: [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md) (the announcing hook), [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md) (the beforeMCPExecution hook it runs in), [ADR 0549](0549-live-shows-each-conversation-of-a-cursor-host-that-serves-them-all-from-one-server.md) and [ADR 0551](0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md) (a host's cards and their messages)

## Context

On a Mac with the Cursor app, the agent host's card on the Agents page kept `process:<id>`: no name and no Task. A message to it from a paired device was refused as "That agent is not shared with this device".
The server had never learned which conversation called it.
Cursor's own hook log showed why:

- The app's `preToolUse` for an MCP tool carries `tool_name: "MCP:<tool>"` and no `mcp_server_name`. This held for every payload Istaryo's hook received in Cursor 3.35.11, 3.36.4, 3.36.16 and 3.36.19.
  [ADR 0583](0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md)'s ticket needs the server's name, so no ticket was ever written.
- The app's agent harness wraps an MCP tool's `preToolUse` with `applyUpdatedInput: () => false`. So a hook that answers with `updated_input` gets the call refused. A ticket could not reach the app's server even with the name.
- `beforeMCPExecution` runs after `preToolUse` and before the call.
  It names the server (`imprint`, or `user-imprint` since 3.36), the conversation and the transcript, and gives the input as JSON text. Its answer cannot change the input.
- Cursor sends the server no id of the call, so nothing ties the request to `tool_use_id`.
- Cursor CLI 2026.12.23 names the server in `preToolUse`, applies `updated_input` and passes the rewritten input, ticket included, to `beforeMCPExecution`.
- On that Mac, two Istaryo servers ran as shared hosts at once: one started by the agent host and one by Cursor's `mcp-process` helper. Which of them serves a given conversation's calls was not established.

## Decision

**The hook before an MCP call announces it.**
Istaryo's `beforeMCPExecution` hook (`hook_entry.py cursor-approval`) announces each call to Istaryo's server, `imprint` or `user-imprint`, that Istaryo did not refuse, once any wait for the dashboard is over.
The announcement holds the tool, a digest of the arguments, the conversation and the transcript path.
It goes in `prompt-notices/cursor-mcp-<random>`, written whole, and only while some shared host server's file is there.
It belongs to no one server, so whichever host server gets the call can take it.
A call whose input already carries a ticket is not announced: the ticket names it.
A caller the payload cannot vouch for is announced as nobody. That covers a session id that is not the conversation's, or a transcript that is neither text nor null.

**The server takes the one announcement that fits.**
A host server's call without a ticket looks for announcements of the same tool and digest from the last 30 seconds, dropping older ones.
A call reaches the server only after its own hook has written. So when every match names one conversation, the call is that conversation's: the oldest match is taken, and only the reader that removes it uses it.
Matches naming two conversations, or naming nobody, cannot be told apart. The call then names nobody, and those announcements are spent.
From there a named caller is checked as a ticket's is ([ADR 0583](0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md)): its transcript, or its main conversation record when no transcript exists yet.

`preToolUse` is unchanged and still writes a ticket only for a server named `imprint`.

## Rejected alternatives

- **Rewrite the input in `preToolUse` for one of Istaryo's tool names, without the server's name.** The app refuses a rewritten MCP call. Another server's tool of the same name would also get the argument.
- **Bind the announcement to the server found among the hook's ancestors**, as the ticket is. With two host servers running, the one the hook finds need not be the one the call reaches.
- **Match by `tool_use_id`.** The request carries no id of the call.
- **The latest announcement of a tool wins**, as in [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md) before tickets. Two conversations could get each other's calls.

## Consequences

The Cursor app's conversations on a shared host are named on their calls of Istaryo's. That gives the host's card its conversation and Board name. Claims, checkpoints and comments work. A paired device's message is accepted, and the folder chooses the workspace without `workspace` on each call.

[ADR 0583](0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md) rejected matching by input: an announcement can survive a call that was refused after its hook. That rejection is accepted here with one remaining gap.
Every call Istaryo lets through is announced, named or not, so an abandoned announcement only stands in the way of an identical call from another conversation.
The gap: a call whose own hook did not run can take another conversation's identical announcement, left by a call refused after the hook, within 30 seconds.

Two conversations making the same call with the same arguments within 30 seconds are both unnamed for that call.
A call Cursor's own prompt holds for more than 30 seconds is unnamed too.
Unnamed, a workspace tool needs `workspace`, and a claim, comment or name is refused for that call, as before.
The hook adds one listing of the notice folder and one small file to each call of Istaryo's while a shared host runs.

## Invalidation conditions

- If Cursor sends a call's id or conversation in MCP metadata, then use that and drop the announcement.
- If the app's `preToolUse` names the server and applies `updated_input` to MCP calls, then the ticket can serve the app too.
- If the app's `preToolUse` names the server but still refuses a rewritten MCP call, then Istaryo's `preToolUse` would refuse the app's calls. It must then tell the app from the CLI before writing a ticket.
- If `beforeMCPExecution` stops running before every MCP call, or stops naming the server, then the app's calls go unnamed again.

## Validation

On macOS (Apple Silicon), `tests/test_cursor_host.py` gave the server beforeMCPExecution payloads modelled on Cursor 3.36.19's, through the hook entry both in its own process and as a library call.
The tests covered:

- a named conversation and its Board name;
- the app's `preToolUse` passing the input through unchanged;
- one-use announcements, and two conversations with the same call;
- an abandoned announcement followed by a retry;
- announcements told apart by their arguments;
- unvouched callers, and stale announcements;
- other servers, shell calls, inputs already carrying a ticket, a call the dashboard refused, and no shared host;
- the host's card refusing a message until the approval hook named its conversations, then each conversation alone hearing its own.

Disabling the matching, the ambiguity rule, the unvouched rule, the refusal check, the ticket check, the host check, the expiry or `user-imprint` each failed at least one test.
The 21 suites that touch hooks, cursor calls and Live passed: 716 tests.
Not tried: a live Cursor app conversation, Cursor CLI, WSL and native Windows.
