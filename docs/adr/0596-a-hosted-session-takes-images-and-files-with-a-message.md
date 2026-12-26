---
title: ADR 0596 — A hosted session takes images and files with a message
description: A message to a hosted agent session carries Chat's kinds of files, text as redacted blocks in the prompt and pictures as ACP image blocks where the client takes them, from this device or a paired one that may answer its agents.
---

- Status: Amended
- Date: 2026-12-23
- Scope: Messages to a running hosted session; the composers are Task T-nxm5g and sessions started in a terminal are Task T-69z54
- Amends: [ADR 0570](0570-chat-keeps-attachments-with-the-message.md) — which live-link requests may exceed 4 MiB
- Amended by: [ADR 0601](0601-a-session-in-a-terminal-gets-a-messages-files-as-paths.md) — the live link's `message` with files also reaches a session started in a terminal
- Related: [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md), [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md), [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md), [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md), [ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md), [redaction](../redaction.md#text-sent-to-models)

## Context

The owner wanted to attach images and files to a message for a coding agent, from the desktop and from Ranyar.
A message to a hosted session was text only, on the dashboard's API and in the live link's `prompt` and `message`.
Chat already checks uploads, extracts documents and redacts them (ADR 0570).
The Agent Client Protocol has an `image` content block, and a client says in its answer to `initialize` whether its prompts take one; Istaryo dropped that answer.
An earlier release on a paired device ignores a field it does not know, so it would deliver the text of such a message without its files.

## Decision

**A message to a running hosted session takes Chat's `attachments`, with Chat's kinds and limits.**
At most six files; images up to 2 MiB, text up to 256 KiB and documents up to 10 MiB; a request under 16 MiB.
The text may be empty when there is a file.
Everything is checked and redacted before anything is kept: a refused request queues and saves nothing.

- **Text and documents** go into the prompt's text as named `<attachment>` blocks, in the order sent.
  Their text and all file names pass through the redaction step first: a name as it was given, before unsafe characters are taken out or it is shortened, and a long document's text from past the point where it is cut, so a secret that crosses the cut is recognized whole.
  No file has to be readable inside a client's sandbox.
- **Pictures** go as ACP `image` blocks after the text, which names each one in its place among the files.
  Istaryo sends them only when the running client advertises `promptCapabilities.image`, and refuses them otherwise with a reason that names the client.
  Pixels cannot be redacted: they go as they are to the agent the person sent them to, and to nothing else.
- **The person's typed words** go as written, as before.

The session's view and its Live card say what a message may carry, in the shape of Chat's status.
A client can advertise images while the chosen model takes none: then the agent refuses the prompt or says so itself.
A refused prompt ends its turn with the agent's reason in the conversation, and the session goes on.
An agent may quote the prompt it refuses: picture data in its reason is replaced with `[image data]` before anything keeps it.

**The originals stay beside the session's record.**
`data/hosted/<session>.files`, open only to its owner on Linux and macOS, holds each file under a random id.
The queue, the record, what is learned from it and a Task's copy of the message hold names and other metadata, never content.
A Task's copy names the files in Markdown code, so an `@name` in one addresses nobody, and shortens a text that would leave no room for them.
The dashboard serves a session's own files by id with Chat's headers.
Istaryo removes the folder 30 days after the session ended, the time it also keeps what reopening a session needs; a reopened session starts that time again when it ends.
Files of a message that was still waiting when the session ended go at once; when the server itself ended first, its next start removes them, keeping those the record says were sent.

**A paired device sends them under the grant it already needs.**
The ops `prompt` and `message` with files may take a frame of up to 16 MiB plus 1 KiB for the envelope, from a satellite or a laptop, and wait 60 seconds for the answer instead of 10.
Every other op but a satellite's `chat`, and every answer, keeps 4 MiB.
A device that takes files says `attachments: true` in its live hello.
To one that does not, the sending device refuses the whole message and asks to update it.

**A prompt with files is written on a thread of its own.**
Megabytes do not fit in a pipe's buffer, so writing them on the thread that reads the agent's output could block both processes for good.
A turn stopped meanwhile is cancelled right after its prompt.

**Out of scope:** the first message of a new session, a Task's note, continuing a terminal conversation, sessions started in a terminal, and browser controllers, whose frames stop at 1 MiB (ADR 0529).
A controller's message with files is refused, not sent without them.

## Rejected alternatives

- Giving the agent a path to each file: its sandbox may not let it read there, and it would read the file unredacted.
- Sending a picture to a client that does not advertise images: the protocol does not allow it, and the agent would answer without having seen it.
- Trusting an earlier release to refuse what it does not know: it ignores the field and delivers the text alone.

## Consequences

The originals can hold secrets on disk until the folder goes.
A client keeps its own copy of the conversation, pictures included, by its own rules.
With Privacy Filter on, redacting a large file can take minutes on a CPU, longer than a paired device waits; the message may then arrive although the sender was told it did not.
A device on an earlier release needs an update before it takes files.

## Invalidation conditions

- If a client advertises images only after a model is chosen, then read the capability again when the model changes.
- If ACP gains a way for the agent to refuse one block of a prompt, then show that reason beside the file.
- If uploads delay a slow link's other requests beyond their deadlines, then split them into bounded pieces.
- If the relay's controller frames grow beyond a picture, then revisit the refusal for controllers.

## Validation

On Linux in WSL, `tests/test_hosted_attachments.py` drove the HTTP routes against a stand-in ACP agent: each kind, the limits, order while waiting and with `now`, a refused prompt, a stop during the write, serving and removal.
`tests/test_live_link.py` sent more than 4 MiB of files between two device processes through a local relay, from the dashboard's API and from the Android app's Python entry point, with and without the grant and over the limit, and refused them to a device with an earlier release's hello.

On 2026-12-23 one PNG and one text file holding a fake GitHub token went to real hosted sessions in WSL:

| Client | Advertises images | Result |
| --- | --- | --- |
| Claude Code 2.1.353, claude-agent-acp 0.118.1 | yes | described the picture, quoted the text, saw only the token's placeholder |
| Codex CLI 0.179.0, codex-acp 2.16.1 | yes | the same |
| Grok 2.0.25 | yes | the same |
| OpenCode 2.5.1 | yes | quoted the text; its configured model said it takes no images |
| Cursor CLI 2026.12.15 | yes | not sent: Cursor did not open the untrusted test folder |

The public relay, a physical Android device, macOS and native Windows were not exercised.
