---
title: ADR 0601 — A session in a terminal gets a message's files as paths
description: Files sent with a message to an agent session started in a terminal are written, text redacted, into a private folder of the message's own in the home where the session runs, told to the agent as absolute paths, and removed 30 days after it was told.
---

- Status: Accepted
- Date: 2026-12-23
- Scope: Messages to a running session that Istaryo does not host; the composers are Task T-nxm5g
- Amends:
  - [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md) — a message may carry files, and one with files is kept until they go
  - [ADR 0596](0596-a-hosted-session-takes-images-and-files-with-a-message.md) — the live link's `message` with files also reaches a session started in a terminal
- Related: [ADR 0201](0201-upkeep-brings-what-is-stored-up-to-date-in-the-idle-slot.md) (a stopped distribution is not started to look into it), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md), [ADR 0448](0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md), [redaction](../redaction.md#text-sent-to-models)

## Context

A hosted session takes images and files with a message (ADR 0596).
A session started in a terminal gets the person's messages through Claude Code's inbox or a notice after a tool call (ADR 0245), and both carry text only.
Such a client has tools of its own that open a file or an image by its path.
The dashboard server can run on Windows while the session runs in a WSL distribution, so a path has to be one the session sees.
The session's own Istaryo server writes the text the agent reads, and it may have been started by an earlier release than the dashboard's.

## Decision

**A message to a running session in a terminal takes the same `attachments` as one to a hosted session**, with the same kinds, limits, redaction and refusals, and the text may be empty.

**The files go into a folder of the message's own in the home where the session runs:** `~/.imprint/message-files/<message id>`, inside the session's WSL distribution or on this device.
The folder is open to the person alone (`0700`, its files `0600`; on Windows the profile's own permissions).
A shell inside the distribution writes them there, since a file made through the distribution's share would be open to its other users.
A file is named by its number in the message and an ending that tells its kind (`1.png`, `2.py`), never by the name it was sent under.
Pictures are written as sent, text files redacted, and a document as the redacted text read from it.

**The project is never written to.** There the files would show in `git status` and could be committed.
When the folder, links followed, lies in a project the conversation works in, such as one at `~/.imprint`, the message is refused.
So is one when the data folder, which keeps the dashboard's copy, lies in such a project.
A Cursor host's server, addressed by its process before any of its conversations has called it, takes no files: the message would reach whichever calls first, whose project only that call tells.
A home folder kept in git is no project here, as for [workspaces](../workspaces.md#workspaces).

**The agent is told each file's name, kind and absolute path** under the person's text, on either path of ADR 0245, once.
The list does not count against the person's 4,000 characters.
Where a notice has too little room for the message, it is told without indentation and with file names cut as far as the paths make necessary, down to 8 characters and without the kinds.
A message that would not fit its client's notice even so, beside the pointers to what else waits, is refused before it is accepted, with how much to shorten it by: it would never be told, nor would the messages after it.
The message's id is told with them, in every path, and Istaryo recognizes the message by it in the transcript, also when it has no text.

**A path the session could not use is never told.**
The session's server records where its client runs: the distribution and home folder, a container, a Dispatched run.
Istaryo refuses the message, with the reason and nothing kept, when the files cannot be written there, when the session runs as another user of the distribution, when its server runs in a container, when Dispatched OpenCode or Grok runs in Istaryo's sandbox, and when its server recorded nothing because an earlier release started it.
Istaryo looks again once the files are written: a session that ended or runs elsewhere by then gets nothing and the files go, and one that has learned its conversation meanwhile gets the message under that name.
A refusal holds no path, as a paired device reads it.
The conversation can also be resumed elsewhere before it was told: with another home folder, in another distribution or in a container.
Its server then compares where the files went with where it runs, and tells the text and the files' names, that the agent cannot open them, and why; the message's `note` tells the person the same.
That sandbox now hides `~/.imprint/message-files`, as it hides other runs' temp folders.

**Views name the files without their paths.**
A message lists each file's id, name, kind, type and size.
`data/message-files/<message id>` holds a second copy, the same redacted one, from which the dashboard serves a file by its id with Chat's headers; a document comes as its text.
It does so at the address of the session's card, of the conversation's, and of the card it was sent through, which it notes with the files: an OpenCode or Grok server's only card stands for its conversation only while Live shows it, so after a restart nothing else finds them.
That card no longer serves them once it stands for another conversation.
Istaryo does not keep what was sent, so no secret it recognizes reaches the disk.
A Task's copy names the files, as ADR 0596's does.
The agent's transcript repeats the paths it was told, so the conversation panel, Live and what paired devices and controllers read show `[message files]/1.png` in their place.
So does what Istaryo learns of the conversation, which search returns and sync takes to other devices, the replies it keeps as decisions, and what a summary is made from.
A permission prompt shows the whole path on its own device, where the person decides about it, and the short one elsewhere.

**They go 30 days after the message was told**, or after it was sent when its session ended without hearing it.
The message goes with them, first and only if it is still as it was when Istaryo decided.
While the message waits and a server that may tell it runs, both stay, however long.
Such a server is one that names the conversation, the one the message was sent through, or any of the same client that serves several conversations (OpenCode, Grok, and Cursor's hosts): which those are, Live reads from the client's own files, and a slow or missing answer does not say that a conversation ended.
The record of its session stays as long as the files, so their address holds once the session has learned its conversation and when others start.
This device's copies go first, whatever becomes of the session's.
The dashboard server looks when it starts and every hour.
In a distribution that is not running, the session's copies wait until it runs, and a small note of the folder they went to stays in the data folder, which also finds them once the distribution has another home; when the distribution is no longer registered, the note goes too.

**A paired device sends them under the grant and limits of ADR 0596.** A browser controller's message with files is refused, as there.

## Rejected alternatives

- Writing the files into the project: they would show as untracked files, and an agent that commits everything would commit them.
- A path to Istaryo's data folder: on a Windows runtime it is on another system than a WSL session's, and Istaryo's sandbox hides it.
- Keeping the originals for the dashboard, as hosted sessions do: a second, unredacted copy adds a place for secrets and shows the person something other than the agent got.
- Taking Live's cards as the list of conversations that go on: it leaves out what it could not read in time and a Cursor conversation recorded over seven days ago, and waiting files were removed.
- Putting the text of files into the message: a notice holds 8,000 characters, 6,000 for Cursor, and a picture has no text.

## Consequences

The agent decides whether to open a file, and its client may ask first: Claude Code asks before it reads outside its project.
Whether the agent sees a picture depends on its client and model.
A sandbox or a rule of the person's own that hides the folder is not known to Istaryo, so the agent then says that it cannot open the file.
A message to a conversation that ended waits, with its files, for as long as some server of a client that serves several is open.
A hook can still print a notice that was prepared before its session was killed and resumed elsewhere; its paths then do not open, and the message's note says so.
A session that was open during the update takes files only once it is restarted.
While upgrading, a server of an earlier release that starts removes messages older than 30 days itself; their files then go at the next hourly look.
A picture's pixels cannot be redacted.

## Invalidation conditions

- If Claude Code's inbox takes image blocks, then send pictures there instead of a path.
- If a client blocks reads outside its project without asking, then refuse files to it or find it a folder it may read.
- If clients tell a session's own sandbox rules, then check them before sending.

## Validation

`tests/test_message_files.py` covers the API, both ways to the agent, hostile names, permissions, refusals (a Cursor host no conversation has called, a data folder in the project), failed writes, a session that ends, moves or learns its conversation while the files are written, the fullest message in each client's notice, also in a home folder of 181 characters, a session resumed elsewhere, a project around the folder, paths kept out of views, and removal, with a WSL distribution stood in for by the local shell.
It passed on Linux in WSL and, without the stand-in's tests, on native Windows 11.
`tests/test_source_snapshots.py` learns a conversation that was told the paths and syncs it to another workspace: neither has them.
`tests/test_live_stores.py` fetches the files of an OpenCode server's only card after its server ended and the dashboard restarted, and not another conversation's.
`tests/test_live_link.py` sent more than 4 MiB of files to a terminal session's record between two device processes through a local relay, with and without the grant and over the limits.
On Windows 11 the real `wsl.exe` wrote a 2 MB file and a text file into Ubuntu 26.04 with the permissions above, removed them, and refused a session of another home folder.

On 2026-12-23 a picture of two shapes and a text file with a fake GitHub token went to real interactive sessions in WSL, served natively there:

| Client | Told through | Result | Permission asked |
| --- | --- | --- | --- |
| Claude Code 2.1.357, Haiku 5.5, manual mode | inbox, idle at its prompt | described both shapes and colors, quoted the text with the token's placeholder | one for each file, with an offer to allow the message's folder for the session |
| Codex CLI 0.180.0-alpha.5.1, GPT-6.3 Astra, workspace-write | its next Istaryo reply | the same | none |

A message with files and no text also reached Claude Code's inbox and settled.
Not exercised: a real session in WSL served by the Windows server from end to end, native Windows clients, macOS, Cursor, Grok and OpenCode with files, and the public relay.
