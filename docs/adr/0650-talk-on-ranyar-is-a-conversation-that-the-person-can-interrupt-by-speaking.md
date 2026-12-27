---
title: ADR 0650 — Talk on Ranyar is a conversation that the person can interrupt by speaking
description: Talk listens, has Chat answer, reads the answer aloud sentence by sentence and listens again; how long it waits depends on the words said so far, and the person's own words stop Echo.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: the Android app, Istaryo Ranyar
- Amends: [ADR 0645](0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md) — a light command without a value, or that fits several lights, asks for what is missing and takes the next words as the answer
- Related: [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (a laptop's Chat for a phone), [ADR 0647](0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md) (the microphone that hands bursts of speech to Android's recognizer), [ADR 0649](0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md) (what Echo answers itself), [threat model](../threat-model.md#a-satellite-device)

## Context

Talk took one question at a time: a tap, Android's recognizer, an answer read once it was whole, and another tap.
The owner found that it stopped listening at the first pause in a sentence, and asked for a conversation as other assistants hold it, with Echo's face between turns (T-6g3gy, T-qdcrs).

Android's recognizer decides by silence alone when a sentence is over, about half a second here, whatever the words are.
Its silence settings are requests that Google's recognizer does not follow.
In segmented mode it keeps listening and hands over each stretch, so the app can decide instead.

## Decision

- **Talk is a conversation.** Ranyar listens, Chat or Echo answers, Echo reads the answer aloud, and Ranyar listens again until the person ends it, leaves Ask or says goodbye.
- **How long it waits depends on the words so far:** 0.7 seconds after a whole light or timer command, 1.5 after other words, and 4 after words that cannot be the end, such as "and", "the" or a light command without its value.
- **An answer is read while it is written,** one whole sentence at a time.
- **The person's own words stop Echo:** at least two words that Echo is not saying itself, or one like "stop" or "wait".
  That needs a device whose microphone can take Echo's voice out of the sound; elsewhere a tap on Echo stops it.
- **Speaking on before the answer has begun joins both parts into one question.**
- **The native code owns the turns and the microphone.** The page shows them and passes Chat's answer on, under the token of the conversation and the number of the question, so that a late answer is never read.
- **After 30 seconds without a word the microphone closes,** and a tap opens it again.
  The page also mutes it, and goes back to typing with the draft kept.

## Rejected alternatives

- **Android's own silence settings,** `EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS` and its relatives. The documentation allows a recognizer to ignore them, and Google's does.
- **One longer wait for every sentence.** Four seconds after "turn off the lights" feels broken.
- **Stopping Echo at any sound.** A television, a cough or what is left of Echo's own voice would cut every answer.
- **Reading the answer once it is whole.** The model on the device writes for many seconds.
- **The page as the owner of the turns.** Its timers sleep when the screen changes, and it would need the microphone.

## Consequences

- The app carries Echo's three looks for the panel, 5.4 MB.
- Rules for words that cannot end a sentence know English, and a few of Romanian.
- A conversation, a dictation and a recording never hold the microphone together: starting a dictation or a recording ends the conversation.
- What was said shows in Ask as it is heard; the chat keeps it only once it is a question that Chat answered.

## Invalidation conditions

- If a model for the end of a turn is right more often than the words on spoken questions from the tablet's microphone, then it replaces the wait after ordinary words.
- If the echo canceller of common devices lets enough of Echo's voice through that it interrupts itself, then speaking over it needs the wake phrase or a tap.

## Validation

- `QuestionTest` and `ConversationTest` play recognizers and time: pauses, endings, interruptions, words of Echo's own, joined questions, mute and rest.
- Playwright plays Ranyar's side in `satellite-ask.spec.ts`: sentences as they are written, a stopped answer, another chat, and the panel's place on a phone and a tablet.
