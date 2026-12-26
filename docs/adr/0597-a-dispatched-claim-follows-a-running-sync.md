---
title: ADR 0597 — A Dispatched claim follows a running sync
description: When the live link cannot carry a claim, the Dispatcher waits while sync makes progress and confirms delivery from a completed Board exchange begun at or after the claim.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0451](0451-a-dispatched-claim-reaches-a-linked-device-over-the-live-link.md) — how long the Dispatcher waits when the live link cannot carry a claim
- Related: [ADR 0352](0352-dispatch-waits-for-outbound-board-delivery.md) (outbound Board delivery), [ADR 0508](0508-a-claim-made-in-a-terminal-goes-over-the-dashboard-servers-live-link.md) (terminal claims), [sync](../sync.md#exchanging-at-once-for-the-dispatcher), [Dispatcher sessions](../dispatcher/sessions.md)

## Context

On 2026-12-19 two terminal starts on the Mac timed out confirming Board delivery to the Linux server while the live link was down (T-90vqp).
One exchange with the Linux server took about 337 seconds.
A claim made during that exchange could miss its snapshot.
The Dispatcher allowed 120 seconds for confirmation and the worker honoured a request for an immediate exchange for 150 seconds.
Both deadlines could expire before the next exchange began.

## Decision

Keep the live link as the first choice, including the dashboard server's link for a terminal start.
When a claim goes by sync, wait beyond the usual two minutes only while each outstanding pair has reported a session event in the last 60 seconds.
Any event counts, including the end of one exchange while the worker prepares the next.
Limit the whole sync wait to ten minutes (`sync_pairs.ATTEMPT_LIMIT`) from the recorded claim, including time already spent trying the link.

While an exchange that began before the claim runs, renew the request for an immediate exchange.
The worker starts the next exchange on its first available tick.
Only a completed exchange that began at or after the claim and reconciled the Board outbound confirms delivery.
The Dispatcher checks that it still holds the claim before starting the client.

## Rejected alternatives

- **Send the Board first inside each sync.**
  As ADR 0451 observed, a claim made during a sync would still have to wait for it to finish.
- **Run a Board-only exchange alongside the first one.**
  That would require a second simultaneous session in the same pair's relay room and add work for an already busy peer.
- **Accept the Board phase of an exchange already under way.**
  Its snapshot can predate the claim even when the Board records travel later.
- **Wait ten minutes for every peer.**
  An unresponsive peer would delay every start for the full ten minutes.

## Consequences

A slow exchange can delay a start for longer than two minutes without forcing a release and retry.
If the wait expires during a sync, the stopped run and `istaryo tasks dispatch status` name the peer and show when the sync began and last made progress.
The client stays unstarted and the Dispatcher releases the claim.
The paired protocol and the order of its transfers stay the same.

## Invalidation conditions

If exchanges regularly reach the ten-minute limit while reporting progress, measure the wait for each exchange and reconsider a separate Board exchange.
If sync acknowledges individual claim events, use those acknowledgements to confirm delivery.

## Validation

On Linux (Python 3.12), `tests/test_dispatch_claims.py` drove the paired worker through a 300-second sync on a fake clock and made a claim ten seconds into it.
Only the following exchange confirmed the claim.
The tests also verified a stalled attempt's times in the stopped run and CLI status, and the limit measured from the claim despite continuous progress.
The local relay tests in `tests/test_sync_pairs.py` passed.
The live pair of the Mac and the Linux server, native Windows and macOS remain unverified.
