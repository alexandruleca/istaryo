---
title: ADR 0698 — Ranyar controls a laptop's Dispatcher and takes the PIN for what the laptop says a change turns on
description: Ranyar's Agents page shows each paired laptop's Dispatcher with the dashboard's controls; Android sends every change, and before one without the PIN the phone asks the laptop what its Dispatcher is now, so that a change that turns something on or raises a limit waits for the PIN whatever the page claims.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: the Android app, Istaryo Ranyar; what a laptop lets a paired device do is unchanged
- Amends: [ADR 0681](0681-the-persons-dashboard-controls-a-paired-devices-dispatcher.md) — Ranyar offers the controls too, and what stands there for the launch secret
- Related: [ADR 0610](0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md) (the laptop's switch and the op), [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) (automode), [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) and [ADR 0693](0693-the-person-chooses-how-long-ranyars-pin-counts.md) (the PIN and how long it counts), [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) (the desktop's components on the phone), [ADR 0561](0561-ranyars-tablet-board-is-the-desktops-boardview-and-taskdrawer-without-what-only-a-laptop-does.md) (the tablet's Board, which still has no Dispatcher strip), [Android](../android.md#what-the-phone-does), [threat model](../threat-model.md#a-satellite-device)

## Context

A laptop lets a paired device control its Dispatcher behind a switch of that pairing, and the dashboard of another computer shows the controls (ADRs 0610, 0681).
The person asked for the same from the phone and the tablet: switching something on takes a confirmation on the device, switching off does not.

On the phone, the page is the part that knows what the person tapped, and it is also the part that could be wrong.
It may show what a laptop said a minute ago, and Android sees only the text of a request: the list of roles to have on.
Whether that list turns anything on depends on which roles are on at the laptop at that moment.

All pairings of a phone share the phone's one workspace, while a laptop has a Dispatcher setting for each of its own.
The phone's Board keeps one announcement of roles for each device, not for each of its workspaces.

## Decision

- **Agents has a section Dispatcher** under Automode, at every width, with one row for each laptop.
  An open row holds the dashboard's own component, `DispatcherElsewhere`, over the phone's data: roles, pinned clients, **Decides for you**, **Keep to** and the seven limits.
  Only the open row's laptop is asked, every 10 seconds.
- **The phone's page reads over its local server and changes nothing there.**
  `read/dispatchers` lists the laptops without asking any, and `read/dispatcher` asks one.
  A change goes only through Android, as every action on an agent does.
- **The laptop says what a change does.**
  While the PIN counts, the change goes at once, as automode does.
  Otherwise the phone reads the laptop's Dispatcher again and compares the change with that answer.
  A change that only switches off, lowers or changes nothing is sent; for any other, Android shows its PIN screen, and the change is sent once the PIN is entered.
- **What takes the PIN:** a role that is off there, **Decides for you**, a higher limit, 0 where it means no limit, another client for a role, and taking other devices' Tasks again.
- **The PIN screen names the change in Istaryo's words,** such as "Turn on Mend on Studio PC?".
  A role, client, switch or limit that the laptop does not have is refused before anything is asked, so no text of the page reaches that screen.
- **A laptop that takes no change says why,** first in its open row, with what to do: offline, paused, paired one way, or without **Let `<device>` control this Dispatcher**, which a laptop of an earlier release does not have.
- **A laptop with several shared workspaces has a row for each,** named by the workspace.
  The roles it last announced are shown for none of them, since nobody can tell which one they were for.

## Rejected alternatives

- **Let the page say whether a change needs the PIN.** A page with old roles, or one that was tampered with, would send a role that is off there as one that was on.
- **Take the PIN for every change.** The person asked that switching off stay quick, and stopping agents is the safe direction.
- **Let the laptop decide, by refusing what turns something on without a confirmed PIN.** The laptop cannot check a phone's PIN, and laptops of the release before would not ask.
- **A page of its own, or the strip on the tablet's Board.** The section stands beside Automode, the other thing a laptop does unattended, and a phone's Board is a list without a strip.

## Consequences

- Whoever holds an open Ranyar can switch off or lower a laptop's Dispatcher without the PIN, on laptops that let that device control it.
- A change without the PIN takes two requests to the laptop, one after the other.
  If the laptop's roles change between the two, about a second, a list of roles sent as switching one off can turn on again one that was switched off there meanwhile.
  The dashboard's own switches have the same gap.
- `remote_dispatch.devices` runs on the phone, so it reads the roles' names from `dispatch.store` and no longer imports `dispatch.status`, which needs much that the app does not carry.
- Clients and their order, temporary switches and running sessions stay on the laptop.

## Invalidation conditions

- If a laptop comes to judge a change by itself, for example by taking the roles to add and to remove instead of the list, then the phone's own reading before a change can go.
- If the Board announces roles for each workspace of a device, then the rows of a laptop with several can show what was last known.
- If people find that a pinned client or **Keep to** asks for the PIN without need, then those two can move to the changes that do not.

## Validation

On Linux:

- `test_android_satellite_dispatch.py`, against a laptop's own code and stores: switching off and lowering go at once; each change that turns something on or raises a limit is not sent and answers with its words; a page's old roles do not matter; names the laptop does not have are refused; a lost answer is told apart from a refusal; a laptop that cannot be asked says why and is not asked; the local server changes nothing; two workspaces of a laptop stand apart.
- `test_live_link.py`: the same over a real live link between two processes, refused until the laptop's switch is on.
- `AgentActionsTest`: the PIN is asked for with the laptop's answer, a cancelled PIN sends nothing, and while the PIN counts nothing is asked.
- `satellite-dispatchers.spec.ts`, in Chromium with a stand-in for Android, at a phone's and a tablet's size, and screenshots of both in light and dark.
- The app on an Android 16 emulator of a phone's size, linked through a local relay to a scratch laptop: refused with the reason, then allowed there; with the PIN asked every time, roles, **Decides for you**, higher limits and **Keep to** off each asked with their words, a cancelled PIN changed nothing and the right one made the change; switching off, lowering and **Keep to** on asked nothing; with the laptop gone, the page said that it is offline.

Not checked: a real phone or tablet, and a laptop that runs an earlier release.
