---
title: ADR 0530 — Istaryo hosts Claude Code and Codex, so every client can run remote-ready
description: A session started in a terminal is attached with what its client allows, while a remote-ready session that Istaryo hosts gets full control; Claude Code and Codex join Cursor, Grok and OpenCode as hosted clients through their ACP adapters (`claude-agent-acp`, `codex-acp`), `istaryo rc start <client>` fills in New session on the person's dashboard for every hosted client, and new `prompt` and `cancel` operations reach hosted sessions over the live link and `/_remote`.
---

- Status: Amended
- Date: 2026-12-19
- Amends:
  - [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md) — its clients and who drives a session: Claude Code and Codex are hosted too; the person's Start on a New session that `istaryo rc start <client>` filled in counts as starting it; a paired device or a controller may prompt or cancel a hosted session over the live link and `/_remote`
- Amended by:
  - [ADR 0697](0697-istaryo-rc-take-leaves-an-ended-terminal-conversation-for-the-person-to-continue.md) — continuing a terminal conversation: `istaryo rc take` asks for it from the terminal, and a Codex conversation continues too
- Related: [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md) (hosted Grok and OpenCode), [ADR 0283](0283-hosted-cursor-sessions-show-on-live-and-history-close-when-idle-and-reopen.md) and [ADR 0281](0281-a-hosted-sessions-requests-and-questions-wait-in-the-prompt-store-with-cursors-own-choices.md) (hosted sessions on Live and in the prompt store), [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md), [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md), [ADR 0275](0275-codex-delivers-conversation-notices-after-tool-calls.md), [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md) and [ADR 0225](0225-a-running-dispatched-session-stops-when-it-no-longer-holds-its-claim.md) (what terminal and Dispatched sessions allow), [ADR 0229](0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md) (Dispatched sessions start none), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) and [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (the live link and its grant), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md), [ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md), [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md), [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md), [hosted sessions](../agents/hosted-cursor.md), Feature T-cm4yh, Artifact A-h26zc

## Context

What a controller or paired device can do with a session depends on how the session runs.
A session started in a terminal is reached only through its client's hooks and its calls to Istaryo.
A-h26zc's matrix, read from the code and records on `dev` at 31ebc441:

| Started in a terminal | See the conversation | Prompt or message | Wake an idle agent | Answer permissions | Answer questions | Stop the turn |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Code | Yes | In its inbox, as a message from another session (ADR 0245) | Yes | Yes, through its `PermissionRequest` hook (ADR 0249) | Yes | No documented way |
| Codex | Yes | After its next tool call (ADR 0275) | No | Allow and Deny through Codex's hook, to be built (Task T-f4tyn) | No | No |
| Cursor CLI | Yes, without tool results | After its next tool call | No | Deny only, within 10 s (ADR 0277) | No | No |
| Grok, OpenCode | Yes | After their next Istaryo call | No | No | No, answered in the terminal | No |
| A Dispatched run, any client | Yes | In its inbox or after a tool call | Not applicable | Not applicable: it decides in its sandbox | Not applicable | Yes, Stop (ADR 0225) |

A session Istaryo hosts is different: Istaryo is its protocol client, sends real prompts, cancels turns and answers its permission requests and questions ([ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md), [ADR 0281](0281-a-hosted-sessions-requests-and-questions-wait-in-the-prompt-store-with-cursors-own-choices.md)).
Istaryo hosts Cursor, Grok and OpenCode today, over ACP, through a client-neutral layer (`imprint/hosted/`, with the clients in `clients.py` and `inside.py`; [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md)).
ADR 0278 has only the person start a hosted session, from the dashboard: no MCP tool or CLI command starts one.

Paired devices answer a hosted session's requests over the live link ([ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)), but cannot prompt or cancel it.
The live link's operations are `watch`, `live`, `claim`, `trail`, `answer`, `message` and `stop` (`imprint/live_link.py`), and a device refuses an operation it does not know.

For Claude Code and Codex, A-h26zc names two routes, both to be verified:
- Claude Code through the ACP adapter built on the Claude Agent SDK (`claude-agent-acp`, formerly `@zed-industries/claude-code-acp`), which fits the existing ACP layer;
- Codex through `codex app-server`, a JSON-RPC protocol with `turn/start`, `turn/interrupt` and `item/*/requestApproval`, or through an ACP adapter for Codex if that is simpler.

