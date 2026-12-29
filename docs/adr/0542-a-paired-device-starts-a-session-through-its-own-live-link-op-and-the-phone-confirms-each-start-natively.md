---
title: ADR 0542 — A paired device starts a session through its own live-link op, and the phone confirms each start natively
description: A paired device asks another for `start_options` and sends `start` over the live link as ops of its own, with no controller, and the other device checks its grant "Let <device> start sessions here" at the request and again right before it makes anything, then starts in that device's name; the Android app reads the options through its host and sends the start only after Android's own biometric or screen-lock confirmation, opening it in its session view.
---

- Status: Amended
- Date: 2026-12-20
- Scope: The op serves any paired device; this record covers the Android app, and [ADR 0689](0689-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md) a device's own dashboard. Checked in Python against the phone's host, over a relay between two devices and in Playwright on mocked phone-host replies at 1500×900, 900×1500 and 412×915, and the Kotlin change compiles; on the Lenovo tablet the start from the WebView, the biometric prompt, a new idea and the refusal with the grant off passed against a stand-in laptop (Task T-9e9cw), which started a plain session rather than a real laptop's hosted one.
- Amends: [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md) — a paired device's own start, which it named but left unbuilt, travels as live-link ops of its own rather than inside ADR 0535's `forward`, and the phone confirms it natively instead of with a passkey
- Amended by:
  - [ADR 0594](0594-ranyar-answers-each-agent-action-with-a-token-and-sends-the-page-its-reply-later.md) — how the page waits: the prompt is answered at once with a token and the reply comes later, so the page shows progress
  - [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) — what confirms a start
  - [ADR 0689](0689-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md) — what confirms a start from a device's own dashboard, and a `start` may carry a `key`
