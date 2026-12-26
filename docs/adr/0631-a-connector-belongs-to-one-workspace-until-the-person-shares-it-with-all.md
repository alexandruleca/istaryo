---
title: ADR 0631 — A connector belongs to one workspace until the person shares it with all
description: Each connector is used by the agents of one workspace, or of every workspace once the person shares it; a session in a project cannot name another workspace, and each Google account has its own client.
---

- Status: Accepted
- Date: 2026-12-26
- Scope: one device; which device signs in for the others is separate work
- Amends:
  - [ADR 0630](0630-agents-read-connected-services-through-istaryos-own-mcp-server.md) — which agents get a connector, and how many Google clients there are
- Related: [ADR 0072](0072-projects-name-their-workspace-and-each-device-approves-it.md) (how a session gets its workspace), [connectors](../connectors.md), [workspaces](../workspaces.md)

## Context

ADR 0630 gave every connector to every session on the computer, one of each Google service, and one Google client for both.
The person has several accounts of one service, such as two mailboxes and two note services, and keeps the work they belong to in different workspaces.
They asked for connectors per workspace, with a way to share one with all of them (T-d3xv2).

Facts that shaped the design, checked on 2026-12-26:

- A Google client made for personal use signs in only the Google account that created it, and its project cannot leave personal use.
  A second account therefore needs a client of its own.
- Workspaces are created and deleted, never renamed, and a deleted name can be used again.
- A session gets its workspace from its client's configuration, its project's folder, or else the default.
  A desktop app works in no project, uses the default and passes `workspace` on a call for another one.
- A session in a project that nothing assigns is told the names of all workspaces, so that it can ask the person which to use.
- Every other tool with a `workspace` argument lets a session name any workspace.
- No release has shipped connectors yet, so no one's list has to be converted.

## Decision

**One workspace, or all.** A connector is added to the workspace open in the dashboard, and only the agents of that workspace list and call it.
A switch beside it, **Shared with all workspaces**, gives it to the agents of every workspace.
Turning it off keeps it for the workspace that is open.
The dashboard shows the open workspace's connectors and the shared ones, and of the others the name and the workspace.

**A session stays in its workspace.** The `connectors` tool takes a `workspace`, for the desktop apps.
A session in a project, or with a workspace from its client's configuration, is refused when it names another one than it uses, the default included.
So is one whose workspace could not be settled.
On a shared Cursor host, a conversation whose project has no approved workspace cannot use connectors, unless there is only one workspace.
A connector of another workspace is answered like one that does not exist.

**Names are unique on the computer.** Two connectors never have the same name, in different workspaces either, so sharing one never makes two alike.
Every connector has a name the person can change while adding it, and adding a second one suggests "Gmail 2".

**One Google client for each account.** The list holds several, by client ID, and each Google connector names its own.
Adding a connector offers the accounts there are, or another one with its own client ID and secret.
Changing a client ends the sign-ins of the connectors that use it, and it is deleted with the last of them.

**Deleting a workspace signs out first.** Its connectors are signed out and removed before its data goes, and shared ones stay.
When one cannot be removed, the workspace stays.
`istaryo wipe --all`, which removes every workspace but `default`, does the same for each of them.

## Rejected alternatives

- **Every connector for all workspaces, told apart by name.** An agent working for one client could read the mailbox of another, and the names alone would decide.
- **A choice of workspaces for each connector.** The person asked for one or all. A list of workspaces needs a dialog where one switch is enough.
- **Letting a session name any workspace, as with memories.** A mail can carry instructions for the agent that reads it, and naming a workspace would then be all it takes to reach another account.
- **Holding only sessions that something assigned to a workspace.** An agent in a new project that nothing assigns yet is common, knows the names of all workspaces, and could have used any of them.
- **Names unique only within a workspace.** Sharing a second "Gmail" would then need a rename or be refused, and an agent would see the same name for two accounts.
- **One Google client for all accounts.** Google lets a client for personal use sign in only the account that made it.

## Consequences

- Two mailboxes can be read side by side in one workspace, or kept apart in two.
- With one workspace nothing changes for the person: there is no switch, and every agent has every connector.
- An agent in a project of another workspace says that there are no connectors until the person shares one or adds it there.
- A session outside any project can name any workspace, so a desktop app, or an agent opened in an ordinary folder, reaches every connector on the computer.
- The person makes a client for each Google account, which takes a few minutes each.
- Wiping a workspace keeps its connectors, as it keeps the workspace itself. Wiping everything keeps those of `default` and the shared ones, as it keeps model connections.

## Invalidation conditions

- If the person needs a connector in some workspaces and not in others, replace the switch with a choice of workspaces.
- If Google lets one client for personal use sign in several accounts, keep one client.
- If workspaces can be renamed, the rename must take their connectors along.

## Validation

- `tests/test_connectors.py` covers the listing, tools and calls of two workspaces and of a shared connector, sessions that name another workspace with and without a project, an approved workspace or a known one, taken names, two Google accounts, changing and dropping a client, and removing a workspace's connectors through its command.
- `cmd/workspace_test.go` checks that `istaryo workspace delete` and `istaryo wipe --all` sign connectors out before any data goes, and delete nothing when one stays.
- `imprint/ui/tests/connectors.spec.ts` covers sharing, the names suggested, and choosing or adding a Google account.
- Not verified: two real Google accounts.
