---
title: ADR 0698 — The person starts a session on a linked device from this one's dashboard
description: Live offers New session for each linked device that lets this one start sessions there; pressing Start is the confirmation, behind the dashboard's secret, and a start without an answer is asked about again under its key instead of started twice.
---

- Status: Accepted
- Date: 2026-12-29
- Amends:
  - [ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md) — what confirms a start from a device's own dashboard, and a `start` may carry a `key`
  - [ADR 0531](0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md) — a device's own dashboard starts sessions on another one too
- Related: [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) (the launch secret), [ADR 0669](0669-a-message-to-an-agent-whose-laptop-is-away-waits-on-the-phone-and-says-so-when-it-comes.md) (a message's key), [ADR 0681](0681-the-persons-dashboard-controls-a-paired-devices-dispatcher.md) (a paired device's Dispatcher from this dashboard), [Live](../agents/live.md), [sync](../sync.md#live-link-between-paired-devices)

## Context

A device that grants **Let `<device>` start sessions here** starts one for that device over the live link ([ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md)).
Only the phone app asked for one.
On a computer the person had to go to the other one, though Live already showed that device's agents and let the person drive them.

The record left open what confirms a start from a dashboard.
A controller signs each start with a passkey, and the phone asks for its PIN; a dashboard has neither.
It has the launch secret, which this device's API needs for everything only the person may do.

A start can take long: a WSL distribution may have to start first.
The link can drop in that time, and then nobody here knows whether the session runs there.

## Decision

The person decided on 2026-12-29 that the other device's switch and pressing **Start** are enough.
Nothing is asked on the other device, and no passkey is needed.

- **Where it is.** Live's section for a linked device has **New session** when that device grants the switch.
  When it does not, the section says so and which switch to turn on there; an offline device's line says to open Istaryo on it.
  Neither has a form.
- **What the form offers comes from that device:** its workspaces, projects, clients and modes, and where its ideas go.
  It is the phone's form (`imprint/ui/src/components/agents/start-form.tsx`), in the dashboard's look.
- **Only the person's page.** `GET /api/agents/remote/{fingerprint}/start-options` and `POST /api/agents/remote/{fingerprint}/start` both need the launch secret, and `remote_start.ask` refuses inside a Dispatched session.
- **The other device still decides.** It reads its grant at the request and again right before it makes anything, and starts the session in this device's name, as in ADR 0542.
- **A start has a key.** The page makes a new one for each press of **Start**.
  A device answers the same key again with the first answer and starts nothing, also while the first start still runs and after the grant was withdrawn.
  A refused start is not kept.
  A device that does this says `start_keys: true` in its hello.
- **Without an answer, the session may run.** This device waits 90 seconds, as for a controller's start.
  The page then says that the session may have started, locks the form and offers **Ask again**, which sends the same start under the same key.
  **Start another** is a separate choice, and the only one for a device of an earlier release.
  A lost connection to this device's own dashboard is told the same way.
- **The session opens here.** Live's panel looks for it until that device's report names it, and says after 30 seconds that it may have ended.

## Rejected alternatives

- **A question on the other device, or a passkey for each start.** The person chose against both: the other device's switch already says that this one may start sessions, and that is given only there.
- **Sending a start again by itself when no answer came.** A device of an earlier release would start a second session.
- **Calling a start without an answer failed.** It can be false, and the next press would then start the same work twice.

## Consequences

The person starts work on any of their computers from the one in front of them.
Any program that holds this dashboard's secret can do so too, as it can already prompt the other device's agents where that is allowed.

Keys are kept in memory for a day.
A restart of the other device's dashboard forgets them, and ends the sessions it hosted.
Closing or reloading the page forgets a start that got no answer; the person was told of it.

The live report says for each linked device whether a session may start there, why not, and whether it reads keys.
Ranyar sends no key yet, so it still calls a start without an answer "Not started".

## Invalidation conditions

- If a switch can say that each start must be confirmed on the device that runs it, then that device asks there and this record's confirmation holds only where the switch is off.
- If hosted sessions outlive the dashboard that started them, then the keys must outlive it too.
- If the Android app sends a key, then its start sheet can offer **Ask again** as well.

## Validation

On Linux (WSL, Ubuntu 26.04):

- `tests/test_live_link.py`, two devices over a local relay, each with its own dashboard server: refused before the switch and with only the answer switch; 403 without the launch secret; the options and a granted start, named after the asking device with remote control on; another workspace refused; the same key again answered with the same session; refused once withdrawn.
  With the link replaced: each reason a device cannot be asked, the 90-second wait, a refusal and a lost answer told apart, and a Dispatched session refused.
- `tests/test_remote_forwarding.py`: the same key sent twice at once, and after the switch went off, is one start; a refused one may be tried again.
- `imprint/ui/tests/live-start.spec.ts`, Chromium with the API's answers replaced: the form for a device that grants the switch, and none for one that does not, is offline or is a phone, both 1440 and 390 px wide; **Ask again**, **Start another**, a refusal, a start whose form was closed, and a session its device never reports.
  `satellite-start.spec.ts` still passes over the shared form.
- Two servers with data folders of their own, linked through a local relay and driven in Chromium, the session itself played by a stand-in: refused, then allowed, started and opened.
  With the other device suspended, the page was told after 34 seconds, when the link closed; **Ask again** once it was back started that session once.
  With an answer dropped on its way to the page, **Ask again** opened the session that had started.

Not checked: a start between two real computers, on Windows or macOS, with a real client, or on a device of an earlier release.
