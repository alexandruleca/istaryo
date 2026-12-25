---
title: ADR 0547 — Cursor CLI is available only where a command in its sandbox runs and writes
description: On Linux and in WSL the Dispatcher's check of Cursor CLI's sandbox runs a real command through its helper after the helper's preflight passes, and Cursor CLI is unavailable, with the helper's message, where that command does not run or cannot write to /dev/null and its folder.
---

- Status: Accepted
- Date: 2026-12-21
- Amends: [ADR 0247](0247-the-dispatcher-starts-cursor-cli-with-its-own-settings-in-its-sandbox.md) — its "Sandbox": on Linux and in WSL a passed preflight is followed by a command that must run and write
- Related: [ADR 0269](0269-the-dispatcher-starts-cursor-cli-on-macos-where-its-sandbox-runs.md) (the macOS probe, unchanged), [ADR 0322](0322-a-hosted-cursor-session-runs-inside-cursors-own-sandbox-helper.md) (the hosted check, which already runs a command), [ADR 0546](0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md) (Cursor CLI's other availability check), [clients](../dispatcher/clients.md)

## Context

[ADR 0247](0247-the-dispatcher-starts-cursor-cli-with-its-own-settings-in-its-sandbox.md) made Cursor CLI available where its own sandbox check passes: `cursorsandbox --policy <file> --preflight-only -- /bin/true`, beside the binary, exits 0 where it can confine a command and 2 where it cannot. The Dispatcher's probe (`CURSOR_PROBE` in [`imprint/dispatch/runners.py`](../../imprint/dispatch/runners.py)) read that exit code alone.

Cursor CLI 2026.12.15-99da7c2 passes that preflight in places where no command in its sandbox runs or writes:

- **The Windows PC's WSL** (Ubuntu-26.04, kernel 6.18.58.1-microsoft-standard-WSL2), Task T-42fwf. The preflight exits 0. The same helper running a command exits 1 with `Error: Failed to restrict the command's calls: Failed to apply seccomp: Failed to start the .git broker: Resource busy (os error 16)`. Every process there, PID 1 included, already has a seccomp filter (`Seccomp: 2`, `Seccomp_filters: 1` in `/proc/1/status`); the cause in the kernel was not confirmed. Versions 2026.12.10-bbb5732 and 2026.12.14-b001b4d run the same command. From 2026-12-16 to 2026-12-19, 16 Dispatched Cursor runs there ran no sandboxed command. Four reviews moved Tasks to Done without running their tests (runs listed on T-42fwf).
- **The Linux server** (Ubuntu 24.04, kernel 6.8.0-155), Task T-17asb. The sandbox starts, but every write in it fails with errno 14, `Bad address`: `/dev/null`, the worktree, the run's temp folder and the git folder. A session there could not commit and stopped to ask the person.

In both places the Board's strip kept Cursor CLI allowed, and the Dispatcher kept starting it.

The hosted check (`CHECK` in [`imprint/hosted/confine.py`](../../imprint/hosted/confine.py), [ADR 0322](0322-a-hosted-cursor-session-runs-inside-cursors-own-sandbox-helper.md)) already runs a command under the helper after the preflight. When that command does not run it exits 6, so a hosted session in the Windows PC's WSL already starts unconfined, with the reason.

## Decision

On Linux, WSL distributions included, the Dispatcher's check of Cursor CLI's sandbox has two steps, both run where the client runs:

1. The helper's `--preflight-only`, as before. Its exit 2 still means no Landlock, and a missing helper still has its own reason.
2. Once the preflight passes, a real command through the helper. The probe makes a fresh folder (`mktemp -d /tmp/istaryo-cursor-probe.XXXXXXXX`), names it as the policy's `cwd`, starts the helper in it, and runs `/bin/sh -c ': >/dev/null && : >"$dir/probe"'`. The command counts only when the helper exits 0 and the file exists. The folder is removed afterwards.

When the command does not run or does not write, Cursor CLI is unavailable. The reason says that its sandbox passed its own check but a test command in it did not run or could not write, followed by the helper's message. When no folder can be made, the reason says the sandbox could not be checked. As for every unavailable client, the Board's strip, `istaryo tasks dispatch status` and `GET /api/tasks/dispatch` show the reason with the client's version, and the Dispatcher gives the work to another allowed client.

On macOS the preflight alone still decides ([ADR 0269](0269-the-dispatcher-starts-cursor-cli-on-macos-where-its-sandbox-runs.md)).

## Rejected alternatives

- **Pinning Cursor CLI to a version whose sandbox works** (`dispatch.cursor.command` set to 2026.12.14's binary, the stopgap on T-42fwf). Cursor updates itself, and a pin holds one device only. The check has to see what the installed version does.
- **Keeping Cursor CLI off the Dispatcher's roles on the Windows PC** until Cursor fixes its helper. That is the person's stopgap for one device. It does nothing for the Linux server or for the next device where this happens.
- **Testing a write in the real worktree and the run's temp folder** before each launch, as T-17asb asked. The check runs hourly and before each launch without a worktree (`clients.launch_problem`). A write to `/dev/null` and in the probe's own folder already catches both failures seen, because both stop every command or every write. Whether the launch check should get the run's worktree is left on T-17asb.
- **Changing the macOS probe the same way.** No Mac was at hand to see what Seatbelt's helper does with the command, and Cursor's own start already fails closed there (ADR 0269).

## Consequences

- Where Cursor CLI 2026.12.15 runs no command, as in the Windows PC's WSL, or writes nothing, as on the Linux server, it is shown as unavailable and no longer gets work, reviews or mendings until a version whose sandbox works is installed. The check runs again at most hourly and before every launch, so a fixed version counts at the next check.
- Each check runs the helper twice instead of once and leaves no folder behind. The helper creates empty `.claude` and `.cursor` folders in its `cwd`, which go with the probe's folder.
- The probe's folder lies in `/tmp`, whatever `TMPDIR` says, so its path needs no escaping in the policy's JSON. The sandbox lets a command write in `/tmp` anyway (ADR 0247).
- A helper that exits 0 without running the command counts as a failure, because the file is missing.

## Invalidation conditions

- If Cursor's helper comes to fail its preflight wherever its commands cannot run, the second step can go.
- If a Cursor version runs commands but refuses writes only in the project or the run's temp folder, while `/tmp` stays writable, then the probe does not see it: test the real worktree before launch (T-17asb).
- If the probe is tried on a Mac and its command runs there, extend the second step to macOS.
- If the helper stops accepting a policy on stdin or starts refusing a `cwd` under `/tmp`, the probe fails everywhere, and it must follow the helper's new form.

## Validation

- **The Windows PC's WSL**, 2026-12-21: `runners.CURSOR.problem` with the new probe against the installed versions. 2026.12.10-bbb5732 and 2026.12.14-b001b4d: None (available). 2026.12.15-99da7c2: unavailable, with the `.git` broker's `Resource busy (os error 16)` message. No probe folder was left in `/tmp`. The hosted check (`confine.check`) with 2026.12.15 there already gave "Cursor's sandbox did not run its test command" with the same message, and with 2026.12.14 confined.
- **The Linux server**, 2026-12-21, the probe script run over ssh against its installed versions: 2026.12.02-5c6ebdc exits 0; 2026.12.15-99da7c2 exits 5 with `sh: 1: cannot create /dev/null: Bad address`. No probe folder was left.
- **Tests:**
  - `tests/test_dispatch_clients.py`, `CursorProbeTests`, run against fake helpers. One passes its preflight, then exits 1 with the EBUSY message. One runs the command where `/dev/null` cannot be written. One exits 0 without running it. All three make Cursor CLI unavailable, the first two with the helper's message. A helper that runs the command and writes leaves it available. That helper's log shows the policy's `cwd` is a fresh folder each time, the folder the command started in, and gone afterwards. On macOS a helper whose commands fail still passes. The tests of the failing helpers and of the one that writes fail on the previous probe.
  - `tests/test_dispatch_clients.py`, `CursorDetectionTests`: a faked probe that reports a command that did not run shows Cursor CLI as unavailable, with its version and the message, in `status.status`, which both the CLI and `GET /api/tasks/dispatch` return. The Task goes to Claude Code although Cursor CLI had the next turn. It fails on the previous reading of the probe's exit codes.
  - `tests/test_hosted_confine.py`: a fake helper that passes its preflight and exits 1 with the EBUSY message leaves the hosted check unconfined with "Cursor's sandbox did not run its test command" and the message. A hosted session started there runs outside the helper and says why.
- **Not run:** `istaryo tasks dispatch status` through the installed runtime on the Windows PC, which needs this change released there (left for the person on T-42fwf). Nothing was run on macOS.
