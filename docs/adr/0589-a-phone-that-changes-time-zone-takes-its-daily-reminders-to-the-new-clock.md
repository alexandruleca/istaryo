---
title: ADR 0589 — A phone that changes time zone takes its daily reminders to the new clock
description: When Ranyar's phone enters another time zone, reminders that repeat at a time of day in the zone it left keep that time on the new zone's clock, on every paired device, and alerts on the phone read in its own zone.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: The Android app; the change on a real device is Task T-vbhfc
- Amends: [ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md) — a reminder repeating at a time of day no longer keeps the zone it was made in once the phone leaves that zone
- Related: [ADR 0515](0515-reminders-sync-between-paired-devices.md) (reminders sync), [ADR 0524](0524-the-android-app-rings-synced-reminders-with-one-exact-alarm.md) (the phone's alarm)

## Context

The bridge set `TZ` once, when the app's process started.
After the phone changed zone, "every day at 9:00" still rang on the old zone's clock, and alerts showed the old clock (Task T-rqe26).
Setting `TZ` again is not enough.
Each entry stores the zone it was made in, and `schedule.next_occurrence` and the alert's text use that stored zone; `schedule.local_zone_name` also remembers the device's zone for five minutes.
The Task asks that a daily reminder move to the new zone's clock.

## Decision

**The phone's zone change moves the reminders.**
A manifest receiver for `ACTION_TIMEZONE_CHANGED` calls the bridge's `set_zone` and then `Alarms.refresh`.
`set_zone` sets `TZ`, drops the remembered zone and calls `schedule.move_reminders`.
Each scheduled reminder that repeats daily, on weekdays or weekly, and whose stored zone is the one the phone left, takes the new zone and keeps its next date and time of day there.
One whose time has already passed there fires at once, marked late; one already due fires as it stands and follows the new clock afterwards.

**Everything else stays.**
One-time reminders, timers and intervals are instants.
Jobs and questions run on the device that made them.
A reminder kept in a third zone was put there on purpose.

**The move is an ordinary change.**
It takes a new change stamp and asks for an exchange, so paired devices ring the reminder at the same moment as the phone.

**The phone remembers its zone in `phone-zone.txt`.**
Every start compares it, so a change while the app was stopped is noticed too.
The zone is written after the move, so a move that failed is tried again.

**Alerts on the phone read in the phone's zone,** whatever zone the reminder was made in.

## Rejected alternatives

- **Only set `TZ` again and refresh.** Entries carry their own zone, so no reminder made on the Reminders page would move.
- **Compute occurrences in the phone's zone without changing the entry.** An occurrence's time is its identity between devices ([ADR 0515](0515-reminders-sync-between-paired-devices.md)), so Done on the phone would no longer clear the laptop's alert.
- **Restart the process.** It would end a recording or an open page, and the stored zones would stay.

## Consequences

- A daily reminder follows the person who carries the phone, and a laptop left at home rings it at the phone's time.
- If a laptop fires the reminder before it hears of the move, its newer change wins and the reminder returns to the old zone until it is edited or the zone changes again.
- A reminder made on purpose in the zone the phone is leaving moves too.
- A zone without a name, such as `GMT+02:00`, moves nothing.
- A notification already on screen keeps its text.
- The first start after the update only records the zone.

## Invalidation conditions

- If a person needs a reminder to keep one zone's clock while they travel, then an entry records whether it follows the phone, and this record is amended.
- If offline moves are often undone by a laptop's firing, then the zone gets a change stamp of its own, and this record is amended.

## Validation

On Linux, `tests/test_android_satellite.py` moves a daily reminder from Bucharest to New York in a living process, and checks its alarm, its alert text, the next day's occurrence and its new change stamp.
It also checks what stays, a time already passed in the new zone, a change while no process ran, a move that failed and a zone without a name.
The Android JVM tests pass; they do not run the receiver.
The receiver on a real device is unverified (Task T-vbhfc).
