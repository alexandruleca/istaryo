---
title: ADR 0644 — Artifacts unchanged for thirty days are in an Archive
description: The library comes a page at a time and leaves out what nobody changed for 30 days, which is worked out at each reading and never stored.
---

- Status: Accepted
- Date: 2026-12-27
- Related: [ADR 0406](0406-artifacts-are-versioned-records-each-workspace-keeps.md), [ADR 0445](0445-dashboard-pages-read-their-stores-in-one-go-and-once.md), [docs/artifacts.md](../artifacts.md#the-artifacts-page)

## Context

Agents make several Artifacts a day, and the library sent every one of them at each reading, to the Artifacts page and again to Home, which shows four.
On a Windows laptop with 83 Artifacts that took about a second, and it grew with each new one.
Most of the wait was not the work, 11 ms, but Python's lock: the server fetched the states row by row, twice, and opened the settings file once per card.

The owner asked for pages, and for Artifacts older than 30 days to go to an archive.

## Decision

- **Pages.** `GET /api/artifacts` gives 24 cards from an `offset`, at most 100, with how many match over all pages. Filters and the search run on the server over every Artifact. Home asks for the four newest.
- **The Archive.** An Artifact is in it when its last change is more than 30 days old and nothing about it waits for the person: it is not pinned, and has no open Comment and no live Public link.
- **Worked out, not stored.** `artifacts.is_archived` decides at each reading from the Artifact's own state. Any change brings it back by itself, paired devices agree without a new event, and links, Versions, Comments, sync and memory search do not know the Archive exists.
- **Searching looks everywhere.** Words typed in the library also find archived Artifacts, marked as such. The agents' `artifacts` tool and `istaryo artifacts` leave the Archive out of a plain list, say how many they left out, and look in it when they are given `text`. An agent that looks for earlier work therefore finds it instead of making a second one.
- **Ranyar** has every card on the device already, so it filters there and draws 24 at a time.

## Rejected alternatives

- **An archive event, by the person or by upkeep.** It needs a rule for two devices that archive and change the same Artifact at once, and a way back for each case.
- **Move old files to slower storage or delete them.** The owner asked for a shorter library, not for less history. Deleting stays the person's.
- **Hide shared or discussed Artifacts too.** An address that is open to others and feedback nobody answered are what the person most needs to see.
- **Load more while scrolling on the desktop.** A page number can be gone back to, and the sources and review lists already work that way.
- **A setting for the 30 days.** Finished Tasks leave the Board after a fixed time as well, and nobody has asked for another one.

## Consequences

- After a month without work, the library can be empty while the Archive is full. The page says so.
- The page's address does not name the page number. Coming back from an Artifact returns to the same place; reloading starts at the first page.
- The server still reads every state for each page, since the filters offer every value. At 83 Artifacts that is 0.4 MB.

## Invalidation conditions

- If the states grow to where reading them all takes longer than the wait for the lock, keep the cards' columns in the projection and page in SQLite.
- If people look for old Artifacts in the library more than they search for them, make the days a setting.

## Validation

`tests/test_artifacts_archive.py` covers pages, the rule and its exceptions, search, the tool and the CLI; `artifacts.spec.ts` and `satellite-artifacts.spec.ts` cover both libraries.

Measured on 2026-12-27 on Windows 11 with a copy of a store of 83 Artifacts, median of seven readings, with the server's thread settings:

| | Before | After |
|---|---|---|
| Alone | 11 ms | 6 ms |
| Beside two busy threads | 1,137 ms | 249 ms |
| Size of the answer | 93 KB | 29 KB |

The running dashboard took 0.8 to 1.4 s for the same list before the change.
