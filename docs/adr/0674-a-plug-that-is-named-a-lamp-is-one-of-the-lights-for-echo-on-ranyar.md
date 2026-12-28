---
title: ADR 0674 — A plug that is named a lamp is one of the lights for Echo on Ranyar
description: A lamp on a smart plug counts among the lights of its room when its name says that it is one. A room's lights are all of them, and a named lamp that Ranyar does not know never changes another light.
---

- Status: Accepted
- Date: 2026-12-28
- Scope: the Android app, Istaryo Ranyar
- Amends:
  - [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) — a plug that is named a lamp is a light too, and a room comes before a light that is only called like it
  - [ADR 0671](0671-echo-on-ranyar-works-the-other-devices-of-a-google-home-but-nothing-that-opens-a-way-in.md) — such a plug needs no PIN, as no light does
- Related: [ADR 0673](0673-echo-on-ranyar-tells-how-locks-and-alarm-systems-are-and-may-secure-but-never-open-them.md) (what may open a way in), [threat model](../threat-model.md#a-satellite-device)

## Context

A bedroom has a lamp and a night light, and the Google Home app shows both as lights.
Echo switched only the night light, whether the person named the lamp, the night light or the bedroom lights (T-cb5yr).

Two things came together:

- Google hands Ranyar such a lamp not as a light but as what it is plugged into.
  In the Google Home app a person can set a plug's type to **Light**, and [Google's assistant then counts it among the lights](https://support.google.com/googlenest/answer/9921419).
  The library does not tell Ranyar about that choice: in a real home such a plug came with the same type, traits and tags as every other plug.
- When no light was called "bedroom lamp", the rules took the words for the room, and the only light known there followed.

## Decision

- **A plug whose name says lamp, light, bulb, spot, lantern or LED is one of the lights.**
  It follows "turn off the bedroom lights", and like any light it needs no PIN.
- **Not where it may open a way in.**
  A plug in a garage, or with a door, a gate, a lock or an alarm in its name, stays left alone by the rule of ADR 0671, lamp or not.
- **"The bedroom light" and "the bedroom" are all the lights there,** unless a light has exactly that name.
  Before, a light called "Bedroom lamp" was taken for them.
- **"The bedroom lamp" is one lamp.**
  Where no light fits it, Echo says so and changes nothing, or finds another device of that name.
- **The app's log counts what it cannot place:** how many lights are plugs, and how many devices are of no kind that Ranyar knows, without their names.

## Rejected alternatives

- **Count every plug in the room.**
  "Turn off the bedroom lights" would then cut the power to a computer or a heater.
- **Ask for the PIN for a lamp on a plug.**
  The same words would work for one lamp of a room and not for the other.

## Consequences

- A lamp on a plug with a name like "Corner" is a plug to Echo: it takes its own name and the unlocked app, until the person renames it.
- Whoever holds the locked device can switch what a person named a lamp, whatever hangs on that plug.

## Invalidation conditions

- Google's library tells which type the person chose for a plug.

## Validation

- `LightsTest` covers a room with two lights, one of them called like the room, the same room without its lamp, and which names of plugs count.
- Read in that home, with 33 devices: 14 plugs, two of them named a lamp or a light, and four other lights.
  With this rule Ranyar finds six lights, as many as the Google Home app lists, and both of the bedroom.
- Not run yet: switching them by voice there.
