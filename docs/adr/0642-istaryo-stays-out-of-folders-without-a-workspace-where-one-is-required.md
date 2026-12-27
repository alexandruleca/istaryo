---
title: ADR 0642 — Istaryo stays out of folders without a workspace where one is required
description: With workspace.required, an agent session in a folder nobody assigned a workspace gets no Istaryo tools, and nothing of it is read, stored, learned or recorded.
---

- Status: Accepted
- Date: 2026-12-27
- Amends: [ADR 0072](0072-projects-name-their-workspace-and-each-device-approves-it.md) — a session nothing assigns can go without a workspace instead of using a default
- Related: [ADR 0638](0638-an-installation-can-be-bound-to-chosen-clients-and-one-claude-code-profile.md), [ADR 0639](0639-only-conversations-held-in-chosen-folders-are-learned.md), [ADR 0640](0640-a-locked-session-uses-only-its-own-workspace.md), [Use Istaryo only where you say](../workspaces.md#use-istaryo-only-where-you-say)

## Context

Setup connects Istaryo to a client once, for all its folders.
A session in a folder without a workspace uses a default: `workspace.unassigned`, else whichever workspace is active (ADR 0072).
Folders to learn from can be chosen (ADR 0639), but the agent's own notes, Tasks and Artifacts from any other folder still land in that default.
While a person had a project's workspace active, sessions elsewhere wrote into that project.
Even with a default of its own, each session was listed under Agents with its folder and calls.

A person who sets Istaryo up for one project expects it to be absent from the others.

## Decision

`workspace.required`, off by default and set by `istaryo isolate`, leaves Istaryo out of a session whose folder has no workspace.

- A folder has one when an approved project file or a single most specific root assigns it, or the session was started with `IMPRINT_WORKSPACE`. `workspace.unassigned` and the active workspace do not count.
- The MCP server offers such a session no tools, answers any call with the reason, and records neither the session nor the call.
- Hooks do nothing there, except that the one at the session's start tells the agent that Istaryo is off. The rules in the client's global file say the opposite, and it reads both.
- A conversation is learned only when a workspace claims every folder it was held in, chosen or not.
- The helper that brings a session what the person confirmed on their phone (ADR 0629) names no folder and is not checked: only a session Istaryo lists is given a ticket to ask with.
- The notice hook, which is a shell script, leaves no stamp outside a project file's folder.
- What cannot be read counts as required, and a folder that cannot be checked as one without a workspace.

The person's own commands and the dashboard keep using the active workspace.

## Rejected alternatives

- **A default workspace that refuses writes.** It would still be read, still be listed under Agents, and its tools would still take part of every session's context.
- **Connecting the client only in chosen folders.** Claude Code can register a server for one folder, but hooks and rules live in the profile, other clients have no equivalent, and subfolders with their own repository would each need it.
- **Asking in each new folder.** ADR 0072 does so in repositories. Someone who already said where Istaryo belongs should not be asked again elsewhere.

## Consequences

- A folder is turned on with `istaryo workspace use <name>` and a new session. A session already open there stays without Istaryo.
- Apps that name no folder, such as Claude Desktop's chats, have no Istaryo while this is on. Nor does a Cursor window whose shared server starts outside every project. `istaryo isolate --allow-unassigned-folders` keeps the default for them.
- The client still starts the server, which answers and does nothing.
- A session that moves from such a folder into an assigned one is not learned, but its hooks run there, so Live can show it.
- In a folder assigned by a root without a project file, Istaryo's notices come with its replies instead of through the hook.

## Invalidation conditions

- If a client can scope a server, its hooks and its rules to chosen folders, connect it there only.
- If a hook or a background step starts from something other than `hook_entry.main` or the server's start, it must check `workspace_policy.left_out` too.

## Validation

On 2026-12-27, `tests/test_workspace_required.py` on Windows and in a Linux container, with Python 3.12:

- Through the real MCP server over stdio, a session in an unassigned repository and one in a plain folder list no tools, and every file in the data folder is byte for byte the same afterwards. A session in an assigned folder has its tools and is recorded. (The first server of a new installation creates its empty databases, wherever it starts.)
- Every tool name answers with the reason, with or without a `workspace`.
- Each hook leaves the data folder unchanged and says nothing, except the one at the session's start.
- A conversation in a chosen folder without a workspace is not learned, nor is one that was partly held there.

Not verified: a live Cursor host, and the setting on the dashboard's Settings page.
