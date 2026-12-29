---
title: ADR 0686 — Changing reminders on the dashboard API needs the dashboard's secret
description: Creating, changing, snoozing, finishing and cancelling a reminder, timer, scheduled job or question under /api/schedule needs the per-launch secret, because the API makes each of them as the person; reading stays open.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0344](0344-the-dashboard-secret-also-guards-the-board-core-memories-skills-sync-and-settings.md) — the list of routes that require the per-launch secret
- Related: [ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md) (reminders), [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) (the secret), [ADR 0330](0330-desktop-reload-restores-person-acting-browser-tabs-stay-read-only.md) (a page without it only reads), [ADR 0564](0564-ranyars-reminders-page-is-the-desktops-and-sets-reminders-and-timers-on-the-phones-own-schedule.md) (Ranyar's own schedule), [ADR 0680](0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md) (what agents may set over MCP), [threat model](../threat-model.md#what-an-agent-may-write-among-your-own-things)

## Context

Over MCP an agent sets reminders and timers in its own name, and cannot change or cancel what the person set ([ADR 0680](0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).
The writes under `/api/schedule` took no secret, so an agent with a shell went around that with one request to the dashboard's port.
What it created there counted as made on the dashboard, and could be a job or a question, which run later and which MCP does not offer.

[ADR 0344](0344-the-dashboard-secret-also-guards-the-board-core-memories-skills-sync-and-settings.md) says that a route that comes to act for the person joins its list.

These use the schedule today:

- The dashboard's Reminders page and the toast that any page shows for an alert, over HTTP.
- The desktop app's system notification. The page raises it from the alerts it reads, and a click only opens the Reminders page.
- Ranyar's page, through the phone's own `change/reminder` and not this API.
- Chat, Echo and the MCP server, inside their own process.

The CLI has no command for reminders.

## Decision

Every `POST`, `PUT`, `PATCH` and `DELETE` under `/api/schedule` requires the per-launch secret, by one more entry in the list in [`dashboard_auth.py`](../../imprint/dashboard_auth.py).
The page sends it with each request.

Reading stays open: a page without the secret still shows what rang, and agents may list reminders over MCP anyway.
On such a page, **Done**, **Snooze** and the other changes say that the page can only read and how to reopen it.

## Rejected alternatives

- **Leave Done and Snooze open, so that a page without the secret can put an alert away.** The server cannot tell that page from an agent's request, and an agent could then silence what the person set.
- **Mark what comes without the secret as an agent's.** The request names no agent, and it could still change and cancel the person's.
- **Guard the reads too, as Notes does.** A Note holds secrets in the person's exact words; reminders are listed to agents by design.

## Consequences

- A dashboard opened at its plain address, without the desktop app or `istaryo ui open`, no longer sets, changes, snoozes or finishes reminders. An alert stays there until it is put away elsewhere.
- A script that called these routes without the secret now gets `403`; none ships with Istaryo.
- Chat's and Echo's routes take no secret, as [ADR 0344](0344-the-dashboard-secret-also-guards-the-board-core-memories-skills-sync-and-settings.md) decided. A program can still ask Chat to set or cancel a reminder.
- A program that can write the data folder can still change its database.

## Invalidation conditions

- If Chat's or Echo's routes come to require the secret, then the third consequence is void.
- If a dashboard without the secret becomes a supported way to use Istaryo, then putting an alert away needs a way of its own there.

## Validation

On 2026-12-29, on Linux x64:

- `tests/test_schedule.py` sends each write without the secret and with a wrong one: all get `403`, and the entries stay as they were, while reads answer and the secret lets the same writes through. Before the change each of them was accepted. `tests/test_dashboard_auth.py` checks the list.
- In Chromium, against a mocked API: every change from the Reminders page carries the secret, and a page without it shows the alert and says why it cannot put it away. Ranyar's page specs pass unchanged.
- The tests of Chat's and Echo's tools, the MCP tool, the phone's schedule and the desktop app's notification pass unchanged.

Not run: a packaged desktop app, and a real phone.
