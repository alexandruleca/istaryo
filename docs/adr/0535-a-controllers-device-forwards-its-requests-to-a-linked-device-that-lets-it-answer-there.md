---
title: ADR 0535 — A controller's device forwards its requests to a linked device that lets it answer there
description: A browser controller reaches the switched-on sessions of the devices its own device keeps a live link with; its device checks the controller and forwards each request as the live link's `forward` op, the other device checks its ADR 0252 grant, the session's switch and the workspace against its current pair records, acts in the name of "<controller> (remote control) via <device>", and the controller page lists those devices by name, offline ones too.
---

- Status: Accepted
- Date: 2026-12-19
- Related: [ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md) (this record builds its "Sessions on the person's other devices"), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (the live link), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) (the grant), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md) (the switch), [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md) (the controller's channel), [ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md) (prompts and cancels), [ADR 0534](0534-the-controller-page-is-served-on-the-viewers-remote-host-and-reaches-only-its-relays.md) (the controller page), [threat model](../threat-model.md#remote-control), Feature T-cm4yh, Task T-x8ysj

## Context

A controller pairs with one device, for example the Windows PC ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
The person's other devices, the Linux server and the Mac, run agents too, and the controller should reach their switched-on sessions without pairing with each of them.
ADR 0528 settled the principle: the controller's device forwards the request over the live link, the other device acts only under ADR 0252's grant to the forwarding device and for sessions switched on there, and the action names both.
It left open what travels, who checks what, and how the controller learns which devices there are.

Three facts of the existing code shaped the answer:
- The Live report a device shares over the live link strips each session's remote-control switch, which belongs to its host alone ([`live_link.shared`](../../imprint/live_link.py), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md)), so the forwarding device cannot tell from it which sessions a controller may see.
- A controller's record, its permissions and its passkey live on the device it paired with and are never synced ([`remote_controllers.py`](../../imprint/remote_controllers.py)).
- The ADR 0252 grant is per pair, that is per workspace, and the controller's scope names the workspaces of its own device; a pair maps one of them to a workspace of the other device, whose name may differ.

## Decision

**One op on the live link.** The controller names a linked device in its request's `device`.
Its device forwards the request as the live link's `forward` op: `{controller: {id, name}, workspaces, op, body}`, where `workspaces` is the controller's scope as that device names it and `op` and `body` are the controller's own.
Every op the remote host serves to a controller rides it the same way but `watch`, `push` and `typing`, which concern the controller's own device and its notifications ([ADR 0532](0532-remote-sessions-send-encrypted-web-push-when-they-need-the-person-or-finish.md)): `live`, `trail`, every agent action, `answer`, `message`, `stop`, `prompt` and `cancel` ([ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)), `start_options` and `start` ([ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)), and any the remote host's table adds later.
The other device serves only its own sessions: a forwarded request is never forwarded again.
Each controller join handles up to two forwarded requests independently of its four local requests so a stalled linked device cannot take all the slots for local sessions.

**Each device checks what it holds.**
- The controller's device checks the controller as for its own sessions, before it forwards: its record is usable, it holds the op's permission, and for Allow and Allow always the passkey signed this prompt and this decision, for a prompt the other device still shows waiting.
- The other device checks the rest as it checks its paired device's own actions, against its pair records read at that moment: the pair is on in both directions on both devices, it grants **Let `<device>` answer my agents**, and it brings the session's workspace into one of `workspaces`.
  It shows and acts on only the sessions whose switch is on, reads the grant again after reading a trail page, so a page read while the grant was withdrawn does not go out, and acts through the same code as Live and the remote host.
- Nothing is cached on either side, so revoking the controller or withdrawing the grant stops the next request.

**Every action names both**, as "`<controller>` (remote control) via `<device>`": the controller's name as its device sends it, and the device's name from the other device's authenticated pair record.
It reaches the conversation, the Task copy of a message, the prompt's record, a hosted session's prompts and stopped turns, and a Dispatched run's stop reason.

**The controller sees the devices by name.** A `live` answer and push carry `devices`: each device the controller's device keeps a live link with that shares a workspace of the controller's scope, offline ones too.
Each says whether it is online, when it was last heard, and whether it advertises the grant to answer, and the grant to start sessions ([ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)), for one of those workspaces, and while both hold it carries that device's switched-on sessions, asked for with a forwarded `live` that waits 2.5 seconds at most.
When that device answers that its grant is withdrawn, this overrides the last advertised grant at once, so the page shows the online device as closed to the controller; any other refusal shows as that device's error.
The whole answer fits one frame of the controller's channel.
The controller page groups sessions by device: each paired device, then the devices linked with it, "through" it, each online with its sessions, not reachable with when it was last heard, or not open to this controller with the switch to turn on there.
The welcome names the device's sync fingerprint, so a browser paired with two linked devices shows each one's sessions once.

## Rejected alternatives

These were weighed while building it (Task T-x8ysj):

- **The other device verifies the passkey itself.** The passkey's public key lives only on the device the controller paired with, and the page signs for that device. The grant already trusts the forwarding device to approve on its own, so a second check there would add a synced secret and no protection.
- **The other device runs its paired device's own handlers for `answer`, `message` and `stop`, flagged as forwarded.** It would spread the controller's checks and naming through the link's handlers, and their report path strips the switch. A separate `forward` handler calls the same `live_link.act` instead.
- **The forwarding device filters the linked devices' shared reports it already watches.** Those reports carry no switch, by ADR 0527's rule that it stays with its host; the device that runs the session filters instead.
- **Trust the advertised grant.** The forwarding device uses it only to decide what to show and what to ask; the other device reads its own records for every request, so a grant withdrawn before the other side hears of it already counts.
- **List only the devices that grant the controller's device.** A device that does not shows as not open to this controller, with the switch to turn on there, so the person knows why its sessions are missing.

## Consequences

- One pairing reaches the person's switched-on sessions on every linked device that lets the controller's device answer there, with no new secret and no new trust: the grant of ADR 0252 decides.
- The other device takes the controller's name, scope, permissions and passkey on the forwarding device's word. A device it lets answer its agents can approve there on its own already ([threat model](../threat-model.md#remote-control)).
- A controller sees another device's sessions only while its own device is online and linked; the page says which hop is out of reach.
- A push asks each granted linked device for its sessions every 3 seconds while the controller watches: one small request per device and push.
- A device linked through a workspace outside the controller's scope is not listed at all.

## Invalidation conditions

- If a controller should reach a device its own device has no live link with, forwarding through one device stops sufficing and a controller pairs with more devices, or links chain.
- If the person wants a controller's actions on another device to need a grant to the controller itself rather than to its device, the other device needs the controller's identity and passkey, and this split of checks reopens.
- If the live link starts sharing the switch with paired devices, the forwarding device could filter itself and the forwarded `live` could go.

## Validation

Task T-x8ysj built it: `imprint/remote_forward.py`, the live link's `forward` op in `imprint/live_link.py`, the forwarding in `imprint/remote_host.py`, and the page's groups by device in `viewer/remote/remote.mjs` and `viewer/remote/remote-devices.mjs`.
Task T-r5gts gave forwarded requests their own two slots per join, and shows a linked device as closed only when it answers that its grant is withdrawn.

**Pieces with stand-ins:**
- `tests/test_remote_forwarding.py`, `FittedTests`: the linked devices keep the sessions that fit one frame and count the rest.
- `tests/test_remote_forwarding.py`, `GrantedTests`: only pairs that grant the answer and bring a workspace into the controller's scope open sessions, the scope read in the names of the controller's device; a link that dropped or changed carries nothing; a malformed forwarded request is refused, and so are `watch`, `push`, `typing`, `claim` and `forward`.
- `tests/test_remote_forwarding.py`, `LinkedTests`: a withdrawn grant overrides the advertised one, while other refusals and timeouts stay errors; the list holds the devices sharing a workspace of the scope, offline ones too.
- `tests/test_remote_host.py`, `test_stalled_forwards_leave_the_devices_own_sessions_responsive`: with both forward slots stalled, the device still answers a `live` for its own sessions.
- `tests/test_remote_push.py`, `test_push_and_typing_naming_another_device_stay_on_this_one`: `push` and `typing` never go to the named device.

**Two devices over the relay built from the checkout.** `tests/test_remote_forwarding.py`, `TwoDeviceForwardingTests`, runs each device as a process with its own data folder and pairs; the first runs the remote host and a controller as the page drives it:
- `test_a_controller_reaches_the_second_device_only_while_it_grants_the_first`: before the grant, and with a grant for a workspace outside the controller's scope, every forwarded request is refused and nothing happens.
  With the grant, the controller sees only the switched-on session in its scope.
  Its Allow takes the passkey on the first device and reaches the real hook on the second.
  The message, the Task comment, the prompt record and the stop reason name "Sam phone (remote control) via device-a".
  Withdrawing the grant refuses the very next request, and revoking the controller ends its join.
- `test_prompt_and_cancel_reach_a_hosted_session_on_the_second_device`: a hosted Cursor session there, with a stand-in for Cursor's ACP connection, takes a forwarded `prompt` as its next turn and a forwarded `cancel` as Stop, both named via the first device; a session started in a terminal refuses both.
- `test_an_offline_device_stays_listed`: once the second device stops, it stays listed as offline with when it was last heard, and a request for it is refused as offline.

**The page:**
- `viewer/remote/devices.test.mjs`: each linked device's status; a refused view closes once the paired device reports the withdrawn grant; a device the browser reaches directly shows once, as its own.
- `viewer/remote/browser.test.mjs`, "it groups sessions by device, shows offline devices and reaches a linked one through its device": Chromium through playwright-core 1.64.1, with stand-ins for what the paired device lists and forwards. It shows the sessions grouped by device, an offline and a closed device with their reasons, and a linked session's trail and message going out with its `device`.

**Platforms.**
- The Python and viewer tests ran on Linux (WSL, Ubuntu 26.04) in the Task sessions that built them.
- Branch tests ran the Python suite on Linux. That workflow installs no Go, so the tests that build the relay run there only when the runner has it.
- CI runs the Python suite on Linux, macOS and Windows, and the controller page's tests on Linux, only once the Feature reaches dev. That run is still to come.
- The repository records no manual check of forwarding in `docs/evidence/`.

**Not verified:**
- Two real machines. On 2026-12-20 the person's tablet started and drove a session on a linked device through a local relay behind TLS, but both devices ran on one laptop (Task T-3f98w, [the tablet run](../evidence/2026-12-20-remote-control-tablet.md)).
- The public relay after release: Task T-7te98.
