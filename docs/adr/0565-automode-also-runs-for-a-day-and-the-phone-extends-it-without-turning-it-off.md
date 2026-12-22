---
title: ADR 0565 — Automode also runs for a day, and the phone extends it without turning it off
description: Ranyar turns on automode for 1, 8 or 24 hours and can add time to its end, up to 24 hours from the latest confirmation.
---

- Status: Accepted
- Date: 2026-12-22
- Amends: [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) — how long automode runs and how the phone extends it
- Related: [Android](../android.md#page-by-page), [Live](../agents/live.md), Task T-s6prv

## Context

The person asked for a day of automode and a way to extend it.
Ranyar offered an hour or eight.
Once automode was on, the phone offered only **Turn off**.
Turning it off and on again left a gap and lost the time still to run.

## Decision

**Automode** heads the phone's Agents page, above Running, with one compact row per online device: its name and state, then its actions.
For each device that lets the phone turn it on, it offers **1 h**, **8 h** and **24 h**.
While it is on, the row shows when it ends, **Extend**, a menu of **+1 h**, **+8 h** and **+24 h**, and **Turn off**.
Android asks the person to confirm each action.

The live link keeps the `automode` op.
The phone sends `{on: true, hours}` to start and adds `extend: true` to extend.
The device checks both of its switches for that phone each time.
It takes only 1, 8 or 24 whole hours.

Under the same lock as **Turn off**, the device adds the hours to the current end for that phone, up to 24 hours from now.
It keeps the original start and device name and never brings the end forward.
If automode has already ended or is off, the device starts it for the chosen hours from now.

[ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) ruled out automode without an end because it would outlive the person's attention.
The cap keeps every hour of automode within a day of a choice the person confirmed.

## Rejected alternatives

- **Extend restarts the time from now.** It is what an older device does with an extension, but an extension of 1 hour would then cut a longer time still to run.
- **Extend adds without a cap.** Repeated extensions would leave automode on for days after the person last confirmed it, which ADR 0554 ruled out.
- **A fourth choice, until turned off.** ADR 0554 rejected an automode without an end; a day the person can extend keeps the end in sight.
- **Extend as three more buttons beside Turn off.** The row then wraps to three lines on a phone; the person asked for a compact section near the top.

## Consequences

The person can keep automode on without a break.
One confirmation can now let the device allow requests for a full day.
Either switch still ends it at once, as does **Turn off** on either device.

An older device that knows automode refuses 24 hours.
For 1 or 8 hours it ignores the unknown `extend` key and starts afresh for those hours.
That can shorten automode, but can never lengthen it beyond what the person confirmed.

## Invalidation conditions

If the phone must guarantee that **Extend** never shortens automode even on an older device, then the device must advertise support before the phone offers it.

## Validation

On Linux under WSL, the Automode tests in `tests/test_automode.py` and `tests/test_live_link.py` passed, including requests between two devices over a test relay.
They cover the durations, the end and its cap, an extension after expiry, the two switches and malformed requests.
At 412×915, `imprint/ui/tests/satellite-agents.spec.ts` checks that Automode heads the page, a device's row stays one row with 44 px targets, and the bodies the phone sends to turn on for 24 hours, extend by 8 and turn off.
The Android build and a real phone were not checked.
