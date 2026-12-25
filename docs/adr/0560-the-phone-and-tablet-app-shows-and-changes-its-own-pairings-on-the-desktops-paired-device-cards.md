---
title: ADR 0560 — The phone and tablet app shows and changes its own pairings on the desktop's paired-device cards
description: From 768 px Ranyar's Devices page renders the desktop's Paired devices card over the phone's own pairings, read through a new read/peers view and changed through change/peer with the desktop's pause, end, forget and remove plus Sync now, through the data seam that now also covers lib/sync-api; the phone gives no agent grants, a phone keeps its short list, and pairing comes first only while nothing is paired.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Python on the phone's host and in Playwright with a fake phone at 1500×900 and 412×915; on 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data: Sync now, Pause and Resume worked; forgetting a pairing was not run there.
- Amends: [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) — the seam covers lib/sync-api's functions that return a promise as well as lib/api's
- Related: [ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md) (the page frame), [ADR 0020](0020-explicit-pairing-and-automatic-workspace-sync.md) and [ADR 0073](0073-remove-a-pairing-from-one-device.md) (pause, forget and one-sided removal), [ADR 0500](0500-one-workspaces-pairing-can-end-without-the-others.md) (ending one workspace), [ADR 0224](0224-a-dispatched-session-starts-only-after-its-claim-has-reached-the-paired-devices.md) (an exchange asked for now), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) and [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md) (the agent grants), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the phone's server), [Android](../android.md#what-the-phone-does); Feature T-2mgej, Task T-6r6ht, Artifact A-dbdje

## Context

The owner asked on 2026-12-21 for every Ranyar page to feel like the desktop on a tablet (Feature T-2mgej), and the chosen mix of Artifact A-dbdje puts the desktop's Devices and sync device cards on Ranyar's Devices page.
The coordinator decided that the pairing block (Scan QR code, Enter a code) shows first only while the phone has no pairing, and that phones keep their compact pages.

Before this change the Devices page listed only what `read/status` gives: each enabled, active pair's laptop, workspace, last sync and error.
The phone had no view of its pairings in the desktop's shape and no way to pause, end, forget or remove one; only the laptop could, so a laptop sold or reset stayed paired on the phone for good.

The desktop's card (`components/paired-devices.tsx`) reads and writes through `getPairedDevices` and `controlPairedDevice` in `lib/sync-api.ts`, not `lib/api.ts`.
ADR 0556's seam covers only `lib/api`, so inside Ranyar those calls would have gone to a laptop's `/api/sync/peers`, which the phone page never calls.
The phone's Python already holds the same `sync_pairs` module the desktop uses, with every pause, end, forget and remove and their confirmations.

## Decision

**From 768 px Ranyar's Devices page shows the desktop's Paired devices card over the phone's own pairings.**

- `read/peers` answers `sync_pairs.pairs(public=True)`: every pairing, paused and pending ones included, in the desktop's `PairedDevice` shape and without secrets or rooms.
- `change/peer` takes `{id, action}`.
  It pauses and resumes (`enabled`), ends one workspace here and on the laptop or here alone (`end`, `end_here`), forgets on both devices (`forget`) and removes from this device alone (`remove`), exactly as `POST /api/sync/peers/{id}` does, with the same `confirm: true` for the last four.
  `sync` asks that one enabled, active pairing for an exchange now; a state change restarts the pairing's attempt by itself, as on the desktop.
- The phone runs no agents and starts no sessions, so it gives a laptop no grant to answer or start them: `change/peer` refuses `lets_peer_answer` and `lets_peer_start`, and the card leaves those switches out.
- The card shows each device's name, fingerprint and platform, its state, the workspaces, the relay and the last sync with what it moved, and its actions menu gains **Sync now**.
  `PairedDevices` takes `syncNow`, `platform` and `grants` for that; the desktop passes none of them and is unchanged.

