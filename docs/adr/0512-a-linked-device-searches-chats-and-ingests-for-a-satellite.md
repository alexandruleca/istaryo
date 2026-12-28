---
title: ADR 0512 — A linked device searches, chats and ingests for a satellite
description: Over the live link, a paired laptop answers a satellite's search, recall, chat, ingest and note-assist requests from the workspaces their pair covers; chat streams under its own timeout, one home device answers each request, and a phone may also chat through its own model connection.
---

- Status: Amended
- Date: 2026-12-19
- Amended by:
  - [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md) — the ops a home device serves (`chats`, `chat_open`) and who keeps a chat's history (the home device's session instead of the phone, for a `chat` that names one)
  - [ADR 0678](0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md) — the tools of a satellite's Chat: beside the read tools it may prepare a copy to another workspace, which the person approves
- Related: [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (the live link), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (answering agents by permission), [ADR 0138](0138-memories-that-wait-for-llm-tagging-travel-to-a-paired-device-that-tags.md) (work sent to a paired device), [ADR 0145](0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md) (a reply runs until answered or stopped), [ADR 0502](0502-the-person-adds-model-connections-with-their-own-address-and-key.md) (model connections), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) (the satellite), [ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md) (the phone's own connection), [sync](../sync.md#live-link-between-paired-devices)

## Context

A satellite holds no memories, facts or models ([ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)), but the person wants to search their memory, talk to Chat and Echo, and send captures from the phone.
The dashboard API answers only loopback (`api.py:2932-2933`), so a phone cannot open a laptop's dashboard.

The live link between two paired devices that send both ways is already a request channel ([`live_link.py`](../../imprint/live_link.py)).
Its ops register through `@handler` (`live_link.py:224-232`), and a device answers an op it does not know with a polite refusal (`live_link.py:765-767`), so new ops do not break older devices.
Today it serves only agents: `watch`, `live`, `claim`, `trail`, `answer`, `message` and `stop`.
A request must be answered within 10 s, at most 8 run at once, and a frame carries at most 4 MiB, which a streamed chat reply does not fit.

Sending work to a paired device already has precedents: LLM tagging ([ADR 0138](0138-memories-that-wait-for-llm-tagging-travel-to-a-paired-device-that-tags.md)), the GPU privacy filter ([ADR 0122](0122-the-sending-device-filters-on-its-gpu.md)) and Artifact thumbnails ([ADR 0409](0409-each-artifact-version-gets-a-thumbnail-one-device-renders.md)).

## Decision

A device that serves satellites answers five new live-link ops from a satellite peer, and names the ones it serves in its hello, as `claims: true` does for `claim`:

- **`search`** takes the arguments of the MCP `search` tool and returns that device's ranked, redacted results.
- **`recall`** returns facts as the MCP `recall` tool does.
- **`chat`** sends one Chat turn and streams the reply back in parts.
- **`ingest`** takes a URL, a text or a shared file that fits a frame. The device fetches, redacts, embeds and stores it as its own ingestion would, and answers with what it stored.
- **`notes_assist`** takes one Note and an action (Title, Summarize or Tidy) and returns the suggestion. The phone applies it, and the Note syncs as usual.

These ops are served only to a peer whose live hello says it is a satellite, because a desktop has its own memory (`live_link.py`, the `HOME_OPS` check in the request loop).

**Scope.**
Answers read only the workspaces of pairs both devices have on, in the direction that sends to the satellite.
The serving device checks that scope under the send lock immediately before each frame is sealed, as it does for `trail` pages and Live reports, so a pause while a reply waits refuses rather than sending.
`ingest` writes only into the serving device's workspace of an active two-way pair with that satellite.
Each request is recorded on the serving device with the asking device's name from the authenticated pair, as [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) records actions.

**One home device answers.**
The satellite sends each request to one **home device**: the linked device the person chose in its settings when that device is online and serves the op, otherwise the most recently seen linked device that serves it.
A request is never sent to two devices at once, so a capture is never stored twice.
With no home device online, `search` and `recall` fall back to an exact search of the phone's own data, captures wait on the phone and go when a home device links, and the page says which.

**Chat streams under its own timeout.**
The 10 s limit applies until the reply's first part.
After that, the stream lasts while parts keep coming within Chat's silence limit, and it ends when the reply is complete or the person stops it ([ADR 0145](0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md)).
Each part is a frame of its own under the 4 MiB limit.
Streams have their own small limit per link, apart from the 8 requests, so a long reply never delays Live reports or claims.
The home device answers with its own model connection or local model, and with its own fallback rules ([ADR 0503](0503-the-model-on-this-computer-stands-in-for-a-connection-that-is-away.md)).

**A phone may chat through its own connection.**
As built, the phone keeps at most one connection of its own, apart from the laptop's model connections of [ADR 0502](0502-the-person-adds-model-connections-with-their-own-address-and-key.md), and its key stays sealed by the Android Keystore and never syncs ([ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md)).
A turn uses it only when no linked device serves `chat` as the turn starts; a laptop that is reachable but fails ends the turn with its error.
Such a turn carries no tools and searches no memory, and the page says it answers without the person's memory (`satellite_home._chat`, `satellite_cloud.stream`).

## Rejected alternatives

- **Open the laptop's dashboard to the network for the phone.** The dashboard refuses every host but loopback, and an authenticated remote mode does not exist. It would expose the whole API beyond the pair's encrypted channel.
- **Sync the memories so the phone searches them itself.** It is the full replica [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md) rejects: about 8 GB, Qdrant and an embedding model on the phone.
- **Send a capture as a memory without a vector, embedded by the receiving device.** The store allows it (`vectorstore.py:1103-1111`), but it would bring the memories dataset back to a satellite and would skip the fetch a URL needs.
- **Fit a chat reply into one 10 s request.** Replies take longer than 10 s, and Echo needs the first words early.
- **Ask every linked device and take the first answer.** A capture would be stored on each of them, and every chat turn would run on each laptop.

## Consequences

- Search, recall, chat, captures and note help on the phone work whenever one paired laptop is online, from anywhere the relay reaches.
- The relay sees the size and timing of these frames, never their content.
- A device that does not serve an op refuses it politely, and a satellite never asks it: the home choice takes only a device whose hello names the op, so beside an older laptop alone the phone says no paired laptop is reachable and falls back as when offline.
- A home device spends its own model connection's budget on the phone's chats, as it does for its own.
- Graph, Organize and Topics are read-only ops for later; they are not part of this record.

## Invalidation conditions

- If the dashboard gains an authenticated remote mode that a phone can use safely, then these ops are weighed against it, and this record may be superseded.
- If a satellite starts holding memories for an offline search, then `search` may answer locally first, and this record is amended.
- If streamed chat frames delay Live reports or claims in practice, then streams move to a link of their own.

## Validation

The live-link limits, handler registry and refusal were read in `live_link.py` on `dev` at 31ebc441 on 2026-12-19.
Task T-wpq54 built the ops (`imprint/live_link.py`, `imprint/live_home.py`); Task T-w8s8s built the phone's search, chat, Echo and Share on them (`android/app/src/main/python/satellite_home.py`).
On Linux (WSL2):
- `tests/test_live_link_home.py` runs linked devices through a stand-in relay on loopback. Only a satellite may ask; an older device refuses each unknown op and stays linked; search and recall read only the shared workspace, and recall redacts; a capture stores text, a file and a fetched URL only in the paired workspace, never fetches a URL on the home device's networks, and checks the two-way pair again after fetching; note suggestions use the existing redacted prompts; chat streams beyond ten seconds while Live still answers, carries the phone's conversation redacted, uses the home model with only the read tools, and stops on close or cancel; the home choice follows capability, seen time and `sync.home_device` without retry; a queued result and the next chat part are refused after a pause; two streams leave the regular request slots free.
- `tests/test_android_satellite_home.py` runs the phone's side: search and recall ask the home device or fall back to an exact local search and say why, chat streams the laptop's reply with the phone's history, stopping the read closes the reply on the laptop, and a share waits offline and then goes once.

On devices, on 2026-12-19:
- On an Android 16 x86_64 emulator running the arm64 APK, paired with a scratch laptop through a local relay, search returned the laptop's ranked result online and the phone's exact matches offline, Chat carried the earlier turns, a shared text reached the laptop's `ingest` once, and Title, Tidy and Summarize went to its `notes_assist` (Task T-w8s8s).
- On a physical arm64 tablet (Android 12), push-to-talk Echo recognised a spoken question on the device, the scratch laptop's `chat` op answered it in streamed parts, and Android's text-to-speech read the answer aloud (Task T-w8s8s).

Not yet run: these ops through the public relay with a released build (Task T-679g4), and Share from another app's share sheet rather than an `am start` intent.
