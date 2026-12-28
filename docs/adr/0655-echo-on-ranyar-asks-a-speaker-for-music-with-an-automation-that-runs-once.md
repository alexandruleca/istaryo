---
title: ADR 0655 — Echo on Ranyar asks a speaker for music with an automation that runs once
description: Google lets an app speak to a speaker's assistant only from an automation, so Ranyar makes one, runs it and deletes it. It builds the sentence itself, passes on nothing but music, and does so only in the unlocked app.
---

- Status: Amended
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) — Ranyar also registers speakers and Google's assistant on them
- Amended by: [ADR 0675](0675-echo-on-ranyar-asks-one-speaker-to-play-on-a-group-of-speakers.md) — a group of speakers plays through one of them
- Related: [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) (what needs no PIN), [ADR 0650](0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md) (Echo asks for what is missing), [ADR 0651](0651-echo-itself-refuses-an-order-that-nothing-in-istaryo-can-carry-out.md) (what Echo refuses), [ADR 0654](0654-echo-on-ranyar-sets-the-heating-of-a-google-home.md) (the heating), [threat model](../threat-model.md#a-satellite-device)

## Context

The owner asked Echo to play Christmas songs on the kitchen speaker.
Echo said that it did, and nothing played.

Google's Home APIs have no command that plays music for an app to call.
They have `AssistantFulfillment.okGoogle(query)`, which makes a speaker act as if the query had been said to it.
Google's documentation offers it for automations only, and its own example is a speaker that is asked to play music.
An automation with a manual starter can be run by the app that made it.

That query is a free sentence, and Google says that it can act on any device of the home.
A sentence passed on as it was heard could unlock a door, open a garage or send a message, although Ranyar itself never sees a lock.

## Decision

- **An automation for each request.**
  Ranyar makes one with a manual starter and the chosen speaker, runs it, and deletes it ten seconds later.
  It has a fixed name and description, and the next request deletes any that an earlier run of the app left behind.
  With no other starter, one that is left never runs by itself.
- **Ranyar builds the sentence.**
  It is one of four fixed ones (stop, pause, resume, next), or "play" and the words asked for.
  Only one class can make such a sentence, and Google's library is given nothing else.
- **A request to play is refused, not repaired,** when it is longer than 12 words or 80 letters, names something else in a home or an assistant, says "then" before more words, has more than four words after "and", has a word that starts an order after such a joint, or goes on with one after a full stop.
  Echo then says that it asked the speaker nothing.
  This also refuses some music, such as The Doors.
- **Only in the unlocked app.**
  After "Listen Echo" on a locked device a request for music waits for the PIN, as a question does.
  The lights and the heating need none because all that can happen to them is known.
  Here a sentence reaches an assistant that can do more than Ranyar can see, and the rules above are a list of words, which can miss one.
  A television in the room must not be able to try them.
- **The volume does not go through the assistant.**
  Ranyar sets the speaker's own level, in percent; "up" and "down" are ten.
- **One speaker plays.**
  With several and none named, or two in the room named, Echo asks which.
  Stop, pause, resume, next and the volume may go to all of a room or all of the home.
- **Echo says that it passed the request on and cannot see whether it plays,** never that music plays: Google reports only that it took the automation.
  When Google refuses it or does not answer in time, Echo says that it failed and that Google did not confirm it.

## Rejected alternatives

- **Pass on what was said.**
  It is the shortest way, and it hands everything a Google speaker can do to whoever is heard.
- **Cut off what follows the music and play the rest.**
  Nobody can tell where the music ends in every sentence, and a refusal is safe where a wrong cut is not.
- **`AssistantFulfillment.playMusic`,** which takes only what to play.
  It would be safer than a sentence.
  It is in the library, but not in Google's documentation, so it can change or be refused without notice.
- **Keep one automation per speaker and change its sentence.**
  The home's members would find it among their own automations for good.
- **Delete it at once.**
  Google does not say that a running automation survives that.
- **Cast from the app.**
  It needs a music service and an account of its own.

## Consequences

- Google gets the words of what to play, which it did not get for lights or heating.
- The home's members may see Ranyar's automation for a few seconds.
- What plays depends on the music service linked to that speaker.
- Until Google approves Ranyar for speakers as well, this works for accounts on the test list only.
- Televisions and other devices that are no speaker to Google Home are not found.

## Invalidation conditions

- If Google documents a command that only plays music, then Ranyar uses it instead of a sentence.
- If a real speaker does not play what an automation asks for, then music leaves the app again.

## Validation

- `MusicTest` holds the sentences: what is asked of which speaker, and the hostile ones, none of which may reach a speaker.
- `LightsTest` covers that nothing about music is done in the locked app, the answer to "Which speaker?" included.
- The app compiles, and these tests pass, with the library and without it.
- Not run yet: a real speaker, and so released untried. Whether it plays, and whether ten seconds are enough, is open.
