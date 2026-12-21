---
title: ADR 0562 — The phone serves a recording's audio to its page under a per-recording key, and saves a download in Downloads
description: Ranyar's loopback dashboard serves a recording's own audio file read only at an address holding an HMAC of its id under the unlock's secret, with ranges for seeking and as an attachment for Download, answering 404 for anything else; the Android host saves such a download in Downloads through MediaStore.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked by the phone's Python server in `tests/test_android_satellite.py`, by the satellite page in Playwright with a fake phone, and by the app's JVM unit test of which downloads it saves; on 2026-12-21 Task T-ywpxe ran the APK on the test tablet (Lenovo TB-J616F, Android 12) paired with a laptop on this Feature's code through a local stand-in relay, over a copy of real data: a recording played and its download was saved into Downloads, but seeking failed, as Android's WebM has one cue for a missing track (Task T-a0wtn).
- Related: [ADR 0177](0177-recordings-travel-between-devices-that-both-turned-it-on.md) (audio deleted on one device is deleted on the other), [ADR 0514](0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md) (the phone's recordings and who transcribes them), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the phone's loopback dashboard), [ADR 0523](0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md) (the recorder that writes the audio), [ADR 0553](0553-the-phone-serves-an-artifacts-files-to-its-frames-under-a-per-version-key-at-an-opaque-origin.md) (the per-Version key this follows), [ADR 0556](0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md) (the data seam), [Android](../android.md#record-a-meeting)

## Context

Task T-w5ck9 puts the desktop's Recordings page on Ranyar, with its Listen and Download.
On the desktop both read `GET /api/recordings/{id}/audio`, whose `download` makes it an attachment named after the title.

The phone's recordings keep their audio as a file in the recording's folder, `recordings/<id>/audio.webm`, written by the native recorder ([ADR 0523](0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md)), and an hour is about 14 MB.
Until now the page could not read it: every data request of the phone's dashboard is a `POST` with the page's token in a header, and a JSON answer.

- An `<audio>` element and a link to download make a plain `GET` without that header, and a player asks for ranges to seek.
- Other apps on the phone can reach the loopback port, so an address must not be guessable, and the route must not serve any other file.
- The WebView saves nothing by itself: a download goes to the app's `DownloadListener`, and without one it is dropped.

## Decision

The dashboard serves a recording's audio read only at `/recording-audio/<key>/<id>`, where `key` is an HMAC-SHA256 of the label `recording-audio/` and the recording's id under the secret the server draws at each unlock (the one Artifact addresses use, [ADR 0553](0553-the-phone-serves-an-artifacts-files-to-its-frames-under-a-per-version-key-at-an-opaque-origin.md)); the label keeps a recording's key from ever being an Artifact's.

- `read/recordings` gives each recording that has audio and is not recording its address as `audio`, so only the page learns one.
- The file is found from the recording's stored details alone: the id must match a recording's and have its details, the recording must not be recording, and the audio must be a regular file at `audio.webm` in that recording's own folder under the recordings folder. Neither the folder nor the file may be a link, the file is opened without following one, and its real path must be that folder's.
- Any other address, a wrong or another unlock's key, audio deleted or not arrived, and an empty file answer 404. Only `GET` is served; a `POST` to the address is the API's 404.
- Every answer has `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin` and `Content-Security-Policy: default-src 'none'; sandbox`, so it is never cached or sniffed, runs nothing if opened as a page, and loads only into the page's origin.
- One `Range` of bytes gets 206 with its part; a range starting past the end gets 416, and several ranges get the whole file.
- `?download` adds `Content-Disposition: attachment` with the title as the file's name, cleaned as the desktop cleans it, in UTF-8 (`filename*`) and in ASCII.
- The file is sent in 64 KiB pieces, so an hour's audio is never read into memory; a player that seeks closes the connection, which ends the copy.

The Android host saves a download only when its address is the page's own origin's `/recording-audio/<key>/<id>?download=1`.
It reads the address itself on a thread of its own and writes the file to Downloads through MediaStore as pending until it is whole, under the name the answer gives, then says so in a toast; a failed copy leaves nothing behind.

## Rejected alternatives

- **The audio through the token's `POST` API, as base64 in JSON or a blob.** The whole file would be read into memory on both sides, a player could not ask for a range to seek, and a `blob:` address cannot be handed to the WebView's `DownloadListener`, which cannot read it.
- **The page's token in the audio's address.** An address can end up in a log, a history or another app; the token opens the whole API, where a key opens one recording's audio until the next lock.
- **A native prompt that copies the file into Downloads by the recording's id.** It would need the host to find a recording's folder through Python and would bypass the route; the route serves Listen anyway, and the download reads the same address.
- **Android's Save as picker (`ACTION_CREATE_DOCUMENT`).** It lets the person choose a folder, at the cost of a second screen for every save; Downloads matches the desktop's one-tap Download.

## Consequences

- Listen plays and seeks the phone's own file; Download saves it as `<title>.webm` in Downloads, where other apps with access to Downloads can read it, as on a laptop.
- The route serves a recording's audio only while the page that knows its address is open: a new unlock draws a new secret.
- The desktop's `/api/recordings/{id}/audio` is unchanged.
- A WebView of another app cannot load an address even if it had one, by the resource policy; an app that learned one could read that recording's audio until the next lock, as with an Artifact's file.

## Invalidation conditions

- If the phone's dashboard moves off the loopback origin, or the page's data requests stop being `POST`s with a token, then the address scheme is reconsidered.
- If Android or the WebView stops handing downloads to `DownloadListener`, or Downloads needs a permission again, then the save path is reconsidered.
- If recordings keep their audio in more than one file, or anywhere but the recording's own folder, then the route's checks are written again.

## Validation

- `tests/test_android_satellite.py` serves a recording's audio from the phone's server whole, in parts and as an attachment named after its title, without the page's token; it refuses another unlock's key, another recording's key, a recording that does not exist or still records, traversal, a link in place of the audio or of the folder, deleted audio, another host and a `POST`.
- `imprint/ui/tests/satellite-recordings.spec.ts` checks that Listen plays and Download starts a download from the address the list gives, at 1500×900 and 412×915, with no request to a laptop's `/api`.
- `SatelliteTest.kt` checks which downloads the app saves and the name it gives them; `./gradlew :app:testArm64DebugUnitTest` compiled the app with the listener and passed on Linux (WSL).
- On 2026-12-21, at the Feature's tip 90383b8a, every satellite spec passed with one worker (177 tests in 19 specs).
- On the test tablet (Task T-ywpxe, 2026-12-21) the WebView played the route and saved the download into Downloads; seeking failed, because the recorder's WebM names a missing track in its single cue and pads its header, which a remux fixes (Task T-a0wtn).
