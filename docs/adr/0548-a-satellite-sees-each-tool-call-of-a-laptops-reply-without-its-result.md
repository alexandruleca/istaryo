---
title: ADR 0548 — A satellite sees each tool call of a laptop's reply, without its result
description: While a laptop answers Ask on the phone or tablet, and in a stored chat opened there, the satellite gets each tool call's name, its one meaningful argument redacted and cut to 120 characters, the lines an edit changed and whether the call failed, and shows them as the conversation component's tool rows, folded from three in a row; a tool's result never leaves the laptop.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked in Python against a home device and the phone's host through a stand-in relay, and in Playwright at 412×915 and 1500×900 on the exported page with a mocked loopback host; not run on the APK against a laptop of this release or through the public relay.
- Amends: [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md) — what a satellite gets of a reply's tool calls (live and from `chat_open`), which stayed on the laptop
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (the `chat` op), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (a satellite holds no memories), [ADR 0060](0060-redact-secrets-before-memories-are-stored.md) (redaction), [Android](../android.md#ask-a-laptop-search-chat-and-echo)

## Context

The owner asked on 2026-12-21 to "show tool calls in Ask too", after Task T-macxn folded runs of three or more tool calls into one row in desktop Chat, Live, hosted sessions, Ranyar's Agents and the controller page.
Ask on the phone and tablet renders through the same conversation component (`components/conversation`), but it had no tool calls to show:

- [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md) kept them on the laptop, "since they quote memory".
  `live_home._wire` sent a live `tool_call` as its name alone ("progress only: its arguments may quote memory"), which the phone's host turned into the line "Searching your memory…", and `chat_open` left a stored chat's tool messages out.
- What quotes memory is a call's result: Chat stores it as the tool message's content and the model reads it ([`chat_store.recorded`](../../imprint/chat_store.py)).
  A call's arguments are what the model asked for, such as a search's query, a source's path or a memory's id.
- The reply's words, which the model writes from those results, already reach the phone, redacted.
- Over the live link the model has only the read tools (`chat._LINKED_READS`), so a call there never edits; the counts of an edit matter for a stored chat started on the desktop and for the shape the dashboard already uses for an agent's calls.

## Decision

**The satellite gets each call's name, what it looked at, how it ended and the lines it changed, and never its result.**

- A live `tool_call` part carries `name`, `summary` and, for an edit, `added` and `removed`; a `tool_done` part with `name` and `failed` follows it when the call's result is in.
- `summary` is the first argument found of `query`, `question`, `source`, `path`, `file_path`, `url`, `command`, `pattern`, `scope`, `subject`, `predicate`, `memory_id`, `id`, `message`, `title` and `name`, redacted whole through `redaction.py`, put on one line and then cut to 120 characters; a call with none of them has an empty summary.
  The name is redacted and cut to 64 characters too.
- `failed` is Chat's own reading of a result that says nothing was done (`chat_research.failed`, such as `[tool error] …`); the result itself stays on the laptop.
- The counts are read from the arguments as the dashboard reads an agent's (`diffCounts`): `old_string` and `new_string`, a list of `edits`, a patch, or a write tool's content.
- `chat_open` returns a stored chat's tool messages as rows `{role: "tool", name, summary, failed, added?, removed?}` in order with its words, under the same 3 MiB bound, which they count toward.

**The phone shows them as the component's memory-tool rows.**
A step for a call another device ran carries `remote` (its summary, state and counts) instead of a result: its row says what it did and to what, a spinner until the laptop says it ended, then done or failed, and does not open.
Three or more in a row fold into one summary row by T-macxn's rules, which count its failures and lines; a call a laptop never says ended stops running when the reply ends.

## Rejected alternatives

- **Send the results too, as desktop Chat shows them.** A result is memory, and a satellite holds none ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)); it would also make an opened chat's frame grow with every search.
- **Keep the name only, as before.** The rows would fold, but each would say "Searched memory" without what was searched, which tells the person little more than the old status line.
- **Send the arguments whole.** A model can put anything in an argument, and long ones (a source's content, a long question) would dominate the frame; one redacted field of at most 120 characters says what the call looked at.

## Consequences

- Ask shows what the laptop looked up while it answers, and an opened chat shows it in place, as the laptop's `/chat` does, without what was found.
- An older phone ignores the new fields and `tool_done`; a newer phone beside an older laptop shows rows without a summary that stop running when the reply ends.
- A chat kept on the phone keeps only its words, as before: a reply there shows its calls while it is written, not when the chat is opened again.
- A query that names something private is now on the phone's screen, redacted, as the question that led to it already was.

## Invalidation conditions

- If the live link offers the model a tool that writes, then whether the phone may confirm or see more of that call is decided again, and this record is amended.
- If redaction misses a secret in a summary in practice, then summaries are dropped or narrowed to tool-specific fields, and this record is amended.
- If people want to read what a call found on the phone, then a home op that reads one result on request, redacted, is weighed against [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md), and this record is amended.

## Validation

Built by Task T-btq8e; run on Linux (WSL2) on 2026-12-21.

- `tests/test_live_link_home.py` runs a satellite and its home device through a stand-in relay on loopback.
  A reply's search with a query of over 300 characters holding a GitHub token, a failed `get_memory`, an edit and a call without arguments reach the phone as the expected `tool_call` and `tool_done` parts; no frame the phone received holds a result, the token, an argument other than the one summarized or the query's tail.
  A summary is redacted before it is cut, so a token at the cut does not pass in part.
  `chat_open` returns a stored chat's tool rows in order, reduced, with a 200 000-character argument cut, no result and no secret, and the 3 MiB bound keeps the newest rows with tool rows counted.
- `tests/test_android_satellite_home.py` runs the phone's dashboard: the page gets `tool` and `tool_done` events and opened tool rows bounded again, without anything else a laptop put in them.
- The `satellite-ask` and `tool-runs` Playwright specs run the exported page against a mocked loopback host and the folding rules without a browser.
  A reply with seven calls shows two plain rows before its first words and five folded into one row, with the failed call in view under it, opening to every row; the stored chat opens with its seven calls folded the same way; a laptop's calls count their failures and lines in the summary.
  Screenshots at 412×915 and 1500×900 are in Artifact A-dn5n7.

Not run: the APK against a laptop of this release, and these parts through the public relay.
