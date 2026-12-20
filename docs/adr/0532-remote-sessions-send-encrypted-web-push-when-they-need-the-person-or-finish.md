---
title: ADR 0532 — Remote sessions send encrypted Web Push when they need the person or finish
description: For sessions with remote control on, the device sends "needs you" and "finished" events to its controllers' browser push endpoints as Web Push encrypted with RFC 8291 and signed with VAPID keys of the device's own, through the sender shared with Task T-qb5tt; push services see the endpoint, timing, size and urgency of each message, never its content.
---

- Status: Accepted
- Date: 2026-12-19
- Related: [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md) (the switch), [ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md) (controllers and their records), [ADR 0246](0246-live-tells-which-agents-need-the-persons-answer-by-three-rules.md) (when a session needs the person), [ADR 0241](0241-a-needs-you-list-shows-what-waits-for-the-person.md) (Needs you), [threat model](../threat-model.md#remote-control), Feature T-cm4yh, Feature T-qyb18, Task T-qb5tt, Artifact A-h26zc

## Context

A controller is a web page ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
While it is closed it learns nothing, so an agent waiting for an Allow waits until the person happens to look.
A-h26zc lists push when the agent needs the person or finishes among what Istaryo copies from Claude Code's remote control.

A browser's Push API gives each subscription an endpoint at the browser's own push service (FCM for Chrome, APNs for Safari, Mozilla's service for Firefox) and the keys a sender encrypts for.
RFC 8291 encrypts a message's content for those keys, and VAPID signs the request with the sender's own key pair.
On iOS, web push reaches only a web app added to the home screen.

The Android Feature (T-qyb18) already chose encrypted Web Push (RFC 8291) for the phone app's "needs you" notifications.
Its Task T-qb5tt built the sender, `imprint/web_push.py`, with RFC 8291 `aes128gcm` content encryption and VAPID ES256 signatures, on the Android Feature's branch.
The app receives through an FCM gateway on the relay; a browser has a push service of its own and needs no gateway.

The person decided on 2026-12-19 (decision 6) that push sends both "needs you" and "finished", as encrypted Web Push sharing T-qb5tt's sender.

## Decision

**Two events, for remote sessions only.**
- **Needs you:** a session with remote control on ([ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md)) waits for the person, with a permission prompt or a question.
- **Finished:** such a session's agent finishes its turn and Live shows it waiting for the person.
  A turn ending in a question counts as Needs you.
- Each controller opts in to the two events independently.
  While the person types in a session on a controller, the page sends a `typing` pulse at most every two seconds; for eight seconds after each pulse neither event for that session goes to any controller, and an event in that time is dropped, not delayed.
- A session with remote control off sends neither.

**Who receives.**
A controller receives an event when it allowed notifications, holds `see`, and the session is in its scope ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
Its device keeps the push subscription only in the controller's local record. It drops it on revocation, on expiry, when the controller turns both events off, when the browser pairs again, and when the push service answers 404 or 410.

**The device sends directly.**
- The device posts a Web Push request to the subscription's endpoint, signed with VAPID (ES256) keys it holds, one pair per device.
- The content is encrypted with RFC 8291 (`aes128gcm`) for the subscription's keys.
- No gateway carries it: the browser's own push service delivers it.
- The content holds the stable remote session id, event kind and a short title built from a fixed client label and event wording.
  No name, command, transcript or prompt text goes into the title.
- A device sends only for its own sessions, to the controllers paired with it. A `push` or `typing` request that names a linked device is handled by the controller's own device and never forwarded, so a session reached through forwarding ([ADR 0535](0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md)) sends no notification.
- It takes a browser subscription only for an HTTPS endpoint of FCM (`fcm.googleapis.com`), Mozilla (`updates.push.services.mozilla.com`), Apple (`*.push.apple.com`) or Windows (`*.notify.windows.com`), and follows no redirect, so a controller cannot point the device's requests anywhere else.
- Each request has urgency `high` and a TTL of 300 seconds.

**One sender.**
Remote control uses the sender Task T-qb5tt built (`imprint/web_push.py`), copied unchanged from the Android Feature's branch at `3f4ba114`, with its one VAPID key per device (`vapid.pem` in the data folder).
It adds a browser mode to `web_push.subscription` that takes only the push services' own hosts, the controllers' subscriptions in their records, and `imprint/remote_push.py`, which watches Live for the two events and calls the sender.

**What push services observe.**
A push service sees the endpoint, when each message is sent, its size and its urgency, never its content.
It also sees the sending device's address, its VAPID public key, which ties together the messages one device sends, and the VAPID subject `https://istaryo.com`, the same for every device.

## Rejected alternatives

A-h26zc weighed these across its versions:

- **A wake-up without content, or no notifications** (question 6 of the first version). Encrypted content was recommended, since the push service sees only when the phone rings, not what it says; the Android Feature's choice of encrypted Web Push settled the form in the third version.
- **"Needs you" only** (decision 6). "Finished" is sent too, but only for sessions with remote control on.
- **A sender of remote control's own** (`imprint/remote_push.py` in the plan's first version). The third version shares T-qb5tt's sender, so one RFC 8291 implementation serves the phone app and the controllers. The `imprint/remote_push.py` that was built only watches Live and picks recipients; it sends through `web_push.send`.

## Consequences

- A closed controller learns within seconds that an agent needs the person, or has finished.
- Push services learn when and how often the person's remote sessions need them or finish, and how large each message is.
- On iOS the person adds the controller to the home screen to get notifications.
- The browser uses a separate service worker registration per paired device so each subscription can use its device's VAPID key.

## Invalidation conditions

- If a supported browser stops delivering encrypted Web Push content, notifications carry no content and the controller fetches the details once opened.
- If the Android Feature drops T-qb5tt's sender, remote control builds the sender itself.
- If the person wants notifications for sessions with remote control off, decision 6 reopens.

## Validation

The Task session that built it (T-ntay2) ran these tests on Linux (WSL, Ubuntu 26.04).
Branch tests ran the Python suite on the self-hosted Linux runner.

- `tests/test_remote_push.py`, with each request captured at the HTTP transport and decrypted by an RFC 8291 receiver written in the test, apart from the sender:
  - only new Needs you and Finished events of switched-on sessions in the controller's workspaces are sent, as `aes128gcm` signed with the device's VAPID key, holding only the session id, the kind and a fixed title (`test_device_sends_only_new_in_scope_events_encrypted_for_the_browser`);
  - each controller's choices hold on their own, and the switch, the scope, `see` and revocation are checked again right before sending (`test_independent_choices_and_the_last_check_before_sending`);
  - a typing pulse silences only that session, notices already queued included (`test_typing_suppresses_only_that_session_including_queued_notices`);
  - without a subscriber Live is not read, and old or superseded turns are not sent (`test_no_live_scan_without_opt_in_and_no_replay_of_old_or_superseded_turns`);
  - only the controller sets its subscription, over its join; the subscription stays out of replies, the sync export and the dashboard API, and revocation drops it (`test_only_the_controller_sets_push_and_revocation_drops_it`);
  - a malformed subscription is refused, and expiry or a 410 from the push service drops a stored one (`test_subscription_validation_expiry_and_gone_endpoint`);
  - only HTTPS endpoints of the FCM, Mozilla, Apple and Windows push services are taken (`test_browser_accepts_only_the_push_services_over_https`);
  - `push` and `typing` that name a linked device stay on the controller's device (`test_push_and_typing_naming_another_device_stay_on_this_one`);
  - a failed send logs neither the endpoint nor the keys (`test_worker_does_not_log_a_failing_services_url_or_keys`).
- `viewer/remote/browser.test.mjs`, test "browser push uses this pairing, shows the decrypted notice and opens the prompt or conversation", in headless Chromium with the page from the release and the device's real remote host:
  - the page subscribes with the device's VAPID key and `userVisibleOnly`, in a service worker registration of its own for that device;
  - a tap opens the prompt on the open page, opens it again without a false error after the relay connection was cut, and opens the conversation on a fresh page;
  - notifications denied in the browser turn the choices off.
- That browser test stands in for the push path: `PushManager.subscribe` is replaced, the device's sender is replaced by a capture, and the worker gets a synthetic push event with the clear content and a captured `showNotification`.
  It exercises no push service, no decryption by the browser and no real notification.

CI has not run these yet: its Windows and macOS matrix, and its Linux job for the browser test, run once the Feature reaches dev.

Delivery through a real push service to Chrome on Android, for a request that needs the person and for a finished turn, was checked on 2026-12-20 in Task T-3f98w ([the tablet run](../evidence/2026-12-20-remote-control-tablet.md)).
A device's Do Not Disturb can hide the notification entirely.

Not yet run:
- An iOS web app on the home screen, and delivery over the public relay after release (Task T-7te98).
