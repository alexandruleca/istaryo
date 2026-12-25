---
title: ADR 0554 — A phone turns on automode, in which its device allows its agents' requests for an hour or eight
description: Ranyar turns on automode on a paired device, after Android's own confirmation, for one or eight hours; that device then allows each of its agents' permission requests once by itself, also while the phone is locked, only behind two switches of its own for that phone, and never a question, a plan, a switch of mode or a Cursor CLI call.
---

- Status: Amended
- Date: 2026-12-21
- Scope: Python against two linked devices over a test relay, and Playwright on mocked replies for the laptop's dashboard and the phone at 412×915, on macOS (Apple Silicon); not on a real phone, and the Kotlin change was not built.
- Amends:
  - [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — its "This device checks every request itself": a third switch per pair, **Let `<device>` turn on automode**, and answers this device gives by itself while it is on
  - [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md) — its actions, each confirmed by Android: one confirmation now turns on a time in which no request asks the phone
- Amended by:
  - [ADR 0565](0565-automode-also-runs-for-a-day-and-the-phone-extends-it-without-turning-it-off.md) — how long automode runs and how the phone extends it
  - [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) — what confirms automode
- Related: [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md) (answering from the dashboard), [ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md) (Cursor CLI takes Allow only in its terminal), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the phone hosts nothing while locked), [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md) (a grant of its own beside answering), [threat model](../threat-model.md#a-satellite-device), Task T-fa00z

## Context

On 2026-12-21 the person asked from the phone for "an automode to ranyar ui that if enabled automatically allows requests from agents".

Every answer from Ranyar needs a fresh strong biometric or screen-lock confirmation, and the threat model rules out a reusable approval.
Ranyar hosts its dashboard only while unlocked ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)), so a phone in a pocket answers nothing, and an agent waits for the person whenever they are away from the laptop.

Three places were put to the person as a security Question on the Task:

1. the agent's device allows the requests itself, for a time the phone turns on;
2. the phone allows what it sees while Ranyar is open and unlocked;
3. the phone switches a hosted session into its client's own auto mode.

The person chose the first, with a switch of the laptop's own for each phone, off by default.

## Decision

1. **The agent's device keeps automode** ([`automode.py`](../../imprint/automode.py)).
   A paired device asks for it over the live link with the op `automode`, `{on, hours}`.
   The device keeps who turned it on and until when in `data/automode.json`, its own file, which is never synced.
   It is on for 1 or 8 hours, then ends by itself, and goes on while the phone is locked or offline.
2. **Two switches of this device's own.** Beside **Let `<device>` answer my agents** ([ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)) each pair has **Let `<device>` turn on automode** (`lets_peer_automode`), off by default and set only on this device.
   It needs answering on, and the dashboard offers it for a phone or tablet, which alone has the control, or where it is on.
   A request to turn it on is checked against this device's pair records at that moment, as an answer is; turning it off needs no switch.
   Automode acts only in the workspaces of active, enabled pairs that send from here and have both switches on, read again at every look, and either switch turned off ends it.
   Each answer is written under the lock that turning automode off takes, after a last look at its state, its time and the switches, so no answer is written once **Turn off**, a switch turned off or a pair paused has returned; one being written then is finished first.
   The link advertises the pairs with both as `autos`, so the phone shows the control only where it would be taken.
