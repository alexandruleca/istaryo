---
title: ADR 0697 — `istaryo rc take` leaves an ended terminal conversation for the person to continue
description: "`istaryo rc take [session]` chooses an ended terminal conversation and opens Continue on it in the person's dashboard, also where the terminal holds the dashboard's secret; nothing goes on until the person writes the next message there. Codex conversations continue as Claude Code's do, in Codex's sandbox, and Istaryo waits the minute for which Codex holds one after its terminal closes."
---

- Status: Accepted
- Date: 2026-12-29
- Amends:
  - [ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md) — continuing a terminal conversation: `istaryo rc take` asks for it from the terminal, and a Codex conversation continues too
- Related: [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) (only the person's dashboard starts a session, unchanged), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md) (remote control), [ADR 0233](0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md) (History, which finds a session's transcript), [hosted sessions](../agents/hosted-cursor.md#continue-a-terminal-conversation)

## Context

A conversation that ran in a terminal can go on as a hosted session, which the person drives from the dashboard, a phone or another device.
ADR 0530 offers that on a row of History, for Claude Code only.
It left two things open: asking for it from the terminal the conversation just ended in, and whether Codex loads a conversation its terminal began.

`istaryo rc start` already leaves a request that opens a filled-in dialog on the dashboard.
Where the terminal holds the dashboard's secret, as a container pins it, it starts the session itself instead, with the first message from standard input.
Whether `rc take` does the same in a container was the person's to decide.

## Decision

**`istaryo rc take` leaves a request, and the person continues.**
- Without an argument it takes the conversation that ended last in the current folder, of Claude Code or Codex.
  With one, it takes the conversation with that agent session id, or with the client's own id of it, in whichever folder it ran.
- The dashboard chooses and checks it (`imprint/hosted/take.py`), with the checks that continuing makes again.
  One that ended a moment ago has its transcript looked for first, as History does it.
  A Dispatched session's conversation is never the last one.
- The request waits where that of `rc start` waits, one at a time and for ten minutes.
  The dashboard window opens **Continue in a hosted session** on whichever page it shows, with the client, the agent's name, the folder, when it ended, and **Remote control** on.
- It carries no message, and nothing goes on until the person writes one and presses Continue.
  That is a person action, so ADR 0320 stays as it is.

**The dialog opens also where the terminal holds the secret.**
The person decided this on 2026-12-29.
A new session in a container begins with the message that was typed for it.
A continued one goes on in a conversation that may be long, with what was said and allowed there, so the person sees which one it is before anything is sent to it.

**A Codex conversation continues as Claude Code's does.**
- `codex-acp` answers `session/load` with Codex's `thread/resume`, which takes a thread whichever Codex client began it.
  Its id is the last part of its transcript's name.
- It goes on in Codex's `workspace-write` sandbox and asks as any hosted Codex session does, whatever it was allowed in the terminal.
- Codex's terminal shows a conversation that a background server of Codex's holds.
  That server lets go of it after a minute without use (`thread_unload_delay_secs`), and until then nothing else may load it.
  Istaryo says so in the panel and asks again every three seconds for 90 seconds, then sends the message.

**Continuing is refused while the conversation is open elsewhere.**
Besides the session that is continued, no other running session of this device may hold the same conversation: one resumed in another terminal would otherwise be split.

**Live offers no entry for it.**
Live shows sessions that run, and only an ended one can continue.
When a session ends it leaves Live and stands first in History, which has the button, and `rc take` opens the dialog on every page.

## Rejected alternatives

- **Continue at once in a container,** with the next message from standard input, as `rc start` does there. The person decided against it, for the reason above.
- **An entry in the menu of a running session on Live** that ends the terminal session and continues it. Istaryo has no way to end a client in the person's terminal, and the entry could only say to end it there first.
- **Refuse Codex and say that it is unchecked.** The check below settled it.
- **Report Codex's refusal at once.** Whoever ends a Codex terminal and runs `rc take` meets it every time, in the first minute.
- **Set Codex's `thread_unload_delay_secs` to zero.** It is the person's own setting, and it also keeps a conversation for someone who reopens their terminal.

## Consequences

- Leaving a terminal for the dashboard takes one command, and it works from whichever page is open.
- Any process of the person on this computer can leave a request, as with `rc start`. It can bring the dashboard forward with a conversation chosen; it cannot continue one.
- A conversation that ended in the folder's subfolder or worktree is another folder's, and needs its id.
- History offers its button on Codex conversations as well.
- A Codex conversation that is still open in an editor or in Codex's own app fails after 90 seconds, with Codex's words for it.
- What Codex says when it holds a conversation is matched by its text, since its error has no code of its own. When the adapter is updated, that text has to be checked.

## Invalidation conditions

- If `codex-acp` stops loading conversations its terminal began, then Codex is refused again, with that reason.
- If Codex lets go of a conversation as its terminal closes, or gives this refusal a code, then the wait or the match on its text goes.
- If a client gains a documented way to hand a running terminal session over, then an entry on Live is weighed again.

## Validation

On 2026-12-29, on Linux x64 (WSL):

- Codex, checked with Codex CLI 0.178.0 and `codex-acp` 2.16.1, a stand-in for the model on this computer, a home folder made for the check, and no sign-in:
  - A conversation held in Codex's interactive terminal was taken and continued by Istaryo's own code (`take.latest`, `carry_on`) right after `/quit`. The panel said that Codex still held it, the message went after about a minute, and the model's request carried the earlier turns.
  - A terminal conversation started with `--dangerously-bypass-approvals-and-sandbox` was continued the same way. Codex's own record gives `danger-full-access` and `never` for the terminal's turn, and `workspace-write` and `on-request` for the continued one.
- `tests/test_hosted_adapters.py`, `TakeTests` (which conversation is taken, either id, what is refused, that only the person's dashboard continues it) and `CarryOnTests` (Codex's id and sandbox, the wait and its end), against a fake ACP agent.
- `tests/test_cli_rc.py`, `CliRcStartTests`: `rc take` with and without the dashboard's secret, both ids, and its refusals. `cmd/rc_test.go`: its arguments.
- `imprint/ui/tests/hosted.spec.ts` and `agents.spec.ts` (mocked API): the dialog `rc take` opens at 1440 and 390 px, and History's.

Not run: `rc take` on Windows, on macOS or in a container; Claude Code's real adapter on a conversation chosen this way, whose loading is as ADR 0530 has it; and Codex with a real account.
