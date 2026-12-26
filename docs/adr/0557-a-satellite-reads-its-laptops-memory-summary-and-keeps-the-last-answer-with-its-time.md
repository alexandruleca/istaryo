---
title: ADR 0557 — A satellite reads its laptop's memory summary and keeps the last answer with its time
description: A home op `summary` sends a satellite the shared workspace's memory, project, source, topic and language counts, the monthly timeline, the ten newest sources by redacted title, project, kind and time, the snapshot's time and the laptop's name, within 32 KiB; the phone serves it as read/summary, keeps the last answer with when it came and serves that, marked, when no laptop answers, and drops it once that laptop is no longer paired.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Python against a home device through a stand-in relay and on the phone's host with a stubbed live link; Home shows it from 768 px (Task T-yczsy), checked in Playwright with a fake phone; on 2026-12-21 Task T-ywpxe's run of the APK on the test tablet (Lenovo TB-J616F, Android 12), paired with a laptop on this Feature's code through a local stand-in relay, showed that laptop's real summary on Home; it was not run through the public relay.
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (home ops), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (a satellite holds no memories), [ADR 0152](0152-dashboard-summaries-are-served-stale-while-they-refresh.md) (the summary's snapshot), [ADR 0548](0548-a-satellite-sees-each-tool-call-of-a-laptops-reply-without-its-result.md) (bounding and redacting what reaches the phone), [ADR 0060](0060-redact-secrets-before-memories-are-stored.md) (redaction), [sync](../sync.md#requests-from-a-satellite)

## Context

The owner asked on 2026-12-21 for Ranyar's pages on a tablet to "feel like the desktop" (Feature T-2mgej) and chose the recommended mix of Artifact A-dbdje.
The mix gives Home the desktop's right column: the Memories hero, the stat tiles, Recently added and the "Updated 4 min ago" line.
On the desktop these read `GET /api/dashboard`, the snapshot [`dashboard_summary`](../../imprint/dashboard_summary.py) keeps per workspace ([ADR 0152](0152-dashboard-summaries-are-served-stale-while-they-refresh.md)).

- A satellite holds no memories ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)), and the phone never calls a laptop's `/api` (the coordinator's decision on T-2mgej): it asks over the live link's home ops ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)).
- The snapshot holds more than Home's right column: the Breakdown's six lists of names, the tagging backlog, a rebuild's error text, and each recent source's key, which for a file is its path on the laptop.
- A tablet on Home is often away from the laptop, and a column of zeros would say the memory is empty.

## Decision

**A home op `summary` sends the counts and the newest sources, and nothing else of the snapshot.**

- [`live_home.summary`](../../imprint/live_home.py) reads `dashboard_summary.get` for the shared workspace and answers `{device, built_at, stale, total, added_7d, project_count, source_count, topic_count, lang_count, timeline, recent}`.
  `timeline` is the last 12 months' counts; `device` is the laptop's name.
- `recent` is up to 10 sources, newest first, each `{title, project, kind, time, memories}`.
  `title` is a conversation's title, else the last part of the source's key, so a file's folders never leave the laptop.
  It is redacted whole through [`redaction.py`](../../imprint/redaction.py), then put on one line and cut to 120 characters, as a tool call's summary is ([ADR 0548](0548-a-satellite-sees-each-tool-call-of-a-laptops-reply-without-its-result.md)); the project and the device name go through the same, cut to 128.
  `kind` is `conversation` or `document`, read as the desktop picks its icon.
- The answer stays within 32 KiB, under a hundredth of a frame: past it the oldest sources are left out.
- The snapshot keeps the 10 newest sources; the desktop's Home still lists 6.
- The Breakdown's lists, the largest project and top topic names, Needs attention, Ingestion progress and a rebuild's error stay on the laptop.

**The phone serves it as `read/summary` and keeps the last answer.**

