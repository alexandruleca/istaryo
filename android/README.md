# Istaryo Ranyar

Istaryo Ranyar is the Android app, a satellite that keeps the Board, Notes, Artifacts, core memories, skills and personas on the phone for use offline.
Its launcher label is **Ranyar**, its package stays `com.istaryo.satellite`, and it names itself in full in its own text ([ADR 0536](../docs/adr/0536-the-android-app-is-named-ranyar-and-each-release-carries-its-apk-as-istaryo-ranyar-arm64-apk.md)).
It began as the spike T-cx0ya, whose measurements and recommendation are in [the spike's report](../docs/evidence/2026-12-19-android-spike.md).

The app is a Kotlin shell around Istaryo's own Python sync core, embedded with [Chaquopy](https://chaquo.com/chaquopy/) 17.2 and Python 3.13.
Gradle copies the Python files and built-in skills from `imprint/`, so the phone runs the same `sync_ws`, `sync_pairs` and `sync_delta` code as a laptop.
It leaves out the modules in [`python-left-out.txt`](python-left-out.txt), which nothing on the phone can reach; a test proves that ([ADR 0707](../docs/adr/0707-ranyars-apk-leaves-out-python-the-phone-cannot-reach.md)).
It downloads Node, installs the dashboard dependencies from the lock file and builds the static export.
Only the satellite page and static bundles go into the APK.
`app/src/main/python/istaryo_satellite.py` is the bridge Kotlin calls.

## Build

You need JDK 17, the Android SDK (platform 36) and a `python3.13` on `PATH`.
Chaquopy installs the Python requirements and compiles the bytecode with a build Python of the app's minor version.
Pass `-PbuildPython=/path/to/python3.13` when it is elsewhere.
`uv python install 3.13` provides one.

```bash
cd android
echo "sdk.dir=$ANDROID_HOME" > local.properties
./gradlew assembleX86_64Debug          # the emulator
./gradlew assembleArm64Release         # phones (arm64-v8a), minified, signed with the debug key
```

Each ABI is a product flavor with its own APK under `app/build/outputs/apk/<abi>/<type>/`.
Native libraries are stored uncompressed and 16 KB aligned.
A local build is version `0.0.0-local` with version code 1.

Each release carries `istaryo-ranyar-arm64.apk`, built by the release's `android` job ([building](../docs/building.md#android-app)).
That job passes `-PistaryoVersionName` and `-PistaryoVersionCode` (both or neither) and `-PistaryoUnsignedRelease=true`, then signs the unsigned APK with `apksigner` outside Gradle, so the release key never reaches the build ([ADR 0517](../docs/adr/0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md)).
`release-signing-cert.sha256` holds the SHA-256 of the release certificate, which the job checks every signed APK against.

FCM needs the Firebase project's client configuration, which stays out of the repository ([ADR 0520](../docs/adr/0520-the-fcm-client-configuration-enters-the-build-from-a-git-ignored-file-or-a-ci-secret.md)).
Name your `google-services.json` with `-PistaryoFirebaseConfig=FILE`, or with `istaryo.firebaseConfig=FILE` in `local.properties`.
The build reads only the client entry for `com.istaryo.satellite`.
Without the file, the APK builds and runs with FCM off, using UnifiedPush and polling.
The release job reads the file from the `ANDROID_FIREBASE_CONFIG` repository secret.
For tests, `-PistaryoPushGateway=URL` replaces the gateway (`https://push.quentistaryo.com`), and in debug builds only, `-PistaryoDebugReleasesApi=URL` replaces the GitHub releases API.

## Google Home

The lights ([ADR 0645](../docs/adr/0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md)) use Google's Home APIs for Android 1.12, which Google offers only behind a sign-in, so the library stays out of this repository.

1. Download `home.android.sdk_1_12_0.zip` from [Google's Home APIs](https://developers.home.google.com/apis/android/sdk) and unpack it outside the repository, or in the ignored `data/` folder.
2. Name the unpacked folder, the one that holds `com/`, with `-PistaryoHomeSdk=DIR`, or with `istaryo.homeSdk=DIR` in `local.properties`.
3. In a Google Cloud project, set up the [OAuth consent screen](https://console.cloud.google.com/auth/branding) with your test accounts, and create an Android OAuth client with the app's package and the SHA-1 of the certificate that signs it.
   Google finds the client by those two, so nothing of it enters the build.

The code that uses the library is in `app/src/home`; without the folder the build takes `app/src/nohome` instead, and the app has no lights, no heating, no music and no other device of a home.
For locks, doors and alarm systems it may only lock, close and turn on ([ADR 0673](../docs/adr/0673-echo-on-ranyar-tells-how-locks-and-alarm-systems-are-and-may-secure-but-never-open-them.md)): never add a call that opens, unlocks or turns one off.
`GuardsTest` lists every call that the sending code may make, and fails when another appears.
The release job takes the library from a Docker volume on its host ([building](../docs/building.md#google-home-library)).

## Pair with a laptop

Use an Android 11 or newer device with a screen lock and a laptop running a [satellite-capable build](../docs/sync.md#automatic-sync-between-paired-devices).
Use a fresh install for testing if you previously ran the development spike, which stored unprotected test pairings.

1. On the laptop, open **Devices and sync** and choose the workspace to serve.
   Choose **Two-way**, enable automatic sync and start serving.
   Keep the code private.
2. Open Ranyar, pass the device's screen lock once and choose a PIN of four digits or more ([unlock](../docs/android.md#unlock)).
   In **Devices**, tap **Scan QR code** and allow camera access, or enter the share code manually.
   Ranyar opens again by itself after the scan.
3. Check each device before approving the other one.
   The phone asks before sharing its local data.
   All laptops paired here share the phone's single local workspace, including changes made before pairing.
   Only pair workspaces you intend to combine.
4. Keep both apps open through the first exchange.
   Use the device name to check the last sync and the refresh button to request another.
   A new Task, comment or Note saved without a connection stays on the phone and syncs when both devices reconnect.
5. For agent actions, allow the phone to answer agents on the laptop in **Devices and sync**.
   Open **Live** for agents or **Needs you** for pending prompts and Board requests.
   Each answer, message and request to stop a Dispatched run needs a PIN that still counts, half an hour unless you chose another time in **Settings** › **PIN**, or asks for it.
   These actions need a live connection.
   **Attach** in a session's message box sends up to six pictures, text files and documents with a message, under 16 MB together; when Ranyar asks for the PIN, it says how many go ([what it takes](../docs/android.md#page-by-page)).
   They wait in the app's memory until then and leave the phone once sent, cancelled or locked ([ADR 0602](../docs/adr/0602-ranyar-stages-a-messages-files-on-the-phone-and-its-confirmation-names-them-by-id-and-count.md)).

**More** holds Recordings, Reminders, Artifacts, core memories, skills and personas, and Devices.
Artifacts shows the desktop's cards with their thumbnails, plays decks and canvases, runs pages in a sandboxed frame and takes Comments on the Version being read ([what the page does](../docs/android.md#what-the-phone-does)).
Skills and personas sync as registry entries and are never installed into client folders on the phone.

## Ask: search, Chat and Echo

**Ask** brings Chat and Echo, and in its composer's **+** menu search and **Shared**, from the home device: the paired laptop that answers for the phone, the **Default device** picked in **Settings** › **Who answers** when it is online, otherwise the linked laptop seen last ([ADR 0512](../docs/adr/0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)).
Each request goes to that one laptop and is never repeated on another.

- **Search** shows the laptop's ranked results for the paired workspace, and **Recall facts** its facts.
  With no laptop reachable, the page says so and shows exact-term matches from the phone's own Notes, Board and Artifacts.
- **Chat** streams the laptop's reply from its local model or model connection, which may look things up in memory with read-only tools.
  A chat started while the home device serves `chats` is one of that laptop's Chat sessions, which keeps its history, and continues only there.
  A chat started without such a laptop, answered by an older laptop or the cloud key, is kept whole in `phone-chats.json` in the data folder, which no sync dataset reads, and sends its last 200 messages with each turn to a laptop or a provider ([ADR 0541](../docs/adr/0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md)).
  **Attach** opens the Android picker or camera and sends the files with your question to that laptop.
  If Android stops Ranyar for the picker, unlock to return to your draft ([ADR 0571](../docs/adr/0571-ranyar-keeps-a-file-input-until-the-person-unlocks-again.md)).
  The tablet's sidebar and the phone's Ask page list both by day, the phone's own under **On this phone**.
  **Stop** stops the reply on the laptop.
- **Talk** is Echo's push-to-talk: tap it, ask, and pause.
  Android's speech recognizer turns the question into text, preferring on-device recognition, Chat answers, and [Echo's voice](#echos-voices) reads the answer.
  When the phone has no on-device speech pack for its language, Talk asks the recognizer once more without that preference, which may send the audio to the recognizer's online service.
  The microphone opens only after a tap, or for ["Listen Echo"](../docs/android.md#listen-echo) once the person turned that on.
  What Echo looks up or adds on the device itself is chosen by the rules in `satellite_echo.py` ([ADR 0649](../docs/adr/0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md)).
  **Stop reading aloud** silences the voice.
  Talk needs a speech recognition service on the phone, such as the one in Google's app, and says so when there is none.

### Chat without a laptop

In **Settings** › **Who answers**, the person can download a model that runs on the device ([ADR 0646](../docs/adr/0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md)).
`LocalModel.kt` downloads the two pinned files and runs llama.cpp's server for each, one that answers and one that turns text into vectors.
`satellite_local.py` decides what the model reads of a chat, and `satellite_recall.py` keeps the text of its files, the pieces with their vectors and the model's notes in `phone-chats.sqlite3` ([ADR 0648](../docs/adr/0648-a-long-chat-on-the-device-stays-whole-and-its-model-reads-what-fits-the-question.md)).

There the person can also add one connection of their own: Anthropic, OpenAI, Google Gemini, or your own server (`https://` unless it is on your own network).
When no laptop is reachable as a turn starts, Chat sends your redacted text and unchanged pictures to that provider without your memory and labels the answer so.
The provider can receive pictures from the latest three turns with pictures, kept in `phone-chats.images` beside the chat file ([ADR 0572](../docs/adr/0572-ranyar-keeps-recent-pictures-for-chat-with-the-phones-key.md)).
Send text files directly or wait for your laptop to read a document.
A laptop that is reachable but fails gives its error instead.
Your own server is the exception: it answers first, with what a laptop's search finds in memory, when its switch is on, and `_from_server` in `satellite_home.py` hands the turn to the laptop when it is away ([ADR 0670](../docs/adr/0670-the-persons-own-server-answers-ranyars-chat-first-with-what-a-laptop-finds-in-their-memory.md)).
The key is sealed by the Android Keystore in the app's private storage, outside the synced data and backups: it never syncs, is never logged or sent to a laptop, and the page never shows it ([ADR 0525](../docs/adr/0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md)).
It stays on this phone; enter it again on a new phone, or when the app no longer shows it after a screen-lock change.

## Echo's voices

`Voice.kt` reads answers aloud, one at a time in the whole app.
Without a download it uses Android's text-to-speech.
Once the person downloads them in **Settings** › **Echo**, `Supertonic.kt` makes the voices of Echo, Iris and Kai on the device with ONNX Runtime ([ADR 0653](../docs/adr/0653-ranyar-makes-echos-own-voices-on-the-device-and-androids-voice-reads-the-rest.md)), as `imprint/supertonic_worker.py` does on a computer.
`Sentences.kt` cuts an answer into pieces and finds the language of each, and `Look.kt` keeps which of the three the person chose.
`OptionalDownload.kt` fetches the pinned files, for the model on the device as well.

ONNX Runtime's Java library also runs on a computer, so the unit tests need no device.
They compare Ranyar's numbers and sound with what the Python package makes, against a model of a few kilobytes that `scripts/android_voice_fixture.py` writes.
With the real files, laid out as the desktop installs them ([live voice](../docs/live-voice.md#use-supertonic-3-for-speech-output)), they compare its speech too and print how fast it is:

```bash
./gradlew testArm64DebugUnitTest --tests '*SupertonicTest' -PistaryoVoiceModel=/path/to/supertonic-3 --info
```

A debug build measures itself on a device in about a minute and a half, with one, two and four threads: the time to the first sound, how much faster than speech it is, memory and heat.
Download the voices, keep Ranyar open and run:

```bash
adb shell am broadcast -n com.istaryo.satellite/.VoiceBench
adb logcat -s VoiceBench
```

## Share to Istaryo

Share a link or some text from another app and choose **Save to Istaryo**, then tap **Send**.
Any app can start a share, so each one needs that confirmation ([ADR 0526](../docs/adr/0526-android-asks-the-person-to-confirm-each-share-before-it-goes-to-their-memory.md)).
A single link goes to the home device as a URL, which it fetches from public addresses only, redacts and stores in memory under the `urls` project; other text is stored under `ingested`.
The share waits up to 20 seconds for a laptop paired both ways and says where it went.
Without one it waits on the phone and goes at a later sync.
**Shared**, in Ask's **+** menu, lists the shares, takes a link or text typed there, and offers **Send again** when a laptop refused one or did not confirm it, in which case it may be stored already.

## Note help

In a Note, **Title** and **Tidy** ask the home device for a suggestion and put it in the editor; save the Note to keep it.
**Summarize** asks about the saved Note and keeps the summary beside it, as the laptop's Notes do, and the summary syncs with the Note.
Each needs a laptop online with its Notes model.

## Record a meeting

The phone records a meeting in the room, and a paired laptop transcribes it and tells the voices apart ([ADR 0514](../docs/adr/0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md)).
The laptop needs **Sync recordings** on in **Devices and sync**; the phone turns it on for itself.

1. In **More → Recordings**, give the meeting a title and confirm that everyone in the room knows it is being recorded.
2. Tap **Record** and allow the microphone the first time.
   A notification shows that the microphone is in use, with a **Stop** button.
   The recording continues with the screen off, the phone locked or the app closed ([ADR 0523](../docs/adr/0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md)).
3. Stop it on the page or in the notification.
   The phone sends the audio to a paired laptop that syncs recordings, the default device or else the one seen last, as soon as a network is there, and resumes after a dropped connection.
4. The laptop transcribes and diarizes it by itself.
   The transcript, by speaker, appears on the phone after the next exchange: at once while the app is open, otherwise with the periodic sync.

The recording's page says which laptop transcribes it, and warns when that laptop does not take recordings.
While it waits, another paired laptop that syncs recordings can be chosen.
After a successful or failed transcription, use **Transcribe again** to [ask for a fresh transcript](../docs/audio-ingestion.md#transcribing-on-a-paired-device) while the audio is still on the phone.
The audio is mono WebM/Opus, about 14 MB an hour, and stays on the phone.
Android does not let apps record the audio of calls held in other apps, such as the phone app, Meet, Zoom or Teams: record those calls on the laptop.
The laptop's own meetings are not sent to the phone ([ADR 0522](../docs/adr/0522-a-satellite-is-sent-only-the-recordings-it-holds.md)).

## Reminders

Reminders and timers set on any paired device ring on the phone at their time, offline too, once an exchange has brought them ([ADR 0515](../docs/adr/0515-reminders-sync-between-paired-devices.md), [ADR 0524](../docs/adr/0524-the-android-app-rings-synced-reminders-with-one-exact-alarm.md)).
Allow notifications when the app asks after unlocking.
An alert due while the app's notifications or its Reminders channel are off keeps waiting, and is notified once they are allowed: at once from the app's prompt, otherwise by the next unlock.
Each alert is a notification with **Done** and **Snooze** (ten minutes); its text shows only while the phone is unlocked, and the lock screen reads "Reminder".
Done or snoozed on the phone reaches the other devices at the next exchange, and done on a laptop clears the phone's notification at the next exchange.
**More → Reminders** lists the alerts waiting and the reminders to come.
The app uses exact alarms through `USE_EXACT_ALARM`, which an APK installed directly may use, and sets them again after the phone restarts.
When the phone changes time zone, reminders that repeat at a time of day in the zone it left keep that time on the new clock, on your other devices too ([ADR 0589](../docs/adr/0589-a-phone-that-changes-time-zone-takes-its-daily-reminders-to-the-new-clock.md)).
One-time reminders and timers still ring at the same moment.
Scheduled jobs run only on the device that made them and never ring on the phone.
A job or question that another device runs names that device on the Reminders page, and a question's notification says which device's chat answered it.

## Push notifications

After the first unlock, the app asks for permission to show notifications (Android 13 and later) and registers for push ([ADR 0519](../docs/adr/0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md)).
With Google Play services, it registers through FCM and the relay's gateway. Without them, install a [UnifiedPush](https://unifiedpush.org/) distributor such as ntfy before opening Ranyar.
**Settings** › **Notifications** names the push host.
For a host other than `push.quentistaryo.com`, it shows the `istaryo config set sync.push_hosts …` command to run on each laptop.
A laptop sends a notification when an agent has waited 15 seconds for an answer, when a Task enters Review or a Question is asked for you, when a comment is addressed to you, and when a visitor comments on an Artifact through a Public link ([ADR 0700](../docs/adr/0700-a-visitors-comment-notifies-the-phone-once-for-each-artifact.md)).
The phone decrypts the message itself. The notification reads "Something needs you" on the lock screen, whatever Android's own setting for sensitive notifications says ([ADR 0694](../docs/adr/0694-ranyars-private-notifications-are-secret-ones-under-a-short-line.md)), and tapping it opens Needs you, the Board or the Artifact at that item once the app is unlocked.
With no push service at all, the phone checks with your laptops every 15 minutes or more.

## Updates

**Settings** › **Updates** shows the installed version and the update channel, **Stable releases** or **Dev builds as well** (`update.channel`), and has a **Check for updates** button.
The app also checks the channel's GitHub releases every six hours ([ADR 0521](../docs/adr/0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md)).
It reads the release's `SHA256SUMS` first and downloads `istaryo-ranyar-arm64.apk` only when it lists the APK's checksum; it offers the APK only when the file matches that checksum, its version code is its release's and newer, and it is signed with the installed app's certificate.
It shows there why it refused any other APK.
Installing asks you in the app and then in Android's installer. The first time, Android also asks you to allow installs from Ranyar.
On a phone with the Play Store, Play Protect may then show "App scan recommended" for the sideloaded update; you choose there whether Google scans it first or it installs without scanning.

## Check the app

Run `./gradlew testArm64DebugUnitTest lintArm64Debug` here and `python scripts/run-tests.py -j 2 test_android_satellite test_android_satellite_dispatch test_android_satellite_share test_android_satellite_home test_live_link_home test_satellite_sync` from the repository root.
Run `npm run test:e2e -- --workers=2 tests/satellite.spec.ts tests/satellite-ask.spec.ts tests/sync.spec.ts` in `imprint/ui` after the dashboard build with Playwright Chromium installed.
On a test device, background and reopen the app, cancel an agent answer, verify it is still pending on the laptop, then retry and confirm.
For dictation, speak several sentences into a Note with pauses of a few seconds and of a minute, type between them, and look for lost or repeated words and for a sound at each turn; then stop, lock the device while speaking, and try to dictate during a recording.
The unit tests play the recognizer's part, so only a device shows what its recognizer does.
To give an emulator's microphone speech on Linux, load a PulseAudio null sink, start the emulator with `-allow-host-audio` and `PULSE_SOURCE=<sink>.monitor`, and play audio into the sink.
Use the windowed emulator (`-qt-hide-window` hides it): the headless binary that `-no-window` starts has no PulseAudio.
The app's window is secure, so `adb screencap` shows it blank; a debug build's WebView can be captured through its DevTools socket instead.
Check a change from each side with the relay disconnected and reconnected.
The foreground service stops when the app leaves the screen.
Android schedules periodic sync with a network constraint and a minimum interval of 15 minutes, so delivery while closed can take longer.
See [the Android host decision](../docs/adr/0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) for what the lock protects.

To test push and updates on an emulator without public services, run a relay with `--push-credentials`, `--push-key` and `--push-host localhost:8433`, and a stand-in releases API.
Build with `-PistaryoPushGateway=http://localhost:8433` and `-PistaryoDebugReleasesApi=http://localhost:PORT/repos/alexandruleca/istaryo`, then forward both ports with `adb reverse`.
Debug builds allow cleartext HTTP to `localhost` and `127.0.0.1` only.
On the sending laptop, add the gateway's host to `sync.push_hosts`.
`adb shell dumpsys deviceidle force-idle` puts the device into Doze.
`adb shell dumpsys activity service com.google.android.gms/.gcm.GcmService` shows when Google Play services received and passed on each FCM message.
On a Google Play image, Play Protect may ask to scan an APK it has not seen before it installs an update; a `google_apis` image has no Play Store and does not ask.
