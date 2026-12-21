---
title: ADR 0541 — A satellite's chats are its home device's Chat sessions, and on the phone only when no laptop can keep them
description: A chat started on the phone or tablet while a home device that keeps chats is reachable becomes one of that laptop's own Chat sessions, listed, opened and continued over two new live-link ops and a chat key on chat; a chat started with no such laptop, answered by an older laptop or by the phone's own cloud key, is kept on the phone and listed apart; each chat continues where it started.
---

- Status: Amended
- Date: 2026-12-20
- Scope: Checked in Python against a home device and the phone's host through a stand-in relay, and in Playwright at 1500×900, 900×1500 and 412×915, light and dark; not run against a laptop of this release or through the public relay; on the Lenovo tablet Ask's chats passed against a stand-in laptop (Task T-9e9cw).
- Amends: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) — the ops a home device serves (`chats`, `chat_open`) and who keeps a chat's history (the home device's session instead of the phone, for a `chat` that names one)
- Amended by: [ADR 0548](0548-a-satellite-sees-each-tool-call-of-a-laptops-reply-without-its-result.md) — what a satellite gets of a reply's tool calls, live and from `chat_open` (each call's name, a redacted summary, how it ended and an edit's line counts; never its result)
- Related: [ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md) (when a turn uses the phone's cloud key, unchanged), [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) (the sidebar's Chats and the phone's immersive chat), [ADR 0141](0141-chat-summarizes-what-no-longer-fits-and-can-look-back.md) (the running summary), [ADR 0145](0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md) (a reply per chat session), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (what a satellite keeps), [Android](../android.md#ask-a-laptop-search-chat-and-echo), [sync](../sync.md#live-link-between-paired-devices)

## Context

Ask on the phone and tablet app kept a conversation only while its page was open, and sent up to 200 earlier messages with each turn ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md), `live_home.HISTORY`).
The Feature T-3r3y2 asks for chats in ChatGPT's style: listed by day in the tablet's sidebar and on the phone's Ask page, opened to continue them, and started with New chat.
The shell already leaves the sidebar's Chats section for that list ([ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md)).
Task T-dqckg named two places a chat could be kept: the home device's Chat sessions through the live link, or the phone, which answers through its own cloud key when no laptop is reachable ([ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md)).

What each side supported, read on the Feature branch at 412b6035:

- A laptop keeps its Chat sessions in a SQLite database per workspace ([`chat_store.py`](../../imprint/chat_store.py)): a title from the first message, the messages with their tool calls, and the running summary of the earliest ones ([ADR 0141](0141-chat-summarizes-what-no-longer-fits-and-can-look-back.md)).
  The desktop's `/chat` lists, opens and continues them, and one reply at a time is written per session ([`chat_replies.py`](../../imprint/chat_replies.py), [ADR 0145](0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md)).
- The live link's `chat` op answered one turn from the history the phone sent and stored nothing (`live_home.chat`, a reply keyed `live-…`); no op listed or read a session.
- A device names the home ops it serves in its live hello, and the phone asks only a device that names the op, so an older laptop is never sent one it lacks ([ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)).
- A cloud-key turn happens precisely when no laptop serves Chat, so no laptop can keep that chat as it is written.

## Decision

**A chat is kept where it started.**

- When the home device serves `chats` as a chat starts, the chat is one of that device's own Chat sessions, in the workspace the pair shares.
  The desktop's `/chat` on that laptop lists it beside its own, and a chat started there can be opened and continued on the phone or tablet.
  It continues only on the device that keeps it: when that device is not reachable, the turn ends with an error naming it, and neither another laptop nor the cloud key answers it.
- Otherwise the phone keeps the chat itself: when no laptop is reachable and the cloud key answers, or when the only reachable laptop is an older release that serves `chat` but not `chats`.
  Such a chat lives in `phone-chats.json` in the phone's data folder, which no sync dataset reads and Android's backups leave out with the rest of the app's data.
  Its later turns go to a laptop that serves `chat`, with the history the phone keeps, or to the cloud key under ADR 0525's rule, and are recorded on the phone either way.
  The phone keeps its 50 newest chats.

**Two new home ops, and a chat key on `chat`.**

- `chats` lists the shared workspace's sessions that have messages, newest first, at most 100, with their titles redacted.
- `chat_open` returns one session's user and assistant messages, redacted, as many of the newest as fit in 3 MiB of the 4 MiB frame; tool calls and their results stay on the laptop, since they quote memory.
- `chat` takes an optional `chat`: an empty string starts a session, an id continues one, and then the phone sends no `history`.
  The laptop reads the history and the running summary from the session, stores the person's message redacted, records the reply as the desktop's Chat does (the summary, tool calls and the reply or what was written of it before a stop, through the same `chat_store.recorded`), and names the session in the stream's first part.
  The reply is registered under the session, so the desktop shows it as being written and a chat is never answered from two places at once.
  It keeps its events as the desktop's Chat writes them, so the laptop's `/chat` can follow it from its first event, and the phone gets only its words, notices and progress.
  A turn that arrives while the chat's reply is still ending, as one sent just after Stop does, waits up to 5 seconds for it to record what it wrote before it is refused.
  With `retry`, a question asked again after its reply failed is kept once and heard once: when it is already the session's last message, the laptop neither stores it again nor sends it to the model twice.