3. **What it allows.** Every second while it is on, the dashboard server looks at the pending prompts ([ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md)) of the agents in those workspaces.
   It answers each permission request once with Allow, through the same path as an answer from the dashboard, never with Allow always.
   A question, a plan (`ExitPlanMode`), a hosted session's switch of mode, a Cursor CLI call, which takes Allow only in its terminal ([ADR 0277](0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md)), and a hosted request that offers no "allow once" still wait for the person.
   Messages, prompts and stops are not automode's: each still needs its own confirmation.
   A hosted request recorded before this release, which does not say whether it switches mode, waits too.
   A prompt whose hook has gone is not looked at, and one it cannot take (another workspace, no agent's) is looked at again after 10 seconds, so the agents are not read every second for it.
4. **Every answer names its phone.** An answer automode gave reads "Answered from `<phone>` (automode)" in the agent's trail and on its prompt, as a remote answer names its device.
5. **Both ends show it and turn it off.** The phone's Agents page has an **Automode** section: per online device **1 h** and **8 h**, then "On until …" with **Turn off**, each confirmed by Android as every action is.
   The device's report to that phone carries only that phone's own automode, with `at`, when the device read it.
   The phone shows the answer to its own action until a report read at or after it arrives (from a device that sends no `at`, until a report agrees with it); from then on the reports say, so the device's own **Turn off** or a switch turned off shows on the phone at its next report.
   The device's own Live page shows "Automode is on from `<phone>` until …", the workspaces it covers, and **Turn off** (`POST /api/agents/automode/off`), which acts for the person and so takes the dashboard secret ([ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md)).

## Rejected alternatives

- **Allow on the phone, while Ranyar is open.** Nothing new on the laptop, but the phone answers nothing while locked ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)), which is when the person needs it.
- **Switch a hosted session into its client's own auto mode.** Only sessions Istaryo hosts have one, and each client words it differently, so a terminal session would keep asking.
- **Answering alone lets a phone turn automode on.** A stolen unlocked phone, or a compromised pair, could then make every request pass without the person; a switch of the laptop's own keeps that a choice made at the laptop.
- **Allow always, or until turned off.** A rule written by Allow always outlives automode, and an automode without an end would outlive the person's attention.

## Consequences

- While automode is on, a request that would have waited for the person runs at once: a phone that turns it on approves every permission request of the agents in those workspaces for that time.
- A stolen phone that is unlocked, with Android's confirmation passed, can turn it on for up to eight hours where the laptop's switch is on; turning either switch off, or **Turn off** on the laptop, ends it at once.
- An older release of either device ignores the op or sends no `autos`, and the phone shows that the device does not let it.
- The trail tells automode's answers from the person's, so a review can find them.

## Invalidation conditions

- If a client's permission request can carry a choice that persists (an "always" under another kind), then automode must leave that request to the person too.
- If agents get a way to raise a request that automode would allow as something else (a plan dressed as a tool call), then what it allows must be named by tool rather than by what it leaves out.
- If the person wants automode for a desktop controller, then that controller needs its own confirmation path first.

## Validation

- `tests/test_automode.py`: on for its hours and off by itself; either switch, a pause or a receive-only pair ends it; Allow once with "(automode)" for Claude Code, Codex and a hosted request; a question, a plan, a mode switch, a Cursor CLI call and an always-only hosted request wait; nothing outside the pair's workspaces; the op refused without the switch and taken with it, and its state in the phone's report, between two linked devices over a test relay.
- An independent review found the agents read every second while a prompt it could not take waited, and an older hosted record taken for allowable; both are fixed and tested, and an unreadable pairing database leaves Live and the report without automode rather than failing them.
- A second review found three defects after it landed, each reproduced, fixed and tested:
  a look that began before **Turn off** still allowed what it had read once **Turn off** had returned;
  the phone kept the answer to its own action over later reports, so the laptop's **Turn off** showed on the phone only once the hour passed;
  and `POST /api/agents/automode/off` took no dashboard secret, so any local process could end it.
  `tests/test_automode.py` now holds a look in its read of the agents while **Turn off**, either switch or the time running out ends automode, and allows nothing;
  checks that turning it off waits for an answer being written and that none begins after it;
  and takes the route through the real app, 403 without the secret and 200 with it.
  Each of these fails on the landed code.
  Playwright: an outdated report keeps the phone's answer, and a later report's Off, from the laptop's **Turn off** or a switch turned off, shows; both fail on the landed page.
- `tests.test_live_link`, `tests.test_android_satellite`, `tests.test_permission_prompts`, `tests.test_remote_forwarding` and the hosted session tests pass with it.
- Playwright: the laptop's switch, which waits for answering, and Live's banner with **Turn off**; the phone's Automode section, which sends the op natively and says where a device does not let it; the Live, satellite and sync specs, 132 tests, pass.
- Not run: the Android build with the new confirmation title, and a real phone.
