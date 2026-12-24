---
title: ADR 0608 — Setup renews Claude Code's whole entry in its file
description: Setup and updates bring the command, arguments and data folder of Claude Code's imprint entry up to the running installation, in Claude Code's own file, and leave alone what the person added and entries they wrote in another way.
---

- Status: Accepted
- Date: 2026-12-24
- Amends:
  - [ADR 0450](0450-istaryos-python-loads-no-code-from-the-folder-it-starts-in.md) — what setup renews in Claude Code's entry: the command, arguments, `PYTHONPATH` and `IMPRINT_DATA_DIR`, not only `-P`
  - [ADR 0434](0434-the-desktop-app-is-named-istaryo-and-keeps-its-identity.md) — how a registration that runs from `Imprint.app` moves to `Istaryo.app`: in the file, not by registering it again
- Related: [ADR 0006](0006-durable-mcp-and-preserved-client-config.md) (preserved client configuration), [Integrations](../integrations.md), Task T-kp7ma

## Context

On 2026-12-22 the macOS package reinstalled `Istaryo.app` as root's on a Mac.
From then on Claude Code's server ended at every start with `PermissionError: … '/Applications/Istaryo.app/Contents/Resources/imprint/data'`, and Claude Code showed only `CONNECTION_CLOSED`.

Setup registered Claude Code without `IMPRINT_DATA_DIR`, which it sets for every other client.
Without it Istaryo uses the `data` folder beside its own code, which in the package belongs to root.
While that folder was writable, the server could keep its data there, apart from every other client's.

Running setup again did not help.
It took any entry named `imprint` as registered and changed it only to add `-P` or to leave `Imprint.app`.

## Decision

**Setup registers Claude Code with `IMPRINT_DATA_DIR`**, beside `PYTHONPATH`.

**Setup renews an entry it wrote, in Claude Code's file.**
It sets the command, the arguments, `PYTHONPATH` and `IMPRINT_DATA_DIR` to those of the installation that runs setup, as it does for the other clients.
Other keys and variables in the entry stay.
This also covers an entry that names another installation or `Imprint.app`: Claude Code's hooks already move to the installation that ran setup last, and the server now goes with them.

**An entry with other arguments than setup writes stays as it is**, such as one that starts the server through another program.
Setup says so, and names the variable to add when the entry sets no data folder.

A new entry is still added with `claude mcp add`.

## Rejected alternatives

- **`claude mcp remove` and `claude mcp add` for every renewal.** ADR 0450 rejected it: a failed `add` leaves no entry, and the person's variables go with the old one. The move out of `Imprint.app` still did it, and now does not.
- **Renewing only entries that name this installation.** An entry of an installation that is gone would never work again, and the server would run other code than the hooks.
- **Another default data folder in Python when the one beside the code is not writable.** The server would start, but with a folder the person did not choose, which hides the wrong entry.

## Consequences

- `istaryo connect claude-code`, `istaryo setup` and an update repair an entry without the data folder.
- With two installations on one device, Claude Code uses the one whose setup ran last, as the other clients do.
- Data that a server kept in a folder beside its code is not moved. It stays there.
- Setup writes `~/.claude.json` whenever the entry differs, and keeps a copy of the file as it was. The race with a running Claude Code that ADR 0450 describes remains.

## Invalidation conditions

- If `claude mcp` can change an entry in place and keep the person's variables, use it instead of writing the file.
- If Claude Code keeps its user servers in another file, setup must follow it there.

## Validation

- `cmd/former_app_test.go` runs setup with a stand-in `claude`: a new registration, an entry without the data folder, one from before `-P`, one in `Imprint.app`, one of another installation, a current one, and one written in another way. The first five failed before the change.
- By hand on macOS 26.7.3 (arm64) on 2026-12-24, in a throwaway home with the real `claude` command and the installed v1.3.0 package, whose folder belongs to root: setup added the entry, and the server started from it in a folder holding another `imprint` package answered `initialize` and listed 13 tools. Without `IMPRINT_DATA_DIR` the same entry ended with the error above. Setup then repaired that entry and kept a variable added by hand.
- Not verified: Windows by hand, and an update of an installed release.
