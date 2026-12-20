---
title: ADR 0512 — A browser paired by QR controls remote sessions and approves with a passkey
description: A phone's browser, or any browser, becomes a controller of one device by scanning a QR code with a one-time token valid for 10 minutes and confirming a 6-character code on the device; its key stays non-extractable in the browser, a passkey confirms every Allow, Allow always and session start, it acts under permissions and a workspace scope of its own, the device checks every request, and it is revoked at once or expires after 30 unused days.
---

- Status: Accepted
- Date: 2026-12-19
- Amends:
  - [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — who may act on this device's agents from elsewhere: also a browser controller paired with this device, under permissions of its own and with a passkey for each approval; a controller's request that a paired device forwards runs under ADR 0252's grant to that device and names both
- Related: [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (the live link), [ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md) (answering prompts), [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md) (messages), [ADR 0225](0225-a-running-dispatched-session-stops-when-it-no-longer-holds-its-claim.md) (stopping a Dispatched run), [ADR 0024](0024-enforce-local-service-boundaries.md) and [ADR 0355](0355-the-dashboard-api-accepts-browser-requests-only-from-its-own-origin.md) (the dashboard answers only this device), [ADR 0412](0412-public-links-pass-through-a-relay-that-keeps-nothing.md) (a key kept in the URL's fragment), [ADR 0511](0511-remote-control-is-a-switch-on-each-agent-session.md), [ADR 0513](0513-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md), [ADR 0514](0514-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md), [ADR 0515](0515-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md), [ADR 0516](0516-remote-sessions-send-encrypted-web-push-when-they-need-the-person-or-finish.md), [ADR 0518](0518-the-controller-page-is-served-on-the-viewers-remote-host-and-reaches-only-its-relays.md) (where the page is served), [threat model](../threat-model.md#remote-control), Feature T-cm4yh, Artifact A-h26zc

## Context

Today only a paired device acts on another device's agents: over the live link, when the agent's device has ticked "Let `<device>` answer my agents" for it ([ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)).
A paired device is a full Istaryo install, so a phone without Istaryo cannot be one.
The Android app (Feature T-qyb18) will pair as a satellite device and reach agents over the live link, but A-h26zc estimates its MVP at 6 to 9 weeks with the risk of its Chaquopy spike, and it covers neither iOS nor other browsers.
The dashboard API answers only this device ([ADR 0024](0024-enforce-local-service-boundaries.md), [ADR 0355](0355-the-dashboard-api-accepts-browser-requests-only-from-its-own-origin.md)), so a phone cannot open it.

Approving a prompt from the phone means running a command on the laptop.
ADR 0252 already treats an answer from elsewhere as remote approval of commands.

A page that holds a controller's key must not come from the relay: a relay that serves the page can replace its script and read what the page holds.
The independent viewer ([ADR 0506](0506-public-links-open-in-an-independent-viewer.md)) serves link pages from pinned releases on an origin independent of the relay.

The person decided on 2026-12-19:
- decision 3: build a phone-browser controller, an installable web app served from the independent viewer's origin, in addition to the Android app;
- decision 4: Allow, Allow always and starting a session from a controller each need a passkey (WebAuthn user verification), every time.

## Decision

**A controller is a browser, not a device.**
- A controller is an installable web app in a phone's browser, or any browser.
  It holds no memories, syncs nothing and is not a paired device.
- Its page is served from the independent viewer's origin, never by the relay.
- It pairs with one device, which keeps its record: a name, its ECDH public key, its passkey's public key, its push subscription ([ADR 0516](0516-remote-sessions-send-encrypted-web-push-when-they-need-the-person-or-finish.md)), its permissions and scope, when it was last seen, and whether it is revoked.

**Pairing by QR.**
1. The person opens **Devices → Add a controller**, or runs `istaryo rc pair`, and the device shows a QR code.
   The device first checks that the controller page accepts the relay's public `wss://` address.
   The QR holds the relay's address, the device's id and a one-time token in the URL's fragment, valid for 10 minutes.
   Browsers send no fragment to a server.
2. The phone opens the controller page from the viewer's origin.
   The browser generates a P-256 ECDH key pair, non-extractable, and keeps it in IndexedDB.
3. Both screens show the same 6-character code.
   The pairing is taken only when the browser proves it holds the token: a hello alone leaves the QR valid.
   The person compares the codes, confirms on the device and names the controller.
4. The phone registers a passkey (WebAuthn with user verification: a fingerprint, a face or the phone's PIN) for approvals.
   The device keeps the public key from that registration's authenticator data, and only when the flags the page sends say the person was present and verified (UP and UV).
   It takes the registration only on the join whose code the person confirmed: a later join opened with the controller's key alone cannot enrol a passkey.
   On that join the device trusts the browser for its one registration, since passkeys send `none` attestation and the device cannot tell a real ceremony from one a script wrote.
5. Optionally, the person adds the page to the home screen and allows notifications.

After the confirmation the token opens nothing; access lives in the phone's key.
Only the person pairs a controller, from the dashboard or the CLI.
No MCP tool can ([ADR 0511](0511-remote-control-is-a-switch-on-each-agent-session.md)).

**A passkey for what runs or starts something.**
- Allow, Allow always and starting a session ([ADR 0515](0515-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)) each need a WebAuthn assertion with user verification, every time.
- The phone signs this device's id, the prompt's id and the decision, and the device verifies the signature against the passkey registered at pairing before it acts.
  It refuses a signature whose counter did not go up, as a copied passkey's would.
- Deny, messages, prompts and stops need the controller's key alone.
- Answers to questions, Skip included, need the controller's key alone. Approving a plan is an Allow on its permission prompt and needs the passkey.

**Permissions and a scope per controller.**
- Each controller holds permissions by action:
  - `see`: the switched-on sessions and their conversations;
  - `write`: messages and prompts;
  - `approve`: answers to permission prompts and questions;
  - `stop`: stopping a turn or a Dispatched run;
  - `start`: new sessions ([ADR 0515](0515-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)).
- It sees only the sessions with remote control on ([ADR 0511](0511-remote-control-is-a-switch-on-each-agent-session.md)) in the workspaces the person scoped it to.
- A new controller holds `see`, `write`, `approve` and `stop`; `start` is off until the person turns it on, since it needs another device's grant ([ADR 0515](0515-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)).

**The device checks every request.**
- A remote host in the dashboard server takes the controller's requests from the relay ([ADR 0513](0513-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md)).
- For each one it checks that the controller is known, not revoked and not expired, that it holds the permission, that the session's switch is on and its workspace in scope, that the prompt still waits, and, where needed, the passkey's signature.
- Only then does it act, through the same code as Live and the conversation panel ([ADR 0249](0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md), [ADR 0245](0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md)).
  What the controller checks serves only its display, as on a paired device.
- The dashboard API stays on loopback: the remote host calls that code inside the server.
- It reuses the live link's handlers for `watch`, `live`, `trail`, `message`, `answer` and `stop`, and adds `prompt` and `cancel` ([ADR 0514](0514-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)), `start_options` and `start` ([ADR 0515](0515-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)), and `push` and `typing` ([ADR 0516](0516-remote-sessions-send-encrypted-web-push-when-they-need-the-person-or-finish.md)).
  `whoami` and `passkey` tell the controller about itself and register its passkey.
  It does not serve `claim` to a controller.
- What it sends is redacted at the source by the existing readers of Live and of the conversation.

**Every action names its controller**, in the conversation, on the Task and in the history, as ADR 0252 names a device.

**Revocation and expiry.**
- **Devices → Controllers** lists the controllers with their expiry and passkey registration status.
  Only the person's dashboard lists them, reads a pairing's code or changes them: each needs the dashboard secret.
- **Revoke** takes effect at once: the device stops announcing the controller on the relay, ends its open join, refuses its requests and drops its push subscription.
- A controller unused for 30 days expires.
- **Forget** removes the local record and its passkey, only after revocation or expiry.
- A revoked or expired controller pairs again with the same browser key, when the person confirms a new pairing. A controller that is still usable is not paired twice.
- `istaryo rc controllers` and `istaryo rc revoke` list and revoke controllers from the CLI.

**Sessions on the person's other devices.**
- A controller pairs with one device.
  To reach a session on another of the person's devices, its device forwards the request over the live link ([ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md)).
- The forwarding device checks the controller as above.
  The other device acts only when it has granted the forwarding device ADR 0252's switch and the session's own switch is on.
- The action names both, for example "Alex's Pixel (remote control) via Northrend".
- What paired devices see and do for themselves stays as ADR 0252 has it.

## Rejected alternatives

A-h26zc weighed these across its versions; the first three were the person's decisions 3 and 4 on 2026-12-19:

- **Only paired Istaryo devices, as today.** A phone would need Istaryo installed; what was missing is a way in from a phone without it.
- **Reach agents from the phone only through the Android app, or wait for it and let it embed the controller.** The first version of the plan had the app embed it later; the third asked whether the app alone was enough. The app is a paired satellite on the live link and needs neither `/_remote` nor controller pairing. The browser controller comes weeks earlier (2 to 3 weeks after the switch, against 6 to 9 for the app's MVP), covers iOS, any browser and people who do not install an APK, and costs little to keep, since its handlers are the live link's and only the transport differs.
- **A passkey once every 15 minutes, or none** (decision 4). Every time was chosen, so a key stolen from the browser is not enough to approve. Claude Code's Trusted Devices is optional.
- **Trust from an account login**, as Claude Code's Remote Control has with claude.ai. Istaryo has no account; trust comes from pairing with the same code on both screens.
- **The relay serves the controller page.** A compromised relay could then deliver a script that steals the key; the independent viewer serves pinned releases instead.

## Consequences

- A phone without Istaryo reaches the person's agents after one pairing, with no account and no open port.
- The Android app is unaffected: it stays a paired device on the live link, under ADR 0252.
- A controller with `write` sends prompts without a passkey, and to a remote-ready session a prompt is the person's turn ([ADR 0514](0514-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
  An agent may then do whatever its client allows without asking.
- The passkey proves the person was present when it signed; it does not prove what the page showed them.
  The viewer's code stays trusted ([threat model](../threat-model.md#remote-control)).
- A non-extractable key in IndexedDB and a passkey are both bound to an origin, so the controller page needs one stable origin on the viewer's domain: `remote.<viewer suffix>` ([ADR 0518](0518-the-controller-page-is-served-on-the-viewers-remote-host-and-reaches-only-its-relays.md)).
  A browser that clears the site's data loses its key and is paired again.
- On iOS, notifications reach only a page added to the home screen.
- The scanning browser reaches the device on the relay by the hash of the QR's token, which the device announces until a browser takes it.
  The code is derived with the join's keys from an ECDH exchange that the token joins, so a relay that knows only the hash cannot sit between the two ([sync](../sync.md#remote-control-channel)).
- The passkey is registered once, on the join whose code the person confirmed and within 10 minutes of it, and never replaced: whoever holds a controller's key alone cannot swap in a passkey of their own, and a lost passkey means pairing again.
- The device cannot verify that registration was a real ceremony: with `none` attestation, a script on the confirmed page could write one with a key it holds.
  It trusts the page it paired for that one registration, as it trusts the viewer's code ([threat model](../threat-model.md#remote-control)).

## Invalidation conditions

- If a supported browser lets a page's script export a non-extractable key, a stolen page could copy the key away, and which actions need the passkey reopens.
- If WebAuthn with user verification does not work on the viewer's origin in a supported phone browser, how an Allow is confirmed reopens.
- If the independent viewer cannot be deployed, controllers wait for it: the relay does not serve their page instead.
- If the person wants approvals without a passkey every time, decision 4 reopens.

## Validation

The Task sessions that built it (T-d286x, T-ykma5, T-x8ysj, T-r5gts and T-2vxtz) ran these tests on Linux (WSL, Ubuntu 26.04).
Branch tests ran the Python suite on the self-hosted Linux runner; the classes that start the relay build it with Go and are skipped without it.

- `tests/test_remote_host.py`, over the relay built from the checkout on loopback without TLS, with the remote host as the dashboard server runs it and `tests/remote_client.py` doing what the page does, with a software passkey:
  - the first browser that proves the QR's token takes the pairing, a hello without the token leaves it waiting, and a second browser gets nothing (`test_pairing_over_the_relay_takes_the_code_and_the_token_works_once`, `test_a_hello_without_the_token_does_not_take_the_pairing`);
  - a pairing needs the code, ends after 10 minutes or when another starts, and is refused to a Dispatched session (`test_a_pairing_needs_the_code_and_its_token_opens_it_once`, `test_a_pairing_ends_after_ten_minutes_or_when_another_starts`, `test_only_the_person_pairs_never_a_dispatched_session`);
  - the device's store never holds the browser's private key, and on POSIX only its user can read it (the pairing test above, `test_the_store_is_private_to_this_user`);
  - only the join whose code was confirmed registers the passkey, once and within 10 minutes (`test_only_the_join_whose_code_was_confirmed_registers_the_passkey`, `test_a_passkey_is_registered_once_right_after_pairing`);
  - a controller sees and acts only on switched-on sessions in its workspaces and within its permissions, is never served `claim`, and is cut off at once when revoked (`test_a_controller_sees_and_acts_on_switched_on_sessions_in_its_workspaces_only`);
  - Allow reaches the real permission hook only with an assertion over that prompt and that decision with the user verified, and a signature count used before is refused (`test_allow_needs_the_passkey_and_reaches_the_real_hook_naming_the_controller`, `test_an_assertion_holds_only_for_its_prompt_decision_page_and_passkey`);
  - the answer, the message, the Task comment and the stop name the controller as "Alex phone (remote control)";
  - a revoked or expired controller pairs again with the same key, a usable one is refused, and Forget takes only revoked or expired ones (`test_a_revoked_or_expired_controller_pairs_again_with_the_same_key`, `test_forget_removes_only_unusable_controllers_including_push_and_passkey`);
  - `/api/remote`, reading a pairing's code included, answers only the person's dashboard (`test_only_the_persons_dashboard_pairs_or_reads_the_code`, `test_list_shows_both_deadlines_and_only_to_the_persons_dashboard`);
  - a start needs `start`, the device's nonce and the passkey (`test_a_controller_with_start_and_its_passkey_starts_a_session_in_a_project_or_a_new_idea`).
- `tests/test_remote_forwarding.py`, two devices over the relay built from the checkout: the first device checks the passkey of a forwarded Allow, the second acts only while it grants the first, and the action names "Alex phone (remote control) via device-a" (`test_a_controller_reaches_the_second_device_only_while_it_grants_the_first`).
- `tests/test_remote_start.py`: the passkey signs every field of a start, its nonce and both devices, and a nonce starts one session of its controller, in time (`test_the_passkey_signs_every_field_the_nonce_and_both_devices`, `test_a_nonce_starts_one_session_of_its_controller_in_time`).
- `tests/test_cli_rc.py`: `istaryo rc pair` shows the QR, takes the code and cancels after three wrong ones, and `controllers` and `revoke` list and end controllers (`test_pair_shows_the_qr_and_takes_the_code_the_browser_shows`, `test_a_code_wrong_three_times_cancels_the_pairing`, `test_controllers_lists_them_and_revoke_ends_one`).
- `tests/test_qr.py`: the pairing QR matches two independent encoders.
- `imprint/ui/tests/remote-controllers.spec.ts`, in Playwright against a stubbed `/api/remote`: **Devices → Controllers** lists, pairs with the QR and the code, edits, revokes and forgets.
- `viewer/remote/channel.test.mjs`: the page's key hashes, relay id, passkey challenges, join keys and code match `remote_crypto.py`.
- `viewer/remote/limits.test.mjs`: the page offers Allow only with a passkey, and Deny and answers to questions without one.
- `viewer/remote/browser.test.mjs`, in headless Chromium at 390 px with a virtual WebAuthn authenticator that verifies the user, against the relay built from the checkout behind a loopback TLS proxy and the device's real remote host:
  - the page pairs, both screens show the same code, and the passkey is registered for `remote.<suffix>`;
  - the private key in IndexedDB is not extractable: `exportKey` fails with `InvalidAccessError`;
  - Allow raises the passkey's signature count and the real hook allows, and a question is answered without the passkey;
  - messages, answers and Stop name the controller;
  - a start is signed with the passkey, and a linked device's session takes a message forwarded through the paired device;
  - a revoked controller is told so.

CI has not run these yet: its Windows and macOS matrix, and its Linux job for the Node, browser and dashboard tests, run once the Feature reaches dev.

Checked on a real tablet on 2026-12-20 in Task T-3f98w ([the tablet run](../evidence/2026-12-20-remote-control-tablet.md)): pairing by QR with the code matched on both screens, a passkey created in Chrome on Android and used to approve a permission request, and a revoke, through a local relay behind TLS.
Chrome refuses WebAuthn on a page with a certificate error, so that run trusted a local certificate authority limited to the test host.

Not yet run:
- Safari, and a deployed relay with a public certificate: the run over the public relay after release (Task T-7te98).
