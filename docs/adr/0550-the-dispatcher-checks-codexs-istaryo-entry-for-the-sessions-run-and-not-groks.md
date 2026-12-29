---
title: ADR 0550 — The Dispatcher checks Codex's Istaryo entry for the session's run, and not Grok's
description: On this system the Dispatcher treats Codex as unavailable, and says to run istaryo connect codex, while the imprint entry of its config.toml does not name IMPRINT_WORKSPACE and IMPRINT_DISPATCH_RUN in env_vars; Grok's entry is not checked, because a Dispatched Grok session's server never comes from it.
---

- Status: Amended
- Date: 2026-12-21
- Amends: [ADR 0546](0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md) — which clients' entries are checked: Codex's too, and not Grok's, which its Consequences named as depending on the same forwarding
- Amended by: [ADR 0684](0684-the-dispatcher-checks-codexs-entry-in-a-wsl-distribution-too.md) — where Codex's entry is checked: in a WSL distribution too
- Related: [ADR 0401](0401-coding-client-mcp-sessions-default-to-the-core-tool-profile.md) (setup writes Codex's `env_vars`), [ADR 0446](0446-grok-is-a-client-of-its-own-and-acts-once-beside-claude-code-and-cursor.md) (Grok's entry), [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) (a Dispatched Grok session's own home and server), [ADR 0264](0264-cursors-imprint-entry-forwards-the-sessions-workspace-and-dispatcher-run.md) (Cursor's forwarding), [clients](../dispatcher/clients.md)

## Context

[ADR 0546](0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md) makes Cursor CLI unavailable while Istaryo's entry in its `mcp.json` does not forward `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_RUN`: a mending's server without its run had every `mend_repair` refused.
Its Consequences said that Codex and Grok depend on the same forwarding, and left their entries to Task T-xbr4a.
The Dispatcher checked only that each has an `imprint` entry ([`imprint/dispatch/clients.py`](../../imprint/dispatch/clients.py), `connected`).

**Codex.**

