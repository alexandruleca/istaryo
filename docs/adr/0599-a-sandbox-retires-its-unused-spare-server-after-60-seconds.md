---
title: ADR 0599 — A sandbox retires its unused spare server after 60 seconds
description: A sandbox keeps a server ready for a quick reconnect for one minute, then waits for the current server to end before starting a replacement.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: The Linux and WSL broker in `imprint/sandbox.sh` and the macOS broker in `imprint/sandbox_macos.py`, for all sessions that use their pipes.
- Amends:
  - [ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md) — how long the next server waits beside the one in use
  - [ADR 0592](0592-a-dispatched-opencode-session-starts-only-once-istaryos-server-lists-its-tools-in-time.md) — the same limit on macOS
- Related: Task T-ywmz4, [Dispatcher clients](../dispatcher/clients.md)

## Context

Grok 2.0.25 connects twice during startup.
Its second connection needs a fresh server while the first may still be shutting down.
Starting a spare as soon as a client takes a connection solved that race, but kept an extra server for the whole session.
ADR 0567 reports 158 MB for that idle server on the Windows PC.

## Decision

Keep the first server ready until a client takes it.
Each connection still gets its own pipes and starts a spare for the next connection.
Give the spare 60 seconds after its startup ping to find a client.
If nobody takes it, close its input and wait for the preceding server to end before starting a replacement.
If that server has already ended, start the replacement immediately.
The replacement waits like the first server, so a quiet session does not restart servers every minute.

On Linux and in WSL the connector asks for a ready pair through its bell.
The broker acknowledges the request by renaming `ready` to `taken` before the connector opens either pipe.
If the timed read expires, the broker removes `ready` and closes the unused pipes.
A connector that missed the offer tries again within its existing wait.

On macOS the broker tries to open the spare's output for writing without blocking.
Only a waiting reader lets that open succeed.
The broker then allows the input relay to open through a signal on a private pipe.
On expiry neither end has been handed out, so the replacement uses the same preallocated pair and a late reader can keep waiting.
The broker still checks each public file against the launcher's record of its identity.

## Rejected alternatives

- Starting every server after the previous one ends would bring back the delay that cost Grok its tools.
- Waking both pipes on a timer without first settling who owns them could close a connection as the client opens it.

## Consequences

The active connection can stay quiet indefinitely.
A late reconnect can wait for both the preceding server to end and a new one to start.
On Linux and in WSL a connector still gives up after about 30 seconds.

## Invalidation conditions

If a client regularly needs a second live connection after the minute has passed, start the replacement on demand for that client.
If clients stop reconnecting at startup, reconsider starting a spare at all.

## Validation

On Linux in WSL, `tests/test_sandbox.py` and `tests/test_seatbelt_grok.py` exercise immediate reconnects, idle retirement, reuse of the active connection and a fresh server after it ends.
The idle tests shorten the wait to one second and failed against both earlier brokers.
With the production timeout and a stand-in server, the spare lived 60.01 seconds in bubblewrap and 60.05 seconds in the Mac broker running on Linux.
A reconnect waiting before the first server ended got a fresh server in both runs.
Native macOS, the Windows bridge and real client sessions were not exercised here.
