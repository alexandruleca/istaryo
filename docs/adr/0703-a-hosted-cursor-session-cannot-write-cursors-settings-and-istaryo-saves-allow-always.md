---
title: ADR 0703 — A hosted Cursor session cannot write Cursor's settings, and Istaryo saves Allow always
description: A confined hosted Cursor session is granted only what Cursor writes while it runs, so everything else in ~/.cursor stays read-only whatever a program outside replaces; its settings go into a folder of the session's own, and Istaryo adds the entry the person approved with Allow always to Cursor's allowlist from outside.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: Linux and WSL, with Cursor CLI 2026.12.14. macOS runs the same code over Seatbelt and was not tried. Native Windows hosts no Cursor session.
- Amends:
  - [ADR 0322](0322-a-hosted-cursor-session-runs-inside-cursors-own-sandbox-helper.md) — what a confined session may write: no longer all of `~/.cursor` with a list of files held read-only
  - [ADR 0281](0281-a-hosted-sessions-requests-and-questions-wait-in-the-prompt-store-with-cursors-own-choices.md) — who saves Allow always in a confined session (Istaryo, not Cursor), and for which entries it is offered
- Related: [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md) (Istaryo writes nothing in `~/.cursor`; this entry is the exception), [ADR 0247](0247-the-dispatcher-starts-cursor-cli-with-its-own-settings-in-its-sandbox.md) (a Dispatched run's own `CURSOR_CONFIG_DIR`), [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md) (the session's own folder and how it is put away), [ADR 0547](0547-cursor-cli-is-available-only-where-a-command-in-its-sandbox-runs-and-writes.md) (versions whose helper runs no command), Task T-b0x1t

## Context

ADR 0322 let a confined session write all of `~/.cursor` and held seven names in it read-only.
Cursor's helper does that on Linux with a mount over each path, and a mount ends when a program outside puts another file or folder in that place.
Istaryo's own setup saves that way, by renaming a new file over the old one, and so do Cursor and most editors.

Measured in WSL on 2026-12-28 and 2026-12-29 with the helper of Cursor CLI 2026.12.14 and a throwaway home folder:

- With ADR 0322's policy a running session was refused each of the seven at first. Once each was replaced from outside, it wrote `mcp.json` and `imprint-wsl`, and a new file in `rules/`, `skills/`, `agents/` and `commands/`.
- What was not on the list, or did not exist, was open from the start: `cli-config.json`, which holds the allowlist of every Cursor session, a `hooks.json` the person did not have, and `imprint-prompt`, which Istaryo's hooks run.
- A path nobody grants stays refused, whoever replaces it.

So a command in a confined session could decide what the person's unconfined sessions run, without being asked.

What Cursor needs, measured with a real session:

- It writes `acp-sessions/` (its conversations) and `projects/` (a folder for each project: trust, terminals, a log and a socket).
- It opens no session when it cannot save `cli-config.json`: `session/new` failed with "EACCES: permission denied, open '….cursor/cli-config.json.….tmp'". It saves caches there.
- On Allow always it adds the entry to that file before it approves the call, and refuses the call when that fails.

The person chose, on 2026-12-29, that the settings folder is read-only for a session and that Istaryo saves the entry.

## Decision

**A session is granted what Cursor writes, and nothing else of `~/.cursor`.**
The policy names the project, Cursor's sign-in folder, `acp-sessions`, `projects`, `credential-locks` (where Cursor renews a sign-in that a company's token command gives, read from its code) and a folder of the session's own.
Everything else stays read-only without being listed, also a file that does not exist yet.
The helper adds `/tmp`, `/var/tmp` and `/dev/shm` by itself.
The list of ADR 0322 stays as a second layer for a project that is itself Cursor's folder; nothing else rests on it.

**Its settings are in a folder of its own.**
Istaryo makes `~/.imprint/tmp/<session id>` new for each start, links each entry of Cursor's settings folder into it, and names it in `CURSOR_CONFIG_DIR`.
Cursor reads the person's settings through the links, and what it saves replaces a link there.
The folder goes when the session ends, or with the next start after a crash.
The conversation is in the real `acp-sessions`, so the session can be reopened.

**Istaryo saves Allow always.**
When the person answers Allow always, the dashboard's process, which is not part of the session, adds the entries of the request's record to `permissions.allow` of the person's `cli-config.json` (`imprint/hosted/allowlist.py`).
That record was made when the request came in and is what the person was shown; nothing in the answer or in what the session says afterwards changes it.
Then Cursor is told `allow-always`, so it asks no more in this session either.
Allow once and Reject write nothing.

**The file is theirs.**
Only the list changes, and only by what is missing.
The new text goes to a file beside it, is flushed to disk and takes its place in one step, with its mode, and a link stays a link.
A file that somebody saved since it was read is read again.
A file that is missing, read-only, or not the JSON Cursor writes is refused and left as it is.
Two sessions that save at once wait for each other.
In a WSL distribution its own `python3` does this, so that owner, mode and links are what they are there.