- Related: [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (the live link), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (the answer grant), [ADR 0535](0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md) (a controller's forwarded requests), [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) (Home's device cards and the sidebar), [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md) (the session view and its native confirmation), [Android](../android.md#what-the-phone-does), [sync](../sync.md#live-link-between-paired-devices), Feature T-3r3y2, Task T-z9w5j

## Context

[ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md) lets "a controller or a paired device" start a hosted session on a device that grants **Let `<device>` start sessions here**.
Task T-2vxtz built it for browser controllers only: the controller's device checks its `start` permission, a single-use nonce and a passkey, and forwards `start_options` and `start` inside ADR 0535's `forward`, which the other device checks against its grant (`imprint/remote_forward.py`).
ADR 0531's Scope line and Decision left a paired device's own start unbuilt, and its Home card in the Android app said so ([ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md)).

On 2026-12-20 the person asked for remote control inside the satellite app: "it would be good to launch stuff on already paired devices to your satellite", with the controller page kept for browsers that are not paired devices.
The design mix chosen on Task T-f64vm (Artifact A-m44zz) opens one start sheet from the sidebar, Home's device cards and a session's header, says why a device without the grant cannot start, and opens the started session in the session view of [ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md).

The phone has no controller record, no controller scope and no passkey.
Its other agent actions (answer, message, stop, prompt, cancel) are confirmed by Android itself and sent over the live link from the native side only, never through the app's HTTP routes ([ADR 0539](0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md)).

## Decision

The person decided, through the Feature's coordinator on 2026-12-20, that the satellite gets its own live-link op checked against the same grant, confirmed by Android's native confirmation, with options that come from the receiving device.

**Two live-link ops of the asking device's own.**
- `start_options` (`{}`) answers what the asking device may start there, as a controller's does: `{workspaces, projects, clients, ideas, max, running}`, with no nonce.
- `start` (`{request}`) starts a hosted session with remote control on; `request` has the shape `remote_start.check` reads (workspace, project or idea, client, model, mode, first prompt), and the answer is `{session}`.
- They are not `forward`: no controller name, scope or permission travels, and nothing is checked on the asking device's word.

**The receiving device checks them as it checks a forwarded start.**
- One path serves both (`remote_forward._start`): the grant is read from the pair records at the request, for the workspaces of pairs on in both directions on both devices that grant **Let `<device>` start sessions here**, with no controller scope to narrow them, and read again for the request's own workspace right before anything is made.
- A device without the grant refuses with "`<device>` doesn't let `<asking device>` start sessions here"; the answer grant alone does not let a device start.
- The session names the asking device as its starter ("From `<device>`: …" and "`<device>` started this session"), as that device's answers and messages do, and counts against `agents.hosted_max`.
- Any paired device the grant names is served, not only a satellite: the grant is per device. A satellite serves neither op, since it runs no sessions.

**On the phone.**
- The start sheet reads the options through the host's `read/start-options`, which only asks: it changes nothing and needs no confirmation.
- The start goes only through the native confirmation, as the other agent actions do: `start` joins `AGENT_OPS` in `istaryo_satellite.py` and the dialog titles in `MainActivity.confirmAction` ("Start this session?"). No HTTP change route reaches it, and no passkey or nonce is added.
- A start waits up to 90 seconds for the other device, as a controller's forwarded start does, since a WSL distribution may have to start there first.
- The sheet lists every linked device and says why one cannot start: not reachable, or no grant. It offers the workspace (first one where the phone may also answer agents), a project or a new idea, the clients installed where the session would run, the mode and the first prompt, which for a new idea is the idea's text when left empty.
- Where the device lets the phone start but not answer its agents, the sheet says so: the session opens, but writing to it, answering it and stopping it need **Let `<device>` answer my agents**.
- The started session opens in the session view, which looks for it until the next Live report names it.

## Rejected alternatives

- **The phone as a controller of its laptop, through `forward`.** `forward` carries a controller that the asking device checked: its record, scope, `start` permission and passkey. The phone has none of them, and pairing it as a controller too would be the second pairing the person asked to avoid. The person chose an op of the satellite's own.
- **A passkey or a nonce for the phone's start.** The person chose Android's own biometric or screen-lock confirmation, as for the phone's other agent actions; each confirmation is fresh and covers that one payload.
- **Options fixed in the app**, such as a built-in list of clients and modes. The person chose options from the receiving device, so the sheet offers only what that device can start: its projects, the clients installed there, its cap and where its ideas go.
- **Serving the ops only to a satellite.** The grant names a device, whatever kind it is, and a laptop's own dashboard is the next to use the ops (Task T-ztesj); a satellite flag would add a second gate the grant already is.

## Consequences

- The person starts work from the phone or tablet on any linked device that allows it, without a browser controller, and drives it from the session view.
- A device that grants starts accepts new agents from that peer through either path, a controller's forwarded start or the peer's own; withdrawing the grant refuses the next one of both.
- A paired laptop could send the ops from code now, though no dashboard of its own does yet; what confirms a start from a laptop's dashboard is open in Task T-ztesj.
- A laptop of an earlier release refuses `start_options` as an unknown op, and the sheet says it needs an update.
- The phone's native bridge carries one more op. A start waits up to 90 seconds on a thread of its own, off the app's shared executor, so pairing, closing and unlock work never queue behind it.
- The page waits on `window.prompt` until the start answers, as it does for the other agent actions, and shows no progress meanwhile; answering the page without that wait is Task T-gaqzb.

## Invalidation conditions

- If a laptop's own dashboard starts sessions on another device, the confirmation it needs is decided in a new record that amends this one.
- If Android's native confirmation can no longer be required for each action (a WebView or biometric API change), the app stops offering starts until another per-start confirmation exists.
- If pairs gain roles of their own (a phone, a server), the ops follow the role, as ADR 0531's grant would.

## Validation

**The receiving device, `tests/test_remote_forwarding.py`,** `test_a_paired_devices_own_start_needs_its_grant_here_and_starts_in_that_devices_name`: with only the answer grant, `start_options` and `start` are refused; with the start grant on one pair, the options name that pair's workspace alone, a request for another workspace starts nothing, and a start in the granted one is named by the asking device with remote control on.
A grant withdrawn while the request is checked starts nothing, and a satellite refuses both.

**Over a relay, `tests/test_live_link.py`,** `test_a_phone_starts_a_session_only_where_the_laptop_lets_it_and_drives_what_it_started`: two devices, each a process of its own, the second a satellite using the Android app's own entry points (its host's `start_options` read and the native confirmation's `start`).
Before the grant, and with only the answer grant, both are refused on the laptop.
Once granted, the phone's Live report names the workspace, the options list the laptop's project and clients, and a start in another workspace is refused.
The start runs through `remote_start` and the grant check down to `sessions.start`, whose stand-in opens the session with a stand-in agent: it starts in the project with remote control on and the chosen mode, named "From device-b", and the phone reads its conversation, answers its permission request, sends it a prompt and stops its turn.
Withdrawn, the next start is refused.

**The phone's host, `tests/test_android_satellite.py`:** the start is sent only by the native path, with the 90-second wait, and the HTTP routes refuse it; `read/start-options` asks the device, says when it is offline, passes its refusal on, and says that a device of an earlier release needs an update.

**The app, `imprint/ui/tests/satellite-start.spec.ts`,** in Chromium at 1500×900 and 412×915 on mocked phone-host replies: a device card, the sidebar and a session header open the sheet; its options come from that device; a device without the grant or offline shows why and is asked nothing; the native confirmation's payload is the request the sheet describes; the started session opens in the session view once a report names it; a refusal, a cancelled confirmation, an offline device and an unusable answer each say why; every control is at least 44 px tall.
`satellite-shell.spec.ts` checks that Home's card and the collapsed sidebar open the sheet.

**Platforms and gaps.**
- The Python and Playwright tests ran on Linux (WSL, Ubuntu 26.04) in the Task session that built them; the relay tests of `tests/test_remote_forwarding.py` were skipped there for want of Go, and none of them changed.
- `MainActivity.kt` compiles (`./gradlew compileArm64ReleaseKotlin` on the Feature branch with this Task merged, 2026-12-20).
- Task T-9e9cw's Playwright run on 2026-12-20, on the Feature branch at 3e481bb4, took every page of the app at 1500×900, 900×1500 and 412×915, light and dark, on invented data (Artifact A-610d6): the start sheet, on the right from 768 px and from the bottom on a phone, passed with no sideways scroll and no target under 44 px.
- Not verified: the start from the Lenovo tablet through the WebView and the biometric prompt against a real laptop, an idea folder made on a real laptop from the phone, and a start on a laptop that runs an earlier release (Task T-9e9cw checks the tablet).
