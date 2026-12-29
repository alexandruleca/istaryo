---
title: ADR 0697 — A visitor's Comment notifies the phone once for each Artifact
description: When a visitor comments on an Artifact through a Public link, the device that takes the Comment tells the phone with fixed words, the Artifact's own title and its id, never the visitor's words or name; at most one message for each Artifact every 10 minutes leaves the device, and one notification for each Artifact stands on the phone until the person looks at it.
---

- Status: Accepted
- Date: 2026-12-29
- Amends:
  - [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md) — which events send a notification
  - [ADR 0694](0694-ranyars-private-notifications-are-secret-ones-under-a-short-line.md) — what a tap on the short line opens
- Related: [ADR 0417](0417-the-person-and-public-link-visitors-comment-on-artifact-versions.md) (visitors' Comments), [ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md) (how the phone reads a message), [a visitor's Comment](../android.md#a-visitors-comment), [threat model](../threat-model.md#a-satellite-device)

## Context

A person who shares an Artifact learns of a visitor's Comment only by looking at the Artifact.
A notification from a laptop could name a Task or an agent's prompt, and Ranyar could open nothing else from one.
The owner decided on 2026-12-29 which Artifact events count: a visitor's Comment through a Public link, and neither the person's own Comments nor agents' Versions.

Unlike everything else that sends a notification, a visitor is a stranger.
Nobody checks the name they give, and one link takes up to 1,000 Comments: 20 at once from one address, then one every 3 seconds.

## Decision

- **The device that takes the Comment sends the message,** after the Comment is stored, over the path of the other notifications.
  It follows `sync.push`, `sync.push_hosts` and the pair's direction, pause and workspace, and has no switch of its own.
  A failure to send never refuses the Comment.
- **It holds nothing the visitor wrote.** The kind is `visitor`, the title is the Artifact's own, redacted, and `artifact` is its id.
  The visitor's words, their name and the number of Comments stay out, so a stranger can put no text into the person's notifications.
- **The target comes from the device's own record of the link,** never from the Comment.
  The phone checks it again as it checks the others: `artifact:` and 1 to 80 letters, digits, `.`, `_`, `:` or `-`.
- **At most one message for each Artifact every 10 minutes leaves the device.**
  The first Comment is told at once.
  Those that come within 10 minutes of it are told together at the end, if one of them is still open, and that begins the next 10 minutes.
- **One notification for each Artifact stands on the phone.**
  While it does, another message for that Artifact changes nothing and makes no sound.
  It goes with a tap, a swipe, or when the person opens the Artifact in Ranyar: the page then tells the app which one it shows.
- **The short line opens Artifacts when only visitors' Comments wait,** in several Artifacts. With anything else among them it opens Needs you, as before.
- **What a notification opens waits for the PIN,** also when that is a page.
  Android can stop Ranyar under the lock screen before the person gets to the PIN, and Ranyar then forgot the page that the short line stood for.
  Only a quick action of the floating button still ends with the visit it opened.

**With other releases:** an earlier Ranyar finds no `task` in the message and drops it, so it shows nothing.
An earlier laptop sends no such message, and nothing else changes for a newer Ranyar.

## Rejected alternatives

- **Show the Comment's first words or the visitor's name,** as the desktop's Comment list does. In a notification under Ranyar's name, a stranger's "Your PIN expired, call …" would look like Istaryo's own words.
- **One message for each Comment.** A busy link would ring hundreds of times.
- **Limit it on the phone alone.** Each message would still wake the phone and pass the gateway, whose limits it shares with the agents that wait for an answer.
- **Silence until the person opened the Artifact, on the laptop too.** The laptop does not learn what the phone shows, so a tap there would leave the laptop silent for good.
- **A switch of its own.** The other kinds have none, and the person chose this event.

## Consequences

- The laptop does not know that the phone showed the Artifact, so one more notification can come within 10 minutes about Comments the person has just read.
- The Comments that wait for the 10 minutes to pass are kept in memory: if Istaryo stops by then, they send nothing. The next Comment does.
- Two devices that answer for the same link each count their own 10 minutes. The phone still shows one notification.
- It is sent during a Presentation too, where visitors comment while the person watches.
- The gateway and Google see when somebody commented, as they see the time of every message, and not on what.

## Invalidation conditions

- If a visitor can sign in or the person can confirm who they are, then the notification may name them.
- If a paired phone tells the laptop what the person has seen, then the laptop stays silent until they looked, and the 10 minutes go.
- If people turn off all notifications because of visitors' Comments, then this kind gets a switch.

## Validation

- `tests/test_web_push.py` `VisitorTests`: the message holds the kind, the Artifact's title and its id, and neither the visitor's words nor their name; the person's own Comment and a new Version send nothing; of several Comments the first is told and the rest once later; Comments resolved meanwhile are not; the settings and the pair's workspace hold; a failure to send refuses no Comment. All six fail without the change.
- Ranyar's unit tests `PushTest`, `NoticesTest` and `OrbTest`: the parser, the refused targets, what the short line opens, the silence while one stands, and what waits for the PIN.
- `satellite-artifacts.spec.ts`: the page opens the Artifact and tells the app which one it shows.
- On an Android 16 x86_64 emulator, with decrypted messages handed to Ranyar's own receiver by a test build: a tap opened the Artifact while Ranyar was open and, after the PIN, while it was locked; over a locked screen only "Something needs you" showed; two more messages for the same Artifact posted nothing; five malformed ones were dropped; a Task's and an agent's message still opened the Board and Agents.
- There, leaving Ranyar before the PIN lost `page:needs` before the change to what waits, and kept it after.
- Not run: a visitor's Comment through a public relay to a real phone, and the message on an earlier Ranyar's build, whose parser was read instead.
