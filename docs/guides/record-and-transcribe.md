---
title: Record a meeting and get a transcript
description: Record a call or a meeting, read who said what, and find it later in your memory.
---

Istaryo records your microphone and, if you choose, what your computer plays, then writes down who said what.
By default, the audio stays on your computer.
The transcript becomes part of your memory and syncs with it even when recording sharing is off.

When two [paired computers](pair-a-device.md) both have recording sharing on, they automatically exchange the audio and transcript of each finished recording.
This applies to **all workspaces**, even if you paired the computers for just one.

![Recordings, with New recording at the top and two finished recordings below, each with a Transcript button](../../site/src/assets/shots/recordings.png)

Tell everyone that you are recording.
In many places it is illegal to record people without their consent.

## Steps

1. Press **Echo** at the top right and choose **Recordings**.
2. Under **New recording**, type a title, and the project the transcript belongs to.
3. Leave **Include what this computer plays** on for a call, so that the other people are recorded too.
4. Tick that everyone on the call knows, and press **Start recording**.
   Allow the microphone, and on a Mac the computer's sound, when you are asked.
5. The top of the window shows the time on every page.
   When the meeting ends, press **Stop** there, which is only a square in a narrow window, or **Stop and transcribe** on the Recordings page.
6. When the recording says **Transcribed**, press **Transcript**.
7. Give the speakers their names and press **Save names**.
   Two speakers with the same name become one.

The transcript is now in [Search](search-your-memory.md), and Echo can answer from it.
**Listen** plays the sound, and **Delete audio** removes it and keeps the transcript.

To write down a sound file you already have, add it as **Audio** on [Home](add-to-memory.md).

## On your phone

Ranyar can record a meeting in the room even with the screen off.
Recording sharing is already on in Ranyar.
Once you enable sharing on a [paired computer](pair-a-device.md#pair-a-phone-or-tablet), it receives the audio and sends back the transcript.
Ranyar shows only meetings you recorded on that phone.

On the computer, open **Settings** and, under **Devices**, switch on **Share recordings between my devices**.
In the advanced dashboard it is **Recordings**, under **Device sync**.
On the phone, open **More**, then **Recordings**.

## If it does not work

- **It says Waiting to transcribe for long.**
  The first recording waits for a download of the model that turns speech into text.
  A long recording can take about as long as the meeting did.
- **Only your own voice is recorded.**
  On a Mac, open System Settings, go to **Privacy & Security**, then **Screen & System Audio Recording**, and allow Istaryo.
  In a browser, choose to share the tab or screen together with its sound.
- **The words are wrong.**
  In **Settings**, under **Recordings**, set **Language spoken** to the language of the meeting.
  **Transcription quality** starts at **Most accurate**; set it back if you chose a faster one.
  In the advanced dashboard they are **Language** and **Speech recognition model**, under **Audio ingestion**, and the model starts at **Large v3**.
  Then press **Transcribe again** on the recording.

## More

[Recordings](../dashboard.md#recordings) describes the page, and [Audio ingestion](../audio-ingestion.md) the models, their sizes and the languages.
