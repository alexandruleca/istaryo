---
title: ADR 0638 — An installation can be bound to chosen clients and one Claude Code profile
description: Settings in an installation's own data folder limit which clients it connects to and learns from and name the one Claude Code profile it uses, so two installations on a computer stay apart; limits that cannot be read stop setup and learning.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0006](0006-durable-mcp-and-preserved-client-config.md) (what setup writes into clients), [ADR 0034](0034-learn-from-client-stores-by-conversation-ownership.md) (which conversations are learned), [ADR 0639](0639-only-conversations-held-in-chosen-folders-are-learned.md), [Two installations on one computer](../installation.md#two-installations-on-one-computer)

## Context

One person can use two Claude Code profiles on one computer, such as a personal one in `~/.claude` and a work one that `CLAUDE_CONFIG_DIR` names, and want nothing shared between them: no memories, no skills, no settings.

Istaryo had no way to be told so:

- `istaryo setup` without a target connects every client it finds, and `istaryo learn` reads every client's store.
- Which Claude Code profile is used depends on `CLAUDE_CONFIG_DIR` in the shell that starts the command, and the dashboard and the hooks have no such shell.
- A second installation took the `istaryo` and `imprint` shell commands and the default ports over from the first.

A separate data folder alone does not separate the profiles.
An installation recognises its own client entries by its program folder, so one program folder with two data folders treats both profiles as its own and writes skills and rules into both.

## Decision

Two profiles kept apart are two complete installations, each with its own program folder and data folder.
Four settings in an installation's `config.json` say what it may reach:

- `clients.only` names its clients. Setup, `connect`, `learn`, WSL registration, skills and personas leave every other client alone, and naming one of those as a target fails.
- `clients.claude_home` names its Claude Code profile. Every command and Python process of the installation points `CLAUDE_CONFIG_DIR` at it, whatever the shell says. For `~/.claude` the variable is removed instead, because Claude Code keeps `.claude.json` in a different place when it is set.
- `command.name` names its shell command. With one set, setup writes neither the `istaryo` and `imprint` commands nor the application launcher.
- `ui.port` is the port its dashboard opens on and its links use.

`istaryo isolate` writes them together with its other ports, before setup, and needs no installed runtime.
It refuses to leave out a client or profile the installation is still connected to.

These settings only narrow, and empty means what it meant before.
A limit that cannot be read, because `config.json` is damaged or a name in it does not exist, stops setup, `connect` and `learn`.
Every other setting still falls back to its default then.

Disconnecting and uninstalling keep looking at every client, so nothing an installation once wrote is left behind.

## Rejected alternatives

- **One installation with two data folders.**
  It shares the program folder by which client entries are recognised, so skills and rules of one profile could be written into the other.
- **Workspaces alone.**
  They separate memories, but clients, skills, settings and the database server are shared.
- **A `--claude-home` option on each command.**
  Forgetting it once connects or reads the wrong profile, and hooks and the dashboard start processes without it.
- **Guess the profile from the client that started the process.**
  `istaryo learn` and the dashboard are started by no client.

## Consequences

- Two installations cost twice the disk space for the runtime and, unless they share a download cache, the models.
- The desktop app's window profile is still shared by every installation of an account ([ADR 0074](0074-uninstall-removes-the-shared-desktop-profile.md)). It holds no memories, and browser storage is kept per address, so per port.
- This keeps Istaryo from mixing two profiles. It does not stop a program running as the same user from reading either installation's files.

## Invalidation conditions

- If client entries identify their data folder rather than their program folder, one program folder could serve several bound data folders.
- If Claude Code changes how `CLAUDE_CONFIG_DIR` places `.claude.json`, the exception for the default profile has to follow.

## Validation

On 2026-12-27:

- `cmd/scope_test.go` and `cmd/isolate_test.go`: limits from nested, dotted and environment settings; unreadable limits are errors; a bound installation has one Claude Code registration whatever the shell says; learning starts no WSL distribution of a client left out; `isolate` keeps other settings and refuses while connected elsewhere.
- `tests/test_client_scope.py`: conversations of another client, another profile or a link into one are refused, and unreadable settings learn nothing.
- Two complete installations in a Linux container, and on 2026-12-24, before this moved to the current code, on Windows 11 x64, each with a made-up home and the real, signed-out `claude` command: connected from shells naming the other profile, each profile named only its own installation, skills went to one profile, Codex, Copilot and Cursor homes did not change, both dashboards and databases ran side by side (container only), and disconnecting one left the other as it was.

Not verified: macOS, WSL clients of a bound installation, and a signed-in Claude Code.
