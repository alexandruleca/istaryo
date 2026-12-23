---
title: ADR 0598 — A Grok launch checks Istaryo's tools once in the session home
description: The Dispatcher checks Grok's two connections from the prepared session home and keeps an independent check when it detects available clients.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: Dispatched Grok sessions.
- Amends: [ADR 0568](0568-a-dispatched-grok-session-starts-only-once-grok-lists-istaryos-tools.md) — when a launch checks the tools and how a failed check affects the next claim
- Related: Task T-ywmz4, [Dispatcher clients](../dispatcher/clients.md)

## Context

A launch listed Istaryo's tools in a scratch Grok home before claiming work and again in the session's own home.
Each check starts two servers for the two connections Grok makes at startup and a third as a spare.
Only the second check uses the worktree and settings the session will use.

## Decision

Keep the independent tools check when the Dispatcher detects clients, including the hourly refresh.
Before claiming work, recheck Grok's executable, sign-in, sandbox and models.
Run the launch's one tools check after preparing the session home.
Both connections must still list `tasks`, `task_edit` and `search`.

If preparation fails because Grok is unready, discard the cached client list for that system or distribution.
The next selection checks availability again before claiming work.

## Rejected alternatives

- Keeping only the check in the scratch home would miss failures specific to the session home.
- Making only one connection per check would miss the failure on Grok's second connection documented in ADR 0568.

## Consequences

A launch avoids a second set of server starts.
When availability needs refreshing, detection can still run its own check just before a launch.
If the tools disappear after detection, one start can fail after claiming work.
The run records the reason and releases the claim, and a persistent failure takes Grok off the list on redetection.

## Invalidation conditions

If failures after detection regularly cost Tasks a failed start, revisit checking before the claim with the actual session home.
If Grok stops connecting twice at startup, reassess the two connections per check.

## Validation

On Linux in WSL, `tests/test_dispatch_grok.py` counted two checks per launch before the change and one afterward, with a separate listing for detection.
With a stand-in Grok and Istaryo's server, missing tools prevented session startup, released the claim and cleared cached availability.
A successful session reached Review.
Native macOS, Windows launching into WSL and a signed-in Grok were not tested.
