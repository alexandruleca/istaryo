---
title: ADR 0675 — Echo on Ranyar asks one speaker to play on a group of speakers
description: A speaker group has no assistant of its own in Google's library, so Ranyar asks one speaker's assistant to play on the group, by its name.
---

- Status: Accepted
- Date: 2026-12-28
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0655](0655-echo-on-ranyar-asks-a-speaker-for-music-with-an-automation-that-runs-once.md) — the sentence for a speaker may end in the name of a group
- Related: [threat model](../threat-model.md#a-satellite-device)

## Context

ADR 0655 lets one speaker play, as two that are asked alone would play out of step.
Google Home has groups of speakers for that, and a person asked whether Echo can use theirs (T-cb5yr).

Google's library has a type of its own for such a group.
By its description a group tells its volume and what plays, but takes no words for an assistant.
In a real home with seven speakers the library listed no group at all.
The assistant on any speaker of the home, though, knows the groups by name.

## Decision

- **Ranyar registers speaker groups and stereo pairs,** and finds them by name, as "Home speakers".
- **Music for a group goes to one speaker,** with the group's name at the end: "play christmas songs on home speakers".
  It is the first speaker that Google does not call offline.
  Echo says what it passed on and to which speaker.
- **A group that Google did not share is asked for by the words alone,** if they end in "speakers" and name no speaker or room: "on the downstairs speakers".
  "On all speakers" and "on the speakers" name none, so Echo still asks which.
- **The name is held to the rules of the sentence.**
  At most five words, none of which names something else in a home or begins an order, or the speaker is asked nothing.
- **The volume of a group is set on the group itself.**

## Rejected alternatives

- **Ask each speaker of the group.**
  They would play out of step, which a group is there to prevent.
- **Send the command to the group.**
  The library lists no such ability for it.

## Consequences

- The sentence for a speaker now holds words that name a place, from the person or from their Google home.
- When the assistant knows no group of that name, it says so aloud on the speaker that was asked.
- As long as Google lists no groups, one whose name does not end in "speakers" is not found.

## Invalidation conditions

- Google lets an automation ask a group directly.
- A real speaker does not follow a request that names a group.

## Validation

- `MusicTest` covers a shared group, one that Google did not share, and names that are refused.
- Not run yet: a real group.
