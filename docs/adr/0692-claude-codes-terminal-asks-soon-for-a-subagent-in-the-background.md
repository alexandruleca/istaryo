---
title: ADR 0692 — Claude Code's terminal asks soon for a subagent in the background
description: Claude Code shows a background subagent's permission dialog only once the PermissionRequest hook has ended, so for such a prompt in a terminal the hook offers it to the dashboard and paired devices for 15 s and then steps aside, or for an hour while remote control was turned on for that session; every other prompt keeps waiting beside its dialog. Live then says that the subagent waits in the terminal until its call has a result.
---

- Status: Amended
- Date: 2026-12-29
- Amends:
  - [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md) — a background subagent's prompt in a terminal is held for 15 s instead of an hour, because its dialog does not show beside the hook, unless remote control was turned on for the session
  - [ADR 0246](0246-live-tells-which-agents-need-the-persons-answer-by-three-rules.md) — a fourth rule: a background subagent's prompt was left to the terminal and its call has no result yet
- Amended by: [ADR 0699](0699-a-claude-code-window-keeps-its-session-in-its-next-conversation.md) — the switch counts for a background subagent's prompt after `/clear` too
- Related: [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md), [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md), [ADR 0533](0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md), [ADR 0684](0684-what-the-person-answers-in-claude-codes-terminal-is-kept-when-its-transcript-says-so-for-certain.md)

## Context

ADR 0249 lets the hook wait up to an hour because Claude Code's own dialog shows beside it.
That does not hold for a subagent that runs in the background: a person at the terminal who never opened Istaryo saw nothing while the subagent waited, for up to an hour.

Claude Code 2.1.358 was run in a pty, against a stand-in for its API, with a hook that held each prompt for a set time:

| Who asks | When the terminal's dialog shows |
|---|---|
| The main conversation | at once, beside the hook |
| A subagent in the foreground (a skill that forks with `background: false`, or background tasks switched off) | at once, beside the hook |
| A subagent in the background | once the hook has ended: after 9 s for a hook of 8 s |
| Any subagent, through the protocol the editor extension uses | the extension is asked at once, beside the hook |

In that release the Agent tool starts its subagents in the background, also with `run_in_background: false`, so this is the usual case.

When the hook ends without an answer, the dialog shows within a quarter of a second, the subagent goes on waiting, and **Yes** there runs the call.
After that the hook can no longer answer: an `async` hook lets the dialog show at once, but Claude Code ignores what it prints later.

The hook's input is the same for both kinds of subagent.
The file `agent-<id>.meta.json` beside the subagent's transcript tells them apart: its `requestShape` is `background` or `foreground`, it was there before the hook started, and it was right in every case above and for a subagent's own subagent.

A short wait alone would take something away: somebody away from the terminal had the hour to answer from their phone, which was told of the prompt after 15 s (ADR 0513).

## Decision

For a prompt of a subagent in a terminal, the hook waits 15 s (`permission_prompts.BACKGROUND_WAIT_SECONDS`) unless the subagent's file says `foreground`.
A file that is missing, cannot be read or says something else counts as in the background: a dialog nobody sees is worse than a short wait.
The main conversation, a subagent in the foreground, and every prompt in the editor extension (`CLAUDE_CODE_ENTRYPOINT` is `claude-vscode`) wait as ADR 0249 says.

**It waits an hour while remote control was turned on for that session** ([ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md)), by the person or by the agent they asked.
That is how a person says that they work the session from elsewhere, and a phone is told of the prompt as before.
A switch that `remote.sessions` turned on does not count, because it says nothing of this session.
The hook reads the switch as the prompt comes and every 2 s while it waits: once it is off, or its session has ended, the wait ends and the terminal asks.

While it waits, the prompt is answered from the dashboard or a paired device with the same controls as before.
Its card says when the terminal asks: if nobody answers within 15 seconds of asking, or, with remote control on, within an hour or once it is switched off.
When the time is up the hook prints nothing: nothing is allowed or denied, and Claude Code asks in its terminal.

The wait is Codex's (ADR 0533), for the same reason: the terminal can show nothing meanwhile.
Live shows a new prompt within 3 s, which leaves about 12 s to answer it, and a person at the terminal pays the wait for each prompt of a background subagent.

**Live then says that a subagent waits in the terminal.**
As the hook steps aside it leaves a small file with the prompt, redacted as before, the subagent and the call's id.
While that call has no result in the transcript, the session needs the person's answer (ADR 0246), with what the subagent asks and that only the terminal can answer it.
Needs you lists it for as long.
Claude Code writes nothing when the person chooses **Yes**, so the card goes only when the call has ended, and it says so.

## Rejected alternatives

