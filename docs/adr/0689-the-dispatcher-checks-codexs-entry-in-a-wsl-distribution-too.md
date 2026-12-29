---
title: ADR 0689 — The Dispatcher checks Codex's entry in a WSL distribution too
description: In a WSL distribution the Dispatcher treats Codex as unavailable, and says to run istaryo wsl setup, while the imprint entry of its config.toml does not name IMPRINT_WORKSPACE and IMPRINT_DISPATCH_RUN in env_vars, because the launcher there makes Windows drop a run Codex did not hand on.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0550](0550-the-dispatcher-checks-codexs-istaryo-entry-for-the-sessions-run-and-not-groks.md) — where Codex's entry is checked: in a WSL distribution too
- Related: [ADR 0264](0264-cursors-imprint-entry-forwards-the-sessions-workspace-and-dispatcher-run.md) (Cursor's entry in a distribution), [ADR 0401](0401-coding-client-mcp-sessions-default-to-the-core-tool-profile.md) (setup writes Codex's `env_vars`), [ADR 0546](0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md) (Cursor's check), [clients](../dispatcher/clients.md)

## Context

ADR 0550 checks Codex's entry on this system and leaves a distribution's entry unchecked.
Whether that entry matters depends on what reaches the Windows server.

A Dispatched session in WSL starts through `wsl.exe`, whose environment carries the workspace and the run.
Codex starts the launcher `istaryo wsl setup` wrote with a short list of variables and the names in `env_vars`.
The launcher sets `WSLENV` and starts the Windows server.

Measured on 2026-12-29 with WSL 3.0.5, using stand-in names, a Windows program started from such a session, and the session started as the Dispatcher starts one:

| What Codex's stand-in handed the launcher | Launcher names the variables in `WSLENV` | What the Windows program had |
|---|---|---|
| neither variable | yes | neither |
| both variables | yes | both |
| neither variable | no | both |

So Windows gives the program the environment of the `wsl.exe` that started the session, and takes out each name in `WSLENV` that is not set on the Linux side.

The launcher has named `IMPRINT_DISPATCH_RUN` since 2026-11-30 (`86a1bbbe`), and setup has written Codex's `env_vars` since 2026-12-06 (`e951dfd2`).
The release between them, v0.68.0, wrote the launcher that names the run beside an entry that forwards nothing.
Only `istaryo wsl setup` writes either file again, so such a profile stays that way through updates.
A Dispatched Codex session there has a server that does not know its run.

## Decision

In a WSL distribution, as on this system, Codex is available to the Dispatcher only when the `imprint` entry of its `~/.codex/config.toml` names `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_RUN` in `env_vars`.
The reason in the client list names the distribution and the command that writes the entry and its launcher together: `istaryo wsl setup --distribution <name> --target codex`.

Cursor's entry in a distribution stays unchecked.
Setup has written its references since v0.67.0, before any launcher named the run.

## Rejected alternatives

- **Leave it unchecked, because the Windows server inherits the variables.** It inherits them only while the launcher does not name them; the measurement above shows them gone.
- **Read the launcher too, and refuse only the entry beside a launcher that names the run.** It would keep a profile from v0.67.0 or earlier available, where the variables arrive by inheritance. That is a second file to read and to interpret in each check, for profiles one command brings up to date.
- **Let the launcher name a variable only when it is set.** That repairs what the next setup writes, and the next setup already writes a correct entry.

## Consequences

- A distribution enrolled for Codex before v0.69.0 gets no Dispatched Codex sessions until the person runs `istaryo wsl setup` for it. The Board's strip shows why, and other clients take the work.
- That includes profiles from v0.67.0 and earlier, whose sessions did reach a server with their run.
- The check reads the file in the distribution's default Codex folder, as the check for a connection does.
- It adds two short `wsl.exe` calls to each check of Codex in a distribution.

## Invalidation conditions

- If WSL stops taking out a listed name that is unset, then the server has the run by inheritance and this check can go.
- If Codex passes stdio servers the session's whole environment, then the check here goes with the one of ADR 0550.

## Validation

- `test_in_a_distribution_the_codex_entry_must_forward_them_too` in `tests/test_dispatch_clients.py` covers an entry from before ADR 0401, one that names only the workspace, a current one and a missing one. It fails without the change.
- The table was measured on Windows 11 with Ubuntu 26.04, with a script in Codex's place and `cmd.exe` in the server's.
- Not run: a Dispatched Codex session in a distribution with an old entry.
