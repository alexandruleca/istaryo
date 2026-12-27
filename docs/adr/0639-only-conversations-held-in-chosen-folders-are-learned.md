---
title: ADR 0639 — Only conversations held in chosen folders are learned
description: learn.folders lists the only folders whose conversations an installation learns; a conversation that was at any point outside them, or that records no folder, is left out by every learning step.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0034](0034-learn-from-client-stores-by-conversation-ownership.md) (which workspace learns a conversation), [ADR 0100](0100-explicit-workspace-inbox-for-unassigned-conversations.md) (conversations without a folder), [ADR 0638](0638-an-installation-can-be-bound-to-chosen-clients-and-one-claude-code-profile.md)

## Context

`istaryo learn` learns a conversation unless another workspace claims a folder it was held in.
So the first run in a fresh installation learns every conversation on the computer, including those of projects the person did not mean to add.
Privacy rules and purging work after the fact, or need every unwanted folder named beforehand.

## Decision

`learn.folders` lists the only folders whose conversations are learned, subfolders included; `none` learns nothing, and empty means every folder, as before.

- A conversation is learned when every folder it recorded lies inside a chosen one. One that records no folder is not, not even by an inbox workspace.
- The choice is an addition to ownership: a conversation in a chosen folder still goes only to the workspace that owns the folder.
- The check is in `workspace_policy.transcript_allowed`, which all learning already asks, the Stop hook before its first step.
- `istaryo learn --folders` lists the folders conversations were held in; `istaryo learn --choose` lets the person pick from that list.
- `istaryo isolate` sets `none`, so a bound installation learns nothing before a choice.
- An export of a desktop app names no folder. With a limit set, it is learned only when `clients.only` names that app.

## Rejected alternatives

- **A list of folders to leave out.**
  A new project would be learned until someone remembered to add it.
- **Learn a conversation in part, up to where it left the chosen folders.**
  Later answers draw on what was read outside them.
- **Use the approved workspace roots as the list.**
  A root decides who owns a folder and permits ingesting its files. Choosing to learn conversations is a smaller step, and a root is also needed for folders whose conversations stay out.

## Consequences

- A conversation that touched a folder outside the choice is missing from memory, even if most of it was inside.
- Conversations learned before the choice stay until the person forgets them.

## Invalidation conditions

- If clients record per message which folder it concerned, learning part of a conversation could be reconsidered.

## Validation

On 2026-12-27:

- `tests/test_client_scope.py`: conversations inside, outside, moving between and beside chosen folders; no folder recorded; `none`; ownership by another workspace; the Stop hook runs no step on a refused conversation; choosing from the list.
- In a Linux container, with the installed Stop hook run as Claude Code runs it: a conversation in a chosen folder reached every step, one outside was refused before the first; `learn --folders` and `--choose` ran through the CLI there and, on 2026-12-24, before this moved to the current code, on Windows 11 x64.

Not verified: learning with the embedding model in those runs, which had no network.
