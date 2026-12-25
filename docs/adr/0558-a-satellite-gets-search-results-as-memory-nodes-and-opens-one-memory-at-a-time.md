---
title: ADR 0558 — A satellite gets search results as memory nodes and opens one memory at a time
description: Asked for nodes, the live-link search op answers the relevant results as memory nodes (id, title, project, type, source, tags, time, a 300-character snippet cut from the redacted content, score and match) within 256 KiB, a new home op `memory` opens one node's content redacted and cut to 32 000 characters, and Ranyar's ask/search passes the nodes through when its page asks for them while a laptop of an earlier release still answers text.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Python against a home device through a stand-in relay and on the phone's host with a stubbed live link, and in Playwright on Ranyar's Search page (Task T-hn0qf) with a fake phone; on 2026-12-21 Task T-ywpxe's run of the APK on the test tablet (Lenovo TB-J616F, Android 12), paired with a laptop on this Feature's code through a local stand-in relay, searched real memories (20 cards) and opened one; it was not run through the public relay.
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (the `search` op), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (a satellite holds no memories), [ADR 0364](0364-a-search-result-is-shown-only-when-it-is-similar-enough-or-an-exact-match.md) (the relevance cut-off), [ADR 0548](0548-a-satellite-sees-each-tool-call-of-a-laptops-reply-without-its-result.md) (redacting before cutting what reaches the phone), [ADR 0060](0060-redact-secrets-before-memories-are-stored.md) (redaction), [sync](../sync.md#requests-from-a-satellite)

## Context

The owner asked on 2026-12-21 for Ranyar's pages on a tablet to "feel like the desktop" (Feature T-2mgej) and chose the recommended mix of Artifact A-dbdje, whose Search page shows the desktop's result cards and preview pane.

- The desktop's Search page lists up to 30 memory nodes from `GET /api/search` ([`cli_viz.search_nodes`](../../imprint/cli_viz.py)), each with its label, source, project, type, match and the start of its content, and opens one with `GET /api/memory/{id}`.
- The phone's search asked the home device's `search` op, which answers the MCP search's compact text ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)), already redacted and already carrying each result's source, project and excerpt; a page cannot draw cards from it.
- A satellite holds no memories ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)) and never calls a laptop's `/api` (the coordinator's decision on T-2mgej).
- A phone of an earlier release asks `search` for text, and a laptop of an earlier release answers only text.

## Decision

**Asked with `nodes: true`, `search` answers memory nodes, never their content.**

- [`live_home.search_nodes`](../../imprint/live_home.py) ranks with the desktop's own `cli_viz.search_nodes`, taking `query`, `limit` (1 to 30), `project`, `type`, `domain` and `mode`, and answers `{nodes, notes}`.
- It keeps only the results that pass compact search's relevance cut-off ([ADR 0364](0364-a-search-result-is-shown-only-when-it-is-similar-enough-or-an-exact-match.md)), so weak matches the phone never showed as text do not leave the laptop now.
- Each node is `{id, title, project, type, source, tags, time, snippet, score, match}`:
  - `snippet` is the stretch of the content around the query's words (`mcp_output.excerpt`), cut to 300 characters from the content redacted whole through [`redaction.py`](../../imprint/redaction.py), on one line with an ellipsis where it was cut;
  - `title` is the desktop's label read from the redacted content; it, the project and the type are cut to 120 and 128 characters, the source to 256, each redacted first;
  - `tags` keeps `lang`, `layer`, `kind` and at most ten `domain` and `topics` of 64 characters;
  - `time` is when the memory was first recorded, `score` its similarity and `match` how it matched.
- The answer stays within 256 KiB: past it the lowest-ranked nodes are left out.
- Without `nodes` the op answers text as before.

**A home op `memory` opens one node.**
It takes the node's `id` and answers the node's fields with `content` redacted whole and then cut to 32 000 characters, `length` and `truncated`; it reads only the shared workspace, so another workspace's id is refused.

**Ranyar passes them on when its page asks.**

- `ask/search` with `nodes: true` asks the home device for 20 nodes and answers `{source: "home", device, fingerprint, nodes, notes}`, each node and note bounded and redacted again on the phone.
  It passes the page's `filters` (`project`, `type`, `method` `hybrid` or `semantic`) through, for text too.
- A laptop that answers text, being of an earlier release, is shown as text, as `{source: "home", device, text}`; with no laptop the phone's exact matches answer, as before.
- `ask/memory` takes `{id, device}`, `device` being the search answer's `fingerprint`, and asks only that laptop; without `device` it asks the home device.

## Rejected alternatives

- **Answer nodes always.** Today's Ask page and every phone of an earlier release read `text`; they would show nothing until the new page lands.
- **A new op for nodes.** The phone could tell an older laptop by the missing op before asking, but the old `search` already answers text, which the phone shows; one op keeps a single place for search's checks and its record.
- **Send each node's content, as `/api/search` does.** The list would carry whole memories the person may never open; the coordinator chose to fetch a node's content only when it is opened, one at a time.
- **Send every ranked result, as the desktop's page does.** The phone's text search already hid results under the cut-off; sending them now would put more of the memory on the phone for no better answer.

## Consequences

- The Search page can render the desktop's result cards and preview, and opens a whole memory only on request, from the laptop that found it.
- A memory's source key, which for a file is its path on the laptop, reaches the phone as it already did in the text answer.
- A laptop of an earlier release refuses `memory` as unknown; the phone says it needs an update, and its search answers text the page shows as text.
- A secret in a memory that `redaction.py` does not recognise reaches the phone, as it did in the text answer.

## Invalidation conditions

- If redaction misses secrets in snippets in practice, then snippets are narrowed or dropped for the title alone, and this record is amended.
- If the phone needs neighbours, the graph or a source's whole text, then each is weighed as its own op against [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md), and this record is amended.
- If no phone of an earlier release is left in use, then `ask/search` answers nodes without being asked, and this record is amended.

## Validation

Built by Task T-1bhgd; run on Linux (WSL2) on 2026-12-21.

- `tests/test_live_link_home.py` runs a satellite and its home device through a stand-in relay on loopback.
  A memory of about 4 500 characters holding a GitHub token comes back as one node whose snippet is at most 302 characters, cut around the query with the token redacted, with neither the token, the content's start or end, nor another workspace's memory on the wire; opened, its content comes whole and redacted, cut and marked under a smaller bound, and another workspace's id, an empty id and a 200-character id are refused.
  Thirty results with 100 000-character fields, 50 tags and a path context answer at most 30 nodes with every field cut, the weak result left out, no token, path or content, under 256 KiB; under a smaller bound the lowest-ranked go first; a limit of 31, a boolean limit, a numeric project and an unknown mode are refused.
- `tests/test_android_satellite_home.py` runs the phone's host with a stubbed live link: nodes reach the page with the laptop's fingerprint, at most 20, only their fields, bounded and redacted again, with the filters passed through and bad filters refused; a laptop that answers text is shown as text; opening a node asks only its laptop, bounds and redacts it again, and says why when that laptop refuses or is unreachable.
- `imprint/ui/tests/satellite-search.spec.ts` renders the nodes on Ranyar's Search page (Task T-hn0qf) with a fake phone: the laptop's results, a memory opened from the laptop that found it, a laptop that cannot open one saying why, an older laptop's text, the phone's own matches with no laptop reachable, and a late answer dropped.
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).

Not run: the APK against a laptop of this release and these ops through the public relay.
The real-tablet check is Task T-ywpxe's device run, still to come.
