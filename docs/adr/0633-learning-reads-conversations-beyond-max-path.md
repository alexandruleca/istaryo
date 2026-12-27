---
title: ADR 0633 — Learning reads conversations beyond MAX_PATH
description: On Windows, learn lists, opens and checks conversations and the memory files beside them through the \\?\ spelling ADR 0147 gave the scan, records their usual path, and names each conversation it still could not open.
---

- Status: Accepted
- Date: 2026-12-27
- Amends: [ADR 0147](0147-the-scan-reads-paths-beyond-max-path-through-extended-length-spellings.md) — learning reads long paths too, which that record left out
- Related: [ADR 0034](0034-learn-from-client-stores-by-conversation-ownership.md)

## Context

Claude Code keeps a conversation in a folder named after the whole directory its session ran in.
The Claude desktop app runs a session opened without a folder in one of its own, several levels deep under `%LOCALAPPDATA%\Claude-Data`.
On the reporter's laptop that made a directory of 188 characters and, with the profile folder in front and the file name behind, a conversation path of 271.
Win32 file calls stop at 260 unless the machine turns on `LongPathsEnabled`.

`learn` found that conversation in its folder, could not open it, and went on without a word.
ADR 0147 had left `learn` on usual spellings and said to change that if conversations hit the limit.

## Decision

**On Windows, learning reads conversations through the spelling ADR 0147 gave the scan.**

- `transcripts`, `cli_conversations`, `cli_extract` and `cli_summarize` open and check a file through `long_paths.os_path`.
- `long_paths.glob` lists a client's store. It globs from the extended-length spelling of the store and returns usual paths, because the project folder can itself be too long to list, and `Path.glob` passes over such a folder silently.
- Everything compared, shown or stored keeps the usual path, as in ADR 0147.

**`learn` names each conversation it found but could not open**, with the reason, at the end of the run. The exit code stays as it was, since a session can be deleted while `learn` runs.

## Rejected alternatives

- **Turning on `LongPathsEnabled`.** It needs an administrator and covers one machine, as ADR 0147 says.
- **Only naming what was skipped.** The person cannot shorten a path that the client chose.
- **Globbing from the usual spelling and prefixing only the opens.** It finds the reported conversation, but not one whose project folder is over the limit too.

## Consequences

- Conversations of sessions the desktop app ran in its own folder can be learned.
- The dashboard's live view of running sessions still opens transcripts by their usual spelling, so it shows less for a session this deep.

## Invalidation conditions

- Those of ADR 0147.
- If the live view needs these sessions, route `live_transcripts`, `live_stores`, `agents_live` and `agent_conversation` through `os_path` as well.

## Validation

- `tests/test_long_paths.py` writes a conversation whose project folder alone is beyond 260 characters. It is found, learned under its usual path, and read by extraction and the recap; the memory file beside it is learned; and a conversation that cannot be opened is named. On Windows with `LongPathsEnabled` off, these four tests fail without the change (2026-12-24, Python 3.12).
- On that laptop, read only: the 271-character conversation is listed and its records are read.

Not verified: a store read through `\\wsl.localhost`.
