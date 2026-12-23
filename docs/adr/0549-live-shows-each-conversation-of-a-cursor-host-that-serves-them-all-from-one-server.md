---
title: ADR 0549 — Live shows each conversation of a Cursor host that serves them all from one server
description: The Istaryo server that Cursor 3's agent host or Cursor's editor starts outside any project folder is never matched by folder; each conversation the hook recorded that no session of its own holds, and that was written while the host ran, is that host's, so the host's card shows its conversation at work and every other one under way gets a card of its own, each in the workspace of its own folder.
---

- Status: Amended
- Date: 2026-12-21
- Amends: [ADR 0262](0262-live-reads-cursor-transcripts-by-when-their-steps-were-written.md) — its "One Cursor session, one conversation": a host's server shows several, found by the hook's records rather than by folder
- Amended by:
  - [ADR 0551](0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md) — its "Which card shows what" and "Messages": each card goes by the conversation it shows, and a message names it
  - [ADR 0583](0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md) — each conversation's Board name comes from its own workspace
- Related: [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md) (Live), [ADR 0440](0440-cursor-cli-is-told-from-other-programs-that-take-its-name.md) (Grok's agent host beside Cursor), [ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md) (OpenCode's one server for many conversations), [ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md) (hooks that name a call's conversation), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (what a paired device is shown)

## Context

On 2026-12-21 the owner reported that agents run in Cursor and in what they call Grok Build did not show on the Agents page of their Mac (Outland, macOS 26.7.3, Istaryo v1.0.1).

What that Mac showed:
- Cursor 3.35.11 starts an agent host, a process named `grok-agents` run with Cursor's own Node in `~/.grok/agent-host-daemon/daemon-cwd`, two seconds after the app; `daemon.json` names Cursor's version and commit.
  Every agent conversation runs in it, for whatever project, and it keeps them in `~/.grok/agent-host-daemon/sessions/<id>/`.
- The host reads `~/.cursor/mcp.json` and `~/.cursor/hooks.json`.
  It starts **one** Istaryo server for all its conversations, which handshakes as `Cursor` 1.0.0 from `daemon-cwd`; 22 such servers since 2026-12-09 made 86 calls.
- Its hooks still record each conversation at sessionStart with its project folder and, at its stop, its transcript, `~/.cursor/projects/<folder>/agent-transcripts/<id>/<id>.jsonl`, written as Cursor CLI writes it.
- Cursor's editor also starts one server of its own, `cursor-vscode`, in the home folder; 41 since 2026-11-23 made 264 calls, for the editor's agents before the host took them over.
- No Istaryo server runs in any of those conversations' folders.

Live pairs a Cursor session with the hook's record of a conversation in **its own folder** ([ADR 0262](0262-live-reads-cursor-transcripts-by-when-their-steps-were-written.md)).
A host's folder is no conversation's, so nothing paired: Live showed two idle "Cursor" cards without a project, for `daemon-cwd` and the home folder, and nothing for the conversation that was working.
A check run against a copy of that Mac's records reported the working conversation `e1f35ba9…` in `transaction-gateway`, whose transcript had been written 212 seconds before, as having no card.

The notice hook that tells a server which conversation calls it ([ADR 0475](0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md)) was not installed on that Mac, and the host's server had never been told one.
Even where it is installed, it names only the conversation that called last, and only when one calls Istaryo.

## Decision

Live finds the conversations of a Cursor **host** by the hook's records, not by folder ([`agents_live.py`](../../imprint/agents_live.py)).

1. **What a host is.** A running Cursor server in a folder under `agent-host-daemon` (Cursor 3's agent host), or Cursor's editor's (`cursor-vscode`) in the home folder.
   An editor's server in a project folder is matched by folder as before.
   A host is never matched by folder, nor by a transcript's first prompt.
2. **Which conversations are a host's.** Each conversation the hook recorded for Cursor in the last 7 days whose transcript exists, that is not a subagent's, that no Cursor session of its own holds, and whose transcript was last written after the host started (less 5 minutes).
   When several hosts run, it is the one that served Istaryo last.
3. **Which card shows what.** The host's own card shows its conversation at work (a turn under way, written in the last hour), else the one its hooks named last, else the one written last, in that conversation's folder and project.
   It keeps the server's id and Board session, so a Task claimed through the server, messages and the remote-control switch stay on it.
   Every other conversation under way, written in the last 15 minutes or in a turn under way, has a card of its own, `<host>~<conversation>`, with the conversation's folder, the Board session `conversation:<id>` and its Board name.
   Its conversation panel reads its transcript.
4. **A host with no conversation shows no card**, unless it holds a Task.
5. **Messages.** While a host shows more than one card, each is marked as served by the host, and the conversation panel says that a message could reach another conversation, as for OpenCode ([ADR 0478](0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md)).
6. **Each card is in its own conversation's workspace.** The host's card and every other one take the workspace this device assigns the conversation's folder, by a trusted project file or the most specific approved root, never the host server's.
   A paired device is shown an agent, reads its conversation and acts on it only in a workspace their pair shares ([ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md)), and one server serves projects of every workspace: a host started in `default` would otherwise show a device paired for `default` a conversation in a project assigned to `private`, with its prompts and replies.
   Where nothing assigns the folder (no claim, a project file this device has not approved, roots of two workspaces that tie), no folder is known or it cannot be checked, the card has no workspace and shows on this device only.
   The `workspace.unassigned` default and the active workspace, which a session of its own in that folder would take, are not used: they say nothing of who owns the conversation.
   A message's check of the conversation's workspace ([ADR 0551](0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md)) uses the same rule.
   The Board names of a host's conversations are still read in the server's workspace, where it names them.
   A card shows a Task only from its own workspace's Board: a conversation claims through the host's server, on the Board of the server's workspace, and that Task's title and next step on a card shared by another workspace would reach devices paired only for that one; a card without a workspace shows none.
   A host that serves no conversation but holds a Task keeps the server's workspace, since that Task is the server's own claim on its own Board, and no conversation's transcript is read for it.

## Rejected alternatives

- **Pair a host with the conversation of the latest call only, through the hook that names it.** It needs the notice hook, which that Mac lacked, and shows at most one conversation per host, whatever else runs.
- **Treat every Cursor server without a pairing as a host.** A Cursor CLI waiting for its first prompt has none either; it would lose its own card and take other folders' conversations.
- **Treat every editor's server as a host.** An editor's server in a project folder serves that folder, and a test of Live relies on its card showing its recent Istaryo call.
- **Give a host's conversations the host server's workspace.** The first build did. A review on 2026-12-21 found that a device paired for `default` was then shown a conversation in a project assigned to `private`, and read its prompt and reply.
- **Give a conversation in an unassigned folder the workspace a session of its own there would take.** That is `workspace.unassigned`, else the active workspace, a default rather than an owner; a conversation nobody assigned would be shown to every device paired for it.
- **Keep the host's card when it serves nothing.** It shows "Cursor, Idle", without a project, for a process that is no agent, which is what the owner saw beside the missing ones.

## Consequences

- Cursor 3's agents, and the editor's, show on Live with their project, activity, Waiting for you and needs-your-answer state, and their conversation panel.
  Whether the host holds Cursor's shell and MCP calls for the dashboard, as [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md) does for Cursor CLI, was not checked.
- A message from a card other than the host's own is refused as from a session that has ended, since no server runs under its Board session unless the hooks named it last.
  Delivering it is a follow-up, Task T-25r4r.
- A conversation of a host in a folder no workspace claims shows on this device but on no paired device, where a session of its own in that folder would show under `workspace.unassigned` or the active workspace.
- A Task a host's conversation claimed through a server of another workspace, or holds in a folder no workspace claims, is not on its card; the Board still shows who holds it.
  Approving the folder for a workspace (`istaryo workspace use <name>` there) shows it to the devices paired for that workspace.
- History still lists the host's server, not its conversations.
- A conversation the hook did not record, as where the hooks are not installed, still shows nowhere.
- Live reads one more table query, a `stat` of each conversation recorded in the last week, and the transcript tail of each written in the last hour, on each request while a host runs.

## Invalidation conditions

- If Cursor passes its Istaryo server the conversation id of each call, as Codex does in `_meta`, Live should take the host's conversations from the calls instead of the hook's records.
- If Cursor moves its agent host out of `agent-host-daemon`, or its editor starts its server in a project folder for every window, the test for what a host is must follow the new layout.
- If Cursor starts one server per conversation again, hosts disappear and ADR 0262's matching applies unchanged.

## Validation

- Three tests in `tests/test_agents_live.py` failed before the change and pass after it: an agent host showing two conversations under way and leaving out one that ended before it started; the editor's server in the home folder showing no card until it serves a conversation; a Cursor CLI session keeping its own conversation beside a host.
  The Live, OpenCode and Grok, message, remote-control, permission-prompt and hosted-session suites pass (246 tests) on macOS arm64.
- Against a copy of Outland's records with the real transcripts, `agents_live.live()` showed the working conversation as Cursor, Waiting for you, in `transaction-gateway-dev`, and no longer the two empty cards; the check passed on two runs.
- Not run: the desktop app's Agents page on this change, the editor's own agents in Cursor 3 (none ran), Windows and WSL.
- 2026-12-21, the workspace of each card (6): two tests in `tests/test_agents_live.py` run a host started in `default`.
  One serves two conversations in a folder assigned to `private`: neither the host's card nor the other card is in what `live_link.shared` gives a device paired for `default`, and its `trail` refuses both, while a device paired for `private` sees and reads both.
  The other serves one conversation in a folder whose project file asks for `default` unapproved, which has no workspace and is refused, and one in a folder assigned to `default`, which is shared and read.
  Both failed on the first build, where `shared` listed the `private` cards for a device paired for `default`, and a probe of the same records had `trail` hand that device both conversations, the prompts and the reply; they pass after.
  A third test gives a host started in `default` two conversations in a `private` folder that each hold a Task on `default`'s Board: neither card carries its Task, in Live or in the answers for Needs you, and what a device paired for `private` is shown holds no Task's id, title or next step; it failed while cards took a Task from any Board.
  A fourth pins that a host serving no conversation but holding a Task shows in the server's workspace with that Task and without the transcript of a `private` conversation recorded before it started.
  The Live, message and live-link suites pass on WSL (Linux); the desktop app and a real Cursor host were not run.
