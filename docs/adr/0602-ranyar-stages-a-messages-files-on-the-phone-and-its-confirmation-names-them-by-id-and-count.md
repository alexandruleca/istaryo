---
title: ADR 0602 — Ranyar stages a message's files on the phone, and its confirmation names them by id and count
description: The page posts a message's files for an agent to the phone's own loopback server, which keeps them in memory; the agent action Android confirms names them by id and count, says how many go, and the phone sends them over the live link with a wait sized for their upload.
---

- Status: Accepted
- Date: 2026-12-24
- Scope: messages and prompts with files from Ranyar's agent conversation to a paired device's agent; Task T-nxm5g
- Related: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md), [ADR 0571](0571-ranyar-keeps-a-file-input-until-the-person-unlocks-again.md), [ADR 0594](0594-ranyar-answers-each-agent-action-with-a-token-and-sends-the-page-its-reply-later.md), [ADR 0596](0596-a-hosted-session-takes-images-and-files-with-a-message.md), [ADR 0601](0601-a-session-in-a-terminal-gets-a-messages-files-as-paths.md), [Android](../android.md#page-by-page)

## Context

A message or prompt to a paired device's agent takes up to six files, under 16 MB together as base64 (ADRs 0596, 0601).
Ranyar's page asks the app for each agent action with `window.prompt("agent", payload)`, the only call that reaches its native side; `MainActivity` asks for a fingerprint or the screen lock, then Python's `confirmed_action` sends the payload over the live link (ADRs 0518, 0594).
Whether a WebView prompt carries several megabytes of base64 was never checked, and Android's confirmation showed only a title, so it could not say what would go.
The live link waits 60 seconds for a message with files (ADR 0596), set for a laptop's connection; a phone's upload of close to 16 MB at 1 Mbit/s takes over two minutes.

## Decision

**The page stages the files on the phone's own server first.**
`POST /api/satellite/staged/add`, under the page's credential like every other request, takes `{attachments}` up to Chat's 16 MB, checks them as Chat checks them (`chat_attachments.unpack`) and answers `{id, count}` with a random id.
A file the laptop would refuse for its kind, size or number is refused here, in the same words, before Android asks anything.

**The confirmed action names them by id and count.**
The payload of a `message` or `prompt` carries `staged: {id, count}` instead of the files.
Android's confirmation says how many go: "Send this prompt with 2 files?".
`confirmed_action` takes the staged files, refuses them when their number is not the confirmed count, and sends them as the action's `attachments` over the live link.
A payload that carries `attachments` itself, or names staged files on any other action, is refused, so nothing goes that the confirmation did not count.

**Staged files live in the app process's memory only.**
They are never written to storage.
The confirmed action takes them whatever the laptop answers; the page drops them when the confirmation is cancelled or the action failed before it ran; locking the app drops every one; and a restart leaves none.
At most two messages' files wait at once, and none longer than ten minutes.
The page's draft keeps its own copy: a cancelled confirmation, an offline laptop or a refusal leaves the text and the files in the box, and the next Send stages them again.

**The wait covers the upload.**
A message with files waits ADR 0596's 60 seconds plus its base64 at 128 KiB a second, about three minutes for one close to 16 MB, and runs on a thread of its own, off the executor that pairing, closing and unlock share.

**The page refuses what cannot go, before anything is picked or sent.**
Each agent in a device's report says what a message to it may carry (ADRs 0596, 0601).
The page reads it with the desktop's rules and words for a paired device's agent and keeps its draft as the desktop's box does, so both give the same reasons.
When the agent or its device takes no files, the Attach button says why instead of opening the picker, and Send keeps a draft with files rather than send its text alone.

## Rejected alternatives

- **The files inside the prompt's payload**, which the T-03tmv branch tested from Python's entry point: the size a WebView prompt carries is unchecked, and Android's confirmation could not say how many files went.
- **Staging in a file under the app's private storage:** a crash or a killed process would leave copies to find and remove at the next start, and the draft is lost with the process anyway (ADR 0571).
- **Python reading the staged files' count for the confirmation's title:** a call into Python on the main thread before every agent action can wait behind sync for the interpreter; the payload's count, checked by Python before anything is sent, says the same.

## Consequences

- Megabytes go from the page to Python over loopback HTTP, and never through the prompt or `evaluateJavascript`.
- A send holds the files twice while it runs: in the page's draft and in the request being sent.
- While a large upload runs, the live link's other requests wait behind it, as ADR 0596 notes, so the conversation can read as offline for a moment.
- A page that dies between staging and its confirmation leaves its files in memory until the app locks or ten minutes pass.

## Invalidation conditions

- If WebView offers a message channel that only the page's own main frame can reach and carries binary data, then send the files through it and drop the staging route.
- If uploads from phones routinely take longer than the wait, then size it from the link's measured rate.
- If the page can ever be served by another release than the app's own (ADR 0594's condition), then the staging route and the payload's `staged` field need a version.

## Validation

On Linux in WSL:

- `tests/test_android_satellite.py`: staging refuses an empty list, seven files, an unreadable file and an image over 2 MB with Chat's words, and a declared 16 MB body before reading it; a confirmed prompt sends the staged files with the wait for their size and lets them go; a laptop that is offline or refuses lets them go too; another count, files in the payload and files on an answer send nothing; a dropped or expired id finds nothing; locking drops them and nothing reaches the data folder; the wait for a 15 MB message is at least 180 seconds.
- `tests/test_live_link.py`: the phone's entry points stage files through the real loopback route and send them through a local relay to a hosted session on another device process, under the answer grant and without it, refused over 16 MB and over six files, and a message of six pictures, 15.1 MiB as base64, arrives whole; nothing stays staged.
- `AgentActionsTest.kt` (JVM): the confirmation's title counts the files, a malformed count names none, and a message with files runs off the shared executor.
- `satellite-agents.spec.ts` (Chromium, the app's side mocked): Android's picker's files go with a prompt after one confirmation that names them by id and count, while its turn runs too; a cancelled confirmation and an offline laptop keep the text and the files and let the staged ones go; a file added while a send waits stays; a session or device that takes no files, or no images, says why; Attach and each chip's Remove are 44 px at phone width.

Not verified: Android's own picker, confirmation and WebView on a device, and an upload over a phone's mobile network.
