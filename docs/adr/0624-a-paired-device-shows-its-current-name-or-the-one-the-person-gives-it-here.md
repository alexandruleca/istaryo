---
title: ADR 0624 — A paired device shows its current name, or the one the person gives it here
description: Every authenticated greeting and paired exchange brings the name the other device has now, and the person can give a paired device a name of their own, which stays on the device where they gave it and outside every text that leaves it.
---

- Status: Accepted
- Date: 2026-12-25
- Scope: Checked in Python with two devices over a local relay, in Playwright with mocked pairings at 1280×800 and 1500×900, and in the Android app's unit tests; not yet run on a phone or tablet.
- Related: [ADR 0020](0020-explicit-pairing-and-automatic-workspace-sync.md) (pairing), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (the live link), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (records name the asking device), [ADR 0560](0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md) (the paired-device card in Ranyar), [paired devices](../sync.md#names-of-paired-devices); Task T-116jv

## Context

On 2026-12-25 the owner asked to rename a linked device.
Their tablet had been paired under its long default name.
They had since changed the name in the tablet's settings, and the laptop still showed the old one.

A pairing kept the host name its peer gave when it was made, in `peer.hostname`, and nothing changed it.
The one exception was an Android device saved as `localhost`, whose name a live hello replaced.
The Agents page already took the name from the live hello, so one device could appear under two names.
Android's Python runtime also read the device's name once, when Ranyar's process started.

The saved name is read in many places: the paired-device card and its switches, Reminders, the default device, removal messages and the Dispatcher's reasons for waiting.
Some of those texts leave the device: a record of an action names the asking device, a refusal is sent to it, and a session that could not start gives its reason on the Task, which every paired device reads.

## Decision

**A device's own name follows it.**
Both sides say their current name in the paired exchange, before any data, and the live greeting carries it as before.
Each is authenticated by the pair's secret and checked against the paired fingerprint.
When the name differs from the saved one, it is written to every pairing with that device.
A blank name and `localhost` change nothing.
Ranyar reads the name in Android's settings each time its sync starts.

**The person can give a paired device a name here.**
**Rename…** in the card's actions menu, `istaryo sync rename` and the `name` action of `POST /api/sync/peers/{id}` set it, in Ranyar as on the desktop.
It applies to every pairing with that device, takes up to 64 characters, and lasts until the person clears it; pairing again keeps it.
A new name of the device's own is still saved beside it, for the day the given one is cleared.

**A given name stays where it was given.**
`peer.hostname` stays the name this device shows, so every page reads what it read before, and `peer.own_name` holds the device's own while a name is given.
This device's pages and messages show the given name, and so does a browser that controls agents through this device.
What another device may read uses the own name: records of its actions, refusals sent to it and reasons written on a Task.

**A new name leaves the live link open.**
The link's plan carries both names outside its comparison, so a rename changes them in place, and no grant changes with a name.

## Rejected alternatives

- **Only following the device's own name.** It answers this request, but two devices of the same model keep the same name, and a computer's host name is often not one the person would choose.
- **Only a name given here.** The person would have to rename the device on each of its laptops after having renamed it in its own settings.
- **Syncing the given name to the other devices.** A name is one person's label for a device, and a workspace may be shared with a colleague, who would then read it.
- **The given name in records and refusals too.** A conversation's "From …" line, the copy of a message on a Task and a refusal are read on other devices.
- **A separate field for the given name, which each reader prefers.** Every reader of the saved name would need the change, and one that was missed would show the old name.

## Consequences

- A tablet renamed in Android's settings shows its new name on a laptop after the next exchange, about a minute after its sync starts, or at the next live hello.
- An older release sends no name in the exchange. The device that opens the paired room still reads it in the greeting; the other one learns it from the live hello.
- A paired device can change what it is called at any time, which it could do before on the Agents page. The card keeps showing its fingerprint, which it cannot change.
- Some computers take their host name from the network, so their name may change with it. A given name covers them.
- Artifacts looked up a paired device's name under keys that pairings do not have, and showed none; they now use the same names.
- On a phone, Devices keeps its short list, without the card or its **Rename…**.
- `@device` addresses on the Board keep using the name each device gives itself.

## Invalidation conditions

- If a paired device is seen to change its name to pass for another one, then a new name needs the person's approval before it shows.
- If people want one name for a device on all their own devices, then the given name needs a synced record that a shared workspace does not carry.

## Validation

- `tests/test_sync_pairs.py`: both sides take a new name in an exchange, also with nothing left to sync; an older release is named by its greeting; a given name covers every pairing, survives pairing again and a new own name, never reaches the other device, shows on Artifacts, and clears; the API and the command refuse what is no name.
- `tests/test_live_link.py`: a new name and a given one change an open link in place; an action's record and a refusal say the own name.
- `tests/test_satellite_sync.py`, `tests/test_automode.py` and `tests/test_android_satellite.py`: the hello, the Dispatcher's reasons, Automode and Ranyar's own pairings.
- `imprint/ui/tests/sync.spec.ts` and `imprint/ui/tests/satellite-devices.spec.ts`: the dialog on the desktop and on a tablet, with 44 px controls.
- The Android app compiles, and its unit tests pass.
- Not run: the rename on a real tablet and on macOS.
