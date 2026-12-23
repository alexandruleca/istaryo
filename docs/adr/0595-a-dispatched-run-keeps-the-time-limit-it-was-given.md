---
title: ADR 0595 — A Dispatched run keeps the time limit it was given
description: The Dispatcher records an explicit limit after the client has had a chance to shorten it and uses it for the session's deadline, a watcher taking over and the check of unwatched runs.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0555](0555-a-dispatched-grok-session-gets-the-time-its-sign-in-leaves.md) — closes the known gap for `--minutes` in the session's deadline and the check of unwatched runs
- Related: [ADR 0376](0376-dispatch-limits-hold-without-a-live-watcher-and-renamed-tasks-keep-their-run.md) (checks without a watcher), [ADR 0312](0312-mend-survives-switch-offs-and-coordinates-attempts.md) (Mend reservations)

## Context

With `dispatch.session_minutes` at 60, a run given `--minutes 120` got a server deadline an hour after its client started (T-a9tf4).
Only the original watcher knew it had two hours.
The Dispatcher recorded a limit only when Grok shortened it, so a watcher taking over after a restart and the check of unwatched runs also used 60 minutes.
A mending could lose its Board reservation after 70 minutes.

## Decision

The limit given to `istaryo tasks dispatch run` or `istaryo tasks mend` with `--minutes` replaces the setting for that run, in either direction.
Before starting the client, the Dispatcher saves the minutes left by the runner's preparation in the existing `runs.minutes` column.
Grok can shorten either an explicit limit or the default when its sign-in ends sooner.
Without an explicit limit or a shortening, the column stays empty and the setting applies.

The session gets `IMPRINT_DISPATCH_DEADLINE` at client launch, including when Windows starts the client through WSL.
The original watcher, a Dispatcher that takes over and `stop_past_deadline` all use the recorded minutes from the client's start.
Mend makes its reservation before preparing the client, so it allows the requested duration plus the usual ten minutes.

## Rejected alternatives

- Passing the argument only to the client would still lose the limit on restart and in the check of unwatched runs.
- Taking the smaller of the setting and the requested limit would still stop the two-hour run after an hour.

## Consequences

The claim's wait for paired devices and the snapshot of Git refs consume none of the session's time.
Older runs with no recorded limit still fall back to the setting when adopted.
The Dispatcher rejects durations that would give a nonfinite deadline before recording a run or a reservation.
The server can enforce the deadline on renewal only when the client's MCP entry passes it through.
T-vyn88 tracks Cursor CLI's reduced environment separately.

## Invalidation conditions

If a running session can gain or lose time after launch, replace the fixed environment deadline with a deadline the server and watchers can refresh together.

## Validation

On Linux x64 in Ubuntu 26.04 under WSL, the dispatch tests checked the default, a fractional CLI limit, a longer Mend reservation and a client shortening an explicit limit.
`tests/test_dispatch_ytc4j.py` checked a 120-minute run with a 60-minute setting, including the client's deadline, recovery and the unwatched check one second before and at the limit.
The Grok and OpenCode whole-run tests used stand-ins with bubblewrap and Istaryo's MCP server, then advanced the watcher's elapsed time after the claim.
`tests/test_dispatch_wsl.py` checked the variables sent through WSL.
Native Windows interop, macOS and live client accounts were untested.
