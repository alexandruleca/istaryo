---
title: ADR 0666 — A session announces the files it plans to change, and an overlap in one checkout is a warning
description: Announcements are kept on the device per real checkout for at most an hour; a later session that names the same file or folder is told who holds it, and nothing blocks an edit.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0210](0210-claims-are-leases-held-by-the-agent-session.md) (claims), [ADR 0216](0216-agents-choose-their-own-names.md) (names), [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md) (Live), [ADR 0240](0240-the-persons-comments-reach-a-working-agent-after-its-next-tool-call.md) (the hook after a tool call)

## Context

A claim keeps two agents off one Task, but two Tasks can need the same file.
A Dispatched session has a worktree of its own.
Interactive sessions often share one checkout, and there each finds the other's changes only when a test fails or a commit holds lines it did not write.

Istaryo knew nothing of it.
Its hook after a tool call is a short shell script that reads no payload, so that every call stays fast, and its hook before a tool call covers reading and searching only.
Neither tells which file a session changes.

## Decision

- **A session announces the files and folders it plans to change,** with `task_edit(action="editing", files=[…])`.
  The list is all it plans to change now: naming it again renews it, a file left out is released, and an empty list releases everything.
- **The scope is the real checkout on this device.** Each path is resolved, links included, to the top of the working tree it lies in.
  Two worktrees of one repository are two checkouts.
  Announcements are kept beside the device's agent sessions and never sync.
- **The same file, or a folder around or below it, is an overlap.**
  The later session is told in the reply who announced it first and for which Task, and Live shows it on both.
- **It is a warning.** No hook and no tool refuses, delays or asks anything because of it.
- **It ends** when the session releases it, lets the Task go or moves it out of In progress, when the session or its process ends, or an hour after it was last made.
- **Files that every session changes stay outside:** numbered records and migrations, the index of the decision records, lock files and generated folders.
  Their conflicts are routine and settled as the work lands.
- **A session of another workspace is not named.** The warning says that one holds the file, without its name or Task.

## Rejected alternatives

- **Taking the files from the edit hooks.** A new hook on every edit would start a Python process each time, or parse JSON in a shell script on three platforms, for clients that each name the file differently. It also comes with the first change, when the overlap has already happened.
- **Taking them from the transcripts Live reads.** They are read only while a page is open, and also show an edit only after it was made.
- **A lock that refuses the edit.** A session that ended badly, or forgot its list, would stop another one's work, and an agent can change a file through a shell, which no lock sees.
- **One list per repository.** Two worktrees change their own copies, so a warning between them would be wrong in the usual case.

## Consequences

- A session that announces nothing is not seen, so no warning does not mean that nobody else changes the file. The built-in Tasks skill asks for an announcement in a checkout that others may share.
- An overlap can last up to an hour after its session stopped working without releasing it, and up to the hour in a client that keeps one server for all conversations, where the end of one is not told.
- A path relative to the session's folder is taken from the folder the session started in, so work in another worktree needs absolute paths.

## Invalidation conditions

- If clients tell Istaryo which file an edit is about in a way a hook can read without starting a process, then announcements can be made from it.
- If the warnings are mostly ignored or wrong, then the list of files left outside, or the hour, has to change.

## Validation

- `tests/test_checkout_edits.py`, with real Git checkouts and worktrees: the warning with its holder and Task, a renewal that keeps its place, a file beside another, a second worktree, a path through a link, a release, the end of a session, a killed process, the hour, the files left outside, another workspace, and Live's two cards.
- `imprint/ui/tests/live.spec.ts`: the card and the List row.
- Not run: Windows and macOS, whose file names differ only in letter case.
