---
title: ADR 0657 — Echo hears when the person is done
description: In hands-free, Silero in the local service says until when somebody spoke, and Smart Turn, an optional download, says whether they are done, so noise no longer holds a question open and a pause in a thought ends fewer of them.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: hands-free in Echo's page and floating window on Windows, macOS and Linux; measured on recordings (see Validation); real microphones, rooms and speakers are unvalidated
- Amends: [ADR 0043](0043-live-voice-and-echo-companion.md) — the silence that ends a hands-free question is heard by a trained detector while it answers, and loudness alone ends it otherwise
- Related: [ADR 0137](0137-echo-wakes-on-hey-echo-from-a-hidden-desktop-listener.md) (Silero in the wake listener), [ADR 0145](0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md) (which sounds are questions, and speaking over Echo), [ADR 0472](0472-choosing-eek-whisper-in-settings-downloads-it.md) (turning a choice on downloads its model), [live voice](../live-voice.md)

## Context

In hands-free, the page decided by loudness alone when a question starts and ends (`VoiceGate` in `voice-client.ts`): about 100 ms of loud sound open it and 600 ms of quiet end it.
So noise opened questions, music and a busy room kept them open, and a pause in the middle of a thought ended them (T-6yfdy).
ADR 0043 deferred a trained detector until testing asked for one.

Four detectors were measured on the same recordings: LibriSpeech and FLEURS in English, FLEURS in Romanian, and callers from MInDS-14, all CC BY 4.0 and all real voices.
Each was played alone, and with a fan, a keyboard, music, a café or other people talking, at 20, 10 and 5 dB above the noise, through the noise suppression and gain control that browsers use.
For turn ends, whole sentences were compared with the same sentences with a pause of 0.5 to 2 s put in at a word boundary.
Speakers were split into a set to choose the values on and another to report on; every figure here is from the second, unless it says otherwise.

## Decision

**Loudness still opens a question, and Silero ends it.**
From the opening on, the page sends the sound to the local service every 80 ms, and the service answers with how long it has been quiet, how much quiet ends the question, and whether anybody spoke at all.
Silero v6 runs there, from inside faster-whisper, which every install already has.
600 ms of quiet end the question, as today, and a sound with less than 96 ms of speech in it is not sent on.
Silero goes on from one question to the next with the state it had, because started anew it took music for speech eight times as often.

**Smart Turn may set the wait, when the person turns it on.**
With `voice.wait_when_unfinished`, Smart Turn v3.2 hears the last eight seconds of the question after 160 ms of quiet, once per pause.
A probability of being done of at least 0.9 ends the question after 400 ms of quiet, at least 0.5 after 1 s, and anything lower after 2 s.
It is off by default, since it also makes some finished questions wait.

**The page has the last word.**
An answer about sound older than half a second is not used, and without answers the 600 ms of the page decide as before.
While Echo speaks, a question never ends later than by loudness alone, so interrupting it stays as it was.

## Rejected alternatives

What each detector does with 600 ms of quiet, from its probabilities on the report set; the wait is from the last word, median and 95th percentile:

| Detector | English over noise | Romanian over noise | Questions per hour of a fan | of a keyboard | of bumps | of music |
|---|---|---|---|---|---|---|
| Loudness, as before | 0.58 s, 4 s or more | 0.35 s, 3.98 s | 142 | 53 | 374 | 245 |
| **Silero v6 (in faster-whisper)** | 0.56 s, 1.26 s | 0.34 s, 0.70 s | 5 | 2 | 38 | 74 |
| Silero 6.3 | 0.55 s, 1.53 s | 0.33 s, 1.27 s | 7 | 0 | 77 | 257 |
| Silero 5.1.2 | 0.56 s, 1.23 s | 0.34 s, 0.81 s | 2 | 0 | 38 | 223 |
| TEN VAD | 0.58 s, 4 s or more | 0.35 s, 3.22 s | 199 | 77 | 394 | 449 |

- **TEN VAD.** It was hardly better than loudness here, and its licence adds conditions to Apache 2.0: no deployment that competes with its maker's products or lets others build on it, which an open project cannot promise.
- **A newer Silero.** It would be a download and was not better.
- **Smart Turn's small file.** Its 9 MB of whole-number weights save 23 MB of download and about 20 ms at each pause, but cut 55 % of English and 73 % of Romanian questions with a pause in a quiet room, against 42 % and 47 % with the full file.
- **Smart Turn for everyone.** It makes about one finished question in four wait more than 0.8 s, so the person chooses.
- **The models in the page.** onnxruntime-web and both models would have to ship with the app, and the page would need its own mel features; the service has the runtime and Silero already.

