---
title: ADR 0654 — Echo on Ranyar sets the heating of a Google home
description: Thermostats join the lights that Echo reaches through Google's Home APIs, by the same fixed rules, from 5 to 30 °C, and one that cools is never made to heat.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) — Ranyar also registers thermostats, and changes their temperature and mode
- Related: [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) (what needs no PIN: the heating joins the lights there), [ADR 0650](0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md) (Echo asks for what is missing), [ADR 0651](0651-echo-itself-refuses-an-order-that-nothing-in-istaryo-can-carry-out.md) (what Echo refuses), [threat model](../threat-model.md#a-satellite-device)

## Context

Echo switched lights, and the owner asked it to "set the heating to 24 degrees or 5 degrees".
It said that it cannot.

The library that Ranyar uses for the lights has a thermostat with a heating setpoint, a cooling setpoint and a mode, in hundredths of a degree Celsius.
Some thermostats only heat, some also cool, and not all can be turned off through it.
A wrong temperature costs money and can let pipes freeze, and nobody notices it at once as they do a light.

## Decision

- **Thermostats join the lights.**
  Ranyar registers that device type with its thermostat and display-unit traits, and still no lock, door, camera or plug.
- **The rules are those of the lights:** fixed forms on the device, a name before a room before part of both, one thermostat needs no name, and Echo asks when several fit or the temperature is missing.
  A sentence is about the heating when it says so, or when its temperature says "degrees"; "set the bedroom to 21" stays the lights'.
- **From 5 to 30 °C,** and less where the thermostat's own limits are narrower.
  Outside it nothing changes and Echo says so.
  "Up" and "down" are one degree.
- **The unit is Celsius** unless the person says Fahrenheit or the thermostat shows it.
- **The mode changes only from off to heating,** when the person names a temperature or says "on", and Echo says that it is on now.
  A thermostat set to cooling stays as it is, and Echo says what it is set to.
- **It needs no PIN after "Listen Echo",** as the lights: the same range holds for whoever speaks, and the thermostat on the wall has no PIN either.

## Rejected alternatives

- **The raise and lower command of the thermostat** for "up" and "down".
  It moves by what the device makes of it; a setpoint that Echo names can be said back.
- **Set the cooling setpoint too.**
  "Set the heating to 24" in a home that cools is more likely a mistake than an order to cool.
- **Refuse a temperature while the thermostat is off.**
  Someone who asks for 21 degrees wants it to heat, and Echo says that it turned it on.

## Consequences

- Until Google approves Ranyar for thermostats as well, the heating works for accounts on the test list only, as the lights do.
- Whoever the device hears can change the heating within the range, and hear what a thermostat measures.
- Echo says that a thermostat is set once Google has taken the change; a thermostat on a battery may follow later.

## Invalidation conditions

- If people ask Echo to cool, then it gets words and a range of its own.
- If a thermostat without a heating setpoint is common, then the rules learn its modes.

## Validation

- `HeatingTest` holds the sentences: names, rooms, the ways a recognizer writes a temperature, both units, the range, each mode, and what is left to Chat.
- `LightsTest` covers what Echo asks for and that a room is its lights without "degrees" and its heating with them.
- The app compiles, and these tests pass, with the library and without it.
- Not run yet: a real thermostat.
