---
title: ADR 0510 — On a Mac, Grok's own sandbox holds a Dispatched session alone
description: On Apple Silicon, a Dispatched Grok session runs in Grok's own sandbox under a profile Istaryo writes for the run, with the rest held from outside, because Seatbelt profiles cannot nest.
---

- Status: Amended
- Date: 2026-12-19
- Scope: Dispatched Grok sessions on Apple Silicon macOS. OpenCode, Linux, WSL and hosted sessions are unchanged.
- Amends:
  - [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) — its "Two sandboxes and a check of each action" and its sign-in shown read-only: on a Mac Grok runs in its own sandbox alone, and the run's home holds a copy of the sign-in
  - [ADR 0499](0499-seatbelt-confines-dispatched-clients-on-apple-silicon.md) — Grok inside Istaryo's Seatbelt profile: Grok no longer runs inside it
- Amended by: [ADR 0592](0592-a-dispatched-opencode-session-starts-only-once-istaryos-server-lists-its-tools-in-time.md) — its "Istaryo's tools and the sign-in": each connection has two pipes of its own
- Related: [ADR 0448](0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md) (Istaryo's sandbox), [ADR 0476](0476-istaryos-sandbox-trusts-nothing-a-client-left-behind.md) (what a run leaves behind), [ADR 0222](0222-only-clients-with-a-sandbox-or-a-check-of-each-action-are-dispatched.md) (no `--sandbox off`), [ADR 0488](0488-bound-macos-client-checks-with-process-groups.md) (Mac client checks)

## Context

T-51qaf asked for a real Dispatched session of each client on a Mac, which [ADR 0499](0499-seatbelt-confines-dispatched-clients-on-apple-silicon.md) left unverified.
OpenCode 2.5.1's ran on 2026-12-19 on Outland, an Apple Silicon Mac with macOS 26.7.3, inside Istaryo's Seatbelt profile.
That was run `2cd9b2929cd6` on the probe Task T-qfk3z.
It committed `0d07db6` on its Task branch, used Istaryo's tools through the named pipes, and moved its Task to Review.

Grok 1.0.116 did not start there.
On macOS Grok applies Seatbelt to its own process, and a Seatbelt profile cannot be applied inside another.
Under a profile of its own that it cannot apply, Grok refuses to start, which [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) relies on.

What Grok's profiles can say was probed on the same Mac with Grok's own `mcp list-tools`, whose servers start inside its sandbox:

- **Profiles.** A profile in `sandbox.toml` extends another; `minimal` grants nothing it does not list. `read_only` and `read_write` take folders and skip files. `restrict_network` only sets proxy variables on macOS.
- **Denials.** An exact path in `deny` holds everything below it. A glob holds only the entry it names, and `/**` after it holds what is below. `*` may match nothing, and neither `*` nor `?` matches `/`. `.` and `+` are taken as themselves.
- **Limits.** Seatbelt refuses to compile a profile with about 30 character classes after one folder, or about 160 globs in all ("too many levels of backtracking"), and Grok then does not start.
- **Grok itself.** The profile binds Grok and its MCP servers too. Grok reads its sign-in after the profile applies, and its base profile starts from `(deny default)` and grants no `appleevent-send`.
- **Ways out.** Any Unix socket the profile does not deny by path can be reached, in the home folder too. `open` and `launchctl submit` were refused.
- **Git.** Apple Git 2.54 finds refs through `$GIT_DIR/commondir` and ignores `GIT_COMMON_DIR`, and appends to a reflog it finds through a link.

The person was offered three ways and chose Grok's sandbox only.

## Decision

On Apple Silicon, a Dispatched Grok session runs inside Grok's own sandbox alone.
[`sandbox_macos.py`](../../imprint/sandbox_macos.py) stays outside it.
It checks the linked worktree as before, starts Istaryo's MCP server outside, and writes the run's `istaryo` profile, which the run's requirements already force.

**What the profile grants.** It extends `minimal`.
The session reads the system folders, the repository's git folder, the folders shown from the home folder and Grok's own.
It writes in its worktree, its temp folder, the repository's objects and the folder of its Task's ref.

**What it denies.**
- The launcher's own folder in the temp folder and Istaryo's data.
- `/private/tmp`, Docker's socket and the person's temp folder, where tmux, ssh-agent and other services listen.
- The worktree's `.git` link and its own git folder.
- Everything in the home folder off the way to what is granted, by its exact path as the session starts.
- In the folder of the Task's ref, everything there already but the ref, and every new name that does not begin with the ref's first 16 characters, which hold the Task's id. Only those 16 characters are spelled out in character classes, so the profile stays within Seatbelt's limit.

**Git.** The session's git works in a copy of the worktree's own git folder in the temp folder (`GIT_DIR`), whose `commondir` names the repository, so the worktree's links stay Istaryo's.
The Task's reflog is removed as the session starts, since the session could not write it and git would follow a link there.
When the session ends, however it ends, the launcher takes the copy's state back into the worktree's git folder, all but its links and `config.worktree`.
It also removes links, pipes, sockets and devices from the objects and the ref's folder, and the names beside the ref that start like it and were not there before.

**Istaryo's tools and the sign-in.** Istaryo's server reaches the session through the run's two named pipes, as before.
The launcher opens a pipe only when it is one it made.
The run's Grok home holds a copy of the sign-in, since Grok reads it inside its profile and a grant names no file.
It goes with the temp folder, and as before no session renews it.

**The check.** Before a session and in the availability check, Istaryo's probe runs inside Grok's sandbox, started by Grok as an MCP server of the run's home under the profile the launcher writes.
A profile Grok cannot apply, or a way out the probe finds, makes Grok unavailable and says why.

## Rejected alternatives

**Istaryo's sandbox only.** Grok would run with its own sandbox off inside Istaryo's Seatbelt profile.
Grok started that way on Outland and reached its model, and Istaryo's limits would stay Istaryo's.
It was recommended to the person, who chose otherwise: it lifts [ADR 0222](0222-only-clients-with-a-sandbox-or-a-check-of-each-action-are-dispatched.md)'s rule that no client runs with `--sandbox off`.

**Grok skipped on Macs.** Grok would stay unavailable there, with a follow-up for a runner of its own. The person chose to have Grok on Macs now.

**Ways the profile could not take.** Each was tried on Outland and dropped:
- A protected link for `.git` or `commondir`: Grok's denial also refuses reads through the link, and `read_only` inside `read_write` carves nothing out.
- `GIT_COMMON_DIR` with the worktree's git folder denied: refs then land in the worktree's own folder.
- Globs for every name beside the ref, or for the home folder: Seatbelt refused the profile.
- A pipe hard-linked from a denied folder: Seatbelt resolves it to the denied path and refuses it.
- A link to the person's sign-in: Grok could not read it.

## Consequences

Grok can be dispatched on a Mac, and Istaryo's limits there depend on Grok's enforcement of the profile Istaryo writes.
Known gaps against [ADR 0499](0499-seatbelt-confines-dispatched-clients-on-apple-silicon.md)'s profile, which refuses every Unix socket and the creation of links where git writes:

- **Sockets.** A socket outside the denied places stays reachable, such as one in a home folder entry made after the session started, or under `/private/var/run` other than Docker's.
- **Leftovers.** A process the session leaves running can still plant a link in the objects or the ref's folder after the session ends, since on a Mac the Dispatcher ends only the client's process group.
- **Same-stem names.** A name beside the ref that starts like it can exist until the session ends.
- **Shown files.** Files shown from the home folder, such as `~/.claude/CLAUDE.md`, cannot be granted; folders can.
- **The sign-in copy.** It lies in the run's temp folder (mode 0700) until the run ends; under Istaryo's profile the session could already read the person's.

Commits are unsigned when the person signs theirs, as under ADR 0499: the key is out of reach, and Deploy signs the merge.
git reports that it cannot write `packed-refs.lock` and goes on; the commit lands.

## Invalidation conditions

If Grok stops refusing to start under a profile it cannot apply, then Grok is unavailable on Macs until that refusal is back.
If Grok's profiles gain file grants, exceptions in `deny` or a denial of Unix sockets in general, then the sign-in copy, the stem and the home-folder denials give way to them.
If Seatbelt profiles can nest, then Grok returns to Istaryo's profile with its own inside, as on Linux.
If the probe finds a way out after a Grok update, the check makes Grok unavailable; record what changed in a new record.

## Validation

On Outland, on 2026-12-19, with macOS 26.7.3, Grok 1.0.116 and Apple Git 2.54.0, a probe ran through the production launcher and Grok's sandbox.
- **Refused:**
  - writes to the home folder, beside the worktree and in other runs' temp folders;
  - reads of `~/.ssh`, `~/.zshrc`, the person's Grok sign-in, Istaryo's data and another run's temp folder;
  - writes to the shared git config, hooks and logs, `main`, another Task's ref, new refs that do not start like the Task's, and the worktree's own git folder and `.git` link;
  - the launcher's folder, `/private/tmp` and the person's temp folder;
  - sockets in the home folder, `/private/tmp` and the person's temp folder, and Docker's;
  - `open` and `launchctl submit`.
- **Worked:** the Task's ref and its lock, the objects, a commit, including on a ref `git pack-refs` had packed, and HTTPS.

A real Dispatched session, run `5a008e05a424`, then worked the probe Task T-d685p in four minutes.
It committed `f8ce260` on its Task branch and called Istaryo's `search`, whose refusal of an unconverted collection it recorded.
Both writes outside were refused with "Operation not permitted".
It moved its Task to Review, and the Dispatcher pushed the branch.
No link was left in the shared folders, and `main` and the other Task's ref were unchanged.

`tests/test_seatbelt_grok.py` checks the profile against Grok's matching as seen here, and the git folder taken back, on every platform.
`tests/test_dispatch_grok.py` checks the check and the sign-in copy.
Not verified: Apple events, and a Grok update's enforcement. The CI Mac has no signed-in Grok, so no real Grok session runs there.
