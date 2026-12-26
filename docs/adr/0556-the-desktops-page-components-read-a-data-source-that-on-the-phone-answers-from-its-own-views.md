---
title: ADR 0556 — The desktop's page components read a data source that on the phone answers from its own views
description: Desktop page components take their lib/api readers and writers from a React context, which is lib/api itself on the desktop; inside Ranyar a PhoneSource answers the functions each page names from the phone's read, ask and change views, every other function refuses without a request, and useCached there neither resolves a workspace nor polls the queue or the change stream.
---

- Status: Amended
- Date: 2026-12-21
- Scope: Checked in Playwright on the exported page with a fake phone (`tests/phone-fixtures.ts`) at 1500×900 and with the desktop specs for Home, Board, Search and Recordings; the page Tasks of Feature T-2mgej moved the other pages onto it, each checked the same way at 1500×900 and 412×915. On 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data: every page drew from the phone's own views at 1333×760, 800×1293 and 412×875.
- Amended by:
  - [ADR 0560](0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md) — the seam covers lib/sync-api's functions that return a promise as well as lib/api's
  - [ADR 0564](0564-ranyars-reminders-page-is-the-desktops-and-sets-reminders-and-timers-on-the-phones-own-schedule.md) — the seam covers lib/schedule's functions that return a promise as well
- Related: [ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md) (the Notes page's own store seam, which stays), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the phone's loopback server answers only `/api/satellite/…`), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (a satellite holds no memories), [ADR 0152](0152-dashboard-summaries-are-served-stale-while-they-refresh.md) (useCached), [Android](../android.md#what-the-phone-does)

## Context

The owner asked on 2026-12-21 for Ranyar's pages to feel like the desktop dashboard on tablets, "all pages, not just Home", and chose the recommended mix of Artifact A-dbdje: the desktop's own page bodies (Board's kanban and drawer, Search, Recordings, Core memories, Skills, Home's memory overview) inside Ranyar's shell (Feature T-2mgej).

Those components read and write the laptop's API directly:

- They import functions from `lib/api.ts` (`getBoard`, `getNeedsYou`, `getRecordings`, `changeTask`, …), each a `fetch` of an `/api/…` path.
- Most read through `useCached` ([ADR 0152](0152-dashboard-summaries-are-served-stale-while-they-refresh.md)), which before any read asks `/api/workspaces` which workspace is active, polls `/api/queue` every two seconds to notice jobs, and opens `/api/stream` for change events.

The phone's page is served by its own loopback server, which answers only `/api/satellite/read|ask|change|note/…` and allows connections to itself alone ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)).
A desktop component dropped into Ranyar would ask that server for `/api/workspaces` and get a 404, so it would never show anything.
The Notes page met this first and gave `note-draft.ts` a `NoteStore` of its own ([ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md)); seven page Tasks now need the same for their components.

The coordinator decided for the Feature that the phone page never calls a laptop's `/api`: it answers from its own views, and those reach the laptop over the live link only where A-dbdje's data table says so (the memory summary and search).

## Decision

**Desktop page components take their readers and writers from a data source, `useApi()`, instead of importing them from `lib/api`.**

- `lib/data-source.tsx` holds a React context. Its value on the desktop, with no provider, is the `lib/api` module itself, so a desktop component reads and writes exactly what the import did.
- The seam covers every `lib/api` function that returns a promise (`Api`), readers and writers alike, with their own types. URL builders and streams (`recordingAudioUrl`, `connectSSE`) are outside it; a component that needs one on the phone takes the phone's URL or stream as a prop.

**Inside Ranyar a phone source answers from the phone's own views, and refuses everything else without a request.**

- `PhoneSource` in `app/satellite/local.tsx` takes `api`, the functions this part of Ranyar answers, each written over the phone's `read/*`, `ask/*` or `change/*` views (`readView`, `request`, `change`) and returning the desktop function's shape.
- Any other `lib/api` function rejects with `NotOnThisDevice` and makes no request, so the component shows its error state rather than reaching for a laptop.
- `page.tsx` wraps all of Ranyar in a `PhoneSource` with no functions. Each page adds its own around its components; a source inside another adds to the outer one's functions, so each page Task keeps its readers in its own file.

**`useCached` follows the source.**
Inside a local source its keys are scoped to `@phone`, which no workspace name can be. It never asks `/api/workspaces`, does not poll `/api/queue` or open `/api/stream`, and does not retry a failed local read by itself.
A finished sync exchange, which Ranyar already announces through `LastExchange`, refreshes every cached read that would refresh on a data change or a finished job.
`useActiveWorkspace` reports the phone's `default` workspace there.

**The rule:** a desktop component in Ranyar reads only what the phone answers.
What the phone does not keep, it asks the paired laptop for in its own view, over the live link, as A-dbdje's data table lists.
`tests/phone-fixtures.ts` fails a test the moment the phone page requests any `/api/` path outside `/api/satellite/`.

The first users are Home's memory summary (`components/home/summary.ts`, read by the desktop Home and by Ranyar's Home through `read/summary`), NeedsYou, ArtifactsRow, BoardView, TaskDrawer, the Board's progress, NewTaskDialog, QuestionAnswer, and the Search and Recordings pages.

