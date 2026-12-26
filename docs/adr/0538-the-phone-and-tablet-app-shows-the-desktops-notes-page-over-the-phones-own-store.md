---
title: ADR 0538 — The phone and tablet app shows the desktop's Notes page over the phone's own store
description: The satellite's Notes page is the desktop's Notes list, editor and page logic behind a store seam; the phone answers the same requests as /api/notes from its own store, Dictate asks Android's speech recognizer, and Summarize and Tidy up ask the home laptop and show only while one is reachable.
---

- Status: Amended
- Date: 2026-12-20
- Scope: Checked in Playwright at 1500×900, 900×1500 and 412×915, light and dark, and on the phone's Python server with a disposable data folder; on the Lenovo tablet the Notes pages passed in both orientations (Task T-9e9cw); Android's recognizer and the keyboard were not part of that check.
- Amended by:
  - [ADR 0586](0586-a-notes-project-travels-with-the-note.md) — a phone records project picks and exchanges them with the Note
  - [ADR 0628](0628-ranyar-dictates-through-pauses-until-the-person-stops-it.md) — Dictate listens until the person stops it and does not hold the page
- Related: [ADR 0441](0441-notes-are-the-persons-documents-with-a-redacted-searchable-copy.md) (what a Note is), [ADR 0444](0444-notes-sync-by-which-edits-each-device-has-seen.md) (Notes sync), [ADR 0462](0462-dictation-writes-at-the-cursor.md) (dictation at the cursor), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (the satellite), [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (`notes_assist` on the home device), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the phone's loopback dashboard), [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) (the app's shell), [Android](../android.md#what-the-phone-does), [Notes](../notes.md)

## Context

Until now the phone's Notes page was a form of its own in `app/satellite/library.tsx`: a list of rows, a title and a text field, a **Save Note** button and three buttons that asked the laptop for a Title, a Summary or a tidied text to paste over the field.
It had no Trash, no versions, no project filter, and words not yet saved were lost on leaving.
A save on an old revision was refused with "This note was changed somewhere else", and the person had to open the note again.

The desktop's Notes page already does all of this ([Notes](../notes.md)): the list in `components/notes/list.tsx`, the editor and its bar in `editor.tsx`, and `lib/note-draft.ts`, which saves as the person types, names the revision it wrote on, keeps the other text as a version on a clash and says so, and keeps unsaved words when the person moves on.
But `note-draft.ts` called the desktop's `/api/notes` functions directly, the editor read the project names from `/api/projects` and the versions through `useCached`, which waits for `/api/workspaces` and the job queue, and Dictate uses Eek Whisper through the desktop app.
None of these exist on the phone, whose loopback server answers only `/api/satellite/…` ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)).

Feature T-3r3y2 asked for the desktop's Notes on the phone and tablet: the same page, with search, the project filter, Trash and versions, side by side from 1024 px, Dictate through Android's speech, and Summarize and Tidy up only when a model is reachable.

## Decision

The phone and tablet app shows the desktop's Notes page, with the desktop's components and page logic, over the phone's own Notes store:

- **One store seam.** `note-draft.ts` takes a `NoteStore` with the signatures of the `/api/notes` functions.
  The desktop passes those functions (`DESKTOP_NOTES`); the satellite passes `SATELLITE_NOTES`, which posts to `/api/satellite/note/<op>`.
  The desktop page's logic (which note is open, first use, unsaved notes, Trash and its Undo, the list beside the note from 1024 px) moves into `components/notes/notes-view.tsx`, shared by `/notes` and the satellite; each page keeps only how it reads its list and, on the desktop, the `?note=` address.
- **The phone answers as `/api/notes` does.** `satellite_http.py` serves `note/<op>` over `person_notes` with the same answers and the same refusals: `missing` (404), `changed` (409), `trashed` (400), `stopped` (409) and `model` (503), so `note-draft.ts` handles them unchanged.
  A note made, left, moved, trashed, restored, deleted, summarized, tidied or restored to a version asks the paired devices for an exchange at once; the saves made while typing travel with the next exchange, every 60 s while the app is open.
- **The editor takes what differs as props.** The project picker lists the projects the phone's notes are in, Dictate is a button that asks Android's speech recognizer for one phrase (the `listen` prompt Ask's Talk uses) and writes it at the cursor, and the versions are read through the draft's store.
- **A Note's project stays on the phone.** A satellite exchanges no placements ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)), so the filter and the picker work on the phone's own placements, and a Note made in a project or moved to one there is not marked as the person's pick: the mark travels with the Note and would pin it on a laptop where the laptop has it.
- **Summarize and Tidy up ask the home laptop** through `notes_assist` ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)), and the list says whether one is reachable, so the bar shows them only then.
  The phone keeps the summary beside the note, and saves the tidied text on the revision it was asked for, keeping the words before as a `tidied` version, so **Bring back my words** works.
  **Stop** answers at once and leaves the note as it was, whatever the laptop answers later.
