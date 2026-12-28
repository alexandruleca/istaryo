---
title: ADR 0673 — Echo on Ranyar tells how locks and alarm systems are, and may secure but never open them
description: In the unlocked app Echo says whether a door is locked or closed and whether the alarm is on, and it may lock, close and turn the alarm on. The code has no way to unlock, open or turn it off.
---

- Status: Accepted
- Date: 2026-12-28
- Scope: the Android app, Istaryo Ranyar
- Amends:
  - [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) — Ranyar registers locks, doors and alarm systems too
  - [ADR 0671](0671-echo-on-ranyar-works-the-other-devices-of-a-google-home-but-nothing-that-opens-a-way-in.md) — these are no longer left out; cameras, doorbells and valves still are
- Related: [ADR 0651](0651-echo-itself-refuses-an-order-that-nothing-in-istaryo-can-carry-out.md) (what Echo refuses), [ADR 0659](0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md) (how long the PIN counts), [threat model](../threat-model.md#a-satellite-device)

## Context

ADR 0671 left locks, garage doors, gates and alarm systems unregistered until the owner decides what Echo may do with them.
The owner chose "tell and close" (T-96tca): in the unlocked app Echo says how they are, and it may lock, close and turn the alarm on, but never the other way.

Three things make this harder than a fan:

- The microphone hears a visitor and a television too, and speech recognition mishears words.
- To know that a door is unlocked is worth something to the wrong person.
- Many a garage opener has one button.
  Told to close while it is closed, it may open.

## Decision

- **Securing is all that the code can say.**
  The commands for these devices are an enum of three: lock, close and arm.
  Only one function sends them to Google, and it has no call that unlocks, opens, stops, moves to a percentage or turns an alarm system off.
  A test reads that file, knows every call this function needs, and fails when any other appears.
- **Telling and securing both need the PIN to count,** in the unlocked app or in Echo's half hour.
  Without it Echo asks for the PIN, and says neither how a door is, nor that there is one, nor that it would refuse.
- **An order to open gets a refusal** that names the key, the keypad or the Google Home app.
  It is given without a look at the home.
- **Every word has to be accounted for** before something is sent.
  A second order, a condition, a time, an exception or a "not" in the sentence means that nothing is done.
- **A door is only told to close when it says that it is open.**
  One that is closed, moves, reports a problem or does not tell how it is stays as it is.
  A door that is open is not locked.
- **An alarm system that is on keeps its mode,** as another mode may guard less.
  With several modes and none named, Echo asks which.
- **A name that fits badly changes nothing.**
  "The front door" is a lock or a door of that name, never the front gate, and a garage door only where its own name has the word door.
  When Echo asks which one, "all of them" are those it named.
- **An offline device is said to be offline.**
  Google keeps what it told last, which may be long past, so Echo neither repeats that nor sends it a command.
- **A device whose parts disagree is not said to be closed or locked.**
  One may name itself both a lock and a door, and tell something as each.
  Trouble and movement are told whichever part reports them.
- **A question about the doors includes those with only a contact sensor,** unless its name says that it is on a window.
  Asked whether the house is locked, Echo also names a door that such a sensor finds open.
- **"The alarm" may be the clock's.**
  It means the alarm system only when the home has one and no other word is left over, so "set the alarm for seven" goes where it went before.
- **What Echo says comes from the device.**
  Google's commands for these return nothing, so Echo waits up to six seconds for a lock to say that it is locked and for an alarm system to say that it is on.
  Otherwise it says that the device took the command but does not confirm it.
  A closing door takes longer, so Echo says to ask again.
- **A device that calls itself both a garage door and a plug or a blind is a garage door.**
  The same goes for one that calls itself a light, whose switch would press the opener's button without a PIN.
  A blind or a plug that only has such a name or stands in a garage is still left alone, for closing too: nobody knows which way its maker wired it.
  A light that is only a switch and has a garage door, a gate, an opener or a lock in its name is left alone too, unless the person names it and calls it a light.
- **States are not kept.**
  The card in Settings shows names and rooms, and the app's log only counts of each kind.

## What Google's library offers

Read from version 1.12 of the library and Google's list of supported devices:

| Device | Tells | Takes |
| --- | --- | --- |
| Door lock | locked, not fully locked, unlocked or unlatched; some also whether the door is open | lock |
| Door | what its maker passes on: locked, open | lock, close |
| Garage door, gate | Google's list has only a lock for them, though its text speaks of opening and closing | lock; close, when the device offers it |
| Alarm system | on, off, turning on, about to sound, sounding, and its mode | turn on, with a mode |
| Matter closure | open, closed, moving or in trouble; in the library, but not on Google's list | close |

Ranyar asks each of them for all of these and tells what it gets.

## Rejected alternatives

- **Unlock after a spoken PIN.**
  Whoever stands nearby hears it, and so does the recognizer's maker.
- **Tell without the PIN and only secure with it.**
  An answer such as "the back door is not locked" is what a stranger wants.
- **One type of command for all devices, with a rule that filters the dangerous ones.**
  A mistake in the rule would then open a door.
- **Close a garage door that does not tell how it is.**
  With an opener that has one button that is a coin toss.

## Consequences

- Who connected a home before has to tap **Change what Ranyar may use** once and, as Google asks for these one by one, choose each lock.
- A garage door whose maker tells Google nothing about its position can neither be told nor closed; Echo says so.
- A lock that wants its own PIN from afar cannot be locked by Echo, as Ranyar never asks for that PIN.
- Echo's window shows its last answer while the PIN counts, also one about a door.
- Echo speaks only of the doors that the person shared, and names each, so what it leaves out can be heard.
- The names that hold a switch back are English words.
  An opener shared as a light called "Front door", or named in another language, is a light to Echo and needs no PIN.
- Until Google approves Ranyar for these kinds as well, this works for accounts on the test list only.

## Invalidation conditions

- The owner wants Echo to open something, which needs a proof that a voice in the room cannot give.
- Google documents a position and a close command for garage doors and gates, or a command that answers whether it worked.

## Validation

- `GuardsTest` holds what each kind tells and takes, the refusals, the clock's alarm and the honest endings.
  It joins 43 opening and 11 harmless verbs with 17 names and 22 endings, in homes where every device takes everything: only a plain order to lock, close or arm sends anything, and never to a door that is closed.
- `GuardsTest` also covers a gate named like a door, the answer "all of them", offline devices and parts that disagree.
- `GuardsTest` reads the code that touches Google for any other command, and checks that it would find a switch or a blind there.
- `LightsTest` covers that nothing is told, done or refused without the PIN, that contact sensors are counted among the doors, that a switch named like an opener is no light, and that the card shows no state.
- The app compiles, and these tests pass, with the library and without it.
- Not run yet: any of these devices for real.
