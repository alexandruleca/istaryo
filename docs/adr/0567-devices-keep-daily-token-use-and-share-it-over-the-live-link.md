---
title: ADR 0567 — Devices keep daily token use and share it over the live link
description: Each device keeps daily totals from its agents' transcripts and shares recent totals and output rates for the workspaces it shares with a paired device.
---

- Status: Accepted
- Date: 2026-12-22
- Amends: [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md) — the server also reads transcripts while Live is closed and keeps daily counts
- Related: [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md), [ADR 0445](0445-dashboard-pages-read-their-stores-in-one-go-and-once.md), [ADR 0566](0566-needs-you-lists-what-waits-on-every-paired-device.md)

## Context

The person asked to see daily and weekly token use and a combined output rate across agents on their desktop and tablet (T-xdpj8).
History can save one total for a finished session, but a session may run across midnight.
Live already counts each day's usage from the transcript.
Its header counts every workspace on this device, including ones a peer may never see.

## Decision

Each device owns the counts for its own agents.
In `data/agent_activity.sqlite3`, `token_days` keeps new input, cached input and output by local calendar date, workspace, client and model, with the time of the last increase.
The meter takes the greater of each stored and observed count so a missing or shortened transcript cannot lower a day.
It removes rows older than 400 local days on its first pass and when the date changes.
The longer retention keeps a year of small daily counts available after the session records expire.

The dashboard server runs the meter off the request path at startup and at most once a minute thereafter.
The first pass covers the last 30 dates including today, using available transcripts of sessions whose lifetimes intersect each date.
A single row in `token_meter` records the date reached even when there were no transcripts.
After a gap the worker closes the last open date and catches up through today, limited to those same 30 dates.
An ordinary Live read contributes today's counts and working agents directly and cannot advance that marker.

Each workspace's output growth between samples about a minute apart, and never under ten seconds apart, gives its tokens per second.
The first sample of a day starts at zero.
The sample window and up to 15 minute points live in memory.
The token report adds the rates and counts of working agents in scope.

The encrypted live link carries 30 dates by client, the last seven dates by model and the rate for the workspaces both devices share.
The sender keeps its source rows local so it can recompute the sum under the send lock if a workspace was paused.
The receiver checks the contributing workspace names and drops a sum it can no longer accept until the next report.
It bounds the names, dates, counts and series before either dashboard sees them.
The existing all-workspace `today` stays local.
This adds no transcript text, paths or per-session records to the link.

## Rejected alternatives

- Assigning a session's saved totals to the day it ended would move earlier days' usage into that day.
- Sending the header's totals would disclose activity in unshared workspaces.
- Reading transcripts on every Tokens request would put the initial scan on the page's response path and miss activity if a transcript disappeared before anyone opened the page.

## Consequences

The desktop adds devices using its local date labels, including the last known days of stale or offline peers.
Only fresh reports contribute to the live rate.
Peer history stays in the link's memory and disappears when the server restarts or the link is removed.
Older peers contribute no token figures.
Different time zones can give the same instant different date labels.
The meter costs background file reads and inherits Live's transcript matching, latest model and partial counts for large or unavailable transcripts.

## Invalidation conditions

If clients regularly switch models within a transcript, attribute each usage event to its model before accumulating the day's totals.
If people need shared totals after a receiver restart while peers are offline, revisit local storage of peer reports and revocation when pairing changes.

## Validation

On Linux the token, live-link, Agents Live, ADR, documentation layout and text encoding tests passed.
The queued push and reply tests check the transmitted frames after a pause on either side.
On native Windows with Python 3.13.17, 10 warm calls to the endpoint function over 1,200 synthetic rows took a median of 3.43 ms alone and 15.73 ms beside one busy thread.
This measurement excludes HTTP transport and rendering.
Native macOS, Android and two physical devices were not exercised.
