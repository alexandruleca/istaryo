---
title: ADR 0564 — Ranyar's Reminders page is the desktop's, and sets reminders and timers on the phone's own schedule
description: Ranyar renders the desktop Reminders page's Now section, day groups, badges and editor over the phone's own schedule, read through read/schedule and read/schedule-alerts in the desktop's shapes and written through change/reminder, through the data seam that now also covers lib/schedule; the phone sets reminders and timers, changes all but a laptop's jobs, and its alarm rings what is set there.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Python on the phone's host and in Playwright with a fake phone at 1500×900 and 412×915; on 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data: New set a reminder that Upcoming listed; its alarm ringing was not checked there.
- Amends: [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) — the seam covers lib/schedule's functions that return a promise as well as lib/api's and lib/sync-api's
- Related: [ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md) (reminders, timers, jobs and questions), [ADR 0515](0515-reminders-sync-between-paired-devices.md) (reminders sync, and a job or question runs only where it was made), [ADR 0524](0524-the-android-app-rings-synced-reminders-with-one-exact-alarm.md) (the phone's exact alarm), [ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md) (the page frame), [ADR 0560](0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md) (the seam's first widening), [Android](../android.md#reminders); Feature T-2mgej, Task T-q9ke4, Artifact A-dbdje

## Context

The owner asked on 2026-12-21 for every Ranyar page to feel like the desktop on a tablet (Feature T-2mgej), and the chosen mix of Artifact A-dbdje gives Reminders the desktop's day groups and kind badges with Done and Snooze, and New and edit on the synced schedule.

Before this change Ranyar's Reminders listed what `read/reminders` gave: each waiting alert's title, message and due text, and up to 50 upcoming entries' title and due text.
It offered Done and a ten-minute Snooze, and nothing could be set or changed on the phone.
The phone already holds the whole schedule: `imprint.schedule` keeps it in its own `schedule.sqlite3`, syncs it with the laptops ([ADR 0515](0515-reminders-sync-between-paired-devices.md)), and every change wakes the Android host, which sets its one exact alarm again ([ADR 0524](0524-the-android-app-rings-synced-reminders-with-one-exact-alarm.md)).

The desktop page reads and writes through `lib/schedule.ts` (`getSchedule`, `createEntry`, `updateEntry`, `snoozeEntry`, `doneEntry`, `cancelEntry`), not `lib/api.ts`, and its alerts come from one poll of `/api/schedule/alerts` that the toasts on every desktop page share.
[ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md)'s seam covers only `lib/api` and, since [ADR 0560](0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md), `lib/sync-api`, so inside Ranyar those calls and that poll would have gone to a laptop's `/api`, which the phone page never calls.

Not every kind can be set on a phone:

- `schedule.create` refuses a job on a satellite, which runs no queue.
- A question runs only on the device that made it, and the phone's scheduler fires it without a chat to answer it (`default_act` has no `run_prompt` there), so a question made on the phone would only ever fail.
- Changing a job sends its command and folder again, which `validate_job` checks against this device's folders and workspace roots; a laptop's folder is not one of the phone's.

## Decision

**Ranyar's Reminders page is the desktop's.**
The desktop page's body moves to `components/reminders.tsx`; `app/reminders/page.tsx` keeps only reading the highlighted entry from the address.
Ranyar renders the same body: Now with the desktop's snooze choices (5, 10 and 30 minutes) and Done, Upcoming in day groups (Today, Tomorrow, This week, Later), Past by time, each row with its kind badge and, when past, its status, and the desktop's editor for New and Edit.
`Reminders` takes an optional `device` that says what differs there: `Frame`, the page frame in place of the desktop's header and width; `kinds`, what New sets; and `edits`, which entries Edit shows for.
Phones get the same body in the frame's compact column, with New heading the page.

**The data seam covers lib/schedule.**
`lib/data-source.tsx` merges `lib/schedule`'s functions with `lib/api`'s and `lib/sync-api`'s.
`lib/schedule` gains `getAlerts`, the reader its poll already made, and `scheduleChanged`, which tells the lists the schedule changed, as its own writers do; `refreshAlerts` becomes the poll's own.
On the desktop every call is the same request as before, and the alerts are the shared poll's.
On a device the page reads alerts through the seam every 5 seconds and after each write, never through the desktop's poll.

**The phone answers from its own schedule.**

- `read/schedule` takes `view`, `before` and `limit` and answers `schedule.list_entries`, as `GET /api/schedule` does.
- `read/schedule-alerts` answers `schedule.alerts()` and the snooze choices, as `GET /api/schedule/alerts` does.
- `change/reminder` takes `action`: `create` with the desktop's `entry` fields, `update` with `id` and `changes`, `snooze` with `id` and `minutes`, `done` and `cancel` with `id`.
  It answers the entry, as the desktop's writes do, and asks the laptops for an exchange.
- `read/reminders` and the old `change/reminder` with its fixed ten minutes go; a notification's Snooze stays ten minutes.

Each write goes through `imprint.schedule` with `created_by` `dashboard`, so its change stamp, its owner and the alarm's wake-up are exactly those of a laptop's write or of a notification's Done today.

**The phone sets reminders and timers, and leaves a laptop's jobs to a laptop.**
New offers Reminder and Timer, and `change/reminder` refuses any other kind.
Edit shows for reminders, timers and a laptop's questions, which that laptop still answers; a laptop's job keeps only Cancel, and `change/reminder` refuses to change one.

## Rejected alternatives

- **Re-exporting the schedule functions from `lib/api`.** `lib/schedule` imports `lib/api`'s `ApiError`, so the re-export makes a module cycle, as it would have for `lib/sync-api` ([ADR 0560](0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md)).
- **A seam-aware `useAlerts`,** as `useUiMode` answers inside a phone source. `lib/schedule` would import `lib/data-source`, which imports `lib/schedule`: a cycle evaluated while `data-source` builds its function table. Splitting the body into a desktop part that takes the shared poll and a device part that reads through the seam keeps the toasts' poll untouched.
- **Translating today's `read/reminders` rows.** They carry no due time, recurrence, payload, status or owner, which the day groups, badges, countdown and editor need; the desktop's own entry shape costs the phone nothing, since it holds the same schedule.
- **Offering questions on the phone.** Nothing would answer one: the phone has no chat for its scheduler, and the question would never move to a laptop.
- **Editing a laptop's job on the phone.** The editor sends the job's folder again, which the phone would check against its own roots and refuse, or worse, normalise as a path of its own; the phone runs no queue to test it on.
- **A compact phone list with New and Edit added.** It would be a second editor to keep in step with the desktop's; the desktop's rows wrap at 412 px without scrolling sideways, as the Recordings page's do.

## Consequences

- A tablet or phone sets a reminder or a timer, changes one, and snoozes for 5, 10 or 30 minutes; it rings there with the phone's alarm and reaches the laptops at the next exchange, as one set on a laptop reaches the phone.
- The page shows the past, each entry's kind, repeat, origin and owner, and a timer's countdown, which the phone page did not.
- The desktop page renders the same body with the same requests; its specs for Reminders, simple pages and tutorials pass unchanged.
- The satellite bundle also carries `lib/schedule`.
- A question made on the phone, by voice say, cannot be set there; it is asked on a laptop or in Ask.

## Invalidation conditions

- If the phone ever answers questions itself, for example with its own cloud key ([ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md)), then Question returns to its New and `change/reminder` takes it, in a record that amends this one.
- If a job may run on another device than the one that made it, then changing a laptop's job on the phone is reconsidered.
- If schedule functions move into `lib/api`, the seam's merge goes and the Amends link to ADR 0556 stays as history.

## Validation

- `tests/test_android_satellite.py::PhoneAlarmTests`: `read/schedule` and `read/schedule-alerts` equal `schedule.list_entries` and the desktop's alerts answer, page by the cursor and refuse unknown fields; a reminder set through `change/reminder` wakes the alarm host, asks for an exchange, sets the alarm at its time, exports as the phone's and rings once due; a change moves the alarm, exports with a newer stamp and rings at its new time and then daily; snooze for 30 minutes, done and cancel act and travel; a job or question cannot be set, a laptop's job cannot be changed and a laptop's question can.
- `imprint/ui/tests/satellite-reminders.spec.ts`, one worker, at 1500×900 and 412×915: Now, the four day groups, kind and status badges, a timer's countdown and the owners of a laptop's question and job; New offers Reminder and Timer and sets one through `change/reminder` with the desktop's fields, and the list reads it again; Edit opens the desktop's editor on the entry and saves through `change/reminder`. At 1500×900 Snooze, Done and Cancel write to the phone and a refusal keeps the editor open with its reason. Each test ends with no request for a laptop's `/api`.
- On 2026-12-21: `npx tsc --noEmit`, eslint on the changed files and `npm run build` passed; with one worker the satellite-reminders (8), satellite, satellite-shell, satellite-seam, satellite-recordings and satellite-devices (56) specs, and the desktop's reminders, simple-pages and page-tours (61) specs passed.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- Not run on the APK or on the test tablet: that is Task T-ywpxe's device run, still to come.