- The phone's Title button goes: as on the desktop, a note left untitled is named by a local model, here a paired laptop's, which names a note that arrived untitled five minutes after it came (`TITLE_ELSEWHERE_SECONDS`).

## Rejected alternatives

- **Keep the phone's own Notes page and restyle it like the desktop's:** it would still lack versions, the Trash, saving as you type and the clash notice, and every later change to Notes would have to be made twice.
- **A copy of the desktop page's logic in the satellite:** that logic decides which note is open, which words wait and what replaces a trashed note; two copies would drift, and the two pages would stop matching.
- **Serve the phone's notes under `/api/notes`, so the desktop functions work unchanged:** every other request the phone answers is under `/api/satellite/`, and the dashboard secret, the 403 and the error shape are that adapter's; one path family keeps the phone's server small and its checks in one place.
- **The desktop's Dictate on the phone:** it records through the desktop app and runs Eek Whisper, which the phone does not have ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)); Android's recognizer is already used by Talk.

## Consequences

- The phone's Notes page matches the desktop's: the list, search, the project filter, Trash with Restore and Delete now, versions with Restore, the clash notice, Summarize and Tidy up with Bring back my words, and the first-use notes.
  Its words save as the person types, also with no laptop reachable, and sync on the next exchange.
- Until satellites exchange Notes' projects, every note on the phone is in `notes` unless it was moved there, and a project picked on the phone stays on the phone; the filter is useful only to the extent the phone's own placements differ.
- The desktop's versions are read by a small hook of the editor instead of `useCached`, so they are no longer read again when the window regains focus.
- Android's recognizer answers one phrase per tap, without the desktop's continuous dictation; the page is held while it listens, as with Talk.
- Words typed in the last second before the app leaves the screen may be lost: Android destroys the WebView in `onStop` without letting the page save first.
- `read/notes`, `read/note` and `change/save-note` are gone from the phone's server; the page and the server ship in the same APK.

## Invalidation conditions

- If the tablet check finds the list and the note too narrow beside the 280 px sidebar from 1024 px, then let the satellite narrow the list or move the versions into the stepper there.
- If Android's recognizer cannot keep up with dictating a whole note one phrase at a time, then give the phone continuous dictation through partial results.
- If the phone's store or `/api/notes` gains a request the other lacks, then add it to both, or the shared page will offer something one side cannot do.
- If satellites start to exchange placements, then the phone's picks should be marked and travel like the desktop's, and this record's project rule is superseded.

## Validation

- On Linux with the repository's virtual environment, `test_android_satellite`, `test_android_satellite_home`, `test_satellite_sync`, `test_person_notes` and `test_person_notes_sync` passed, 195 tests on one worker.
  They run the phone's loopback server on a disposable data folder: a note written with no peer saves, is offered to the next exchange and asks for one only when left; a save on an old revision is refused as `changed`; versions, Trash, the project filter and the per-operation fields hold; a Note made in or moved to a project on the phone is not marked picked, and reaches a laptop in `notes`.
  With the home laptop stubbed, Summarize and Tidy up answer only through `notes_assist`, a tidy on a changed note is refused, and **Stop** answers before the laptop does.
- `tsc`, `eslint` on the changed files and `next build` passed.
  Chromium passed the 60 desktop Notes tests in `notes.spec.ts`, and the satellite specs on one worker: the eight Notes tests (side by side at 1500 px, the list then the note at 900 and 412 px, search, filter, versions, Trash, Summarize and Tidy up shown and hidden, a note written while the host is down, the clash notice, Android's `listen` prompt answered and dismissed), the shell's touch-target and overflow checks, and the Ask and flow specs.
- Screenshots of the desktop's `/notes` and the satellite's Notes at 1500 × 900 and 1024 × 1366, light and dark, on invented data, are on T-a2901.
- Task T-9e9cw's Playwright run on 2026-12-20, on the Feature branch at 3e481bb4, took every page of the app at 1500×900, 900×1500 and 412×915, light and dark, on invented data (Artifact A-610d6): Notes' list and an open note, beside each other at 1500 px and one after the other at 900 and 412 px, passed with no sideways scroll, no target under 44 px and no cut text.
- Android hardware, its keyboard and speech recognizer still need the tablet check in T-9e9cw.
  Windows was untested.
