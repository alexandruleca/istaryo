---
title: ADR 0570 — Chat keeps attachments with the message
description: A Chat session keeps the original files and extracted document text, redacts the attached text for the model and sends images only to the selected remote model.
---

- Status: Amended
- Date: 2026-12-22
- Scope: Desktop Chat and the home device answering Ranyar's Ask
- Amended by: [ADR 0596](0596-a-hosted-session-takes-images-and-files-with-a-message.md) — which live-link requests may exceed 4 MiB
- Related: [ADR 0145](0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md), [ADR 0159](0159-a-reply-can-ask-the-user-and-wait-for-the-answer.md), [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md), [ADR 0525](0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md), [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md), [Chat API](../api.md#chat)

## Context

The owner wanted to send a picture or file with a question on the tablet.
Both the desktop API and the laptop answering Ask required a text message.
The person may return to a chat from another window, retry a failed reply or ask about the same file several turns later.
A file chosen for one question can contain private information that should stay out of searches across the workspace.

## Decision

**Keep the files with their chat.**
Validate the entire request before recording the question or writing any attachment.
Allow an empty message with files, at most six files, and a request under 16 MiB including base64.
This bounds the work and storage per turn while leaving room for several pictures or one large document.

- Identify PNG, JPEG, WebP and GIF from their bytes, keep their dimensions and accept up to 2 MiB each after the client scales to a longest side of at most 1568 pixels.
- Accept up to 256 KiB of UTF-8 text without NUL bytes per text file.
- Accept up to 10 MiB per supported document and use the installed ingestion readers to extract its text once.
  Refuse a document without a reader or readable text.
  Cut the extract at a UTF-8 boundary with a notice inside the 256 KiB budget.

The workspace's `chat_messages.attachments` JSON column holds metadata and defaults to an empty list in older databases.
The person's words stay in `content`, with the existing redaction on a question from the phone.
Beside `chat.sqlite3` or `chat_<workspace>.sqlite3`, a folder with the same stem and suffix `.attachments` holds one directory per chat.
Each original is named by a random id, with document text beside it as `<id>.txt`.
Only the display name uses the submitted name, reduced to at most 128 printable characters.
Serve a chat's own images inline and other files as downloads, with sandboxing and content sniffing disabled.
Delete the directory with its session.

**Rebuild the model input each turn.**
Append text and document extracts in named `<attachment>` blocks, redacted with the files' names, before the model or conversation history tools see them.
The typed words go as written, as every desktop Chat message does ([redaction](../redaction.md#text-sent-to-models)); a file is where a secret arrives unnoticed, such as a log or a configuration file, while the person chose each word they typed.
Apply the usual summary and compaction rules to that text.
Chat does not ingest files or add them to the index.
Only the usual redacted memory writes can save text from a conversation.

Pixels cannot be redacted.
Send image bytes only to the remote Chat model the person chose, as image parts alongside the text.
The local model cannot read them, so refuse a new image before saving and never substitute the local model for an image question.
Resend images from at most the three newest user turns with pictures, including the current turn, so follow-ups work without paying for every picture on every turn.
Use `[image: name]` for older images, for local text follow-ups, in summaries, in section analysis and in conversation lookups.
Image bytes never enter memory or the index.
Estimate 1,600 tokens per image and omit tool parameter descriptions if needed to fit the question while keeping the tools and their argument types.

**Use the existing live link.**
A satellite's `chat` request with attachments can carry the same body under 16 MiB.
Reserve 1 KiB more for the request envelope and 16 bytes for sealing.
Other requests and all answers keep the 4 MiB limit.
The paired relay already accepts 80 MiB messages.
A chat kept on the phone can ask with files without creating a session on the laptop.
The phone's own cloud key remains on the phone.

## Rejected alternatives

- Putting base64 in message text would send images to summaries and history searches and charge text tokens for encoded bytes.
- Extracting again on each follow-up would repeat the work and break an existing chat if a reader were later removed.
- Increasing every live-link operation's allowance would also expand unrelated agent reports and capture requests.

## Consequences

The original and the extracted copy may contain secrets on disk until the chat is deleted.
A model can still decline images or run out of context even for a request inside the upload limits.
A laptop with an older live link may refuse larger frames and needs an update to handle attachments.

## Invalidation conditions

- If the local model gains a supported image input, then revisit the refusal and the fallback for image questions.
- If the paired relay lowers its limit below a sealed upload or large uploads delay other requests beyond their deadlines, then split the upload into bounded pieces.

## Validation

On Linux, `tests/test_chat_attachments.py` exercised the HTTP routes, in-place migration, file removal, native RTF extraction, redaction, retries, tool calls and image history with a stand-in provider.
`tests/test_live_link_home.py` sent five 1.5 MiB images and a text file through a loopback relay to a session in the paired workspace.
Real providers, the public relay, physical Android devices, macOS and Windows were not exercised.
