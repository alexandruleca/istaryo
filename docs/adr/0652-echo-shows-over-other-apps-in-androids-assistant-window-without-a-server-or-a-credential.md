---
title: ADR 0652 — Echo shows over other apps in Android's assistant window, without a server or a credential
description: Echo comes as a card, a stage or beside the app in use, which the person can still touch; its page comes out of the app package, and native code asks Chat only while the PIN counts.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar, on Android 13 and later
- Amends: [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) — on an unlocked screen Echo answers over the app in use, and the assistant's gesture no longer opens Talk
- Amended by:
  - [ADR 0659](0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md) — what the PIN opens outlives the window
  - [ADR 0668](0668-echos-window-goes-on-with-the-last-conversation-while-the-pin-counts.md) — so does the chat
- Related: [ADR 0650](0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md) (the conversation), [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) (when the PIN is asked), [ADR 0632](0632-ranyars-floating-button-is-an-overlay-that-only-opens-the-locked-app.md) (the floating button), [threat model](../threat-model.md#a-satellite-device)

## Context

Asked by its phrase or by the assistant's gesture, Echo either answered with a voice and no face, or opened Ranyar over what the person was doing.
The owner asked for Echo's face over the app in use, chose three layouts from a prototype, and wanted each person to pick one (T-8m2fa).
One of them, Beside, stands in the corner while the app stays in use.

Ranyar's own page is served by a local server that exists only behind the PIN, together with the credential that opens it.
A window that comes before the PIN can have neither.

## Decision

- **Echo shows in the window Android gives its assistant,** a `VoiceInteractionSession`.
  The app under it goes on running, and the window tells Android which parts of it show something: touches anywhere else reach the app.
- **Three layouts,** chosen in **Devices → Echo over other apps**: Card, Stage and Beside.
  Until the person chooses, a tablet uses Beside and a phone Card.
- **Its page comes out of the app package** at an address that no network has.
  Every file it asks for is answered from the package or refused, so it loads and sends nothing itself.
- **Native code listens, checks the PIN and asks.** It passes the page only the lines of an answer.
- **Without the PIN, Echo does what it does from across the room,** such as lights and timers, and nothing more.
  Any other question shows **Enter PIN**, and is asked again by itself after it.
  What the PIN opens ends when the window closes, as it does when the person leaves Ranyar.
- **The wake service still acts first.** It changes the light at once and hands the window what Echo did, to show and say.
  If the window has not come after three seconds, the service speaks as it did without one.
- **The window closes** when the person says goodbye, taps beside a card or a stage, goes back, or says nothing for ten seconds.
- **On a locked or dark screen nothing shows.** Echo speaks, and the gesture opens Ranyar at its PIN.

## Rejected alternatives

- **A see-through activity.** Android brings the app under it to the front at the first touch, so Echo would leave.
- **An overlay as the floating button's.** It needs one more permission, and Android does not treat it as the assistant.
- **Serving the page from the local server, without a credential.** Any app on the device could reach that server before the PIN.
- **Opening Ranyar for every question.** The person loses sight of what they asked about.
- **A window over the lock screen.** What Echo shows and says would be there for whoever picks up the device.

## Consequences

- The page of Ranyar and the page of this window share the conversation, the avatar and how an answer is read, but not how it is asked.
- The window has a chat of its own for as long as it shows, which is kept with the others.
- "Forgot PIN" and a first PIN need Ranyar itself, which then takes the question along.
- The avatar draws over other apps for as long as the window shows.

## Invalidation conditions

- If Android lets an assistant's window no longer pass touches on, then Beside becomes a floating overlay or goes.
- If the window takes so long to come that the fallback often speaks first, then it is kept ready while the device charges.

## Validation

- `EchoSessionTest` covers which files the page gets, its size, the usual layout, the lines of an answer and the chat of the next question; `ConversationTest` covers what was done already and a question asked again after the PIN.
- Playwright plays Ranyar's side in `satellite-echo.spec.ts`: each layout on a phone, a phone on its side and a tablet, the PIN, an interruption, the parts it covers, closing, and that the page asks no server.
- Not measured: how long the window takes to come, its memory and its power on a device.