## Rejected alternatives

- **A `NoteStore`-style prop per component.** It is what Notes did ([ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md)) and stays there. For the Board it would thread a store through BoardView, its columns, TaskDrawer, its panels and QuestionAnswer, and each page Task would invent another store type; a context reaches every depth with the types `lib/api` already has.
- **Readers keyed by `useCached` key** (`"recordings"`, `"tasks-board:…"`) in a map the phone supplies, leaving the components unchanged. Keys are untyped strings that encode arguments (`tasks-board:{"project":…}`), and writes such as `changeTask` do not go through `useCached`, so they would still reach `/api`.
- **Translating `/api/…` paths inside `fetchAPI`** to the phone's views. The path-to-view mapping would live in one shared function every page Task edits, the shapes would be converted far from the component that needs them, and `fetchAPI` is a module function that cannot know whether it runs on the phone.
- **A refusal that throws at once.** A component that calls a missing reader inside an effect's `.then` chain would throw out of the effect and blank the whole page; a rejected promise lands in the component's own error handling.
- **One registry of every phone reader at Ranyar's root.** Seven page Tasks in parallel would all edit that one file.

## Consequences

- On the desktop nothing changes: the context's default is `lib/api`, and the desktop specs pass as before.
- A page Task moves a component to the phone in two steps: read through `useApi()` instead of the import, and wrap it in a `PhoneSource` whose functions read the phone's views. TypeScript checks that each phone function returns the desktop's shape.
- A component the phone cannot feed fails visibly (an error state or `NotOnThisDevice`) instead of silently asking a server that is not there.
- The satellite bundle now carries all of `lib/api`, since the desktop source is the whole module.
- Components that call `lib/api` outside this seam (URL builders, `useProjectNames`, `useUiMode`, the desktop recorder) still need their own answer on the phone; the page Tasks handle each, and the fake phone's guard finds the ones left.

## Invalidation conditions

- If the phone page is ever allowed to reach a laptop's `/api` directly (for example through an authenticated relay route), the refusal could fall back to that route, and this record is reopened.
- If the desktop dashboard moves its reads to a query library with its own cache and providers, the seam moves into that library's fetch layer and this record is superseded.
- If Ranyar stops rendering desktop components and keeps pages of its own again, the phone source and the root wrap go.

## Validation

- `npx tsc --noEmit` and eslint on every changed file passed.
- Playwright, one worker, on the exported page: `satellite-seam.spec.ts` renders the desktop MemoryHero and three StatTiles on Ranyar's Home from a fake `read/summary`, shows none while the phone has no summary, re-reads it after a sync exchange, and sees no request for a laptop's `/api`.
  With the phone sources removed it failed on `/api/workspaces`; with `useCached` polling the queue on the phone it failed on `/api/queue`.
- With one worker, 176 tests in 13 specs passed on 2026-12-21: the desktop's `home` (7), `home-simple` (11), `board` (49), `search` (6), `recordings` (8) and `needs-you` (16), and the satellite's `satellite` (9), `satellite-shell` (26), `satellite-ask` (13), `satellite-notes` (8), `satellite-agents` (16), `satellite-start` (5) and `satellite-seam` (2).
- Each page that Feature T-2mgej moved onto the seam has a spec whose tests end with no request for a laptop's `/api`: `satellite-home.spec.ts`, `satellite-home-artifacts.spec.ts`, `satellite-devices.spec.ts`, `satellite-board.spec.ts`, `satellite-needs.spec.ts`, `satellite-search.spec.ts`, `satellite-recordings.spec.ts`, `satellite-reminders.spec.ts`, `satellite-core.spec.ts` and `satellite-skills.spec.ts`, all over `fakePhone` in `imprint/ui/tests/phone-fixtures.ts`, which fails a test whose page asks a laptop's `/api`.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- Not run on the APK or on the test tablet: that is Task T-ywpxe's device run, still to come. `read/summary` itself is [ADR 0557](0557-a-satellite-reads-its-laptops-memory-summary-and-keeps-the-last-answer-with-its-time.md)'s.