## Consequences

As built, on the report set:

| Case | Loudness, as before | Silero | With Smart Turn |
|---|---|---|---|
| English, wait after a whole question, quiet room | 0.54 s, 0.61 s | 0.53 s, 0.60 s | 0.48 s, 2.10 s |
| English, the same over noise | 0.58 s, 4 s or more | 0.55 s, 1.26 s | 0.49 s, 2.12 s |
| English, cut at a pause after "the", "and", "to" | 83 % | 84 % | 40 % |
| English, cut at a pause within a phrase | 85 % | 85 % | 44 % |
| English callers who paused by themselves, cut | 83 % | 83 % | 33 % |
| Romanian, wait after a whole question, quiet room | 0.32 s, 0.49 s | 0.30 s, 0.47 s | 0.28 s, 1.87 s |
| Romanian, the same over noise | 0.35 s, 3.98 s | 0.34 s, 0.68 s | 0.31 s, 1.84 s |
| Romanian, cut at a pause after a function word | 82 % | 83 % | 48 % |
| Romanian, cut at a pause within a phrase | 84 % | 85 % | 47 % |

- Silero alone does nothing for a pause in a quiet room; that needs Smart Turn.
- Over noise Silero cuts more questions at a pause than before (English 81 % against 64 %, Romanian 81 % against 65 %), because loudness did not notice the pause at all and then also missed the end.
- With Smart Turn, a pause of 2 s still ends nearly every question.
- With Smart Turn, sentences read without a long pause are cut more often than before: 10 % against 4 % in English, 20 % against 10 % in Romanian. It hears a clause as an end, and then 400 ms are enough.
- Of 26 English sentences whose reader paused inside them, 4 were sent without their first sound instead of 1: up to a third of a second before an early pause, in which Silero heard nobody speak.
- Questions nobody asked fall from 374 to 50 per hour of bumps, from 142 to 10 of a fan and from 245 to 91 of music. A café (137) and other people talking (about 600) stay as they were: that is speech, and nothing here tells whose.
- A short word on its own, such as a "yes", is sent as often as before in English (70 %) and slightly less often in Romanian (81 % against 84 %). Three in ten were already lost by loudness.
- While a question lasts, its sound goes to the local service as it is spoken instead of at its end. Up to eight seconds stay in memory; nothing is written.
- Silero takes about 5 ms of one core for each second of speech and 23 MB of memory. Smart Turn takes about 0.1 s of one core at each pause, 100 MB of memory and a download of 31 MiB, pinned by revision and SHA-256.

## Invalidation conditions

- If real rooms show Echo ending questions early or late more often than loudness did, then the values are to be chosen again on recordings from such rooms.
- If a Silero in a newer faster-whisper changes its inputs or its answers, then `tests/test_turns.py` fails and the values are to be measured again.
- If a version of Smart Turn makes fewer than one finished question in ten wait, then it can be offered as the default.
- If Echo's own voice through speakers makes Silero hear a person, then questions over Echo go back to loudness alone.

## Validation

- Measured on Linux on one core with the page's gate written again in Python and `imprint/turns.py` itself. The recordings were shaped by WebRTC's own audio processing, not taken from a microphone.
- The pauses were put into sentences read without one, so the voice does not fall or stretch before them as it would in talk. The callers of MInDS-14 paused by themselves.
- Smart Turn's makers list 23 languages and not Romanian. In Romanian it cut about as many pauses as in English, but it took a pause at the end of a clause for the end: of read sentences whose reader paused there, it cut 66 %, against 84 % by loudness.
- The figures for Smart Turn's small file were taken before two last changes (the 96 ms of speech, which were 200, and Silero's state kept between questions). The full file's were taken again after them, and its shares of cut questions moved by at most 3 points.
- `tests/test_turns.py` checks the features, Silero's steps, the waits, the socket and its fallback; the gate's cases are in `voice-audio.test.mjs` and the page's in `voice.spec.ts`.
- Not run: a real microphone, Echo's own voice from speakers, Windows and macOS, and the download from Settings.
