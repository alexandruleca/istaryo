---
title: ADR 0524 — The Android app rings synced reminders with one exact alarm
description: The phone runs the schedule's own firing in Python and sets one exact alarm at its next wake; each new alert is a notification with Done and Snooze, every change to the schedule, a synced one included, sets the alarm again, and done or snoozed there travels at the next exchange.
---

- Status: Amended
- Date: 2026-12-19
- Scope: The Android app
- Amended by: [ADR 0682](0682-ranyars-private-notifications-are-secret-ones-under-a-short-line.md) — what a locked device shows of a reminder
- Related: [ADR 0515](0515-reminders-sync-between-paired-devices.md) (reminders sync), [ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md) (the scheduler thread), [ADR 0523](0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md) (the exchange job), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the unlocked Activity)

## Context

[ADR 0515](0515-reminders-sync-between-paired-devices.md) syncs reminders, timers, jobs and questions between paired devices, and says a reminder or timer alerts on every device that holds it, the phone with exact alarms.
On a laptop, a scheduler thread in the API process sleeps until `schedule.next_wake()`, fires with `schedule.run_due()`, and wakes early when `schedule.changed()` reports a change, a synced one included ([ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md)).
The phone's process does not live while the app is closed, so no thread can wait for the next reminder.
Android rings at a time with `AlarmManager`; an exact alarm needs `SCHEDULE_EXACT_ALARM`, which the person grants and Android 14 denies by default, or `USE_EXACT_ALARM`, granted at install and limited on Google Play to alarm and calendar apps.
The APK ships directly from GitHub releases ([ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)).
A notification needs `POST_NOTIFICATIONS` from Android 13, and alarms are cleared when the phone restarts.

## Decision

**Python decides and Android rings.**
The phone uses the schedule's own rules: the app sets one exact alarm at `schedule.next_wake()`, and when it rings, a receiver runs `schedule.run_due()`, which fires what is due and brings back snoozed alerts, as the thread does on a laptop.
`schedule.attach` lets the app stand in for that thread, so every change to the schedule, a reminder that arrived by sync or an alert another device marked done, makes the app read the schedule again, set the alarm, notify new alerts and cancel the notifications of alerts no longer waiting.
The alarm is set again when the app opens, when the phone has started and when the app is updated.

**Each alert is a notification with Done and Snooze.**
A waiting reminder, timer or question is notified once for each time it rings; a job never rings on the phone, since it runs only on the device that made it.
An alert counts as notified only once Android has posted it: Python lists each alert with its ring, and the app reports the rings it posted, so an alert whose process ended or whose post failed in between is posted at the next read.
The notification shows its title and text only while the phone is unlocked, and it stays until the person acts.
Done calls `schedule.done`, Snooze calls `schedule.snooze` for ten minutes, and both ask for an exchange through the job of [ADR 0523](0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md), so the change reaches the other devices when the network allows.
A question shows Done only, and names the device whose chat answered it.

**Exact alarms by `USE_EXACT_ALARM`.**
The app declares `USE_EXACT_ALARM` for Android 13 and later and `SCHEDULE_EXACT_ALARM` below, and rings with `setExactAndAllowWhileIdle`.
Where exact alarms are not allowed, it falls back to an inexact alarm that is allowed while idle.
It asks for the notification permission when the person first unlocks the app.

## Rejected alternatives

- **One alarm for each entry.** The app would keep a set of pending alarms in step with the schedule; one alarm at the next wake does the same, because `run_due` fires everything due when it rings.
- **`setAlarmClock`.** It shows each reminder as the person's next alarm clock in the status bar and on the lock screen.
- **Count an alert as notified when Python lists it.** A process that ends, or a post that fails, before Android shows the notification would leave the alert waiting and never notified.
- **A push from the laptop when a reminder comes due.** [ADR 0515](0515-reminders-sync-between-paired-devices.md) rejected it: a reminder must ring offline.
- **A scheduler thread in the phone's Python process.** The process does not live while the app is closed.

## Consequences

- A reminder made on a laptop rings on the phone at its time, offline too, once one exchange has brought it.
- Done on the phone clears the laptop's alert at the next exchange, and done on the laptop clears the phone's notification at the next exchange.
- An occurrence that came due while the phone was off rings once when it starts, marked late, unless another device already marked it done.
- Without the notification permission, the alarm still fires and the alert waits on the Reminders page.
- A Google Play listing would have to justify `USE_EXACT_ALARM` or move to `SCHEDULE_EXACT_ALARM` with the person's grant.

## Invalidation conditions

- If the app is listed on Google Play and the listing cannot keep `USE_EXACT_ALARM`, then the app asks for `SCHEDULE_EXACT_ALARM`, and this record is amended.
- If Android delays allowed-while-idle exact alarms so much that reminders ring late, then the app uses `setAlarmClock`, and this record is amended.

## Validation

Gradle ran the JVM tests that plan the alarm: it rings at the next wake, only new alerts are notified, an alert that rings again is notified again, and an alert done elsewhere takes back its notification and cancels the alarm when nothing is waiting.
They also check that the app reports an alert as shown only after posting it, and that alerts posted before a failed post are reported while the failed one is not.
`tests/test_android_satellite.py` rings a reminder once and exports it as done, re-arms the alarm after a snooze and rings again, says "Was due" for a late occurrence, never rings a queue job, and marks an alert done from the Reminders page.
It keeps an alert new until the app reports it posted, a test that fails on the bridge that counted it as shown when it listed it.
Playwright marked a reminder done on the phone's Reminders page.
On the Android 16 x86_64 emulator with the arm64 APK, a first run's emulator stopped under host load before its reminder came due.
In a second run, a reminder due in five minutes was created on the paired scratch laptop while the app was open.
The phone listed it and set one exact alarm at its time, allowed by `USE_EXACT_ALARM`.
The app was then sent to the background, the screen turned off and the app's process killed with `am kill`.
At the due time the alarm started a new process for `AlarmReceiver` 39 milliseconds late, which started Python and the schedule.
2.8 seconds later the notification "Call the bank, Due today 20:49" was posted with Done and Snooze, and only then recorded as shown.
After unlocking, Done on the notification took it away, and within 24 seconds the next exchange had brought it to the laptop.
There, no alert was left waiting and the reminder was done.
A real arm64 phone, its exact-alarm timing and Doze over a long idle remain untested (Task T-6w904).
