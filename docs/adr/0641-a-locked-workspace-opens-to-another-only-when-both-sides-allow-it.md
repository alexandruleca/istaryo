---
title: ADR 0641 — A locked workspace opens to another only when both sides allow it
description: workspace.reaches lists the workspaces a workspace's sessions use beside their own and workspace.admits whose sessions a workspace lets in; while workspaces are locked, access exists only where both list the other, one way, at the lower of their two levels, read or write.
---

- Status: Accepted
- Date: 2026-12-27
- Amends: [ADR 0640](0640-a-locked-session-uses-only-its-own-workspace.md) — a locked session may use another workspace that both sides opened to it, and is told of those
- Related: [ADR 0072](0072-projects-name-their-workspace-and-each-device-approves-it.md), [ADR 0082](0082-retain-readable-conversation-evidence.md) (tool results are learned), [ADR 0638](0638-an-installation-can-be-bound-to-chosen-clients-and-one-claude-code-profile.md), [Open one workspace to another](../workspaces.md#open-one-workspace-to-another)

## Context

ADR 0640 locks every session in its own workspace, with no exception.
The user who asked for that also has real uses for reading across, such as notes shared by several projects, and wanted to say who may see whom and in which direction.
They wanted a workspace to be able to close itself: a rule written for another workspace, or one that names every workspace, must not open it.

## Decision

Two settings hold the two sides, for each workspace:

- `workspace.reaches`: the workspaces its sessions may use beside their own.
- `workspace.admits`: the workspaces whose sessions it lets in.

Each side lists workspaces by name, every workspace (`*`), or none, which is the default.
While `workspace.locked` is on, a session of A may name B only when A reaches B and B admits A.

- **Levels.** An entry allows reading, or with `:write` changes too. The lower of the two sides counts. An entry by name counts before `*`.
- **What reads.** A call reads when its tool is marked read-only for clients. Every other tool counts as one that changes, one added later without the mark included, and so does reading the Board's inbox, which marks its comments read.
- **One way, one step.** A pair opens neither the way back nor a third workspace, and `use_workspace` still moves no session.
- **What the session is told.** The server's instructions and each refusal name the workspaces open to it. A refusal reads the same for a closed workspace and for one that does not exist.
- **Who decides.** `istaryo workspace access` shows and sets both sides, and the settings are on the dashboard. No agent tool sets them, and a Dispatched session is refused. When only one side names the other, the command says which is missing and does not add it.
- **What fails, closes.** A side that cannot be read opens nothing. Deleting a workspace removes it from both sides, so a later one of its name starts closed.

With the lock off, as by default, neither setting has an effect.

## Rejected alternatives

- **One list of allowed pairs.**
  A pair or a wildcard written for one workspace would open another that was meant to stay closed.
- **Fill in the other side when one is set.**
  It would make the second consent automatic, which is the point of having two.
- **Groups of workspaces.**
  They save writing with many workspaces; nobody has that many yet, and `*` covers the common case.
- **Rules in a project's `.imprint/workspace.json`.**
  The file travels with the repository, so whoever changes it would propose access on this device.
- **Search every open workspace at once.**
  Results of one project would mix with another's without anybody asking; the agent names the workspace when the request needs it.

## Consequences

- Reading moves information. A conversation is learned with its tool results (ADR 0082), so what a session of A reads in B is kept in A, where whoever may read A finds it. A chain that the rules refuse can form this way, one conversation at a time.
- A closed workspace with `:write` on another can still carry its own content out.
- Both settings are in this installation's `config.json`. They guard against a mistake and against a rule that is too wide, not against someone, or an agent, who can edit that file or run `istaryo`; the client's permissions must deny that.
- Skills, personas and core memories are kept outside workspaces and are not covered.
- The instructions name what was open when the session connected; each call is checked against the settings as they are now.

## Invalidation conditions

- If results read from another workspace are kept out of what is learned, the first consequence no longer holds.
- If a tool marked read-only changes the workspace it names, it must count as one that changes.
- If people keep many workspaces with the same rules, add groups.

## Validation

On 2026-12-27:

- `tests/test_workspace_access.py` (Linux container and Windows, Python 3.12): both sides are needed, the lower level counts, access goes one way and one step, a closed workspace stays closed against a wildcard, values that cannot be read open nothing, a mistake changes neither side, and deleting a workspace removes it from both. On the server, every tool that takes a workspace is let through for reading only when it is marked read-only, the inbox is not, and a closed workspace answers like one that does not exist.
- In a Linux container, through the CLI and the real MCP server over stdio, with four workspaces: a session whose workspace reaches for all read the one that admits it, was refused the closed one, and was not told its name.
- On 2026-12-24, before this moved to the current code, on Windows: `istaryo workspace access` typed in Windows PowerShell, which splits `a,b` into two arguments.

Not verified: a live Cursor host, and the two settings on the dashboard's Settings page.