Remote control 02 (Task T-wwn1c) is the spike that checks them.

The person decided on 2026-12-19 (decision 5) to have both modes: terminal sessions attached with what their client allows, and remote-ready sessions with full control, for all five clients.

## Decision

**Two modes.**
- A session started in a terminal is **attached**.
  A controller or paired device gets what its client allows, as in the matrix above, and the controls it cannot use show disabled with the reason, as Live already shows them.
- A **remote-ready** session is one Istaryo hosts.
  It gets full control: a prompt from elsewhere counts as the person's turn, wakes an idle agent and can stop a turn.

**Every client can run remote-ready.**
- Cursor, Grok and OpenCode are hosted already, so they are remote-ready today.
- Claude Code and Codex become hosted clients: two new hosted clients in `imprint/hosted/adapters.py`, listed by `clients.every()`, their command lines checked by `runners.check` as the others' are.
- Both run through ACP adapters, as Remote control 02 recommended ([spike evidence](../evidence/2026-12-19-remote-control-spike.md)); the next block says how.

**How Claude Code and Codex are hosted (Remote control 08, Task T-7w7p7).**
- Claude Code runs through `@agentclientprotocol/claude-agent-acp` and Codex through `@agentclientprotocol/codex-acp`, at pinned versions started with `npx`, on the person's own `claude` or `codex` (`CLAUDE_CODE_EXECUTABLE`, `CODEX_PATH`), checked by `runners.check`; both need Node.js 22 (`imprint/hosted/adapters.py`).
  Codex's adapter was chosen over `codex app-server` because it speaks ACP like every other hosted client, so the session code keeps one protocol.
  The cost: its presets have no `untrusted`, so in `workspace-write` Codex runs a command its sandbox allows without asking, where `codex app-server` could have every command ask.
- They run on the person's own sign-in, a subscription included: Istaryo adds no key.
- Confinement: Claude Code runs as in the person's terminal, without a sandbox, with their settings, hooks, MCP servers and permission rules, and the panel says so; Codex runs in its own `workspace-write` sandbox.
  [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md)'s sandbox is not used: what confines them is that neither ever runs in a mode that acts without asking.
  Istaryo sets Claude Code's `default` (or `plan`) and Codex's `workspace-write` with its `default` or `plan` collaboration mode, asks Claude's adapter to leave `bypassPermissions` out of its modes, leaves out the plan-exit choices that switch to `bypassPermissions`, `auto` or `acceptEdits` and Claude Code's "allow all edits during this session" on a file write (Write, Edit or NotebookEdit), which switches to `acceptEdits` (T-v6p4n), and ends a session whose client reports a switch to one of those or to Codex's `agent` or `agent-full-access`.
- Questions come as ACP `elicitation/create` forms, which Istaryo offers in `initialize`; without that offer Claude Code turns its question tool off.
  A form with choices waits in the prompt store like Cursor's questions ([ADR 0281](0281-a-hosted-sessions-requests-and-questions-wait-in-the-prompt-store-with-cursors-own-choices.md)); one that needs a typed answer is refused with an error.
- Istaryo's own Claude Code and Codex hooks step aside in a hosted session: the start and stop hooks see `IMPRINT_HOSTED_SESSION` and record no transcript, Claude Code's permission hook leaves an `sdk` entrypoint alone, and Codex's acts only on a rollout its terminal began ([ADR 0533](0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md)); so a request waits once, in the prompt store, and the transcript is not learned twice.

**A terminal Claude Code conversation can continue as a hosted session.**
- History offers **Continue in a hosted session** on an ended terminal Claude Code session whose transcript Istaryo found, outside the worktrees agents keep.
  The person writes the next message; a new hosted session `session/load`s the conversation, named by its transcript's file, in the folder it ran in, and sends it.
- It is the person's action, through `POST /api/agents/hosted` as any start is.
  `istaryo rc take` from a terminal is left to a later Task.
- A Codex conversation does not continue this way: thread resume of a terminal conversation is unchecked.

