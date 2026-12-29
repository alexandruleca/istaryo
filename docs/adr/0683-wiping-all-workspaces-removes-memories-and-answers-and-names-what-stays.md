---
title: ADR 0683 — Wiping all workspaces removes memories and answers, and names what stays
description: istaryo wipe --all removes every store made of memories or of the person's answers to agents, keeps what the person made or set up outside a workspace, and lists both; a test makes each new database take a side.
---

- Status: Amended
- Date: 2026-12-29
- Amended by: [ADR 0704](0704-deleting-a-workspace-deletes-its-chats-and-a-wipe-keeps-them.md) — `wipe --all` also drops the pairings, approved folders, exclusions and settings of the workspaces it takes off the list, and wiping one workspace drops its proposals and project links
- Related: [ADR 0040](0040-documents-with-nothing-to-index.md), [ADR 0176](0176-deletions-reach-paired-devices-that-hold-the-memory.md), [ADR 0441](0441-notes-are-the-persons-documents-with-a-redacted-searchable-copy.md), [ADR 0609](0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md), [ADR 0631](0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md)

## Context

`istaryo wipe --all` said it would delete "ALL imprint data" and ended with "all imprint data deleted".
It deleted a list written by hand in `cmd/wipe.go`, and stores added since were not on it.
Among them was `person-decisions.sqlite3`, which holds what the person answered to agents ([ADR 0609](0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md)).
Others hold text of memories: Organize's proposals, lists of memories to copy to another workspace, and the download of a sync that did not finish.

Not every missing store is a leftover.
Chats, recordings, core memories, skills and reminders are the person's own, and pairings, settings and approved folders hold no memory.

## Decision

**Memories and answers go.**
`wipe --all` removes every store that holds memories of a workspace, was made from them or points at them, and the person's answers to agents.

**What the person made or set up outside a workspace stays.**
That covers chats, recordings, core memories, skills, personas, reminders, export bundles, settings, pairings, approved folders and purged sources, and the history of agents and jobs.
The record of deleted memories stays too: without it a paired device would send those memories again.

**Both are lists the command prints.**
`wipedStores` and `keptStores` in [`cmd/wipe.go`](../../cmd/wipe.go) are what it deletes, what it shows before it asks, and what [Wiping](../workspaces.md#wiping) explains.
A test reads the Python source for the names of databases and fails for one that is on neither list, or whose entry the page lacks.

**Wiping or deleting one workspace also forgets which chat exports it learned**, since that list would keep them from being learned again.

## Rejected alternatives

- **Deleting the whole data folder.** It would take settings, keys, pairings and downloaded models with it, which uninstalling does already.
- **Removing chats, recordings, core memories and reminders now.** Whoever ran `wipe --all` until now kept them, and nothing brings a recording back. That is the person's choice to make.
- **Only completing the list.** The next store would be missed the same way.

## Consequences

After `wipe --all`, no list of decisions, proposal or prepared copy refers to a memory that is gone.
Chats, and the shortened calls in the agents' history, can still quote a memory; the page says so.
Organize forgets which core memory records it already read for guidelines, so it may draft from them again; it proposes no guideline whose text it has already proposed.
A new database fails the test until its author decides.

## Invalidation conditions

- If the person wants chats, recordings, core memories or reminders to go with `wipe --all`, or a way to choose, then move them in the two lists and the page.
- If a store on the list of those that stay starts to hold whole memories, then decide about it again.

## Validation

- `go test ./cmd` on Linux with Go 1.27.5: every store on the first list is removed, with its SQLite side files and in folders, and every one on the second stays; each database the Python source names is on exactly one list; the page names every store.
- With `cmd/wipe.go` as it was, `person-decisions.sqlite3`, `organize.sqlite3`, `workspace-copies.sqlite3`, `desktop_exports_*.json` and the sync downloads stayed.
- Not run: the command against a real installation, and on Windows and macOS.
