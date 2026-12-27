---
title: ADR 0637 — Istaryo can be kept off the internet
description: With network.offline, Istaryo's own processes look up no name and connect only to this computer, and the search model and database are fetched by one explicit command.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0063](0063-auto-spawned-local-qdrant-server.md), [ADR 0357](0357-read-tools-never-download-the-embedding-model.md), [ADR 0121](0121-optional-tools-install-when-turned-on.md), [ADR 0407](0407-artifacts-run-on-a-second-loopback-origin-in-a-sandbox.md), [Keep Istaryo offline](../installation.md#keep-istaryo-offline)

## Context

Istaryo works on this computer, but several features connect elsewhere: sync, public links, remote control, connectors, web pages, online AI providers, update checks and downloads.
Each is off or waits for the person. Nothing says so for the installation as a whole, and the first memory stored downloads 670 MB without asking.

Someone who keeps private work in Istaryo wants to know that it cannot leave the computer through Istaryo.
A firewall rule is the usual answer, but a managed computer may not allow one: on Windows, a security product that takes over the firewall leaves local rules in place without applying them.

## Decision

`network.offline`, off by default, keeps every Python process of Istaryo on this computer.

- `imprint/__init__.py` installs a Python audit hook before anything else can connect. It refuses every name lookup, and every connection or datagram to an address that is not loopback. It covers the libraries Istaryo uses, and a process cannot remove it.
- asyncio on Windows connects through calls Python does not audit, so the hook also guards those two methods before the first socket is made.
- A proxy on this computer, named by the system or a variable, is refused too: it would carry a request further.
- A refusal is an `OSError`: each feature treats it as a network that is not there.
- Settings that cannot be read count as offline.
- `istaryo update` asks for no release while it is on.
- `istaryo download` fetches the search model and the database, with the setting off for that one process.
- `istaryo ui open` in a source checkout starts the desktop app with `npx electron`, which downloads Electron. While the setting is on, it opens the browser instead.
- A hosted session's adapter also runs through `npx`. While the setting is on, `npx` may use only what it already holds.
- The optional extractors are not installed, and obscura, a browser, is not started.
- The dashboard and the Artifact origin send a content security policy that lets the browser load from this computer only. A picture named in a conversation is not fetched from the web, and an Artifact gets nothing from the CDNs: a Mermaid diagram shows its source.

## Rejected alternatives

- **A check in each feature.** There are about thirty places that connect, and the next one would forget it.
- **Only a firewall rule.** It needs an administrator, differs on each system, and can be silently without effect.
- **Proxy variables that point nowhere.** Libraries may ignore them, and the agents Istaryo starts would inherit them.

## Consequences

- Programs Istaryo starts keep their own connections: the agents' clients, git, `gh`, `uv` during setup, and Qdrant, whose usage statistics are off.
- Artifacts that load a library or a font from a CDN lose it while the setting is on.
- What an agent reads from memory still goes to that agent's provider, like anything else in its conversation.
- A server on the local network, such as Ollama on another machine or your own Qdrant, is outside this computer too.
- A running process keeps what it started with. Restart the dashboard and open sessions after a change.
- It guards against Istaryo's own features and libraries, not against hostile native code inside the process.
- A process that asks reads `config.json` once more as it starts.

## Invalidation conditions

- If Istaryo uses a Python runtime or event loop whose connections are neither audited nor guarded, such as uvloop, guard it too.
- If Istaryo starts another program that fetches something by itself, that call must ask `offline.active()`.
- If a native library that connects by itself becomes part of Istaryo's processes, this no longer covers everything.
- If the CLI, written in Go, gains a feature that connects outside besides updates and the relay server, it must ask `networkOffline`.

## Validation

On 2026-12-27, `tests/test_offline.py` on Windows and in a Linux container, with Python 3.12:

- Seventeen ways out are refused, through sockets, UDP, name lookups, urllib, httpx, asyncio and websockets, and so is a proxy on this computer. With the Windows guard taken out, the test fails.
- This computer is still reached in each of those ways, and a server still answers.
- A missing or plain setting is read without loading the settings module.
- No installer and no obscura starts, and neither the dashboard's policy nor an Artifact's names an address outside.

`TestOfflineTheDashboardOpensWithoutNpx` (Go) and `test_offline_npx_may_only_run_an_adapter_it_already_holds`: neither path downloads. The first was missed at first: with the setting on, `istaryo ui open` downloaded Electron 45.8.2 on a real installation.

A dashboard with the setting on, on Windows in the desktop app's browser: eight pages opened with no refusal of their own. A picture and a request to another site were refused, and a Mermaid Artifact showed its source.

Not verified: a live agent session, macOS, and the setting on the dashboard's Settings page.
