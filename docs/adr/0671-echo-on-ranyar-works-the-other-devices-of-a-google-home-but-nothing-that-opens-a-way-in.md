---
title: ADR 0671 — Echo on Ranyar works the other devices of a Google home, but nothing that opens a way in
description: Plugs, fans, air conditioners, televisions, blinds and vacuums follow fixed rules in the unlocked app. Machines with laundry or food in them and sensors only tell. Locks, garage doors, gates, alarm systems and cameras stay unregistered.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) — Ranyar registers most other devices too
- Amended by:
  - [ADR 0673](0673-echo-on-ranyar-tells-how-locks-and-alarm-systems-are-and-may-secure-but-never-open-them.md) — locks, doors, garage doors, gates and alarm systems are told of, locked, closed and turned on
  - [ADR 0674](0674-a-plug-that-is-named-a-lamp-is-one-of-the-lights-for-echo-on-ranyar.md) — a plug that is named a lamp is a light
- Related: [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) (what needs no PIN), [ADR 0651](0651-echo-itself-refuses-an-order-that-nothing-in-istaryo-can-carry-out.md) (what Echo refuses), [ADR 0654](0654-echo-on-ranyar-sets-the-heating-of-a-google-home.md) (the heating), [ADR 0655](0655-echo-on-ranyar-asks-a-speaker-for-music-with-an-automation-that-runs-once.md) (music), [threat model](../threat-model.md#a-satellite-device)

## Context

Ranyar asked Google for lights, thermostats, temperature sensors and speakers.
A person asked for everything that Google's Home library supports (T-219gn).

The library has well over a hundred kinds of devices.
Some of them open a home, watch it or can do harm when nobody is there.
A command comes from whoever the microphone hears, a television included, and speech recognition mishears words.

## Decision

- **Three groups.**
  - Echo works plugs, fans, air purifiers, extractor hoods, air conditioners, televisions and what plugs into them, coffee makers, air fresheners, blinds and curtains, and robot vacuums.
  - Echo only says how washing machines, dryers, dishwashers, ovens and the sensors for humidity, air quality, movement, contact, smoke and leaks are.
    Such a machine is started beside it, with the laundry or the food in it.
  - Ranyar does not register locks, doors, garage doors, gates, alarm systems, doorbells, cameras, water valves, sprinklers, car chargers, kettles, cooktops and heaters.
    Google's library then never shows it one.
- **What a plug or a blind is called counts too.**
  One named after a door, a gate, a lock, an alarm or a garage, or that stands in a garage, may open one, so Echo leaves it alone and says why.
- **Only in the unlocked app,** or while the PIN counts, as music.
  That covers questions too: whether somebody moves in the hall is nothing to tell a stranger.
- **Fixed rules on the device match the words,** as for lights.
  A word for the kind of device, or the device's own name, has to be in the sentence.
  A room alone means its lights.
  With several devices that fit, Echo asks which.
- **What the words do not find goes on.**
  A question or a start with more words than the device, such as "how long does a turkey take in the oven", goes to Chat.
  "I found no light called TV" ended the search before.
  Now another kind of device may have that name, and only when none has does Echo say what it did not find.
- **Echo says that something is done only after the device took it.**
  A vacuum and a player answer a command with a status, which is checked.
  A blind takes a while, so Echo says that it is opening.
- **An air conditioner is set only while it cools,** from 16 to 30 °C.
  Echo does not change what mode it is in.

## Rejected alternatives

- **Register everything and refuse by rules.**
  A missing rule would then open a door. What is not registered cannot be reached by any mistake in Ranyar.
- **Hand the sentence to a speaker's assistant,** as for music.
  It knows every device, the locks included, and tells nothing back.
- **Start washing machines and ovens too.**
  The library can. Nobody hears what a tablet starts in an empty home.
- **Clean one room.**
  Which rooms a vacuum knows is not in what Google documents for apps, so "vacuum the kitchen" goes to Chat instead of cleaning the whole home.

## Consequences

- Who connected a home before has to tap **Change what Ranyar may use** once, as Google asks for each kind of device.
- A device whose maker gives Google less, such as a blind without a position, takes fewer commands; Echo says which it cannot do.
- "Everything" is not everything: locks, doors and cameras wait for a decision of the owner on what they may do and when.
- Until Google approves Ranyar for these kinds as well, this works for accounts on the test list only.

## Invalidation conditions

- The owner decides that Echo may work a lock, a garage door or an alarm, with a confirmation that a voice in the room cannot give.
- Google documents cleaning by room for apps.

## Validation

- `GadgetsTest` holds the sentences: what each device is told, what only tells, what is left alone and what goes to Chat.
- `LightsTest` covers that nothing of this is done or told in the locked app, and that lights keep their commands.
- The app compiles, and these tests pass, with the library and without it.
- Not run yet: any of these devices for real.
