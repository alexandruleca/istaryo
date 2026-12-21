---
title: ADR 0559 — The phone and tablet app frames every page with the desktop's page header, width and cards from 768 px
description: Ranyar keeps its sidebar, rail and bottom bar, and every page renders through one frame that, from 768 px, opens with the desktop's PageHeader, takes the desktop page's width and draws its sections on the desktop Card, while a phone keeps its compact pages with the title in the top bar.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Playwright on the exported page with a fake phone at 1500×900, 900×1500, 800×1293, 900×400 and 412×915; on 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data, at 1333×760, 1024×728, 800×1293 and 412×875, which found the portalled dialogs and menus below 44 px.
- Amends: [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) — from 768 px a page's title moves from the top bar into the page's own header, the top bar steps aside beside the full sidebar, the one centred column gives way to the desktop page widths, and More groups its pages by the desktop's areas
- Related: [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md) (an open agent session), [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md) (an open chat), [ADR 0442](0442-the-dashboard-navigates-by-a-top-row-of-tabs-with-no-sidebar.md) (the desktop's areas), [Android](../android.md#what-the-phone-does); Feature T-2mgej, Task T-zqbe9, Artifact A-dbdje

## Context

On 2026-12-21 the person found Ranyar "very basic on tablets" and asked that "all pages should feel like the desktop, not just Home" (Feature T-2mgej).
Task T-akyn0 put every Ranyar page beside its desktop page at 1500×900 (Artifact A-dbdje, "Audit: today vs desktop").
The gap was the same on every page:

- no page header: the title sat only in the 56 px top bar, with no description, count or actions;
- one centred column at most 768 px wide (`max-w-3xl`; Home `max-w-5xl`), under half of a landscape tablet beside the sidebar;
- Ranyar's own `panel` class and `Row` button for sections and list items, where the desktop draws its Card.

The artifact drew three looks: A, the desktop's top row and pages row around the desktop's pages; B, Ranyar's shell ([ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md)) around the desktop's pages; C, an area rail with a side panel.
The person chose the recommended mix: B's shell, A's page frame on every page, phones compact.
They asked the coordinating agent to make the decisions as it went, so the choices below were made for them.

## Decision

Every page of `/satellite` renders through one frame, `SatellitePage` in `imprint/ui/src/app/satellite/frame.tsx`, inside ADR 0537's sidebar, rail and bottom bar, which stay as they are.

- **From 768 px a page opens with the desktop's PageHeader** (`components/split-page`): its title, a count where the desktop's page shows one (Recordings, Reminders, Artifacts, Skills and personas), a sentence on what the page is for, and its actions, such as the Board's **New Task**.
  The top bar keeps its sync chip and **Sync now** but not the title; beside the expanded sidebar, which holds both, it leaves the screen.
- **The page takes its desktop counterpart's width:** `narrow` (`max-w-4xl`: Recordings, Reminders, Devices), `medium` (`max-w-5xl`: Needs you), `wide` (`max-w-7xl`: Search, Agents), `full` (Home, the Board, Notes, Artifacts, Core memories, Skills and personas) or `reading` (`max-w-3xl`: Ask and an open conversation, as the desktop's Chat column).
- **Sections and list items are the desktop Card** (`components/ui/card`): `PageCard` where a page had `panel`, `ItemCard` where it had `Row`.
- **An open agent session or chat is a conversation, not a page:** it has no header, and the top bar names it at every width with its device chip and actions.
- **Below 768 px a page keeps the compact column it had:** the title in the top bar, no description, the actions at the top of the page.
- **More groups its pages by the desktop's areas,** in the desktop's order ([ADR 0442](0442-the-dashboard-navigates-by-a-top-row-of-tabs-with-no-sidebar.md)): Imprint (Search, Core memories), Forge (Needs you, Board, Skills and personas), Artifacts, Echo (Reminders, Recordings) and Settings (Devices).

The frame shows the shell's notices, a failed status read and a pairing in progress, under the header of whatever page is open, and makes every control in it at least 44 px.
Dialogs, popovers, menus and select lists open in a portal outside the frame; while Ranyar is open its root carries `data-satellite`, and a rule in globals.css gives their controls the same 44 px, which the tablet check of T-ywpxe found missing (the Reminders editor, the device actions menu).
What each page shows and does stays the same; the page Tasks of Feature T-2mgej swap its body for the desktop's.

## Rejected alternatives

- **Look A's frame, the desktop's top row and pages row:** it drops the sidebar's running sessions and chats, which the person asked for a day earlier (Feature T-3r3y2), and its two rows are cramped on a phone (A-dbdje).
- **Look C's area rail and side panel:** the 360 px panel narrows every landscape page, squeezes the Board and repeats Needs you, which Home and the rail's count already show.
- **The title in the top bar and the header without one, as look B's prototype drew it:** the page then opens without the desktop's title, count and actions in one place, and a tablet keeps a 56 px bar over every page.
- **The page header on phones too:** it costs a phone about 100 px of height above every page for a title the top bar already shows.
- **A header on an open conversation:** the desktop's Chat has none, and the top bar already gives the session's or chat's whole name, its device chip and its actions (T-7jtxn).

## Consequences

- A tablet shows each page at the desktop's width under the desktop's header; until a page Task swaps its body, the body is the phone's list or form drawn on Cards, which at `full` width runs across the page.
- The top bar's title is unseen from 768 px but keeps its room, so the sync chip stays at the bar's end; the chip no longer gives way to a title it does not show.
- Home's header says **Home** on a tablet; the top bar still says Ranyar on a phone.
- The frame does not yet give Agents, Ask and Notes their final desktop layouts: Task T-wc6a8 checks and adjusts them in the frame.
- Pages a later Task adds render through `SatellitePage` and use `PageCard` and `ItemCard`; `panel` and `Row` no longer exist.

## Invalidation conditions

- If the tablet check (Task T-ywpxe) finds the header crowding a page at 900×1500 or 1500×900, then shorten the descriptions or leave them out in portrait.
- If a page Task needs a width the desktop page does not use, then add it to the frame's widths with the desktop page it follows, rather than a page-local maximum.
- If phones are found to need a page's actions or description, then show them there and amend this record.

## Validation

- Playwright on the exported page with mocked phone views, at 1500×900, 900×1500, 800×1293, 900×400 and 412×915: the satellite shell, phone, Ask, Agents, Notes and start specs with one worker.
  Screenshots of Home, the Board, Search and Recordings at 1500×900, 900×1500 and 412×915 are on Task T-zqbe9.
- The frame's own tests are in `imprint/ui/tests/satellite-shell.spec.ts`: a page names itself once, in the desktop's header from 768 px and in the top bar on a phone; sections and list items are the desktop's Card; More groups its pages by the desktop's areas; an open chat or session keeps its whole name in the top bar.
  `expectPageFrame` in `satellite-fixtures.ts` checks a page's one heading and its desktop width, in `satellite-ask.spec.ts`, `satellite-agents.spec.ts` and `satellite-notes.spec.ts`; each page Task's spec checks its page in the frame at 1500×900 and 412×915.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- Not yet run on the Lenovo tablet itself: that is Task T-ywpxe's device run, still to come.
