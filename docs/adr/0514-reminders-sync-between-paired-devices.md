---
title: ADR 0514 — Reminders sync between paired devices
description: Reminders, timers and scheduled entries become a dataset paired devices exchange like core memories; an alert marked done on one device is done on all, reminders and timers alert on every device, and jobs and questions fire only on the device that made them.
---

- Status: Proposed
- Date: 2026-12-19
- Related: [ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md) (reminders, device-local today; accepting this record amends it), [ADR 0384](0384-times-a-paired-device-sends-are-held-to-a-day-past-this-devices-clock.md) (times a paired device sends), [ADR 0510](0510-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (the satellite), [ADR 0512](0512-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md) (push), [dashboard](../dashboard.md)

## Context

The person sets reminders by chat, by voice with Echo or on the Reminders page ([ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md)).
They live in `data/schedule.sqlite3`, "device-local, never synced, outside every workspace" (`schedule.py:1-5`).
There are four kinds: a `reminder` at a time, a `timer` that counts down, a `job` that submits an allow-listed queue command, and a `prompt` whose answer is a new chat reply.
Each occurrence fires once (`UNIQUE(entry_id, occurrence_at)`), and its alert stays until the person marks it done or snoozes it.

A reminder set on the laptop never reaches the phone, the device the person carries.
On 2026-12-19 the person chose to sync reminders between devices, with the rule that done on one device is done on all.

## Decision

**Reminders travel like core memories.**
Reminders become the extra dataset `reminders`, sent only to a peer whose handshake offers it.
Like core memories and skills, they belong to no workspace, so every paired workspace's sync carries them.
An entry is one record, and its newest change wins: an edit, a pause or a deletion on any device holds on all of them.
Deletions use the existing deletion records, so a deleted entry does not return from a device that was offline.

**Done on one device is done on all.**
Each occurrence's alert is one record, keyed by its entry and its time.
Marking it done on any device marks it done everywhere, and a later snooze from a device that had not heard yet does not reopen it.
A snooze changes the alert's next time on every device.
An occurrence fires at most once per device.
A newer edit from a device that had not fired it yet can bring the entry back at that time; the device that fired it then moves the entry on as the firing did, without alerting again, and marking that alert done finishes a one-time entry.

**Where each kind fires.**

- A `reminder` or `timer` alerts on every device that holds it: a notification on the phone, and the dashboard's toast and desktop notification on a laptop.
- A `job` fires only on the device that created it, because its queue command acts on that device's data. The other devices show it as belonging to that device.
- A `prompt` is answered once, by the device that created it. The other devices show the alert and say where the answer is, because chats do not sync.
- A satellite makes no jobs and no prompts: its schedule refuses a job (`schedule.create`), and its Reminders page lists, marks done and snoozes but creates nothing, so a prompt never runs on a phone.

The phone schedules alerts with exact alarms, which work offline and need no push.
The APK is installed directly, so it is not subject to Google Play's limits on exact alarms.

**Times are bounded.**
The change stamps a paired device sends are held to a day past this device's clock ([ADR 0384](0384-times-a-paired-device-sends-are-held-to-a-day-past-this-devices-clock.md)).
An entry's due time is the person's data and is kept as sent.
An occurrence that came due while a device was off fires once there, marked late, unless another device already marked it done.

## Rejected alternatives

- **Keep reminders device-local.** A reminder set on the laptop would never ring on the phone, the device that is with the person.
- **Let the laptop send each reminder to the phone by push when it comes due.** It needs a laptop online at that moment, and a reminder must ring offline too.
- **Run jobs on every device that holds them.** The command would run once per device, each on its own data.

## Consequences

- A reminder made anywhere rings on the phone and on the laptops, and dismissing it once clears it everywhere.
- Two devices that ring for the same occurrence show the same alert, so marking it done on one clears it on the other at their next exchange.
- The schedule database gains change stamps, alert records and deletion records, and older releases neither send nor take reminders until they update.
- A job made on the phone is not possible, because a satellite runs no queue.

## Invalidation conditions

- If the person finds alerts on several devices noisy, then a per-device choice of which kinds ring there is added, and this record is amended.
- If chats start to sync, then a `prompt`'s answer is shown on every device, and this record is amended.

## Validation

Proposed: the dataset and the phone's side are built; laptops do not yet show which device a job or a prompt belongs to.
The schedule's storage and firing rules were read in `schedule.py` on `dev` at 31ebc441 on 2026-12-19.
Task T-zre8m built the dataset (`schedule.py`, the `reminders` extra in `sync_delta.py`); Task T-ryb7q built the phone's alarms ([ADR 0523](0523-the-android-app-rings-synced-reminders-with-one-exact-alarm.md)).
On Linux (WSL2):
- `tests/test_reminders_sync.py` makes an entry on one device and finds it on the other; carries an edit and a deletion; keeps done on both and does not let a late snooze reopen it; moves a snooze on every device; does not fire again when a newer edit from a device that had not fired arrives after the other fired, so a one-time entry stays fired until done and a repeating one moves to its next time; fires an occurrence missed while off once, late, unless already done; runs a job or prompt only on the device that made it and refuses a job a peer could make this device run; keeps a deleted alert gone after reopening; holds a received change stamp to a day past this clock; and sends nothing to a peer that does not offer reminders.
- `tests/test_schedule.py::test_a_satellite_cannot_schedule_a_job`.
- `tests/test_android_satellite.py` rings a laptop's reminder once on the phone, carries done back and never rings a queue job.

On an Android 16 x86_64 emulator on 2026-12-19, a reminder made on a paired scratch laptop rang on the phone, and Done there reached the laptop at the next exchange (ADR 0523's Validation).

Not built: the other devices' label for a job or a prompt another device made.
Entries and alerts carry `created_on`, but the dashboard's Reminders page and alert toasts do not read it: a job's alert from another device reads "Queued." and a prompt's "The answer is in a new chat." (`alertDescription` in `imprint/ui/src/lib/schedule.ts`), as if this device had run them.
The phone says a prompt was answered on the device that asked, but lists another device's job alert without naming that device.
