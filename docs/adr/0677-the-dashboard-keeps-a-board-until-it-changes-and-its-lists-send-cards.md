---
title: ADR 0677 — The dashboard keeps a Board until it changes, and its lists send cards
description: The dashboard server reads a Board from the disk only after an event was added to it, the lists that a page asks for every few seconds leave out what they do not show, and answers become JSON in the thread that made them.
---

- Status: Accepted
- Date: 2026-12-28
- Amends: [ADR 0445](0445-dashboard-pages-read-their-stores-in-one-go-and-once.md) — a Board read for one page is kept for the next ones, while nothing was added to it
- Related: [ADR 0302](0302-a-read-answers-landing-from-what-it-knows-and-refreshes-the-rest-in-the-background.md) (landing is checked in the background), [architecture](../architecture.md#pages-that-answer-while-the-server-is-busy)

## Context

A Board with 1,415 Tasks and 26,666 events made the dashboard slow again, and "Local service is unavailable" came back.
With no job running, the server used 0.7 to 1 processor core all the time and read up to 170 MB a second.
One health check took 10.8 seconds; the notice shows after three missed ones.

Measured on a copy of that data:

- The Board page's answer was 4.9 MB and the Features page's 5.4 MB, and every open window asked for both every five seconds. 85% of the Board's answer was finished Tasks, and a third of it their comments, which no card shows.
- Each answer read all states of the Board, 14 MB, from the disk and decoded them, also when nothing had changed.
- FastAPI turns what a route returns into JSON on the event loop, also for a route that runs in a thread. The same loop answers the health check. All samples of a blocked loop were in that step.
- Whether finished Tasks have landed is checked in the background every three minutes while a page is open. It asked for the Handoff of 154 Tasks, and each Handoff read the whole Board again: 2 GB a pass.
- Needs you looked through all 2,014 recorded runs of the device for each finished Task it reported on, and asked git what commit a commit id names, once for each Blocker of a Feature. For a repository in WSL each question starts a program on Windows, 0.15 seconds.

## Decision

- **A Board is kept until it changes.** The dashboard server holds the decoded states of a Board and answers from them while the newest event of the store, its fold version and its schema are the same. That mark is read from the store at every read, so a change by another process counts at once, and an answer is as fresh as one from the disk. Threads that ask together wait for one reading. The server's background threads share it (`keep_boards`); a client's own MCP server and the CLI keep nothing outside a page. At most 32 Boards are kept.
- **A change in progress does not use it.** Code that writes reads its own connection, which sees its uncommitted events.
- **Lists send cards.** `/api/tasks/board` and `/api/tasks/features` leave out what neither shows: comments, Questions, checkpoints and who made a Task. A finished Task leaves out its description and criteria too. The drawer reads the Task by itself, as before.
- **The server searches finished Tasks.** The Board's search filters cards in the browser and asks `/api/tasks/found` which finished Tasks have the text.
- **Answers become JSON in the worker thread.** The API's routers use `WorkerJSONRoute`, which writes a dict or list in the thread that made it. What JSON does not know, a route with its own status, and a route that sets headers go through FastAPI as before.
- **One Task's runs are found by an index** on `runs(task, started_at)`, and a base named by its commit id is not looked up in git again.

## Rejected alternatives

- **An answer "not changed" (`ETag`) for the lists.** It saves sending the answer and nothing of making it: ages, Stalling claims and landing change without an event, so the server has to work the answer out to compare it. The cards are small enough to send.
- **Asking for the lists less often.** A moved Task would show later in every window, and one window still cost 14 MB from the disk each time.
- **Keeping the finished answers, not the states.** They depend on the filters, the leases and the time, and each page would need its own rule for when an answer is out of date.
- **Paging the Done column.** Its counts, filters and search need every Task. As cards all of them together are smaller than one window's earlier share of comments.

## Consequences

- On the copy, on Linux, before and after:

| Page | Answer | Read from the disk | Time |
| --- | --- | --- | --- |
| Board | 4.93 → 0.65 MB | 14 MB → almost nothing | 0.12 → 0.01 s |
| Features | 5.43 → 0.76 MB | 14 → 1 MB | 0.13 → 0.01 s |
| Needs you | 0.06 MB, unchanged | 149 → 5 MB | 0.45 → 0.10 s |

- On the owner's PC, Windows 11, three simulated windows over the same copy, after the first answers, in seconds:

| Request | Before: typical, slowest | After: typical, slowest |
| --- | --- | --- |
| Health check | 0.03, 1.51 | 0.00, 0.05 |
| Board | 1.78, 4.11 | 0.13, 0.21 |
| Features | 2.09, 4.15 | 0.14, 0.23 |
| Needs you | 7.42, 8.22 | 0.83, 1.13 |

- Looked at every 0.03 seconds for 45 seconds, the event loop was late by more than 0.12 seconds 111 times before. In 20 seconds after, it never was.
- The first Needs you after the server starts still takes about 18 seconds there: it asks git about every finished Task once.
- The server holds one decoded copy of each Board that a page showed.
- Kept states are shared by every reader. A reader that changed one in place would change it for all, so `_view` gives each its own copy of a state, and lists inside a state are never changed in place.
- The API's list routes lost fields. The dashboard was their only reader in this repository; a script that read a comment or a finished Task's description from a list asks `/api/tasks/{id}` now.
- A finished Task shows in the Board's search a moment after the open ones, once the server has answered.
- The index is made when a release with it first opens the store.

## Invalidation conditions

- If something changes a Task's projected state without adding an event or raising `FOLD_VERSION`, then pages show the old state: that change has to become part of the mark.
- If a page shows a Task with another's tags, criteria or status, then a reader changed a kept state in place: fix that reader.
- If the lists pass 2 MB for a real Board, then page the finished Tasks or send only what changed.
- If FastAPI writes JSON outside the event loop itself, then `WorkerJSONRoute` can go.

## Validation

- `tests/test_tasks_kept.py` checks that an unchanged Board is read once, that a change by this process, inside a page and by another process is seen, that a change in progress neither reads nor fills what is kept, that the check of what landed reads the Board once, and that no page changes a kept state.
- `tests/test_worker_json.py` checks that JSON is written in the worker thread, with the same bytes as before, and that every route of the dashboard that answers in a thread does so.
- The Board, Dispatcher, sync, satellite and Presentation tests (111 files) also ran with every reader sharing kept Boards and a comparison at each reuse: about 27,000 reuses, no state changed in place.
- The tables' figures come from a copy of the owner's data, the first on Linux and the second on native Windows with the installed Python, where the routes ran without the rest of the server. The 10.8-second health check itself was not reproduced.
- Not verified yet: the owner's own dashboard, which runs the change only after an update, and macOS.
