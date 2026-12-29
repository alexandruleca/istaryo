---
title: ADR 0684 — What the person answers in Claude Code's terminal is kept when its transcript says so for certain
description: When Claude Code's own dialog is answered first, the waiting hook reads the choice from the asking call's result in the transcript and keeps it, marked as from the terminal; a result that may be another call's, or that does not say what the person chose, is not kept.
---

- Status: Accepted
- Date: 2026-12-29
- Amends: [ADR 0609](0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md) — answers given in Claude Code's own dialog are kept too, and each decision says where it was given
- Related: [ADR 0060](0060-redact-secrets-before-memories-are-stored.md), [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md), [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md), [ADR 0533](0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md)

## Context

ADR 0609 keeps what the person answers from Istaryo.
Claude Code asks in its terminal at the same time, and an answer given there first left nothing: the hook saw the call's result in the transcript and ended.

What the transcript says was read from Claude Code 2.1.358, run against a stand-in for its API with each answer given in turn, and compared with the shapes in real transcripts:

| What happened | What the line with the result says |
|---|---|
| Yes | `permissionDecision` with `accept`, `user_temporary` and `grantScope: once` |
| Yes, for the session or with another mode | the same with `grantScope: session` |
| Yes, and don't ask again | `accept`, `user_permanent` |
| Allowed, and the tool failed | the same as Yes, with `is_error` |
| No, with a reason | `reject`, `user_reject`, and the reason in `userFeedback` |
| No without a reason, or Esc | no `permissionDecision`; `toolDenialByPerson`, then "[Request interrupted by user for tool use]" |
| Stopped while it ran | no `permissionDecision`; the text of a refusal, with a correction after it |
| Decided by a mode, rule, classifier or hook | `config` or `hook`, or `user_permanent` with a `reasonType` |
| A question answered | `toolUseResult.answers`, one text for each question |

The text of a result does not tell these apart: a stopped call opens with the words of a refusal, and a command's own output can hold any words.
The hook is not told which call asks (ADR 0249), and two calls can be identical.

## Decision

When the terminal answers first, `permission_prompts.wait` reads the choice from the asking call's result and keeps it as ADR 0609 keeps an answer from Istaryo, redacted by the same rules.

- **Only fields decide, never the wording.** `permissionDecision` says who decided and how; `userFeedback` and `toolUseResult.answers` hold the person's words. A line without them, as versions before 2.1.332 write, is not kept.
- **Only the asking call's result.** It is kept when the call is the only one of exactly this input without a result, in the transcript of the agent that asked, and no prompt for an identical call was waiting or just answered from Istaryo. Otherwise nothing is.
- **Only an answer.** An interrupted prompt is not one. Claude Code writes the same for No without a reason and for Esc, and calls both an interrupted request, so neither is kept. Nor is a question whose dialog closed by itself while the person was away.
- **Marked.** Each decision has `answered_in`, `istaryo` or `terminal`; those kept before are `istaryo`. `allow_session` is new: it allows something for the rest of the session, which may be another mode than the suggested rule.
- **At the time of the result.** The transcript does not say when the dialog was answered, so an allowed command's decision has the time it ended.

## Rejected alternatives

- **Reading the wording of the result.** A stopped call and a refused one open with the same sentence, and a failed command can print it.
- **Keeping No without a reason and Esc as a refusal.** It would record a refusal where the person may only have stopped the agent. It would also need the hook to outlive its end: Claude Code ends it with a signal about 0.1 s before the result can be read.
- **Reading the transcripts later, from the dashboard's server.** The result alone does not hold what was asked as the dashboard shows it, and every transcript would be read again for it.

## Consequences

Most terminal answers of a Claude Code session are kept from now on, and a refusal only with its reason.
The rule loses some that were the person's: the first of two identical calls in one message, and an identical call asked within about a minute of one answered from Istaryo.
A comment typed with a Yes is not kept, because the transcript does not mark it as the person's.
Claude Code shows a background subagent's dialog only after the hook's time is up, so an answer there is not kept.
Answers in Cursor's and Codex's terminals come after their hooks have stepped aside (ADR 0277, ADR 0533) and are not kept either.

The hook reads no more of a transcript than before: its last 512 KB at the first look, then what is added.

## Invalidation conditions

- If Claude Code stops writing `permissionDecision`, or changes what its values mean, then nothing certain is left to read, and this record is reopened.
- If Claude Code tells No without a reason from Esc, then keep the first as a refusal.
- If Claude Code gives the hook the call's id, then use it alone to find the result.

## Validation

- `tests/test_person_decisions.py` on Linux: each choice kept and marked; a failed command kept as an allow; questions by option, several options, typed text and a label with a comma; nothing kept for each line of the table that is not an answer, for an interrupt, for identical calls, just after an identical prompt was answered from Istaryo, for another command of the same tool, or for another agent's transcript; typed secrets redacted; an older store read. The tests for what is kept fail without the change, and each guard was removed in turn to see its test fail.
- The real hook beside Claude Code 2.1.358 on Linux, in a throwaway home: Yes, Yes with a failing command, Yes for the session, don't ask again, No with a reason, a question with a choice, typed text and several choices, a plan approved and refused, and a subagent in the foreground were kept as given; No, Esc, a question left with Esc, a command stopped while it ran and the first of two identical calls were not.
- With a transcript of 60 MB, the hook's first look took 3 ms, later ones 0.1 ms, and keeping the decision 2 ms.
- Not run: Windows, macOS, and the closing of a question while the person is away, whose field is known only from Claude Code's own description of it.