**What cannot be saved is said.**
When saving fails, the call is allowed and the entry holds for this session; the conversation says that it was not saved, and why.

**Allow always is offered only for an entry that means what the request shows.**
It is not offered, as where Cursor names no entry, when one of the entries holds a pattern character (`*`, `?`, brackets, a backslash), names a shell, names a program the shown command does not run, or is not in the form Cursor gives a program.
It is never offered for a part of them.

**A start the sandbox refuses names the path.**
The message carries Cursor's own error and says what a confined session may write.

**Where a session runs without the sandbox** (for a Task, or where the helper does not work), Cursor uses the person's settings and saves Allow always itself, as before.

## Rejected alternatives

- **Hold more files read-only.** The mount ends at the next replacement, and a file that does not exist cannot be mounted over.
- **Grant nothing and let Cursor's saves fail.** It opens no session then.
- **Copy the settings.** `cli-config.json` also holds the account's name and address. A link leaves them where they are and shows the file as it is now.
- **Let Cursor save Allow always in the person's file.** Then whatever runs in the session can write it too.
- **Istaryo's own sandbox for Cursor**, as for Grok and OpenCode. It would replace the helper altogether, and it stays possible.
- **Grant only this project's folder in `projects`.** Cursor derives two names for it, one of them shortened with a hash in a way that differs between 2026.12.14 and 2026.12.23. A wrong guess would stop sessions from starting.
- **Tell Cursor `allow-once` after saving.** The same command would ask again in the same session.

## Consequences

- A confined session cannot change what other sessions run through `~/.cursor`, now or after setup, an update or Cursor itself saved a file there.
- A session can still widen the allowlist in its own folder. That lasts as long as the session, inside the sandbox.
- Settings Cursor changes during a session, such as its caches, are not kept.
- **Where `XDG_CONFIG_HOME` is set for a native Linux runtime, this does not hold for the allowlist.** Cursor then keeps `cli-config.json` in its sign-in folder, which it must write. The file is only mounted read-only there, and the session's notice says that it could change the allowlist.
- `projects/` holds each project's trust mark and approvals of MCP servers, and a session can write those of other projects. An approval starts only a server that the person's or that project's own `mcp.json` names.
- **The project's own `.cursor`, `.claude` and git hooks** are held read-only by the helper itself, with the same kind of mount. Measured: when `.cursor` or `.claude` in the project was replaced from outside, the session could write there. The project has to be writable, so no grant closes that.
- No lock is common to Istaryo and Cursor. What Cursor saves in the instant between Istaryo's last look and the rename is lost.
- Fewer requests offer Allow always, for example an edit of `[slug]/page.tsx`.
- In a distribution without `python3` the entry holds for the session only, and the conversation says so.
- The check now makes the folders first: the helper confines nothing while a folder it should grant is missing.

## Invalidation conditions

- If a confined session starts to fail with a path in `~/.cursor`, then Cursor writes something new: it is granted only after checking that it steers no other session.
- If Cursor stops reading `CURSOR_CONFIG_DIR`, then sessions do not start, and where its settings go is decided again.
- If Cursor names or matches allowlist entries differently, then the forms Istaryo accepts change with it.
- If Cursor's sandbox works in ACP mode by itself, then this record is reviewed together with ADR 0322.

## Validation

- `tests/test_hosted_confine.py`: a running session tries to write each steering file, a missing one, and new files in each folder, before and after each file and folder is replaced from outside. It runs against a stand-in helper that grants exactly the policy with Landlock, and against the real helper where one is installed. With `~/.cursor` granted again both fail; without the missing files in the test, the real helper refused everything at the start and wrote every one of them after the replacement.
- The same file: the session's own folder over a start, an end, a reopening and a failed removal; Allow always, Allow once and Reject; a request the session renames meanwhile; a file that cannot be saved; a refused start.
- `tests/test_hosted_allowlist.py`: what is kept, refused and retried when saving, twelve writers at once, and the same code given to another Python as in a distribution. `tests/test_permission_prompts.py`: the entries that are not offered.
- A real hosted session through Istaryo's own code in WSL on 2026-12-29, with the person's own sign-in and a throwaway home folder: it started confined in 4.4 s, edited its project, and ran `touch` without asking, whose entry Istaryo had saved before. `date` was asked about as `Shell(date)`. The folder of its own was there meanwhile. After the server was ended during that request, the next start put the folder away and reopened the conversation in 3.5 s, and Cursor still said it was signed in.
- Not tried: the answer Allow always given to the real Cursor inside the sandbox; the renewal of a sign-in during a session; a Windows runtime that saves into a distribution; macOS; Cursor CLI 2026.12.23 confined, whose helper runs no command in WSL.
