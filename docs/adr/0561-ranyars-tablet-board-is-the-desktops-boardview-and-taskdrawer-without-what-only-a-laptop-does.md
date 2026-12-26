---
title: ADR 0561 — Ranyar's tablet Board is the desktop's BoardView and TaskDrawer, without what only a laptop does
description: From 768 px Ranyar's Board renders the desktop's BoardView and TaskDrawer over the phone's read/board, read/progress, read/needs and read/task, which now answers the desktop's TaskDetails with the Question to answer; on a device's own data the Board's components leave out the Dispatcher, Mend, hosted sessions, landing and every change no change/* view makes, the drawer answers a Question itself, and it is put inside the page.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Playwright on the exported page with a fake phone at 1500×900 and 412×915, and in `tests/test_android_satellite.py`; on 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data: its popovers, drawer and status list fit at 1333×760 and 800×1293; answering a Question in the drawer was not run there.
- Related: [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) (the data seam this Board reads through), [ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md) (the page frame, and phones keeping their compact pages), [ADR 0256](0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md) (Questions), [ADR 0208](0208-agents-track-work-as-tasks-on-a-board-in-each-workspace.md) (the Board), [Android](../android.md#what-the-phone-does)

## Context

Feature T-2mgej puts the desktop's page bodies into Ranyar from 768 px; for the Board that is the desktop's BoardView (columns, cards, search, filters, grouping, Progress, the Needs-you strip) and its TaskDrawer (Artifact A-dbdje's recommended mix, chosen by the owner on 2026-12-21).
T-6pk6c gave the phone `read/board` and `read/progress` in the desktop's shapes, but three things stood in the way:

- `read/task` answered the phone's own shape (the Task, its comment texts and its Question), while the drawer reads the desktop's TaskDetails (`{task, history, handoff, related}` from `/api/tasks/{id}`).
- The phone's `change/*` views make only some of the drawer's changes: a move, a comment and a Question's answer (plus a new Task and a dismissal). Editing a Task's fields, its tags, assignees and links, blocking, releasing, Ready for pickup, deleting, Mend and hosted sessions have no phone view; the Dispatcher strip, landing details and hosted clients read `lib/api` directly and would reach for a laptop's `/api`.
- The desktop answers a Question in Needs you beside the drawer, not in the drawer; a phone's notification of a Question opens the Task itself.

The Feature's coordinator decided that the Dispatcher strip is hidden, because only the laptop knows its runs, and that drawer actions without a `change/*` view are hidden, not built.

## Decision

**`read/task` answers the desktop's TaskDetails from the phone's synced Board, with the Question to answer beside it.**
It returns what `/api/tasks/{id}` returns (the Task with its Generation, its history, its handoff and the Tasks it links to) without a Done Task's landing or the platform note, which only a laptop knows, and `question`: the Question waiting on the Task, or one Imprint assumed and the person has not answered, as Needs you offers it (`needs_you.task_question`).
`change/comment` takes `to`, `change/move` a `position` in the column, and `change/question` an `option` by its number, answering whether work went back, so the drawer's changes carry what the desktop sends.

**On a device's own data the Board's components leave out what only a laptop does.**
`useDesktopBoard()` is false inside a local source ([ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md)).
There BoardView shows no Dispatcher strip, no "Agents take unasked" and no New task of its own (Ranyar's page header has New Task); cards offer no Copy link, hosted session or Mend; the drawer keeps its Status, comments, Question and its "Move back", "Cancel task" and "Reopen Feature" moves, shows priority, project, Feature, platform, criteria, description, tags and assignees without their controls, and leaves out Copy link, Release, block and unblock, Ready for pickup, the links' add and remove, landing details and Delete; the Needs-you strip offers no Ready for pickup.
The Board relies on `useUiMode` answering the advanced dashboard there without reading `ui.mode`, as T-hn0qf made it for Search.

**The drawer answers a Question when its details carry one.**
Only `read/task` sends `question`, so the desktop's drawer is unchanged and the tablet's drawer answers the Question a notification opened.

**Ranyar puts the drawer inside its page.**
BoardView and TaskSheet take a container for the drawer; Ranyar's is an element in the page's frame, so the drawer takes the frame's 44 px targets and, with the shell's keyboard handling, stays above the keyboard.

**A phone keeps today's list** ([ADR 0559](0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md)): a status at a time, the search and a Task as a page, now read from the same `read/task`.

## Rejected alternatives

- **Let the missing functions refuse**, as ADR 0556 allows: each control would show and then fail with "This device does not answer…", and the Dispatcher strip, landing details and hosted clients would still call `/api` themselves.
- **One prop listing the changes the drawer may make**, threaded through BoardView, TaskSheet, TaskDrawer, its panels and TaskCard. The local source already says the Board is a device's own; a second switch could disagree with it.
- **Build the missing `change/*` views** (edit, tags, link): the coordinator decided to hide them in this Task and file a follow-up only if the tablet check misses them.
- **Add the Question to the desktop's drawer too**: it would change the desktop's dashboard, whose Questions are answered in Needs you beside the drawer.
- **The desktop's New task dialog over `change/create`**: the phone's view keeps a title, a project and a description, so the dialog's priority, criteria, tags, Feature and status would be dropped without a word.
- **One column at a time on a phone**: the Feature keeps phones' compact pages, and today's list already shows a status at a time with 44 px rows.

## Consequences

- On a tablet the Board looks and works like the desktop's, offline too: moves, comments and answers are written to the phone's Board at once and sync at the next exchange.
- What the phone does not make is absent rather than broken; adding a `change/*` view later means answering its function in Ranyar's `LocalApi` and showing its control where `useDesktopBoard()` now hides it.
- `read/task`'s shape changed for every reader on the phone: the phone's Task page and the agent session's details sheet read `task` from it.
- Select lists, menus and popovers of the Board still open outside the page, at the desktop's sizes.

## Invalidation conditions

- If the phone gains `change/*` views for edits, tags, assignees or links, their controls show on the phone and `useDesktopBoard()` narrows to what stays the laptop's.
- If the desktop's drawer starts answering Questions itself, the phone-only `question` in TaskDetails is answered from the desktop's own field and this part is superseded.
- If the phone page may reach a laptop's dashboard ([ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md)'s invalidation), the Dispatcher strip and landing details can come back on the tablet.

## Validation

- `tests/test_android_satellite.py`: `read/task` equals the desktop's `/api/tasks/{id}` for a synced Task, leaves out a Done Task's landing under guards that fail on landing or Dispatcher reads, and the drawer's comment (with `to`), move (with `position`) and answer (by option) change the phone's Board with no live link and request an exchange.
- Playwright, one worker, `satellite-board.spec.ts` with a fake phone: at 1500×900 the desktop's columns, cards, search, a project filter sent to `read/board`, grouping, Progress and the Needs-you strip, no Dispatcher, every target at least 44 px; a card opens the drawer inside the page with no edit controls, and its answer, comment and move are `change/question`, `change/comment` and `change/move`; a notification opens its Task in the drawer, which closes with the page. At 412×915 today's list, its search, a Task and a comment. No test page requests a laptop's `/api`.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- Not run on the APK or the test tablet: that is Task T-ywpxe's device run, still to come.