- A request can name the device it goes to, so a turn and an opening go to the laptop that keeps the chat even after another one became the home device.

**The page lists both.**
The tablet's sidebar and the phone's Ask page show the home device's chats grouped by day (Today, Yesterday, This week and on), then the phone's own under **On this phone**.
On a phone only an open chat hides the bottom bar, and its Back returns to the list.
Under the composer the page says where answers come from and where the chat is kept: the laptop, which keeps it; the laptop, with the chat kept on the phone; the cloud provider, without memory, with the chat kept on the phone; or nowhere, with what to do.

## Rejected alternatives

- **Keep every chat on the phone.** It needs no new op, but a chat on the tablet would not show in the laptop's `/chat` or on another phone, each turn would carry up to 200 messages over the relay, and the running summary that keeps a long chat within the model's context lives only in the laptop's store.
- **Sync the laptop's chat sessions to the phone as a dataset.** A satellite holds only small datasets and no memory ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)), and a session's tool results quote memories; laptops do not sync their chats with each other either.
- **Continue a laptop's chat elsewhere when that laptop is away.** Its history is on that laptop; another laptop or the cloud key would need it copied off first, and the cloud would answer without the memory the chat was written with.

## Consequences

- The tablet, the phone and the laptop that keeps a chat share one history of it; a second laptop keeps its own chats, and the phone lists those of its current home device.
- The phone's turns appear in the laptop's `/chat` as ordinary chats, with the person's messages as redaction left them.
- As before, closing the phone's stream stops a reply on the laptop, unlike a reply the desktop starts; the session keeps what was written.
- A failed turn leaves its question in the chat, as desktop Chat does; Retry asks it again without a second copy, on the laptop and on the phone, and the page lets nothing be sent while a chat it opens is still loading.
- Beside an older laptop, chats are kept on the phone and the page says to update it; once it is updated, new chats go to it and the phone's earlier ones stay on the phone.
- The phone cannot yet rename or delete a chat, nor move one of its own to a laptop.

## Invalidation conditions

- If laptops start syncing their chat sessions with each other, then the phone lists every laptop's chats and this record is amended.
- If people want a chat kept on the phone moved to a laptop once one is reachable, then a home op that imports a history is weighed, and this record is amended.
- If replies stop half-written in practice because the phone's dashboard closes (the app leaving the screen, [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)), then a laptop's reply for a chat it keeps runs on as the desktop's does and the phone reattaches, and this record is amended.

## Validation

Built by Task T-dqckg; run on Linux (WSL2) on 2026-12-20.

- `tests/test_live_link_home.py` runs a satellite and its home device through a stand-in relay on loopback.
  `chats` and `chat_open` read only the shared workspace's sessions, leave out empty sessions and tool messages, redact what they send, and refuse another workspace's session or a malformed id.
  A new chat creates a session there whose id is the stream's first part, and the session then holds the redacted message, the reply and the running summary; the next turn hands the model the stored history and summary.
  A chat whose reply the desktop is writing refuses the phone's turn, closing the phone's stream stops the reply and keeps what was written, and a request pinned to a device goes only to that device.
  The desktop's own reply watcher (`api._watch`), attached to a reply the phone started, reads its words, tool call and final message as the dashboard's `readChatEvents` does, while the phone gets neither the tool's arguments nor the final message.
  A retried question is stored once and the model hears it once; a turn sent just after Stop waits for the stopped reply and hears what it wrote, and one sent while the stopped reply takes longer than the wait is refused as still finishing.
- `tests/test_android_satellite_home.py` runs the phone's dashboard.
  A new chat goes to the laptop that keeps chats and the page learns where it is kept; a laptop's chat continues only on its device and never on the cloud key, even with a key saved.
  Offline with a cloud key, the chat is kept on the phone, listed and opened with the message redacted, and its next turn carries its history to the provider; beside an older laptop the chat is kept on the phone, that laptop hears its history on the next turn, and the list says to update it.
- `tests/test_chat_stream.py`, `tests/test_chat_memory.py` and `tests/test_connection_fallback.py` pass with the desktop's Chat recording through `chat_store.recorded`.
- The `satellite-ask`, `satellite-shell` and `satellite` Playwright specs (32 tests) run the exported page against mocked loopback answers, and `satellite-notes` (8) passes beside them after the merge with T-a2901's Notes.
  On a phone, Ask lists chats under Today, Yesterday and On this phone with the bottom bar shown, opens one under its title without the bar, continues it, and Back returns to the list; on a 1500×900 tablet the sidebar lists them, marks the open one, and New chat starts afresh.
  Stop leaves the turn stopped, Retry after an error sends the same message again, and the line under the box names the laptop, the cloud provider without memory, or neither.
- Task T-9e9cw's Playwright run on 2026-12-20, on the Feature branch at 3e481bb4, took every page of the app at 1500×900, 900×1500 and 412×915, light and dark, on invented data (Artifact A-610d6): the chat list by day, in the sidebar at 1500 px, in the rail's menu at 900 px and on Ask at 412 px, and an open chat passed with no sideways scroll and no target under 44 px.
  On a phone the top bar's sync state cuts a long chat title ("Launch day che…"), filed as T-7jtxn.

Not run: the APK on a device or an emulator against a laptop of this branch, and these ops through the public relay; the check on the tablet itself is Task T-9e9cw.
