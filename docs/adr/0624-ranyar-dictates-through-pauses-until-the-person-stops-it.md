---
title: ADR 0624 — Ranyar dictates through pauses until the person stops it
description: Dictation in Ranyar's Notes, Ask and agent message boxes is a session of Android's speech recognizer that the app starts again after each pause, with segmented results from Android 13, and it hands the page each phrase under a token until the person taps Stop, leaves the page or locks the app.
---

- Status: Accepted
- Date: 2026-12-26
- Scope: the Android app, Istaryo Ranyar. No recognizer on a device has run it yet ([Validation](#validation)).
- Amends: [ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md) — Dictate hears more than one phrase per tap and no longer holds the page
- Related: [ADR 0462](0462-dictation-writes-at-the-cursor.md) (dictation on the desktop), [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (Echo's Talk), [ADR 0523](0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md) (recordings), [ADR 0594](0594-ranyar-answers-each-agent-action-with-a-token-and-sends-the-page-its-reply-later.md) (the token), [ADR 0623](0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md) (what locks Ranyar), [Dictate](../android.md#dictate), Task T-02tc3

## Context

Dictation in Ranyar's Notes heard one phrase per tap.
The page asked with `window.prompt("listen")`, which holds the page until it is answered, and Android's `SpeechRecognizer` ends at a pause.
The owner asked that it work like a voice recorder, through pauses and until it is stopped, and that messages can be spoken the same way.
Ask had only **Talk**, which sends one question at once, and an agent's message box had no microphone.

Android's documentation, read on 2026-12-26, sets the limits:

- [`SpeechRecognizer`](https://developer.android.com/reference/android/speech/SpeechRecognizer) "is not intended to be used for continuous recognition, which would consume a significant amount of battery and bandwidth", since a recognizer may stream the audio to its servers.
- After `stopListening` an app waits for a result or an error before it may listen again; "otherwise such an attempt would be rejected".
- From Android 13 (API 33), [`EXTRA_SEGMENTED_SESSION`](https://developer.android.com/reference/android/speech/RecognizerIntent#EXTRA_SEGMENTED_SESSION) asks for results in segments, each through `onSegmentResults`, until `onEndOfSegmentedSession`.
  "Depending on the recognizer implementation, this value may have no effect."
  The pages do not say whether `onResults` still follows the segments.

## Decision

**A dictation is a session that only the person, or something that takes the microphone or the page away, ends.**
`Dictation.kt` starts the recognizer again as soon as a turn ends with a result, no match or a speech timeout.
There is no limit on a pause.
**Stop** closes the microphone and still writes the words said before it, for which it waits up to eight seconds.

**From Android 13 it asks for a segmented session**, which ends after five seconds of silence.
A recognizer that knows it hands over several phrases without closing the microphone between them.
One that ignores it ends at the first pause and is started again, as on Android 11 and 12, so both ways run through the same code.
A result after segments is not written, since it would repeat them.

**The page is not held.**
The `dictate` prompt is answered at once with a random token, as an agent action's is (ADR 0594), and `stop-dictation` names it.
The app sends the page an event under that token when the microphone opens, for each phrase, and at the end with the reason when there is one.
The words travel as quoted JSON, and only to the page at the app's own address.

**Errors get three more tries**, 300, 600 and 900 ms after one another, and then end the dictation in words.
So does a recognizer that keeps ending within a second without hearing anything, so that a broken one is not asked forever.
A phrase, or a turn that lasts longer, starts the count again.
The last try goes without the segmented session.
A missing permission, recognizer or language, and too many requests, end it at once.
As in Talk, the recognizer is asked to stay on the device, and without that preference only when it lacks the language.

**One user of the microphone at a time, and the other is told.**
A running recording refuses dictation, and dictation refuses a new recording and Talk.
An answer that Echo would read aloud meanwhile stays unread, because dictation would write it down.
The PIN over the page, leaving the note, the page or Ranyar, and a box that is hidden end it.

**The screen stays on while the person dictates, and for ten minutes after the last words.**
After that Android's own screen timeout counts again.
A dictation somebody forgot then ends with the screen, which also locks Ranyar.

**The control is one component in three places**: under a Note, and in the message box that Ask and an agent's session share, beside Talk in Ask.
Send stays off while it listens, and nothing is sent by itself.

## Rejected alternatives

- **Keep the prompt open for the whole session.** The page could show no phrase and take no tap until the end.
- **Record the audio in the app and give it to the recognizer** (`EXTRA_AUDIO_SOURCE`, Android 13). A session then ends only when the app closes the audio, so nothing would be lost between turns. The recognizer opens the microphone itself when it does not support this, so the app would have to find out which one happened, and it does not exist on Android 11 and 12. It stays the next step if the gap below proves to matter.
- **Two recognizers that take turns, the second one listening before the first ends.** Android's documentation has no such use, and a recognition service may answer that it is busy.
- **Record the speech as a meeting and let the laptop transcribe it.** It needs a reachable laptop and gives no words while the person speaks.
- **End the dictation after a long silence.** The request was for pauses of any length; the screen timeout bounds a forgotten one.

## Consequences

- The person speaks a whole note or message with one tap, and can type, move the cursor and scroll meanwhile.
- Between two turns the microphone is closed for a moment, and words said then are lost.
  Without segmented sessions that is after each pause the recognizer takes for the end of a phrase; with them, after five seconds of silence or whenever the recognizer ends the session.
  The connection to the recognizer is kept between turns to make it short; its length on a device was not measured.
- Some recognizers play a sound each time they start to listen, which can then be heard after each pause.
- The words of an unfinished phrase are lost when the person leaves the page or the app, or when the recognizer fails.
- A recognizer that takes the five seconds of silence but not the segments writes each phrase only after that silence.
- Listening for long uses more battery, and data when the recognizer works online, as Android's documentation warns.
- Echo's Talk runs through the same adapter (`Recognizer.kt`), with one turn and no segments, as before.

## Invalidation conditions

- If words are lost between turns often enough to be noticed on a device, then feed the recognizer from a recording of the app's own where Android 13 allows it.
- If a recognizer in use repeats, delays or drops phrases in a segmented session, then ask for one only from recognizers known to work, or from none.
- If Android limits or ends repeated listening by an app on screen, then the restarts have to go.
- If a speech model of Istaryo's own runs on phones, then it takes the recognizer's place, as Eek Whisper does on the desktop.

## Validation

- On Linux, `testArm64DebugUnitTest` and `lintArm64Debug` passed.
  `DictationTest` runs the session against a recognizer played by hand and a clock of its own: several phrases in one turn and over many, 500 silent turns in a row, Stop with and without last words, errors that pass and that stay, a missing speech pack, the permission, a refusal, leaving the app, the PIN, a second dictation and the screen.
- Chromium passed the satellite Notes, Ask and agent specs with the app's side played by the test: phrases at a cursor that moves while the person types, five minutes of silence, Stop and the last words, errors and refusals, leaving the note, the page and the list, a box that goes off, and nothing sent before **Send**, at 320, 360, 412, 900, 1280 and 1500 px.
- Not run: Android's own recognizer, on any version, for dictation or for Talk through the new adapter.
  The gap between turns, sounds, the segmented session and the soft keyboard need a check on a device.
