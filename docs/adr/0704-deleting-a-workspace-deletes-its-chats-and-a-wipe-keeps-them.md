---
title: ADR 0704 — Deleting a workspace deletes its chats, and a wipe keeps them
description: Deleting a workspace removes its chats, their files and everything else a later workspace of its name would find, and leaves it listed until all of it is gone; a wipe keeps every chat.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0683](0683-wiping-all-workspaces-removes-memories-and-answers-and-names-what-stays.md) — `wipe --all` also drops the pairings, approved folders, exclusions and settings of the workspaces it takes off the list, and wiping one workspace drops its proposals and project links
- Related: [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md), [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md), [ADR 0500](0500-one-workspaces-pairing-can-end-without-the-others.md), [ADR 0631](0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md), [deleting a workspace](../workspaces.md#deleting-a-workspace)

## Context

`istaryo workspace delete` removed a list of files, and what was added since was not on it.
The workspace's chats and the files attached to them stayed, so a workspace made later with the same name showed them again.
So did its sessions on the Agents page, Organize's proposals and its project links.
On Linux and macOS the dashboard could also go on showing the chats of a store that had been deleted, since it held it open.
For someone who keeps one workspace for each client, that shows one client's conversations in another's.

`istaryo wipe --all` takes every workspace but `default` off the list, and left their pairings, approved folders and exclusions in place.

The command asked nothing before it deleted, and it reported success when a file could not be removed or the list could not be written.

Asked when chats may go, the person answered: only when they delete the workspace.

## Decision

**A delete takes everything a later workspace of that name would find.**
That is its files, its chats with their attachments, its sessions on the Agents page with their rows in History, the messages sent to its agents, and its rows in the stores that all workspaces share.
What belongs to the device stays: recordings, reminders, core memories, skills, answers to agents, and the history of terminal agents, jobs and token use.

**A wipe keeps every chat, and says so.**
Wiping one workspace drops only what was made from its memories.
`wipe --all` also ends the pairings of the workspaces it takes off the list and drops their folders, exclusions and settings.
It says that a workspace made later with the same name shows the chats again, since they are still there.

**What goes is said before it goes.**
The command and the dialog give the number of chats and sessions, and ask for the workspace's name.
`--force` skips the question, as it does for `wipe`; without it, a command that has no terminal deletes nothing and fails.

**The name leaves the list last, and comes back when something stays.**
Every step before it fails the command, so an unfinished delete leaves the workspace listed and can be repeated.
On Windows a database that Istaryo has open is emptied at once, noted, and deleted when the dashboard next starts.

**Nothing is written again afterwards.**
Whatever begins a chat or a hosted session writes first and then looks whether the workspace is still listed.
The delete takes the name off the list first and then looks for files again.
So one of the two always sees the other.
A reply to a chat that is gone is not saved, and a connection to a deleted store is closed before it is used again.
A delete is refused while a hosted session runs in the workspace.

**Names are compared whole.**
Files are found by the exact name each store gives them, never by a pattern, so deleting `trial` cannot reach `trial-2`, and `default` is refused.

**Other devices lose nothing.**
A delete ends the pairings, and the other device keeps its copy.
The record of what was deleted in the workspace goes too: paired again under the same name, it would ask the other device to delete those memories.

## Rejected alternatives

- **Stopping the sessions that run in the workspace.** It would end an agent in the middle of its work, and the command line has no authenticated way to ask the dashboard for it. The person stops them where they see what they do.
- **Deleting the files of any workspace that is not on the list.** Those `wipe --all` keeps are exactly such files, and nothing tells them from the ones earlier releases left behind.
- **Marking a workspace as being deleted.** Every reader of the list would have to know the mark, and a crash would leave it there.
- **Deleting reminders and scheduled jobs too.** They are listed for the device and not for a workspace, and deleting one deletes it on every paired device.

## Consequences

A workspace's chats cannot be brought back once it is deleted.
Scripts that ran `istaryo workspace delete <name>` without a terminal need `--force`.
A delete needs the Python runtime and a Qdrant that answers, and wiping one workspace now fails too when Qdrant cannot delete its memories.
Chats left by an earlier release, or kept by `wipe --all`, go when a workspace of that name is made and deleted.
A database that Istaryo has open on Windows keeps its empty file until the dashboard restarts.
An agent's own folder inside a WSL distribution that is not running stays until it runs; what is kept to find it names no workspace and no conversation.
A new file named after a workspace, or a new table with a column for it, fails a test until a delete takes it or the test says why it stays.

## Invalidation conditions

- If chats begin to sync between paired devices, then decide again what a delete here does to the other device's.
- If the person wants a wipe to take chats, or a way to choose, then change both commands' texts, `keptStores` and the page with it.
- If a store that stays begins to be shown for one workspace, then a delete has to take its rows.

## Validation

Run on Linux with Python 3.13 and Go 1.27.5, on made-up data in temporary folders:

- `tests/test_workspace_removal.py`: a workspace made again shows no chat, file, proposal or project link of the deleted one, also through a connection that was open; workspaces with similar names keep everything; `default` and names that are paths are refused; a file that stays, or comes back as the name goes, leaves the workspace listed; an open store is emptied and deleted later; a reply still being written makes nothing again; no file named after the workspace and no row in a shared store is left but the histories it lists. Each of ten parts of the change was taken out once, and a test failed for it.
- `tests/test_hosted_sessions.py`, `tests/test_message_files.py` and `tests/test_voice.py`: hosted sessions, messages with files, and a conversation with Echo, against a stand-in for the client.
- `go test ./cmd`: what the command says, asks and does when a step fails, and that a wipe of one workspace keeps its chats.
- `imprint/ui/tests/workspaces.spec.ts` in Chromium: both dialogs' texts, and a delete refused while a session runs.
- The built command against a stand-in for Qdrant: before this change it showed two chats again in a workspace made after a delete, and left a dropped workspace's folder approved after `wipe --all`; with it neither was there.

Not run: Windows and macOS, where a refused deletion was only stood in for; a real Qdrant; two paired devices, for which only the ended pairing was checked.