**`istaryo rc start <client>` opens a remote-ready session for the person to start.**
- It opens **New session** on the person's dashboard with that client, the current folder's project and remote control ([ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md)) filled in, and the person writes the first message and presses Start there (the person's answer on Task T-abxrk).
  Start is a person action, so [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) stays as it is: only the person's dashboard starts the session.
- The command leaves a start request with the dashboard's server, which starts nothing and carries no message.
  One request waits at a time, in the server's memory, for ten minutes, and a newer one replaces it.
  A dashboard window that can act for the person shows the form on whatever page it is on, and the desktop app brings its window forward for it; a read-only page ignores it.
  Starting or closing the form ends the request.
- Where the terminal holds the dashboard's secret, as a container pins it, the command starts the session itself, with the first message from its input.
- It works for every hosted client: for Cursor, Grok and OpenCode from Remote control 03 (Tasks T-cz49p and T-abxrk), and for Claude Code and Codex from Remote control 08 (Task T-7w7p7).
- Pairing stays separate: `istaryo rc pair` or the dashboard's Devices page shows the QR code ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
- Ctrl+C in the terminal does not stop the session: it belongs to the dashboard's server, as every hosted session does, and is stopped on Live.
- It is the person's command: it is refused inside a Dispatched session ([ADR 0229](0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md)), and still no MCP tool starts a hosted session.
- It counts against `agents.hosted_max` like any hosted session.

**`prompt` and `cancel` reach a hosted session from elsewhere.**
- `prompt` sends the person's turn.
  A prompt sent while a turn runs waits and goes as the next one, as a message typed in the panel does ([ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md)).
- `cancel` stops the running turn, through ACP's `session/cancel`, which every hosted client speaks.
- Both go on the live link, so the Android app and any paired laptop get them, under ADR 0252's grant as messages and stops are.
- Both go on `/_remote` for controllers, under their `write` and `stop` permissions ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md), [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md)).
- The conversation names who sent each one.

**How `prompt` and `cancel` work (Remote control 09, Task T-4e2et).**
- They are ops of their own beside `message`, authorized as the others are: on the live link by the pair's grant, read again at the point of use, and on `/_remote` by the controller's permissions, read again before each request, `prompt` under `write` and `cancel` under `stop`.
- `prompt` (`{agent, text}`) answers `{prompt: {id, text, sent_at, state}}`: `state` is `sent` when it started a turn and `waiting` when it waits for the one that runs.
  Its text goes as `From <source>: …`, as a remote message does, and is not copied to the session's Task, as a message typed in the session's panel is not.
- `cancel` (`{agent}`) answers `{cancelled}`, false when no turn runs.
  A cancel that comes while the turn is already being stopped is answered true and goes no further, so Stop pressed twice is noted once.
  The conversation notes `You stopped the turn from <source>`, and the requests it answers as cancelled say from where.
- A session started in a terminal refuses both, saying what to do instead: send it a message, or stop it where it runs.
  `message` to a hosted session goes on working as before, as a prompt, so a device of an earlier release that sends it still reaches the session.
- The message box on the controller page and in the Agents page's sections for other devices decides by the card's `hosted`: a prompt to a hosted session, a message to the rest.
  It says under the box how the text will arrive and afterwards which it sent; Stop on a hosted session asks, then cancels, and is off while no turn runs.
- A device of an earlier release refuses both as ops it does not know, and the link stays; the dashboard turns that refusal into the words that the device needs an update.

## Rejected alternatives

