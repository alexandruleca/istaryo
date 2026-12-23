---
title: ADR 0580 — Ranyar can ask a paired laptop to transcribe a recording again
description: An explicit request travels with a ready or failed recording, and only the named laptop queues another pass, once for that request.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0514](0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md) — a named laptop can also transcribe a ready or failed recording on request
- Related: [ADR 0068](0068-merge-identical-waiting-jobs.md) (queue identity), [ADR 0177](0177-recordings-travel-between-devices-that-both-turned-it-on.md) (recording sync), [audio ingestion](../audio-ingestion.md#transcribing-on-a-paired-device)

## Context

A person may want a better transcript after changing the laptop's model or another attempt after an error.
Ranyar could name another laptop only while a recording waited for its first transcription.
The laptop deliberately skips recordings that already have a transcript or that it has queued before.
A sync can repeat after an interruption, and starting the laptop scans the same recordings again.

## Decision

**Transcribe again** on Ranyar writes a fresh request ID to the recording's `transcribe_request` and advances its version.
The phone needs the audio and an active pair that syncs recordings in the recording's workspace.
It uses the named laptop while eligible, otherwise the most recently seen eligible laptop, unless the person chooses one.
The phone shows the request as waiting, leaves any previous transcript readable and asks for consent only when recording starts.
A paused laptop cannot take a request.
When it resumes, the handshake also names a transcriber for recordings stopped while no laptop was available.

The recording keeps its `ready` or `failed` state during transfer.
Both devices must enable `sync.recordings`.
Only the named laptop, with local transcription enabled, queues the recording.
It saves the ID locally as `transcribe_queued_request`, separately from the first transcription's `transcribe_queued_at`.
The queued job also carries the ID so a restart can recognize the job before the laptop has saved its local copy, even if a previous worker is still exiting.
A waiting desktop job that takes the request keeps its ID too.
If the local receipt is missing, the laptop checks the queue history for that recording and request, including jobs that have already ended.
Imports preserve both local values and discard late copies that would overwrite the result.
Queue comparisons include the recording ID so two meetings in one exchange each get a job.

The laptop clears the request when it starts the same transcription job the desktop uses.
At startup and when preparing to sync, the named laptop checks for a queued request that never started or a worker that stopped before recording its result.
If no job for that recording is waiting or running and the recording still has no answer, the laptop marks the attempt as failed with an interruption message.
Success replaces the transcript and its memories under the existing recording source.
The newer recording carries the transcript and speakers or the failure and its error back to the phone.
Either outcome allows a new request.

The phone increments `transcribe_attempt` on each request and the result keeps that number.
The sync manifest lists `<id>#retry` alongside the recording's timestamp so that a request and a simultaneous speaker rename both travel even when their timestamps match.
For attempt *n* the value is *2n − 1* while pending and *2n* once answered.
An edit to the previous transcript can travel with the pending request.
Once the laptop answers, the result takes precedence over edits to that previous transcript because the new speaker keys can refer to different people.
Deleting the audio while a request waits clears it, and a later result can update the transcript without restoring the audio.

## Rejected alternatives

- Using only the recording's modification time lets a later speaker rename erase a pending request or bring back one the laptop already answered.
- Clearing the first transcription's queue marker would lose the distinction between an explicit request and a repeated delivery.
- Setting the recording back to `stopped` would still leave the transcript check in the way, and removing the transcript would lose the last good copy if the next attempt failed.

## Consequences

The request can wait for an offline laptop and uses the existing recording transfer, including its checks for audio the laptop already holds.
An older laptop that does not understand the field ignores the request and needs an update.
The phone still receives no transcript memories.

## Invalidation conditions

If recording sync moves away from versioned recordings, then the replacement must carry a request identity and preserve the laptop's record of which request it queued.
If Ranyar gains local transcription, then revisit the choice of where another pass runs.

## Validation

On Linux under WSL, `tests/test_recording_sync.py` exercised repeat delivery, restart, the named device, sync off, failure followed by success and two meetings in the real queue.
It simulated a worker stopping before and after it marked the recording as `transcribing`, a missing local receipt and cancellation without a restart.
Each failure reached the phone and allowed a fresh request.
It also checked a laptop resuming after a pause, a rename before the request arrived, equal timestamps, a second laptop editing the previous transcript after the reply and a reply arriving after audio deletion.
The transcription test substituted speech recognition and memory storage and checked the replacement source and the transcript and speaker data returned to the phone.
`tests/test_recordings.py` checked incoming fields and `tests/test_android_satellite.py` exercised requests and refusals.
Playwright exercised the built page at phone and tablet widths with a simulated phone, and the desktop Recordings tests passed.
With separate phone and laptop data folders and deliberately damaged audio, two successive requests each started one real queue worker in the paired workspace and returned its failure to the phone while preserving the previous transcript.
The Android arm64 debug JVM tests and lint passed using the built dashboard.
A physical Android device and a laptop running the speech models were not tested together.
