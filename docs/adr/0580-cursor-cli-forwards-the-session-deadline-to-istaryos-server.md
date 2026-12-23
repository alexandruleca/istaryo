---
title: ADR 0580 — Cursor CLI forwards the session deadline to Istaryo's server
description: Native and WSL Cursor entries forward the deadline so the server can stop an overdue run without the dashboard, and the Dispatcher checks native entries for it.
---

- Status: Accepted
- Date: 2026-12-23
- Amends:
  - [ADR 0264](0264-cursors-imprint-entry-forwards-the-sessions-workspace-and-dispatcher-run.md) — Cursor's entries forward the deadline alongside the workspace and run
  - [ADR 0546](0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md) — the native Cursor check requires the deadline too
- Related: [ADR 0376](0376-dispatch-limits-hold-without-a-live-watcher-and-renamed-tasks-keep-their-run.md) (claim renewal and stop), [ADR 0550](0550-the-dispatcher-checks-codexs-istaryo-entry-for-the-sessions-run-and-not-groks.md) (Codex eligibility), [Dispatcher clients](../dispatcher/clients.md)

## Context

The Dispatcher sets `IMPRINT_DISPATCH_DEADLINE` when it starts a client ([`_env`](../../imprint/dispatch/dispatched.py)).
The server checks that time when it renews claims, even if the watcher and dashboard have gone away.
Cursor CLI gives a stdio server a reduced environment.
Before T-vyn88, the entries forwarded only the workspace and run.
The Windows Dispatcher also omitted the deadline from `WSLENV` on the way into Linux, and the profile launcher omitted it on the way back.

## Decision

[Cursor setup](../../cmd/setup_cursor.go) writes `"IMPRINT_DISPATCH_DEADLINE": "${env:IMPRINT_DISPATCH_DEADLINE}"` into the native and WSL entries.
The [Dispatcher](../../imprint/dispatch/wsl.py) and [launcher](../../cmd/wsl.go) name it in `WSLENV` in both directions.
At startup the [server](../../imprint/session_env.py) removes empty values and whole references that Cursor left unexpanded, just as it does for the workspace and run.

On the system running Istaryo, the [Dispatcher](../../imprint/dispatch/clients.py) requires Cursor's entry to reference each of the three variables by its own name, in either `${env:NAME}` or `${NAME}` form.
A fixed timestamp would apply to every run and fails the check.
The WSL exception in ADR 0546 remains in force because the Windows server can inherit the environment of the `wsl.exe` that started the session.

## Rejected alternatives

- Accept an older native Cursor entry until the next setup.
  Even an entry with both earlier references would let a server continue renewing an overdue claim if its watcher disappeared.
- Require the deadline for Codex too by extending the shared check.
  Codex setup already writes the deadline, and ADR 0550 accepts custom entries listing just the workspace and run.
  This change keeps that eligibility rule separate from the list of variables the server cleans up.

## Consequences

- Run `istaryo connect cursor` once for an existing native profile.
  Until then the Dispatcher skips Cursor CLI and the client list names the command.
- For a Cursor CLI profile registered from Windows, rerun `istaryo wsl setup --distribution <name> --target cursor` to update both the entry and the launcher.
  The Dispatcher checks that a distribution has an entry but gives no warning about an old one.
- The next renewal after expiry skips the claim and requests a stop for the run.
  An interactive session with no deadline continues to renew.

## Invalidation conditions

If Cursor CLI starts passing the whole session environment to stdio servers, remove the redundant references and the corresponding native eligibility check.
If Windows stops supplying the starting process's environment to the bridge, check the distribution's entry and launcher before dispatching there.

## Validation

These checks used disposable profiles on Ubuntu 26.04 in WSL (Linux x64).

- Go setup tests upgraded both entries and a managed launcher, kept unrelated settings and produced identical files on a second setup.
- Cursor CLI 2026.12.15-99da7c2 ran `mcp list-tools imprint` against a stub through both generated entries.
  An unlisted control variable disappeared, the deadline arrived unchanged, and an unset deadline arrived as its literal reference.
  The WSL profile ran the generated shell launcher with stand-ins for `wslpath` and the Windows interpreter.
- With those captured values and a real test claim, `tasks_tool.renew_now` renewed zero claims and called a mocked `request_stop` once after expiry.
  With the interactive values it renewed one claim and requested no stop.
- With the native entry pointing at this checkout's server, Cursor listed 13 tools for an interactive session and 28 for a Dispatched one.
  The server recorded `reached its session time limit` in a temporary run store only for the expired run.
  No dashboard or watcher ran, and a stub replaced process termination.
- Python tests checked the environment passed to a simulated `wsl.exe`, stale native entries and Codex eligibility with just the workspace and run.
- Native Windows interop, macOS, the Cursor app and a full model session remain unverified.
