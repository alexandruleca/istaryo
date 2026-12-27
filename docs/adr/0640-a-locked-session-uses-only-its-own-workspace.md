---
title: ADR 0640 — A locked session uses only its own workspace
description: With workspace.locked, an agent's tool call that names a workspace other than its session's own is refused before any tool runs, and the session is not told which others exist.
---

- Status: Amended
- Date: 2026-12-27
- Amended by: [ADR 0641](0641-a-locked-workspace-opens-to-another-only-when-both-sides-allow-it.md) — a locked session may use another workspace that both sides opened to it, and is told of those
- Related: [ADR 0072](0072-projects-name-their-workspace-and-each-device-approves-it.md) (which workspace a session uses), [ADR 0386](0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md) (who may assign a folder), [ADR 0638](0638-an-installation-can-be-bound-to-chosen-clients-and-one-claude-code-profile.md), [Keep a session in its workspace](../workspaces.md#keep-a-session-in-its-workspace)

## Context

A session reads and writes its folder's workspace, but almost every tool takes a `workspace` argument that names another one, and the guidance tells agents about it.
That is useful when the person asks for it.
It also means that nothing but the agent's judgment keeps a session on one project out of the memories of another, and the text an agent reads can suggest a name.

## Decision

`workspace.locked`, off by default and set by `istaryo isolate`, keeps each session in its own workspace:

- One check in the MCP server, ahead of every tool, refuses a call whose `workspace` is not the session's own, and a `use_workspace` that names another. Nothing is read, written or created.
- Its own workspace is the one the session started in. On a shared Cursor host it is the one recorded for the calling conversation, and an unidentified conversation has none.
- The question an unassigned folder raises no longer lists the other workspaces or offers `use_workspace`, and the server's instructions say that workspaces are locked.
- The person's own ways stay open: the dashboard and `istaryo workspace`.
- When the settings cannot be read, sessions are locked.

## Rejected alternatives

- **Check in each tool.**
  A tool added later would be open until someone noticed.
- **Remove the `workspace` argument from the tools.**
  Clients cache tool lists, and a caller that still passed it would get a schema error instead of a reason.
- **A list of workspaces a session may read.**
  Nobody has asked for it, and it can be added without changing what locked means.
- **One installation for each workspace.**
  It is the stronger separation, and stays possible, but costs a runtime, ports and a connection for each, and one Claude Code profile can only have one connected.

## Consequences

- An agent cannot answer a request that spans two workspaces; the person searches the other one in the dashboard.
- This limits Istaryo's tools and not the agent's other ones. An agent allowed to run any command can still read the data folder or run `istaryo` itself, so the client's own permissions must deny that too.
- Existing memories in the wrong workspace stay there; the lock separates workspaces, not their contents.

## Invalidation conditions

- If a tool reaches another workspace through an argument other than `workspace` or `use_workspace`'s `name`, the check must learn of it.
- If the client can enforce which files and commands an agent uses per project, the boundary belongs there as well.

## Validation

On 2026-12-27:

- `tests/test_workspace_lock.py`: every tool the server lists that takes a `workspace` refuses another one, with no other argument given; its own works, named or not; `use_workspace` neither moves nor creates; unreadable settings lock; no other workspace is named to the session; a shared Cursor host checks each conversation's own.
- In a Linux container, through the real MCP server over stdio: a session in one project's folder was refused another workspace's Tasks, search and recall, and nothing it was told named that workspace.

Not verified: a live Cursor host.
