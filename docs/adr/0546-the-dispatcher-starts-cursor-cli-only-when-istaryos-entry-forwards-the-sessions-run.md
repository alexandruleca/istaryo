---
title: ADR 0546 — The Dispatcher starts Cursor CLI only when Istaryo's entry forwards the session's run
description: On this system the Dispatcher treats Cursor CLI as unavailable, and says to run istaryo connect cursor, while the Istaryo entry in Cursor's mcp.json does not forward IMPRINT_WORKSPACE and IMPRINT_DISPATCH_RUN to the server.
---

- Status: Amended
- Date: 2026-12-21
- Amended by:
  - [ADR 0550](0550-the-dispatcher-checks-codexs-istaryo-entry-for-the-sessions-run-and-not-groks.md) — which clients' entries are checked: Codex's too, and not Grok's
  - [ADR 0580](0580-cursor-cli-forwards-the-session-deadline-to-istaryos-server.md) — the native Cursor check requires the deadline too
- Related: [ADR 0264](0264-cursors-imprint-entry-forwards-the-sessions-workspace-and-dispatcher-run.md) (the forwarding this record checks), [ADR 0222](0222-only-clients-with-a-sandbox-or-a-check-of-each-action-are-dispatched.md) (when a client is available), [ADR 0269](0269-the-dispatcher-starts-cursor-cli-on-macos-where-its-sandbox-runs.md) (Cursor CLI on macOS), [ADR 0313](0313-a-mending-asks-for-one-of-five-repairs-and-imprint-performs-it-only-when-its-own-check-holds.md) (the gate of `mend_repair`)

## Context

A mending runs as a Dispatched session. Its Istaryo server knows which run it serves only from `IMPRINT_DISPATCH_RUN` in its own environment ([`imprint/dispatch/repairs.py`](../../imprint/dispatch/repairs.py), `mending_run`). Cursor CLI starts stdio MCP servers with a reduced environment. Since [ADR 0264](0264-cursors-imprint-entry-forwards-the-sessions-workspace-and-dispatcher-run.md), the Istaryo entry in `~/.cursor/mcp.json` forwards `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_RUN` through `${env:NAME}` references. An entry gets them only when setup writes it again.

Task T-ensf0 came from a mending on 2026-12-03: run `923f75f7c18c`, Cursor CLI 2026.12.02 on a Mac, mending T-tw2kq of another project. It asked twice for `comment_instructions` and was refused both times with `mend_repair is only for a running mending session`. Yet the session's shell had `IMPRINT_DISPATCH_RUN=923f75f7c18c` and `IMPRINT_WORKSPACE=default`, and the run was in the Dispatcher's store as an unfinished `mend` run. The run's log under `data/dispatch/` shows why:

- The server's first reply said *No workspace is assigned to this project*. That notice appears only when no `IMPRINT_WORKSPACE` pins the server ([`imprint/workspace_policy.py`](../../imprint/workspace_policy.py), `ask`). So the server had neither variable.
- At that time, the Istaryo entry in `~/.cursor/mcp.json` set `IMPRINT_DATA_DIR` and `PYTHONPATH` alone. Setup rewrote the file on 2026-12-13 and kept the earlier copy beside it as `mcp.json.imprint-<time>.bak`. The ADR 0264 forwarding was merged on 2026-11-30 but reached the device only with that rewrite.

The Dispatcher checked only that an `imprint` entry exists ([`imprint/dispatch/clients.py`](../../imprint/dispatch/clients.py), `connected`). So it started Cursor sessions whose server could not tell it served a run. For such a session:

- `mend_repair` and `mend_decide` refuse every request.
- The server has no workspace pin.
- The server cannot treat its Tasks as a Dispatched session's until the session takes a claim over ([ADR 0227](0227-dispatched-work-never-feeds-the-dispatcher-until-the-person-moves-it.md)). A mending never takes one.

## Decision

On this system, not in a WSL distribution, Cursor CLI is available to the Dispatcher only when the `imprint` entry of its user `mcp.json` forwards both `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_RUN`. Each must be a reference to the variable of the same name: `${env:NAME}`, as setup writes it, or `${NAME}`. Cursor expands both forms.

Otherwise the client list shows Cursor CLI as unavailable. The reason says that the entry does not forward the session's workspace and run, and asks the person to run `istaryo connect cursor`, which merges the two variables into the entry. The check reads the file each time the clients are checked, so a fixed entry counts at the next check.