- [`satellite_home.summary`](../../android/app/src/main/python/satellite_home.py) asks the home device and answers `{state: "live", received_at, summary}`, bounded and redacted again, since a laptop of another release may send more.
- It keeps that answer with `received_at` in `laptop-summary.json` in the data folder, which no sync dataset reads.
- When no laptop answers (offline, a timeout, a refusal, or a laptop of an older release without the op), it serves `{state: "kept", received_at, reason, summary}`; with nothing kept, `{state: "none", reason}` and no counts.
- A kept answer is served only while its laptop's pair is active and on; once that pair is paused, forgotten or removed, the file is deleted.

## Rejected alternatives

- **Send the snapshot whole, as `/api/dashboard` returns it.** The page could reuse every desktop component unchanged, but the snapshot carries file paths, the Breakdown's names of every large project, topic and domain, and error text; the coordinator kept the Breakdown, Needs attention and Ingestion progress on the laptop.
- **Send each recent source's key, as the desktop links it.** The phone opens no laptop page from it, and the key of a file is its path there; the title is what the row shows.
- **Show nothing without a laptop.** Home would lose its right column whenever the tablet is away; the kept answer, marked with its time, says how old it is instead.
- **Keep the last answer after its laptop is unpaired.** It would leave that laptop's counts and titles on a phone the person stopped sharing with.

## Consequences

- Home can show the laptop's memory at a glance and stays filled offline, marked with when the phone last heard from it.
- The phone keeps up to 10 redacted titles and the laptop's counts between visits; the person's earlier choice to pause or end the pair removes them.
- Each `read/summary` asks the laptop once and is logged in its `live-requests.jsonl` like other home ops; a page that polls every 60 seconds, as the desktop's Home does, adds one line a minute while open.
- A laptop of an earlier release refuses the op as unknown; the phone says it needs an update and serves the kept answer, if any.
- A secret in a title that `redaction.py` does not recognise reaches the phone, as it would in a search result.
  Its token patterns need a boundary before the token, so a file named `notes-ghp_…` keeps its token in the title.

## Invalidation conditions

- If the phone needs the Breakdown or Needs attention, then what `summary` sends is decided again, against [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md), and this record is amended.
- If redaction misses a secret in a title in practice, then titles are dropped for documents or narrowed further, and this record is amended.
- If the phone ever keeps memories of its own, then it counts them itself and this op is retired.

## Validation

Built by Task T-m3saz; run on Linux (WSL2) on 2026-12-21.

- `tests/test_live_link_home.py` runs a satellite and its home device through a stand-in relay on loopback.
  Twelve sources stored in the shared workspace and one in another answer with the shared workspace's counts, the ten newest sources, a conversation's title holding a GitHub token redacted and cut to 120 characters, a file named with a token redacted, and neither a path, the other workspace's names nor the oldest two sources on the wire; the desktop's snapshot still lists six.
  A snapshot with 50 sources of 100 000-character paths and projects, 99 months and extra lists answers 10 sources, 12 months, cut fields, nothing else of the snapshot and under 32 KiB; under a smaller bound the oldest sources go first.
- `tests/test_android_satellite.py` runs the phone's host with a stubbed live link: the answer is bounded and redacted again and kept, then served with its time when the laptop is offline, times out or refuses; with nothing kept it says so without counts, also beside an older laptop and a laptop that answers text; a paused pair removes the kept answer.
- `imprint/ui/tests/satellite-home.spec.ts` reads the summary on Home's Your memory from 768 px with a fake phone: the desktop's MemoryHero and StatTiles from a live answer, the read again every 60 s while Home is open, a kept answer shown as of when it came and marked when its refresh fails, a dropped one staying dropped, none ever received shown without counts, and a phone's Home not asking for it; `satellite-seam.spec.ts` reads it again after a sync exchange.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).

Not run: the APK against a laptop of this release and the op through the public relay.
The real-tablet check is Task T-ywpxe's device run, still to come.
