---
title: ADR 0672 — Ranyar's settings are one page whose list says how each stands
description: Everything a person can set in Ranyar moves from Devices and Ask to one Settings page, a list that says how each part stands now, with the open part beside it on a tablet and in its place on a phone; Devices keeps the paired laptops.
---

- Status: Accepted
- Date: 2026-12-28
- Scope: the Android app, Istaryo Ranyar, on phones and tablets
- Amends: [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) — Settings is a page of its own, beside Devices in the sidebar and the rail and under More
- Related: [ADR 0560](0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md) (Devices), [ADR 0614](0614-the-person-picks-ranyars-default-device-and-recordings-and-new-sessions-follow-it.md) (the default device), [ADR 0670](0670-the-persons-own-server-answers-ranyars-chat-first-with-what-a-laptop-finds-in-their-memory.md) (a server of the person's own), [Android](../android.md#page-by-page)

## Context

Each new setting of Ranyar got its card where there was room.
Devices held the pairings and, below them, the default device, theme and size, Echo's voice, where Echo shows, Listen Echo, the floating button, Google Home, the PIN, notifications and updates.
Ask held the model on the device, the person's own server or provider, and which of them goes first.

So the answer to "who answers me?" was on two pages, and most cards had to be scrolled to before they said whether they were on.
The owner asked for one place for all settings (T-cv1hd) and chose from three layouts, shown as screenshots on example data.

## Decision

- **One Settings page has every setting of the app.**
  Its parts are Who answers, Echo, Google Home, Notifications, Appearance, PIN and Updates.
  Devices keeps the paired laptops and pairing, and is the list's last row.
- **The list says how each part stands now,** such as "Connected · 2 devices" or "Counts for 30 minutes".
  The page reads each state once and gives it to both the list and the open part, so the two cannot disagree.
- **A part opens beside the list from 768 px, and in its place on a phone,** as in Android's own settings.
- **Who answers shows the order in which Ranyar asks,** the first one first: the person's own server, a laptop, the model on the device or a provider.
  `satellite_home.py` decides that order; the page only shows it.
- **Listen Echo and the floating button have a switch in the list.**
  A switch that Android does not allow yet asks Android and opens Echo's part, which says what is missing and has the button for it.
  Android's own settings lead back to that part too, behind the PIN.
- **A setting that a device cannot have is left out,** as before: no Google Home without Google's library, no model where the processor cannot run it.
- **Ask keeps one way in,** "Change who answers", where it matters that nobody can.
- Earlier records that name Devices as a setting's place now mean Settings.

## Rejected alternatives

- **All cards on one long page.** It is the old page with a new name: the person scrolls to learn what is on.
- **Sections named after the devices.** Most settings belong to this phone or tablet, so nearly everything would be in one of them.
- **Settings that also change the laptop.** The laptop's settings page has its own checks and asks its own questions; changing them from a phone would need a grant of its own.

## Consequences

- A new setting needs a part, or a card in one, and a short line for the list.
- The page keeps asking while it is open: every two seconds for Listen Echo when it is on, every three for an update and for who answers, since a laptop comes and goes.
- People who knew the old places find Devices without them; the gear and More have the new page.
- Google's consent screen returns to Google Home in Settings.

## Invalidation conditions

- The list grows past what a phone shows on two screens, so that the parts need groups.
- A device lets a paired phone change its settings, so that Settings covers more than this device.

## Validation

- `satellite-settings.spec.ts` covers the list at 360, 800 and 1280 px, the search, both switches, each part and what the host is told, and that a phone returns to the row it came from. It also covers a laptop that comes online while the page is open, a download that ends while another part is, and turning the device with a half-typed key.
- `satellite-devices.spec.ts` covers what is left on Devices; `satellite-shell.spec.ts` the ways to Settings; `satellite-ask.spec.ts` the way from Ask.
- `test_android_satellite_home.py` covers the order in which Ranyar asks, which Who answers shows.