- **Only hosted sessions** (decision 5). The person's terminal sessions would get nothing remotely. Both modes were chosen.
- **A terminal that starts a session on its own** (Task T-abxrk's Question). The terminal would need a credential of its own, and any agent running as the person can read what the person's terminal can, so agents could start hosted sessions, which [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) and [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md) rule out. The person chose to confirm in the dashboard.
- **A first message in the request.** An agent that can reach the dashboard's server could then put its own instructions in a form the person might start without reading. The person writes the first message.
- **Claude Code's own Remote Control for Claude Code.** It covers one client, does not work with API keys, Bedrock, Vertex, Foundry or a gateway, and keeps the transcript on Anthropic's servers while connected. The Feature leaves it out of scope.
- **A hello flag that announces `prompt` and `cancel`,** as `claims` announces `claim` ([ADR 0451](0451-a-dispatched-claim-reaches-a-linked-device-over-the-live-link.md)). A claim is sent by the Dispatcher without the person, which must know beforehand whether the other device takes it; a prompt is sent by the person, and the unknown-op refusal tells them at that moment, in words the dashboard gives it.
- **Copying a remote prompt to the session's Task,** as a remote message is ([ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md)). A prompt is the person's turn in a conversation Istaryo records, like one typed in the session's panel, which is not copied either.

## Consequences

- All five clients get full control when started remote-ready; a terminal session keeps what its client allows.
- ADR 0278's "only the person starts one" keeps one door: `istaryo rc start` fills in the dashboard's form, and the person's Start there starts the session; no agent tool is added.
- Any process that can reach the dashboard's server can put a filled-in **New session** in front of the person, as `istaryo rc start` does; it cannot start anything or choose the first message.
- A paired device holding ADR 0252's grant can now also prompt and cancel a hosted session, not only answer and message it.
- A Claude Code conversation begun in a terminal can continue as a hosted session once the terminal session has ended; a Codex one cannot.
  Resuming it in the terminal while it runs hosted would split the conversation, which the dialog says.
- Hosted Claude Code and Codex run on the person's subscription sign-in as their terminals do.
- Hosted Claude Code has the person's whole terminal access, so a hosted session started from a phone can do what the person's terminal session can, asking first as its rules say.
  Grok and OpenCode keep [ADR 0477](0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md)'s sandbox.
- Their adapters come from npm at pinned versions, so a new version of either is taken in by a change to Istaryo.
- Hosted Codex asks its questions as forms with choices, as hosted Claude Code does; a question that needs a typed answer is refused.
- Hosted Codex's Allow always is shown as lasting this session; whether Codex keeps its execpolicy amendment afterwards is unchecked.

## Invalidation conditions

- If a pinned adapter (`claude-agent-acp` or `codex-acp`) stops giving prompt, cancel and permission answers, or stops being maintained, the guarantee for that client reopens; for Codex, `codex app-server` directly is the fallback the spike proved.
- If Claude Code or Codex gain a documented way to prompt and stop a terminal session from outside, attached sessions could get full control and hosting them becomes a choice rather than the only way.
- If an agent can start a hosted session through any tool Istaryo offers, [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md) is breached and the tool is removed.

## Validation

Recorded runs:
- The matrix and the live link's operations were read on `dev` at 31ebc441.
- Remote control 02 (Task T-wwn1c) drove the adapters with Istaryo's ACP client from scratch scripts on 2026-12-19, on Linux (WSL2), and changed nothing in `imprint/` ([spike evidence](../evidence/2026-12-19-remote-control-spike.md)):
  - Claude Code 2.1.352 through `claude-agent-acp` 0.118.1: a prompt, a cancel, Allow and Deny, a question as an `elicitation/create` form, plan mode, and a `claude -p` conversation continued with `session/load` and with `session/resume`;
  - Codex 0.179.0-alpha.5.1 through `codex-acp` 2.16.1: a prompt, a cancel, an escalation allowed and rejected, and a question as a form;
  - Codex through `codex app-server` directly, the route this record did not take.
- Remote control 08 (Task T-7w7p7) ran hosted Claude Code (2.1.352, adapter 0.118.1) and Codex (adapter 2.16.1) through Istaryo's hosted layer on 2026-12-19, on Linux (WSL2), on the person's subscription sign-ins:
  - each answered a prompt, asked before a write or a command and was allowed and denied, asked a question answered through the prompt store, had a turn cancelled, and was learned and reopened with its conversation;
  - a Claude Code conversation begun with `claude -p` in a terminal continued as a hosted session and recalled a word from it.
- Remote control 09 (Task T-4e2et) ran its tests on Linux (WSL2) against a stand-in agent that runs a turn until it is cancelled, not a real client.

Automated tests on this branch:
- **Hosting Claude Code and Codex:** `tests/test_hosted_adapters.py`, the sessions against the fake ACP agent:
  - `StartTests`: the pinned adapters run on the person's own `claude` and `codex`, a binary path with a bypass flag is refused, and Codex reports its own sandbox while Claude Code reports none;
  - `NodeTests`: Node 22 or later is required, and the start form says why when it is missing;
  - `ModeTests`: a mode that asks is always set, and modes and plan-exit choices that act without asking are refused;
  - `FormTests`: forms with choices become questions, and a form Istaryo cannot show does not;
  - `HookTests`: under `IMPRINT_HOSTED_SESSION` the start and stop hooks record and learn no transcript, and Claude Code's permission hook leaves an `sdk-ts` session alone;
  - `ClaudeSessionTests` and `CodexSessionTests`: `initialize` offers forms, `session/new` leaves bypass out, questions wait in the prompt store, Skip declines, a form Istaryo cannot show is answered with an error, and a switch to bypass or full access ends the session;
  - `CarryOnTests`: a terminal conversation loads in the folder it ran in, reopens there, runs in one hosted session at a time, is refused with the reason when it cannot continue, and is offered by History and the API.
- **`istaryo rc start`:**
  - `tests/test_cli_rc.py`, `CliRcStartTests`: the start where the terminal holds the secret, the start request on a usual install, a request that starts nothing and takes no message, its ten minutes, and Claude Code and Codex.
  - `imprint/ui/tests/hosted.spec.ts`: the filled-in **New session** on any page with only Start starting it, closing it, a page that cannot act for the person, and New session's Remote control.
  - `ui-electron/main.test.js`: the desktop window comes forward once for a request and starts nothing.
- **Continue in a hosted session:** `imprint/ui/tests/agents.spec.ts` (`an ended terminal Claude Code conversation continues as a hosted session from its row`).
- **`prompt` and `cancel`:**
  - `tests/test_live_link.py`, `TwoDeviceTests.test_a_granted_device_prompts_a_hosted_session_and_cancels_its_turn`, over a local relay between two device processes: refused without the grant, a prompt that starts a turn and one that waits, a cancel that answers the waiting request cancelled, a second cancel noted once, `{cancelled: false}` once no turn runs, the device named in the conversation, and a terminal session refusing both.
  - `LinkTests.test_a_device_without_prompt_and_cancel_refuses_them_as_ops_it_does_not_know` and `ActionApiTests.test_a_device_of_an_earlier_release_refusing_prompt_or_cancel_is_said_to_need_an_update`: a device without the ops refuses them, the link stays, and the dashboard says it needs an update.
  - `tests/test_remote_host.py`, `RemoteHostTests.test_a_controller_with_write_and_stop_prompts_a_hosted_session_and_cancels_its_turn`, over the relay built from this checkout: the same for a controller, refused without `write` or `stop`.
  - `tests/test_remote_forwarding.py`, `TwoDeviceForwardingTests.test_prompt_and_cancel_reach_a_hosted_session_on_the_second_device`: a controller's prompt and cancel forwarded to a linked device.
  - `tests/test_hosted_sessions.py`, `PermissionTests.test_a_turn_stopped_from_elsewhere_says_from_where_once_and_answers_its_request_cancelled`: a cancel from elsewhere against the fake ACP agent.
  - `imprint/ui/tests/live.spec.ts` (mocked API) for the Agents page, and `viewer/remote/browser.test.mjs` (`a hosted session takes the message box as a prompt, its next turn, and Stop cancels the turn`) for the controller page in Chromium over a local relay.

Platforms:
- The Task sessions ran these tests on Linux (WSL2, Ubuntu 26.04).
- Branch tests run the Python suite on Linux for each push ([ADR 0273](0273-branches-run-a-quick-python-test-and-the-full-ci-runs-on-dev-main-and-pull-requests.md)); they do not run the dashboard, desktop or controller-page tests.
- Windows and macOS: the CI matrix runs only once the Feature reaches dev, and it has not run yet.

Not verified:
- Hosted Claude Code and Codex on macOS, and in a Windows host's WSL through the installed Windows runtime.
- That Istaryo's Codex permission hook stays out of a real hosted Codex session: the hook acts only on a rollout whose source is `cli` ([ADR 0533](0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md)), and no test uses a rollout written through `codex-acp`.
- Whether Codex's Allow always, an execpolicy amendment, outlives the session: the request says it lasts this session only (`always_ends` in `imprint/hosted/adapters.py`), and the spike left it unchecked.
- `istaryo rc start` refusing a Dispatched run: no test covers it.
- A prompt and a cancel sent to a real hosted Claude Code session from the person's tablet, through a local relay behind TLS: checked on 2026-12-20 in Task T-3f98w ([the tablet run](../evidence/2026-12-20-remote-control-tablet.md)).
  That run found that choosing "allow all edits during this session" on a file write ended the session; T-v6p4n leaves the choice out.
- The same over the public relay after release: Task T-7te98.
