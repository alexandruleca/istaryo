---
title: ADR 0676 — Agents publish Artifacts only when the person asks
description: By default the handshake and the rules blocks tell agents to publish an Istaryo Artifact only when the person asks for one. The setting artifacts.first_pick, off by default, brings back the rule that makes Artifacts their first pick.
---

- Status: Accepted
- Date: 2026-12-28
- Amends: [ADR 0411](0411-imprint-artifacts-are-agents-first-pick-for-work-meant-to-be-looked-at.md) — its rule holds only while the person has `artifacts.first_pick` on, no longer by default for every agent
- Related: [ADR 0214](0214-the-rules-block-shrinks-to-a-stub-once-agents-keep-searching-first.md) (the rules blocks), [ADR 0213](0213-built-in-skills-ship-with-each-release-and-a-fork-replaces-them.md) (built-in skills), [ADR 0410](0410-agents-publish-artifacts-through-two-core-mcp-tools.md) (the Artifact tools)

## Context

ADR 0411 tells every agent to publish what it makes to be looked at as an Istaryo Artifact, and to use another place only when the person asks for it.
A person who uses Istaryo for its memory, in a team that keeps its pages and reports elsewhere, wants the opposite.

They could not get it.
Removing the line from the client's global instructions file lasts until setup or `istaryo connect` next writes the block.
The MCP handshake carries the same rule in every session, and no setting reaches it.
A line of their own in that file contradicts both, so each agent has to decide which one holds.

ADR 0411 foresaw this: "If the person asks for a different default per Project or client, add a setting rather than changing the rule."
The change was first proposed as a setting that is on by default.
Reviewing it, the owner, who had asked for ADR 0411's default, chose the other one: an Artifact gets made only when the person wants it.

## Decision

By default, agents get this rule:

> Anything made to be looked at (a page, report, document, diagram, mockup or deck) goes where the person or your other instructions say. Publish it as an Istaryo Artifact only when the person asks for one.

The setting `artifacts.first_pick` is off by default.
On, ADR 0411's rule takes its place, word for word.

- It changes everywhere ADR 0411 put the rule: the handshake, in both tool profiles, and the full and short rules block of every client, natively and in WSL profiles.
- The handshake reads the setting each time a client connects.
  A rules block changes the next time setup or `istaryo connect` writes it, as with `instructions.full_rules`.
- The `imprint-artifacts` skill no longer repeats the rule.
  It refers to Istaryo's instructions, so one text fits both values.
- Disconnecting a client removes a rule file Istaryo owns whole with either rule in it, whatever the setting is by then, so also one an earlier release wrote.

The setting covers what agents are told.
The Artifact tools, the skill, the Artifacts page and sync work as before, so an agent still makes an Artifact when asked.

## Rejected alternatives

- **On by default, as first proposed.**
  Nothing would change for an installation that leaves the setting alone, but everyone who wants Artifacts only on request would have to find the setting first.
- **Leave the rule out when the setting is off.**
  Nothing would then hold agents back from the Artifact tools they still see, whose description is about work made for the person to look at.
- **Put it under the person's own instructions.**
  That is the contradiction described above, and it has to be written again for every client.
- **Turn off the Artifact tools too.**
  The person may still ask for an Artifact, and may have some.
- **A setting per client or Project.**
  The request was for a whole installation.
  The handshake would need the Project's folder, which a desktop chat does not have.

## Consequences

An installation that updates gets the new default without choosing it: its agents stop publishing Artifacts unasked, and the release notes say how to turn that back on.
Between the update, or a change of the setting, and the next setup or `istaryo connect`, the handshake says one thing and the client's rules block the other; the setting's help says which command brings them together.
The rule is now two texts, each held in Go and in Python.

## Invalidation conditions

- If agents still publish Artifacts unasked with the setting off, take the rule out of the tools' descriptions too, or hide `artifact_edit` until the person asks.
- If a person needs both values on one device, for two Projects or two clients, make the setting a list of the clients or Workspaces it holds for.

## Validation

- Go `internal/instructions/instructions_test.go`: every client's block, full and short, asks for an Artifact only on request, takes ADR 0411's rule instead, still names `imprint-artifacts`, and turns back into the block it stands in for.
- Go `cmd/rules_mode_test.go`: every client's block follows the setting from `config.json` and from the environment, which takes precedence; a value Istaryo cannot read leaves the default.
  Disconnect removes the rule files of Cursor, Cline and OpenCode written with the setting on, and keeps an edited one.
  The Cline and WSL setup tests write and remove the rule with both values.
- `tests/test_artifacts_first_pick.py`: both texts are the same in Go and in Python, and the handshake of both tool profiles carries exactly one of them, as the setting says.
- On 2026-12-28, with the setting on by default as first proposed, the whole Python suite passed in a Debian 13 container (Python 3.12), and `go vet`, `go build` and the Go suite in a Debian 12 one (Go 1.27).
  One Go test failed in some runs, `TestRelayKeepsAClientWhoseFirstReadsWereAborted`; it fails as rarely without this change.
- Not run: how often agents publish unasked with the setting off; macOS.
