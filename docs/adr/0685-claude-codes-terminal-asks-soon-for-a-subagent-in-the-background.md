---
title: ADR 0685 — Claude Code's terminal asks soon for a subagent in the background
description: Claude Code shows a background subagent's permission dialog only once the PermissionRequest hook has ended, so for such a prompt in a terminal the hook offers it to the dashboard and paired devices for 15 s and then steps aside; every other prompt keeps waiting beside its dialog.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md) — a background subagent's prompt in a terminal is held for 15 s instead of an hour, because its dialog does not show beside the hook
- Related: [ADR 0246](0246-live-tells-which-agents-need-the-persons-answer-by-three-rules.md), [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md), [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md), [ADR 0533](0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md), [ADR 0684](0684-what-the-person-answers-in-claude-codes-terminal-is-kept-when-its-transcript-says-so-for-certain.md)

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

## Decision

For a prompt of a subagent in a terminal, the hook waits 15 s (`permission_prompts.BACKGROUND_WAIT_SECONDS`) unless the subagent's file says `foreground`.
A file that is missing, cannot be read or says something else counts as in the background: a dialog nobody sees is worse than a short wait.
The main conversation, a subagent in the foreground, and every prompt in the editor extension (`CLAUDE_CODE_ENTRYPOINT` is `claude-vscode`) wait as ADR 0249 says.

While it waits, the prompt is answered from the dashboard or a paired device with the same controls as before.
Its card says that the terminal asks if nobody answers within 15 seconds of asking.
When the time is up the hook prints nothing: nothing is allowed or denied, and Claude Code asks in its terminal.

The wait is Codex's (ADR 0533), for the same reason: the terminal can show nothing meanwhile.
Live shows a new prompt within 3 s, which leaves about 12 s to answer it, and a person at the terminal pays the wait for each prompt of a background subagent.

## Rejected alternatives

- **Letting the dialog show at once with an `async` hook.** Claude Code ignored the hook's later answer, for a background subagent and for the main conversation, so Istaryo could not answer at all.
- **Telling the subagents apart by the main conversation's transcript.** Its line for a started subagent is missing for forked skills and for a subagent's own subagents.
- **A longer wait while somebody watches Istaryo.** No cheap sign says so for certain: every open page, the desktop orb, automode and linked devices read the waiting prompts whether or not anyone looks.
- **A longer wait while the session's remote control is on.** The switch ([ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md)) says that the session may be controlled, not that someone is away from the terminal, and a setting can turn it on for every session.

## Consequences

- A person at the terminal sees a background subagent's dialog about 15 s after it asks.
- Someone away from the terminal has 15 s to answer it from Istaryo. After that only the terminal can.
- A phone is not told about such a prompt, since it is told only of one that still waits after 15 s (ADR 0513).
- Once the time is up Live does not show that the subagent waits: its rules (ADR 0246) read the main conversation's transcript, where the call that started the subagent already has its result.
- What the person then answers in the terminal is not kept (ADR 0684), since the hook that would read it has ended.
- Another program that shows Claude Code's prompts itself gets the short wait for subagents until it is known to ask beside the hook.

## Invalidation conditions

- If Claude Code shows a background subagent's dialog beside the hook, then every prompt should wait as ADR 0249 says and this rule can go.
- If Claude Code takes an answer after its dialog shows, then the hook should let the dialog show at once and go on offering the prompt.
- If Claude Code stops writing `requestShape`, or names how a subagent runs in the hook's input, then the hook should read that instead; until then every subagent in a terminal waits 15 s.
- If 15 s proves too short to answer from away, then the wait should be longer only while the person has said that they are away from the terminal.

## Validation

Run on Linux (WSL2) with Claude Code 2.1.358 in a pty, a throwaway configuration, a stand-in for its API and this branch's hook:

- **A background subagent, nobody on Istaryo:** the call was asked at 0.7 s and the dialog showed at 16.1 s; **Yes** there ran the call, and no record was left.
- **A background subagent answered from Istaryo after 5 s:** Allow ran the call and Deny with a reason reached the subagent, both `delivered`, and no dialog showed.
- **The main conversation and a subagent in the foreground:** the dialog showed within 0.3 s while the record waited for an hour; each was also allowed from Istaryo with the dialog open, the subagent's after 18 s.
- **The editor extension's protocol:** with a background subagent the client was asked at once, and an Allow from Istaryo 18 s later ran the call and withdrew the client's own question.

`BackgroundSubagentTests` in `tests/test_permission_prompts.py` covers which prompts wait how long, a file that is missing or broken, the time being up, an answer while it waits, and the card's hint.
In `imprint/ui/tests/live.spec.ts`, `a background subagent's request says that its terminal asks later` covers the card, with a mocked API.

Not verified: Windows, macOS, the editor extension itself, a paired device answering such a prompt, and versions of Claude Code other than 2.1.358.
In real transcripts on one computer, `requestShape` was there from 2.1.332 on.
