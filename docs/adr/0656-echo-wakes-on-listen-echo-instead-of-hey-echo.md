---
title: ADR 0656 — Echo wakes on "Listen Echo" instead of "Hey Echo"
description: The wake phrase no longer begins as Google's and Apple's do; it has to open what is said, the desktop's listener keeps half a second before a burst of speech, and a few English sentences that sound like it still wake Echo.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: the phrase on the desktop app and in Ranyar, the Android app; measured with synthetic voices on the desktop's recognizer, and not yet on Ranyar's
- Amends:
  - [ADR 0137](0137-echo-wakes-on-hey-echo-from-a-hidden-desktop-listener.md) — the phrase, what the matcher accepts, and how much sound before a burst the listener keeps
  - [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) — the phrase, what the matcher accepts, and that "Echo" alone counted
- Related: [live voice](../live-voice.md), [Android](../android.md)

## Context

The owner asked for another phrase, because "Hey Echo" collides with Google's and Apple's assistants: they listen for "Hey Google" and "Hey Siri", often in the same room or on the same device (T-r10hc).

The desktop's "Hey Echo" is released, so people have it turned on.
Ranyar's has never been in a release.

ADR 0137 accepted seven other greetings and several spellings of Echo, because small recognizers wrote a short "hey" in many ways.
ADR 0647 also accepted "Echo" as the very first word, because a soft "Hey" was thought to be lost across a room.
Neither list says anything about another phrase, so both were measured again.

## Decision

- **The phrase is "Listen Echo" everywhere, and "Hey Echo" no longer wakes it.**
- **It has to open what is said:** "listen", then Echo or a spelling that sounds the same ("Ecco", "Eko").
  No other word stands for "listen", and Echo's plural does not count.
  "Listen Echo worker" does not count either: that is how the recognizer writes "Listen, a co-worker".
- **"Echo" alone does not count on Ranyar any more.**
- **On the desktop, the recognizer has to be sure:** a check whose mean log probability is under −0.7 does not wake Echo.
- **The desktop's listener keeps 0.5 s of sound before a burst instead of 0.24 s,** still within the 2 s it sends.
  "Listen" begins more softly than "Hey", and the energy gate opened only after it.
- **What people chose on the desktop stays:** `wake.json` and the `voice.wake.*` settings never held the phrase, so a listener that was on listens for the new one.
- **Ranyar's names change with the phrase:** its classes, its preference file, its notification channel and the page's command.

## Rejected alternatives

- **Both phrases for a while.** The collision would stay for as long as the old one worked.
- **No bias toward the phrase.** `tiny.en` then writes "This is an echo" for "Listen Echo": it heard 70 of 147 calls, and with the phrase as its bias 127.
- **Only "Echo" as the bias.** 84 of the same 147 calls.
- **A second look without the bias,** which vetoes when it is surer of other words.
  On the 59 and 59 above it lost 3 and turned away 19, no better than the floor, and every wake would wait for it.
- **A higher floor on the recognizer's confidence.** Of 59 calls and 59 sentences that had been taken for one, −0.7 lost 2 and turned away 20; −0.5 turned away 39 but lost 5.
- **"Listen" anywhere in the first four words,** as ADR 0137 allowed for "Hey".
  "You never listen. Echo that to the others." then woke it 58 of 96 times.
- **0.7 s of sound before a burst.** It heard as many quiet calls as 0.5 s.

## Consequences

- People who use "Hey Echo" on the desktop have to learn the new phrase; the release notes, the top bar, the tray and Echo's settings name it.
- More ordinary sentences sound like the new phrase than like the old one.
  "Listen, ego is not the problem" woke the desktop's listener in 77 of 104 clips, "Listen, I go there every Sunday" in 26 of 102 and "Listen, a co-worker called you" in 10 of 103.
- "Listen to the echo" and "Did you listen to Echo?" never woke it; "Listen to Echo and tell me …" did in 4 of 103 clips and "Listen, I got it" in 1 of 100.
- "Okay, listen Echo" does not wake it; the phrase comes first.
- This record's file and those of ADR 0137 and ADR 0647 keep the old phrase in their names, as links do.

## Invalidation conditions

- If Ranyar's recognizer writes "Echo" first for more than a few commands from across a room, then "Echo" alone counts there again.
- If either recognizer writes the phrase in another way often with real voices, then that spelling is added once it is shown to cost no false wake.
- If people report wakes from sentences that begin with "Listen, I …" or the like, then the floor on the recognizer's confidence is raised, or the phrase changes again.

## Validation

- **The desktop's way, end to end:** a port of the page's energy gate, then `imprint/wake.py` itself with Silero and `tiny.en`, on Linux.
  Synthetic speech in 26 voices (10 of Supertonic 3, 8 American and 8 British speakers of Piper), at a normal level and just above the gate's threshold, each in a quiet room and with white noise 10 dB below the voice:

  | | "Listen Echo", as shipped | "Hey Echo", as before |
  |---|---|---|
  | Voices | 26 | 25 |
  | Calls heard, normal level, quiet / noisy | 255 of 260 / 235 of 260 | 250 of 250 / 248 of 249 |
  | Calls heard, low level, quiet / noisy | 235 of 254 / 224 of 246 | 243 of 250 / 233 of 249 |
  | Thirty near misses that woke it | 145 of 3,097 | 25 of 2,904 |
  | Read speech | 1.19 hours, no false wake | 1.19 hours, no false wake |

  Most of the near misses were written to sound like the new phrase, so the two numbers are not a comparison of ordinary talk.
  The floor and the lead were chosen on part of these clips.
  The read speech is LibriSpeech's dev-clean; it was checked before the floor was added, which can only turn wakes away.
- **"Listen" is written as "listen":** in all 584 calls whose text held the phrase, so no other spelling was added.
- **0.5 s of lead:** on 11 voices at the low level it raised the calls heard from 70 to 87 of 95.
- **The old phrase, spoken to the new listener:** it woke in none of 104 clips.
- **"Echo" alone on Ranyar:** it never came first in 208 clips of both phrases through a simulated room and a port of Ranyar's gate, with `tiny.en` in place of Android's recognizer.
  Of these, 91 of 104 "Listen Echo" and 99 of 104 "Hey Echo" were heard.
- `tests/test_wake.py`, `ListenEchoTest`, the desktop app's node tests and Playwright cover the matchers, the floor, the lead and the names.
- **Not measured:** Ranyar's own recognizer with the new phrase, on any device; real voices and rooms; Windows and macOS.