- Codex starts a stdio MCP server with a short list of variables, on Unix `HOME`, `LOGNAME`, `PATH`, `SHELL`, `USER`, `__CF_USER_TEXT_ENCODING`, `LANG`, `LC_ALL`, `TERM`, `TMPDIR` and `TZ`, adds the variables the entry names in `env_vars`, and then sets the entry's `env` values as they are written.
  This is `DEFAULT_ENV_VARS` and `create_env_for_mcp_server` in `codex-rs/rmcp-client/src/utils.rs` of [openai/codex](https://github.com/openai/codex), read on 2026-12-21.
  Codex's configuration reference gives an `env_vars` item as a name or as `{ name = …, source = "local" | "remote" }`; a name is local, and a remote source serves only an executor's remote stdio server.
- A Dispatched Codex session reads the person's own `config.toml`, in `CODEX_HOME` or `~/.codex`: its runner adds `-c` settings for the sandbox alone ([`imprint/dispatch/runners.py`](../../imprint/dispatch/runners.py), `Codex.argv`).
- Since [ADR 0401](0401-coding-client-mcp-sessions-default-to-the-core-tool-profile.md) (2026-12-06), setup writes `env_vars = ["IMPRINT_WORKSPACE", "IMPRINT_DISPATCH_RUN", "IMPRINT_DISPATCH_DEADLINE"]` into the entry ([`cmd/setup_codex.go`](../../cmd/setup_codex.go)).
  ADR 0401 already noted that an entry from before needs `istaryo connect codex` again.
  Until then a Dispatched Codex session's server has neither its workspace nor its run: the failure ADR 0546 found in Cursor's run.

**Grok.**

- Setup has written `${IMPRINT_WORKSPACE}` and `${IMPRINT_DISPATCH_RUN}` in the entry's `env` since it first connected Grok ([ADR 0446](0446-grok-is-a-client-of-its-own-and-acts-once-beside-claude-code-and-cursor.md), commit `16d34637`, 2026-12-16), so no entry setup wrote lacks them.
- A Dispatched Grok session does not start Istaryo's server from the person's entry.
  The run's own Grok home has a `requirements.toml` whose one `imprint` entry is the run's pipe to Istaryo's server ([`imprint/dispatch/grok.py`](../../imprint/dispatch/grok.py), `files`; [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md)).
  Istaryo's sandbox launcher starts that server outside the sandbox ([`imprint/sandbox.py`](../../imprint/sandbox.py), `server_command`; on a Mac `GROK_BROKER` in [`imprint/sandbox_macos.py`](../../imprint/sandbox_macos.py)), with the run's environment, which holds both variables ([`imprint/dispatch/dispatched.py`](../../imprint/dispatch/dispatched.py), `_env`).
  In a WSL distribution the entry only names the launcher that starts the server there.

## Decision

On this system, not in a WSL distribution, Codex is available to the Dispatcher only when the `imprint` entry of its `config.toml` names both `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_RUN` in `env_vars`.
Each may be a name, as setup writes it, or a table whose `source` is `local` or not given.
The file is the one Codex reads, in `CODEX_HOME` when that is set.

Otherwise the client list shows Codex as unavailable.
The reason says that the entry in Codex's `config.toml` does not forward the session's workspace and run, and asks the person to run `istaryo connect codex`, which adds the names and keeps the ones the person listed.

Grok's entry is not checked.
Cursor CLI's check stays as ADR 0546 has it.

## Rejected alternatives

- **Check Grok's entry like Cursor's**, as ADR 0546 and Task T-xbr4a's criteria proposed.
  Grok would be unavailable for an entry no Dispatched session uses, with a reason that is not true: the session's server knows its run either way.
  And since setup always wrote the references, only an entry written by hand would be caught.
- **Accept references in Codex's `env`**, as Cursor's entry forwards them.
  Codex sets `env` values as written, so the server would get the text `${IMPRINT_DISPATCH_RUN}`, which [`imprint/session_env.py`](../../imprint/session_env.py) treats as unset.
- **Pass the names on Codex's command line**, as `-c mcp_servers.imprint.env_vars=[…]` in each Dispatched run.
  The run would forward its variables whatever the entry says.
  It was set aside for the reason ADR 0546 rejected a second writer: setup alone says what reaches the server, and a stale entry needs `istaryo connect codex` once, which also gives the person's interactive sessions their workspace pin.

## Consequences

- A device whose Codex entry predates ADR 0401 gets no Codex sessions until the person runs `istaryo connect codex`, and the Board's strip shows why.
  Meanwhile work, reviews and mendings go to the other allowed clients, as for Cursor CLI under ADR 0546.
- A name in `env` with a value, such as a fixed run id or a reference, does not count, and neither does an item with a remote source.
- Grok stays available with any `imprint` entry, as before.
  An interactive Grok session whose entry was written by hand without the references still has no workspace pin; `istaryo connect grok` writes them, and the Dispatcher does not ask for it.
- In a WSL distribution no entry is checked, Codex's included.
  A Linux Codex there starts the distribution's launcher with the same short list of variables, so an entry `istaryo wsl setup` wrote before ADR 0401 has the same gap; checking it is left to Task T-e2qxq.
- `tests/test_dispatch_clients.py` writes, for Codex, the entry setup writes.

## Invalidation conditions

- If Codex passes stdio MCP servers the session's whole environment, or expands references in `env`, then the check must accept that, or go.
- If setup stops writing `env_vars` for Codex, for example because the Dispatcher tells a server its run another way, then this check must follow it; otherwise Codex is never available.
- If a Dispatched Grok session starts Istaryo's server from the person's entry, for example because the run's requirements stop naming it, then Grok's entry must be checked like Cursor's.

## Validation

On the person's Mac (macOS 26.7.3, arm64), 2026-12-21:

- `tests/test_dispatch_clients.py`, failing on the base commit and passing with the change:
  - Codex is unavailable, with the reason, for an entry without `env_vars`, with only the workspace, with only the run, with an empty list, with references in `env`, with a fixed run in `env`, and with remote sources.
  - It is available with the names as setup writes them, as tables, and beside names of the person's own.
  - The entry is read where `CODEX_HOME` points.
  - A Grok entry without the references leaves Grok's check as it was.
- `tests/test_dispatch_clients.py` and `tests/test_dispatch_reviews.py` pass in full.
- **Not run:** a Dispatched Codex session with a stale entry, start to finish: Codex is not installed on this Mac, and that needs a model run.
  How Codex builds a server's environment was read from its source, not observed.