**The data seam covers lib/sync-api.**
`lib/data-source.tsx` merges `lib/sync-api`'s functions with `lib/api`'s, so `useApi()` gives `PairedDevices` and the grant switch the desktop functions on the desktop, and a `PhoneSource` answers them on the phone.
Every other `lib/sync-api` function refuses there without a request, as `lib/api`'s do.

**Pairing first only while nothing is paired.**
With no pairing the page opens on the QR scanner and the code field.
Once anything is paired, they wait behind **Pair another device** in the page's header.
On a tablet a pairing counts if `read/peers` lists it, so a paused pairing or one being forgotten keeps its card and its Resume or Remove.

**A phone keeps its short list:** each laptop syncing with it and when it last synced, without the card, and it does not read `read/peers`.

## Rejected alternatives

- **Passing the card its reader and writer as props.** It is ADR 0556's rejected store-per-component again; the grant switch writes through the same function, and the Agents page's Live reads the same list.
- **Re-exporting the pairing functions from `lib/api`.** `lib/sync-api` imports `lib/api`, so the re-export would make a module cycle.
- **Only Sync now and Forget on the phone,** as the Task named them. The desktop's menu would then offer actions that fail; the phone already holds each one with its confirmation, and Remove from this device is the only way off a laptop that is gone for good.
- **Agent switches shown read-only,** as A-dbdje's mix listed them. On the phone those switches would govern the phone's own agents and sessions, which it has none of; a disabled switch suggests a setting that does not exist. What a laptop lets the phone do is set on the laptop, and the start sheet says when it is off.
- **Deciding "paired" from `read/status` alone.** It lists only enabled, active pairs, so a paused pairing, or one being forgotten, would vanish behind the pairing block with no way to resume or remove it.
- **The card on phones too.** The Feature keeps phones' compact pages; the card's dense menu and relay line were made for a wider page.

## Consequences

- A tablet manages its pairings as the laptop does: pausing, ending, forgetting and removing act on the phone's own pairing, and forgetting tells the laptop when both reconnect.
- The desktop renders the same card with the same reads and writes; its specs for Devices and sync, Live, curation, simple pages and remote controllers pass unchanged.
- The satellite bundle also carries `lib/sync-api`.
- A phone in portrait gains no pairing actions; turned to landscape it is 768 px wide or more and shows the card.
- The desktop's card does not show the platform; only the phone passes `platform`.

## Invalidation conditions

- If the phone ever runs agents or hosted sessions, the grant switches return to its card and `change/peer` takes the grants, in a record that amends this one.
- If phones get the desktop's card, the short list goes and this record is amended.
- If pairings move out of `lib/sync-api` into `lib/api`, the seam's merge goes and the Amends link to ADR 0556 stays as history.

## Validation

- `tests/test_android_satellite.py::PushAndUpdateTests::test_the_devices_page_reads_and_changes_the_phones_own_pairings`: `read/peers` lists both pairings without secrets or rooms; Sync now asks one pairing; a pause keeps the pairing listed and drops it from `read/status`; Sync now waits for a resume; forget and remove refuse without confirmation and work with it; a grant and an unknown pairing are refused.
- `imprint/ui/tests/satellite-devices.spec.ts`, one worker: at 1500×900 the cards, platform, state and last sync, no switches, Sync now, Forget and Pause through `change/peer`, Pair another device and its code; a paused pairing alone keeps its card with Resume; unpaired opens on pairing without cards; at 412×915 the short list with pairing behind its action, no `read/peers`, and unpaired opens on pairing. Each test ends with no request for a laptop's `/api`.
- On 2026-12-21, after merging the Feature at dccc63b6: `npx tsc --noEmit`, eslint on the changed files and `npm run build` passed; with one worker, 69 tests in the satellite-devices, satellite, satellite-start, satellite-shell, satellite-seam, satellite-artifacts and satellite-artifact-viewer specs, and 84 in the desktop's sync, live, curation, simple-pages and remote-controllers specs, passed; `tests/test_android_satellite.py` passed 46.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- Not run on the APK or on the test tablet: that is Task T-ywpxe's device run, still to come.
