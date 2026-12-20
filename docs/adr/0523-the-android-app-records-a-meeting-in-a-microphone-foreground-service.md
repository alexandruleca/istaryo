---
title: ADR 0523 — The Android app records a meeting in a microphone foreground service
description: The phone records the room as mono WebM/Opus with MediaRecorder in a foreground service of type microphone, straight into the recording's folder, also with the screen off; stopping hands the upload to a one-time job that needs the network and retries until the exchange completes.
---

- Status: Accepted
- Date: 2026-12-19
- Scope: The Android app
- Related: [ADR 0514](0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md) (a paired device transcribes), [ADR 0177](0177-recordings-travel-between-devices-that-both-turned-it-on.md) (resumable audio transfer), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the unlocked Activity), [ADR 0522](0522-a-satellite-is-sent-only-the-recordings-it-holds.md) (what comes back)

## Context

Task T-ryb7q builds the phone side of [ADR 0514](0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md): the person records a meeting in the room on the phone, and a paired laptop transcribes and diarizes it.
A meeting lasts an hour or more, and the phone's screen turns off and locks meanwhile.
The Activity that hosts the dashboard stops with the screen and closes its WebView and loopback server ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)), and the sync service stops with it.
On Android 14 and later, a service that uses the microphone in the background must be a foreground service of type `microphone`, started while the app is visible, with `RECORD_AUDIO` granted.
A recording's audio already travels in 1 MiB pieces that resume from the bytes the other device holds, and becomes the recording only when its size and SHA-256 match ([ADR 0177](0177-recordings-travel-between-devices-that-both-turned-it-on.md)).
The laptop transcribes WebM, Ogg or WAV with PyAV (`recordings.split_channels`); a dashboard recording is stereo, the microphone on the left and the computer's audio on the right.
Android does not let an app capture the audio of another app's call: playback capture covers only apps that allow it, and never voice calls.

## Decision

**A foreground service of type microphone records.**
The person starts a recording on the unlocked app's Recordings page, after confirming that everyone in the room knows; the app asks for the microphone permission the first time.
`RecorderService` runs in the foreground with an ongoing notification that has a Stop action, and holds a partial wake lock while it records.
It keeps recording with the screen off, the app closed or the phone locked, until the person stops it on the page or in the notification, the recorder fails, or the audio reaches `audio.max_file_size_mb`.

**MediaRecorder writes mono WebM/Opus straight into the recording's folder.**
The recording is created first with `recordings.start`, so it is `recording` while the audio grows and is listed to no paired device.
MediaRecorder writes 48 kHz mono Opus at 32 kbit/s, about 14 MB an hour, to `recordings/<id>/audio.webm`; stopping calls `recordings.stop`, which names the paired device that transcribes it.
The laptop takes a recording with one channel as the room alone: it is transcribed and diarized as the microphone, and no copy of it passes for the computer's audio.
A recording whose process ended while it recorded is stopped when the app's process next starts, with the audio written until then; one with no audio is removed.

**Stopping hands the upload to a one-time job.**
The app enqueues a WorkManager job, expedited while the system's quota allows, that needs a network connection and holds sync for up to nine minutes.
It succeeds when every active pair has finished an exchange that began after it started, and otherwise retries with exponential backoff from 30 seconds.
A network that drops mid-transfer stops the exchange; the next one resumes from the bytes the laptop holds.

**The app says what it cannot record.**
The page says that Android does not let apps record call audio from other apps, such as the phone, Meet, Zoom or Teams, and that such a call is recorded on the laptop.

## Rejected alternatives

- **Record with AudioRecord and encode Opus in the app.** MediaRecorder writes WebM/Opus itself from Android 10, and the app's minimum is Android 11.
- **Record to a temporary file and copy it into the recording on stop.** It would hold the audio twice for no gain, and a recording that ended with the process would be harder to find.
- **Keep the service running as a data-sync foreground service to upload after stopping.** Android 12 and later restrict starting foreground services from the background, and the service would have to watch the network itself; WorkManager waits for the network and retries.
- **Stream the audio to the laptop while recording.** [ADR 0514](0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md) rejected it: it needs the laptop online for the whole meeting.
- **Capture call audio with playback capture.** It cannot capture voice calls or apps that do not allow it, which covers the calls the person means.

