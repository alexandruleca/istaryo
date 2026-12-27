---
title: ADR 0632 — Ranyar's floating button is an overlay that only opens the locked app
description: An opt-in button over other apps carries the desktop orb's four actions; it shows no content, opens Ranyar behind its PIN with a key only the app's process knows, and runs as a special-use foreground service.
---

- Status: Accepted
- Date: 2026-12-26
- Scope: the Android app, Istaryo Ranyar
- Related: [ADR 0135](0135-the-floating-launcher-is-a-handle-with-its-actions-around-it.md) and [ADR 0232](0232-agents-get-their-own-desktop-window-and-a-fourth-orb-action.md) (the desktop's orb and its four actions), [ADR 0174](0174-the-floating-orb-is-off-unless-the-user-turns-it-on.md) (off by default), [ADR 0523](0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md) (recordings), [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) (the PIN), [threat model](../threat-model.md#a-satellite-device)

## Context

The owner asked for a floating button in Ranyar like the desktop app's, with quick actions (T-00be6).

On Android such a button lies over other apps, so it needs the "Display over other apps" permission, which only the person gives, in Android's settings.
Three of Android's rules shape it:

- Android freezes and later ends an app that has nothing on screen and no foreground service.
- A microphone foreground service cannot start from the background, even for an app that may display over others.
- Any app can start Ranyar's main activity, which the launcher needs.

Ranyar asks for its PIN each time the person comes to it (ADR 0623), and what it shows stays off the lock screen.

## Decision

- **Off until the person turns it on**, in **Devices → Floating button**, which leads to Android's permission.
- **It carries the desktop ring's four actions:** open Ranyar, Echo, a recording and the agents.
  It shows only while nothing of Ranyar is on screen.
- **It only opens the locked app.**
  Each action goes to its page after the PIN.
  The button itself shows a count and whether a meeting is recorded, never a title or a name.
  Stopping a recording is the one action it does itself, as the recording's notification does.
- **An action travels with a key made anew in each run of the app.**
  Another app can start Ranyar, but not have Echo listen after the PIN.
  An action that the PIN did not follow ends when the person leaves.
- **A recording starts on the Recordings page,** where the person confirms that the room knows.
- **It runs as a foreground service of the type `specialUse`,** started as the person turns it on, when Ranyar opens, and after a restart or an update.
  The service starts before the permission is there, so it hears the person give it.
- **The count is of Ranyar's notifications that something needs the person and that came since they last had it open.**
  It asks no laptop.

## Rejected alternatives

- **Android's Bubbles:** they belong to a conversation's notification, so there is no button until something arrives, and they open an activity rather than a ring of actions.
- **A Quick Settings tile or a home screen widget:** neither is over the app in use, which is what was asked for.
- **An overlay without a foreground service that listens for the permission:** tried first on Android 16. The app was frozen while the person was in the settings, never heard that they allowed it, and no button came.
- **Ask the laptops for the count every 30 seconds, as the desktop does:** it would keep the radio awake all day for a number that push already brings.
- **Start a recording from the button:** Android refuses the microphone there, and the consent question would be skipped.
- **Let the button rest anywhere, as on the desktop:** on a phone it would lie over the text and the keyboard of the app in use, so it slides to the nearer edge.

## Consequences

- While it is on, Ranyar's process stays in memory and Android shows a silent notification, from which the person can turn the button off.
- Someone who holds the unlocked device sees the count and can stop a recording, as from the notification shade.
- A request answered on another device stays in the count until Ranyar is opened or its notification is swiped away.
- Google Play reviews `specialUse` services and this permission. The app is not there today.
- Some screens, such as Android's own settings and permission dialogs, hide every overlay while they show.

## Invalidation conditions

- If Android lets an app keep a small overlay without a foreground service, then drop the service and its notification.
- If the app goes to Google Play and its review refuses the type or the permission, then the button stays out of that build.
- If notifications are taken back when a request is answered elsewhere, then the count follows by itself and its note here ends.

## Validation

- `OrbTest` covers the key, when an action ends, where the button rests and the ring's places on an upright and a turned screen.
- Playwright covers the switch in Devices, each action's page, and that Echo listens once and only for Talk.
- On an Android 16 emulator (2026-12-26):
  - The switch led to Android's list, and the button came once Ranyar was allowed there, also after 15 seconds in the settings.
  - It rested at both edges, kept its place through a turn and back, and returned after an app update and after a restart.
  - It was not on the lock screen or over Ranyar.
  - Each action opened its page after the PIN. A start with a wrong key opened plain Ranyar, and nothing listened.
  - During a recording it had its red rim, Echo read Open Ask and did not listen, and Stop ended the recording without opening Ranyar.
  - Three notifications counted as 3, swiping them away cleared the count, and opening Ranyar did too while they stayed.
  - **Turn off** in its notification took it away, and so did taking back the permission.
- Not run: a physical phone or tablet, and Android 11 to 15, where Back reaches the ring in another way below Android 13.
