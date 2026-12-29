---
title: ADR 0610 — A paired device controls this Dispatcher only when the person allows it here
description: A switch per pair, off by default and set only on the device itself, lets a paired device read and change its Dispatcher roles, pins and limits over the live link.
---

- Status: Amended
- Date: 2026-12-23
- Amends: [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — another switch per paired device, for its Dispatcher
- Amended by: [ADR 0681](0681-the-persons-dashboard-controls-a-paired-devices-dispatcher.md) — the dashboard offers the controls, to the person's page alone
- Related: [ADR 0229](0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md), [ADR 0291](0291-work-review-land-are-the-dispatchers-flow.md), [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md), [ADR 0491](0491-mend-decides-for-the-person-within-a-boundary-istaryo-checks.md), [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md)

## Context

The person asked on 2026-12-23 "to be able to control the dispatcher settings for each device and enable roles in it like I do to desktop".

Roles, pinned clients and limits are kept by each device and were changed only on it. Paired devices hear which roles are on through the Board, and could already answer agents, start sessions and turn on automode there, each behind a switch of its own.

Switching a role on makes a device start agents on the person's plans without asking again, so what may do it matters.

## Decision

**Let `<device>` control this Dispatcher** is a switch per pair, off by default, set only on the device whose Dispatcher it is.

With it, the live link op `dispatcher` answers that device's Dispatcher in the pair's workspace and changes, when asked, the roles, pinned clients, Decides for you, Keep to this device, and seven limits: `dispatch.concurrency`, `dispatch.daily_limit`, `dispatch.mend.daily_limit`, `dispatch.session_minutes`, `dispatch.failure_limit`, `dispatch.review_rounds` and `dispatch.unlanded_limit`.

- **Read at each request** from this device's own records, for reading as for changing. Turning the switch off refuses the next request.
- **Checked whole first.** A bad value, or a limit an environment variable sets, changes nothing.
- **The limits are the device's.** They hold for every workspace, although the pair covers one.
- **The switch stands alone.** It needs no other switch and gives none.

## Rejected alternatives

- **Sending the wanted roles through the Board's sync.** It would reach a device that is offline now, but would switch roles on hours later with nobody looking, and any device that writes the Board could ask.
- **Making it part of "answer my agents".** People who turned that on did not agree to have sessions started.

## Consequences

A device must be online to be changed.
A stolen paired device with the switch on can have agents run here within the limits' bounds.
The dashboard and Ranyar do not offer the controls yet (T-wfwwy, T-qhe8b).

## Invalidation conditions

If the person needs to change devices that are asleep, then revisit sending the change through the Board, with an expiry.

## Validation

Tests on Linux over a local relay: refused without the switch, read and changed with it, refused again once off, a bad value leaves everything, a second workspace stays out of reach.