## Consequences

- A meeting recorded on the phone keeps recording with the screen off and reaches the laptop without the person opening the app again, once a network is there.
- The phone holds the audio until the person deletes it on a laptop; about 14 MB an hour.
- The notification shows that the microphone is in use for as long as it records, as Android requires.
- A call held on the phone cannot be recorded by the phone.
- A recording in progress is lost after its last write if the process is killed; the audio written until then is kept, and the laptop indexes it on arrival.

## Invalidation conditions

- If Android stops letting a foreground service of type microphone record with the screen off, then the recorder is redesigned, and this record is superseded.
- If the transfer of a recording often outlasts the job's limit on real networks, then the upload moves to a long-running worker, and this record is amended.
- If the person wants the phone to record calls and Android offers a way, then this record is reopened.

## Validation

On Linux under WSL, Gradle built the arm64 APK, passed lint and ran the JVM test that keeps the recorder at mono Opus, 48 kHz and 32 kbit/s, small enough for an hour on a phone.
`tests/test_android_satellite.py` sends a phone recording to a laptop in six pieces, drops the transfer after two and resumes it, checks the size and SHA-256, and sees the laptop queue the transcription itself; it also checks that consent is required, that an empty recording is removed, that an orphaned recording is stopped, and that the pages show the transcriber and the transcript by speaker.
`tests/test_recordings.py` checks that a mono phone recording is transcribed once, as the room.
Playwright drove the phone's Recordings and Reminders pages at phone width.
On an Android 16 x86_64 emulator running the arm64 APK with ARM translation, paired with a scratch laptop through the public relay, the service recorded for 665 seconds in the foreground with type microphone.
The screen was asleep and Wi-Fi and mobile data were off for part of that time, and the system still showed the app's microphone input as active and not silenced.
Stopping it with the network off left the upload job waiting on its network constraint.
When the network came back, the job ran and the laptop received the 2,022,576-byte file with the same SHA-256 as the phone's.
The laptop queued and ran the transcription without anyone acting, as the recording's `transcribe_on` asked.
That run's microphone delivered only silence, so no transcript came back.
A second run gave the emulator's microphone real speech, from the monitor of a PulseAudio null sink with `-allow-host-audio`; the windowed emulator binary was used, with its window hidden, because the headless one has no PulseAudio.
The app was installed without granting permissions, so it asked for notifications after unlocking and for the microphone at the first recording, and both were allowed on screen.
An 84-second meeting of two synthesized voices taking turns played into the sink while the service recorded, for 2 minutes 16 seconds in all.
The screen went to sleep 5 seconds into the speech and Wi-Fi and mobile data went off a minute later; the system showed the app's microphone input as not silenced.
Stopped with the network off, the upload job waited on its network constraint.
About 90 seconds after the network returned, the scratch laptop, paired through a local relay, held the 1,196,361-byte file with the phone's SHA-256 and had queued the transcription itself.
The scratch laptop ran the schedule's thread, the job queue's dispatcher and the sync worker, as its dashboard server does; its first run lacked the dispatcher, so the job waited in the queue until the dispatcher started.
The queue transcribed the recording with large-v3-turbo and told the voices apart on Linux in about 80 seconds.
Every sentence was transcribed, and the two voices were kept apart: each turn of one voice became "You" and each turn of the other "In the room 2", but the first and the last short sentence of the meeting went to a third speaker, "In the room 1".
27 seconds after the laptop finished, the phone held the transcript, and its Recordings page showed it by speaker with those names.
The app's window is secure, so adb screenshots are blank; the page was captured through the WebView's developer tools.
On a physical arm64 tablet (Android 12) on 2026-12-19, with the microphone permission revoked, Record opened Android's permission screen; after the grant the service recorded 30 seconds in the foreground, and stopping it left the recording waiting for a paired laptop that syncs recordings, because the scratch laptop did not sync them (Task T-w8s8s).
A meeting in a room recorded on a physical device and transcribed by a laptop remains untested.
