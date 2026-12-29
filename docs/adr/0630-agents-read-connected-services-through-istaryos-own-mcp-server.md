---
title: ADR 0630 — Agents read connected services through Istaryo's own MCP server
description: The person signs in to Gmail, Google Calendar or an MCP server once on a device, and every client there reads from it with one tool of Istaryo's; nothing can be changed through it, and what it returns is not learned.
---

- Status: Amended
- Date: 2026-12-26
- Scope: one device, reading only; changes with the person's approval and calls from paired devices are separate work
- Amended by:
  - [ADR 0631](0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md) — which agents get a connector, and how many Google clients there are
  - [ADR 0685](0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md) — which devices read through a connector: also a paired one the person allows, through the device that signed in
  - [ADR 0697](0697-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md) — "Reading only": an agent may ask for a change where the person allows it, and at Google only known tools count as reading once the sign-in allows more
- Related: [ADR 0355](0355-the-dashboard-api-accepts-browser-requests-only-from-its-own-origin.md) and [ADR 0367](0367-the-dashboard-api-refuses-other-sites-requests-and-acts-on-no-get.md) (what the dashboard's routes refuse), [ADR 0401](0401-coding-client-mcp-sessions-default-to-the-core-tool-profile.md) (core tools), [ADR 0502](0502-the-person-adds-model-connections-with-their-own-address-and-key.md) (where keys are kept), [ADR 0588](0588-uninstall-removes-model-connection-keys-with-the-data.md) (uninstall), [connectors](../connectors.md)

## Context

The person asked for popular services to be available to every agent on every client, starting with Gmail and Google Calendar (T-b51gr), and for a self-hosted application's MCP server to plug in the same way.

A connector added in a chat company's own product connects from that company's cloud.
It has to be added again in each product, and it cannot reach a server that is only on the person's network or VPN.
Istaryo's MCP server already runs on the person's computer inside each client.

Facts that shaped the design, checked on 2026-12-26:

- Google's MCP servers accept neither dynamic registration nor client ID metadata documents, so a sign-in needs a client from the person's own Google Cloud project.
  Their metadata advertises scopes for the whole mailbox.
  Each has a second address, `/mcp/v1self`, without the tools that send, reply, forward or delete an event; those that change labels, drafts and events or move mail to the trash remain there.
- At those addresses Gmail lists 25 tools and Google Calendar 8. The 7 and 5 that only read are the ones marked `readOnlyHint: true`.
- The MCP SDK's OAuth client asks for the scopes a server advertises in place of the ones given, renews at the MCP server's host after a restart, and opens a browser when a renewal fails during a background call.
- The dashboard's routes refuse requests that come from another site, and a browser returning from a sign-in is one.
- The installed MCP client reports a refused token as "an error response", and waits out its timeout for a server that is not there.

## Decision

A **connector** is a remote MCP server the person signed in to on this device: Gmail, Google Calendar, or one added by its address.
Agents reach all of them through one core MCP tool, `connectors`, with the actions `list`, `tools` and `call`.

**Reading only.** A tool is listed and called only when its server marks it `readOnlyHint: true`.
Google is asked for `gmail.readonly` and `calendar.readonly` alone, at the `/mcp/v1self` addresses.
For another server the person picks from the scopes it offers, and names that sound like changes start unticked.

**Signing in.** Istaryo has a small OAuth client of its own: discovery (RFC 9728, RFC 8414), dynamic registration (RFC 7591), PKCE with S256, the `resource` parameter, and the issuer check of RFC 9207.
Addresses a server names must be encrypted, and may be on this computer only when the server is.
No redirect is followed while signing in, and later ones only within the server's own origin.
A server that greets anyone but describes a sign-in is signed in to: Google's own servers answer `initialize` without one.
Google's endpoints are fixed in the code.
The browser returns to a listener on `127.0.0.1` with a port of its own, which takes one answer with the right `state` and closes after ten minutes at most.

**Keeping a sign-in.** Refresh tokens and client secrets are kept as model connection keys are (ADR 0502), in code both now share.
Each is stored under a name that includes the server and the token endpoint it came from, so a changed address finds no credential.
Access tokens stay in the memory of the process that asked for them, each with the sign-in it came from, so that a new sign-in, perhaps to another account, replaces it in every process.
Renewals hold a lock file, because every client has its own MCP process and a service may take a refresh token used twice for a theft.
A refused renewal deletes the sign-in and tells the agent to ask the person; no background call opens a browser.
When Google refuses the person's own client instead, the sign-in stays, since they may have mistyped its secret.

**Who decides.** Adding, signing in, signing out and removing need the dashboard's per-launch secret.
A Dispatched session can neither change nor use a connector.

**What is learned.** Each answer, an error too, is wrapped as data from outside, under a number that is new each time.
Learning a session replaces every tool output that carries this mark.

## Rejected alternatives

- **The MCP SDK's OAuth client.** The three behaviours above ask for too much, send a refresh token to the wrong host, and surprise the person with a browser.
- **Calls made by the dashboard server for all MCP processes.** It would keep the renewals in one process, but needs a route that every local program could call unless another secret guarded it, and connectors would stop working whenever the dashboard is closed. A lock file settles the only conflict.
- **A callback route on the dashboard's port.** It would need an exception in the rule that keeps other sites out of the API.
- **Every tool of every connector in Istaryo's own tool list.** The descriptions and arguments of Google's twelve reading tools come to 31,800 characters, which each session would carry whether it reads mail or not.
- **A fixed list of Google's reading tools.** A new one would be refused until Istaryo is updated, and the scope already prevents changes.
- **Redacting what a connector returns.** Message and event ids look like tokens, and an agent needs them to read the item. Nothing of it is stored.
- **A Google client shared by all of Istaryo's users.** Reading mail with it needs Google's review for restricted permissions, and its quota would be shared.

## Consequences

- A client that runs Istaryo's MCP server gets every connector, and one sign-in serves all of them.
- The person makes a Google client first, which takes a few minutes.
- The core profile grows to fourteen tools, and the full one to 29.
- A server's `readOnlyHint` is its own word. With a server the person added, a wrong mark could change something there within the scopes they allowed.
- An agent's replies are still learned, and can repeat what it read. A client that saves a long answer to a file and reads it back also gets past the mark.
- Google's terms for its AI tools, in force from 1 February 2027, limit how long data derived from its services may be kept after a disconnect. Leaving out the answers covers most of it; the replies are the person's decision before that date.
- Google does not say whether a Desktop client may return to an address with a path, so the listener uses none.
- A process running as the same user can read the sign-ins, as it can the keys of model connections.

## Invalidation conditions

- If the MCP SDK's OAuth client keeps the asked scopes, renews at the endpoint a token came from and can be kept from opening a browser, use it and drop ours.
- If Google accepts dynamic registration or client ID metadata documents for its MCP servers, drop the person's own client.
- If a popular service marks a changing tool as reading, replace the mark with a list for that service.
- If agents get to change things through a connector, the learning rule and the person's approval need a decision of their own.

## Validation

- `tests/test_connectors.py` runs the flow against a real FastMCP server over HTTP behind an OAuth server that checks PKCE, the callback and reused refresh tokens. It covers a restart, a refused and a failed renewal, four processes and six threads renewing at once, answers with a wrong state or issuer, addresses a server may not name, the keychain, Dispatched sessions and learning.
- The dashboard page has browser tests in `imprint/ui/tests/connectors.spec.ts`, and uninstall a Go test for each way it can fail.
- On Linux, a self-hosted application's MCP server with its own OAuth server was added in the built dashboard, approved on its page in Chromium, and read by two separate Istaryo MCP processes over stdio, one in the full and one in the core profile. After its owner disconnected Istaryo there, both the agent and the dashboard said that the sign-in had ended.
- Not verified: a sign-in at Google, which needs the person's own client; one of Google's pages says that Desktop clients do not work with agents, against its other pages. Nor Windows and macOS, where only the keychain's stand-in was tested, or the Windows uninstaller's changed messages.
