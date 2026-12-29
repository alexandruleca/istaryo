---
title: ADR 0681 — The person's dashboard controls a paired device's Dispatcher
description: The Board's Dispatcher strip shows a chosen paired device's own switches and limits, through routes only the person's page may call, and says why when that device cannot be asked.
---

- Status: Amended
- Date: 2026-12-29
- Amends: [ADR 0610](0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md) — the dashboard offers the controls, and the clients it offers are those the device can start
- Amended by: [ADR 0698](0698-ranyar-controls-a-laptops-dispatcher-and-takes-the-pin-for-what-the-laptop-says-a-change-turns-on.md) — Ranyar offers the controls too, with its PIN for what turns something on
- Related: [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md), [ADR 0337](0337-a-dispatcher-switch-answers-with-the-switch-alone-off-the-event-loop.md), [ADR 0344](0344-the-dashboard-secret-also-guards-the-board-core-memories-skills-sync-and-settings.md), [ADR 0587](0587-the-dashboard-secret-guards-every-remote-agent-action.md)

## Context

[ADR 0610](0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md) made a device answer and change its Dispatcher for a paired one over the live link, and nothing offered it to the person.
The person chose the shape: the controls of this device, for a chosen device, with that device's name always beside them.

The dashboard's API answers any program on the computer, and only requests that carry the launch secret count as the person's.
The other device cannot tell them apart: it sees a request from this device, which it lets in.
A device can also be offline, not let this one in, refuse a change, or take one and never answer.

## Decision

The Board's Dispatcher strip has a choice of device where the workspace has a paired device with a Dispatcher. A chosen device's switches, pinned clients and seven limits stand in place of this device's.

- **Only the person's page.** `GET` and `PUT /api/tasks/dispatch/devices/{fingerprint}` both need the launch secret, and `remote_dispatch.ask` refuses inside a Dispatched session. Reading needs it too, because it makes this device ask the other one.
- **The list costs no request to another device.** `paired` in the strip's status comes from the pairs, the link's state and the roles each device last announced on the Board.
- **Asked only when it can answer.** Only a chosen device that is linked and lets this one in is asked, every 10 seconds. Otherwise the strip shows what it last told, closed, with the reason and what to do: its last answer when it went offline while shown, or else the roles it announced on the Board.
- **A lost answer is said to be unknown.** A change sent without an answer is 504 with `unanswered`: it may have been made. The strip says so, and opens the controls again once the device has said what it is now.
- **The device's name stands beside its controls.** It is in the choice of device, the section headings, **Keep to**, the button that saves the limits and every message. A visit starts with this device: the choice is not remembered.
- **The limits are the whole device's.** The controls say so beside the limits, and the switch that lets a device in says so too, because the switch is set for one workspace.
- **Pins offer what the device can start.** Its answer lists the clients its last check allowed, or every client Istaryo dispatches before the first check.

## Rejected alternatives

- **Leaving the read open, like this device's status.** Any program here could then make this device ask another one, and learn its limits, through a grant the person gave to themselves.
- **Remembering the chosen device.** The strip is where the person switches this computer's roles by habit, and the same click would then start agents on another one.
- **Showing the switches as changed when no answer came, or as unchanged.** Either can be false.

## Consequences

The strip's status reads the pairs and the Board's announcements at each poll.
The Board carries a device's roles, **Decides for you** and **Keep to**, and neither its limits nor its pinned clients, so a device that was offline from the start shows without them.
Clients, their order, temporary switches and running sessions of another device stay on that device's own dashboard.
Ranyar does not offer the controls yet; `remote_dispatch.devices` and `remote_dispatch.ask` know nothing of HTTP, so it can use them.

## Invalidation conditions

If the other device can tell the person's request from a program's by itself, then the launch secret on the read can be reconsidered.
If people mostly control one other device, then revisit remembering the choice, with the name shown before the first click.

## Validation

On Linux:

- Python tests over a local relay: the routes answer 403 without the launch secret and reach the other device with it; a Dispatched session is refused; each state gives its reason and asks nobody; a refusal and a lost answer are told apart.
- Dashboard tests with the API's answers replaced: every control sends its change to the chosen device and none to this one; offline, not allowed, paused, refused, unanswered, and a device that goes offline while shown; a 390 px wide page in the simple dashboard.
- Two servers with data folders of their own, linked through a local relay and driven in Chromium in light and dark, 1280 and 390 px wide: allowed on one, then roles, a pin, **Decides for you** and limits changed there from the other. With the second server suspended, a change was told as unanswered after 10 seconds, and turned out to have been made once the server went on.

Not measured: what reading the pairs and announcements adds to the strip's poll on Windows.