- **Letting the dialog show at once with an `async` hook.** Claude Code ignored the hook's later answer, for a background subagent and for the main conversation, so Istaryo could not answer at all.
- **Telling the subagents apart by the main conversation's transcript.** Its line for a started subagent is missing for forked skills and for a subagent's own subagents.
- **A longer wait while somebody watches Istaryo.** No cheap sign says so for certain: every open page, the desktop orb, automode and linked devices read the waiting prompts whether or not anyone looks.
- **Reading every subagent's transcript for calls without a result**, as Live does for the main conversation. Most of them run without asking, and nothing there tells a prompt from a long command.
- **15 s for everyone.** Somebody away from the terminal would have 15 s to answer and their phone would say nothing, for the usual kind of subagent.
- **A longer wait also when the setting turned remote control on.** With `remote.sessions` set to `all`, every terminal would hide these dialogs for an hour, for people who never chose that for the session they sit at.
- **A longer wait when the person's latest message came from Istaryo.** Istaryo keeps when it was sent, and the transcript marks a prompt typed in the terminal, but the last one can be hours of an agent's work back in the file.
  The answer would still only say where the person last wrote.
  Somebody who wrote from a phone and came back to the terminal leaves no trace by looking at it, and would see nothing for an hour, with no switch to turn off.

## Consequences

- A person at the terminal sees a background subagent's dialog about 15 s after it asks.
- **While the switch is on, the terminal hides these dialogs**, for up to an hour each. Somebody who comes back and forgets to turn it off sees no dialog. The card on Istaryo says why, and turning the switch off brings the dialog within about 2 s.
- Without the switch, someone away from the terminal has 15 s to answer from Istaryo, and only the terminal can answer after that. A phone is not told about such a prompt, since it is told only of one that still waits after 15 s (ADR 0513).
- With `remote.sessions` set to `all`, a person who wants the long wait turns the session's switch off and on again, because a repeated **on** keeps who turned it on first.
- After `/clear`, Claude Code goes on under a new session id while Istaryo's server and its switch stay with the former one, so the switch no longer counts here.
- A call that runs long after **Yes** still shows as waiting until it ends.
- A subagent that was stopped while its dialog was open shows as waiting until its session ends, or for a day, unless Claude Code writes the stop into its transcript.
- Live cannot say it when the call was not found in the subagent's transcript, or for a session that has no Istaryo server of its own.
- A phone or a remote controller is not told again: it heard of the prompt while it could be answered there, or not at all as above.
- What the person then answers in the terminal is not kept (ADR 0684), since the hook that would read it has ended.
- Another program that shows Claude Code's prompts itself gets the short wait for subagents until it is known to ask beside the hook.

## Invalidation conditions

- If Claude Code shows a background subagent's dialog beside the hook, then every prompt should wait as ADR 0249 says and this rule can go.
- If Claude Code takes an answer after its dialog shows, then the hook should let the dialog show at once and go on offering the prompt.
- If Claude Code stops writing `requestShape`, or names how a subagent runs in the hook's input, then the hook should read that instead; until then every subagent in a terminal waits 15 s.
- If people forget the switch and miss dialogs in the terminal, then the long wait should be shorter, or end when they type there.

## Validation

Run on Linux (WSL2) with Claude Code 2.1.358 in a pty, a throwaway configuration, a stand-in for its API and this branch's hook:

- **A background subagent, nobody on Istaryo:** the call was asked at 0.7 s and the dialog showed at 16.1 s; **Yes** there ran the call, and no record was left.
- **A background subagent answered from Istaryo after 5 s:** Allow ran the call and Deny with a reason reached the subagent, both `delivered`, and no dialog showed.
- **A background subagent with remote control on:** the prompt still waited 37 s after it was asked with no dialog in the terminal, and an Allow from Istaryo then ran the call.
  In a second run the switch was turned off after 27 s, and the dialog showed within a second.
  In both, a small stand-in for Istaryo's MCP server recorded the session with Istaryo's own functions.
- **`/clear`:** the next prompt came with a new session id, and the MCP server was not started again.
- **The main conversation and a subagent in the foreground:** the dialog showed within 0.3 s while the record waited for an hour; each was also allowed from Istaryo with the dialog open, the subagent's after 18 s.
- **The editor extension's protocol:** with a background subagent the client was asked at once, and an Allow from Istaryo 18 s later ran the call and withdrew the client's own question.

`BackgroundSubagentTests` in `tests/test_permission_prompts.py` covers which prompts wait how long, a file that is missing or broken, who turned remote control on and for which session, turning it off meanwhile, the time being up, an answer while it waits, and the card's hint.
In `imprint/ui/tests/live.spec.ts`, three tests cover what the card says for each wait and once the terminal asks, with a mocked API.
In `tests/test_web_push.py`, `test_a_background_subagents_prompt_is_announced_only_while_it_waits_long` covers the phone's notice, with a stand-in for the push service.

In `tests/test_agents_live.py`, four tests cover what Live and Needs you say once the terminal asks: until the call has its result, after a question of the main conversation, for a transcript that the hook names by another path, and not for an earlier run of the conversation.
`test_a_subagents_request_left_to_the_terminal_is_not_told_a_second_time` in `tests/test_remote_push.py` covers the remote controller's notice.
These use transcripts written by the tests.
In the transcript of a real background subagent, the same reader found the call that was running then, without a result; a dialog left open in a real terminal was not tried with it.

Not verified: Windows, macOS, the editor extension itself, a paired device answering such a prompt, a real phone's notice for one, and versions of Claude Code other than 2.1.358.
In real transcripts on one computer, `requestShape` was there from 2.1.332 on.
