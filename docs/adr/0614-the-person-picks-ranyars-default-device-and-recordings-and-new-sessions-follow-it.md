---
title: ADR 0614 — The person picks Ranyar's default device, and recordings and new sessions follow it
description: Ranyar's Devices page writes the home device setting sync.home_device, live requests keep falling back to the laptop seen last, and the same laptop also transcribes the phone's recordings and is the one New session opens on.
---

- Status: Accepted
- Date: 2026-12-25
- Scope: Istaryo Ranyar, and any satellite with `sync.home_device` set
- Amends: [ADR 0514](0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md) — which laptop a stopped recording names first
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (the home device), [ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md) (New session), [ADR 0573](0573-ranyar-keeps-its-theme-on-the-phone-and-androids-bars-follow-the-page.md) (settings kept on the phone), [Devices](../android.md#page-by-page)

## Context

The owner asked for a default device in Ranyar instead of one the app picks by itself, with today's choice kept while none is set (T-kf07j).

[ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) already lets a satellite prefer one laptop, by its fingerprint in `sync.home_device`.
Ranyar had no way to set it, so with two laptops paired each request went to whichever was heard from last, and Ask's list of chats changed with it.
Recordings and **New session** did not read the setting: a stopped recording named the laptop seen last, and the sheet opened on the first laptop that allows starts.

## Decision

- **Devices has a Default device card** once at least two laptops sync with the phone.
  It offers **Automatic** and each laptop, and writes `sync.home_device` on the phone; Automatic empties it.
- **The phone offers only what can answer:** paired devices that sync with it now and are not satellites themselves.
  It refuses any other fingerprint.
  A default that is paused or no longer paired shows as Automatic, which is how the phone then behaves; the setting stays, so resuming the pairing brings the choice back.
- **Live requests are unchanged.** Ask, Search, shares, Notes help and the memory on Home go to the default device while it is online and serves the request, otherwise to the laptop seen last.
  A chat already kept on another laptop goes on there.
- **A stopped recording names the default device first,** when that laptop syncs recordings, whether or not it is online, and waits for it.
  The person can still name another.
- **New session opens on the default device** when it lets the phone start sessions, unless the person opened the sheet from another device.

## Rejected alternatives

- **Ask only the default device, and report it offline otherwise:** a sleeping laptop would take Search and Ask with it while another could answer. The owner called today's choice fine.
- **A separate setting for recordings:** two defaults to keep in step for one question, which laptop does the phone's work.
- **Clear the setting when its pairing ends:** pairing the same laptop again would lose the choice, and the phone already ignores a fingerprint it is not paired with.

## Consequences

- Ask lists the default device's chats as soon as the person picks it.
- A recording can wait for a default device that is switched off while another laptop is on, as it could before for the one seen last. Recordings says which laptop it waits for and offers another.
- With one laptop paired the card is absent, because every choice gives the same laptop.

## Invalidation conditions

- If a satellite asks several laptops at once, then one default no longer describes who answers, and this record is reopened.

## Validation

- Python: `test_android_satellite.py` covers the offered laptops, the refused fingerprints, a paused default and Automatic; `test_recordings.py` covers which laptop a recording names. `test_live_link_home.py` already covered the preferred home device and the fallback.
- Playwright: `satellite-devices.spec.ts` covers the card, a choice the phone could not keep, and Ask's chats after a change; `satellite-start.spec.ts` covers the device New session opens on.
- Not run on a device.