## Rejected alternatives

- **The server reads the run from its parent's environment when its own has none.** Cursor CLI's process, which starts the server, has the whole session environment (on macOS `ps -E`, on Linux `/proc/<pid>/environ`). This would have saved the run of 2026-12-03. It was rejected for three reasons:
  - Every interactive session's server would read its client's environment as it starts, with code for each platform.
  - A variable exported in the person's shell would reach the server without the entry saying so.
  - ADR 0264 already states what reaches the server. An old entry needs `istaryo connect cursor` once.
- **The Dispatcher rewrites the entry itself.** Setup owns the person's client files ([`cmd/setup_cursor.go`](../../cmd/setup_cursor.go)). It merges the keys it owns and keeps a backup. A second writer in Python would copy that work, and it would change the person's configuration without their command.
- **Improve the refusal alone.** The session would still run without its run: every repair and decision is refused, and the Tasks it files are not held as a Dispatched session's. The refusal now explains itself too (see Consequences), but a mending that cannot act should not start.

## Consequences

- A device whose Cursor entry predates ADR 0264 gets no Cursor sessions until the person runs `istaryo connect cursor`. The Board's strip shows why. Meanwhile, work, reviews and mendings go to the other allowed clients. A role pinned to Cursor CLI falls back to the clients in turn ([ADR 0298](0298-each-dispatcher-role-may-pin-its-own-client.md)).
- A literal value, such as a fixed run id, does not count as forwarding, and neither does a reference to another variable: either would tell every session the same, wrong run.
- In a WSL distribution the entry is not checked. There the Windows server takes both variables from the `wsl.exe` that started the session (ADR 0264).
- `mend_repair` and `mend_decide` keep their refusal, `… is only for a running mending session`, and add which check failed:
  - the server's environment has no `IMPRINT_DISPATCH_RUN`, with the cause and `istaryo connect <client>`;
  - the run is not one of the Dispatcher runs on this device;
  - the run has another role;
  - the run has ended.
  A refused mending can then put the cause in its diagnosis.
- Codex and Grok depend on the same forwarding (Codex's `env_vars`; Grok's `${NAME}` references, [ADR 0446](0446-grok-is-a-client-of-its-own-and-acts-once-beside-claude-code-and-cursor.md)). This record does not check their entries; Task T-xbr4a does that.

## Invalidation conditions

- If Cursor CLI passes the session's whole environment to stdio MCP servers, then the forwarding is unnecessary (ADR 0264), and this check may go with it.
- If setup stops writing the two references for Cursor, for example because the Dispatcher tells a server its run by an argument or a file of its own, then this check must follow it. Otherwise Cursor CLI is never available.
- If Cursor CLI starts expanding references in a way that leaves the variable's name out of the entry, then the check must accept that form.

## Validation

On the person's Mac (Outland, macOS 26.7.3, arm64) with Cursor CLI 2026.12.02-8b70b6c, 2026-12-21:

- **Forwarding on macOS**, which ADR 0264 left unchecked. A stub MCP server that writes its environment to a file sat in a scratch home's `~/.cursor/mcp.json`, and `cursor-agent mcp list-tools` started it.
  - With `${env:…}` references and both variables set, the stub got `IMPRINT_WORKSPACE=probe-ws` and `IMPRINT_DISPATCH_RUN=probe-run`.
  - With both variables unset, it got the literal references, as on Linux.
- **The failure, reproduced.** The same stub with an entry like the one of 2026-12-03, without the two references, got neither variable, although the session had both set.
- **Evidence of the run.** The log of run `923f75f7c18c` and the copy of `~/.cursor/mcp.json` that setup kept on 2026-12-13, as described in Context.
- **Tests**, all failing on the base commit:
  - `tests/test_dispatch_clients.py`. Cursor CLI is unavailable, with the reason, for an entry without the two references, with only one, with a literal run id, or with a reference to another variable. It is available with either reference form. A distribution's entry needs neither.
  - `tests/test_dispatch_repairs.py`. The refusal names each failed check. A Cursor mending's run, expanded and passed through `session_env.drop_unexpanded`, reaches the repair's own check, which refuses unnumbered instructions and performs numbered ones.
  - `tests/test_dispatch_decisions.py`. `mend_decide` names each failed check.
- **Not run:** a Dispatcher-started Cursor mending calling `mend_repair` from start to finish, which needs a model run.
