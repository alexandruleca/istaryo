---
title: ADR 0536 — The Android app is named Ranyar, and each release carries its APK as istaryo-ranyar-arm64.apk
description: The Android app's launcher label is Ranyar and it names itself Istaryo Ranyar in full, with its package id unchanged; every release attaches its APK as istaryo-ranyar-arm64.apk, under no other name, and the updater looks only for that name.
---

- Status: Accepted
- Date: 2026-12-20
- Amends:
  - [ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md) — the APK's asset name: `istaryo-ranyar-arm64.apk` instead of `istaryo-android-arm64.apk`
  - [ADR 0521](0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md) — the asset the phone downloads, `istaryo-ranyar-arm64.apk`, after reading its line in `SHA256SUMS`
- Related: [ADR 0517](0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md) (the release key and the test build), [ADR 0520](0520-the-fcm-client-configuration-enters-the-build-from-a-git-ignored-file-or-a-ci-secret.md) (the Firebase configuration), [Istaryo Ranyar](../android.md), [building](../building.md#android-app)

## Context

On 2026-12-20 the person asked for the Android app to be named Ranyar and shown on the website as "Istaryo Ranyar", as Istaryo Forge and Istaryo Imprint are (Task T-236ps).
Until then the app's launcher label was "Istaryo", the docs called it "Istaryo for Android", and [ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md) had every release carry it as `istaryo-android-arm64.apk`, the only name the updater looks for ([ADR 0521](0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md)).

No release ever carried that file.
On 2026-12-20, GitHub's releases API listed no APK in any release from v0.77.0 to v1.0.0-dev.1: the Android Feature reached `dev` that day.
The only installations are debug builds put on a test tablet with adb, signed with a debug key, which an update signed with the release key could not replace anyway.
So no installed app looks for `istaryo-android-arm64.apk`, and nothing needs it after the rename.

The package id `com.istaryo.satellite` is what installs, the Firebase registration and Android's same-signer update check are tied to.

## Decision

**The name.**
The app's launcher label (`app_name`) is **Ranyar**, because "Istaryo Ranyar" is cut short under a launcher icon.
Where the app names itself in full, as in its update status, update dialog and update notification and the version line on Devices, it says **Istaryo Ranyar**.
Where a short message names it, or sends the person to find it among Android's apps, it uses the label: "Unlock Ranyar", "Open Ranyar to install the update", "Allow Ranyar to install apps".
The website, the docs and the dashboard's pairing QR call it Istaryo Ranyar, the Android app.
The package id stays `com.istaryo.satellite`, and so do the signing key and the Firebase registration.

**The asset name.**
A release's APK is `istaryo-ranyar-arm64.apk`, and a test build's is `istaryo-ranyar-arm64-test.apk`.
`publish` requires `istaryo-ranyar-arm64.apk`, attaches it under no other name, and `SHA256SUMS` lists it once.
The updater looks for that name only.
It reads the release's `SHA256SUMS` before downloading and refuses the release, without downloading, when it does not list the APK exactly once.
The website's download link looks for the same name.

## Rejected alternatives

- **"Istaryo Ranyar" as the launcher label.** Android cuts a label of that length under the icon.
- **A new package id for the new name.** The app would install beside the old one instead of updating it, lose its Firebase registration and need its pairings made again.
- **Attaching the APK under both names through 1.x, with an updater that falls back to the old one.** This was built first on the Task's branch. It protects only apps installed from a release that carried the old name, and no release ever did, so it would have carried a duplicate APK in every release and a second code path in the updater for nobody.

## Consequences

- The first release with an APK carries it as `istaryo-ranyar-arm64.apk`, and every later release under the same name, so every release-signed installation finds its updates.
- A release cut from `dev` before this change lands would carry the APK under the old name, and the apps installed from it would not find later releases; land this before the next release.
- `rootProject.name` in `android/settings.gradle.kts` stays `istaryo-android`; nobody sees it and the build does not depend on it.
- Strings that name Istaryo as the destination, such as the share target "Save to Istaryo", are unchanged, since the share goes to the person's memory on their laptop.

## Invalidation conditions

- If the APK is ever published under another name, then apps that look for this one stop finding their updates, and that change needs a record with its own transition.
- If the app moves to Google Play as its main channel ([ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)), then the listing's name follows this record, and the asset name matters only for sideloaded installs.
- If Android stops cutting labels of "Istaryo Ranyar"'s length on common launchers, then the launcher label can become the full name without changing the package or the asset.

## Validation

Executed on 2026-12-20 in WSL (Linux) on the branch of Task T-236ps:

- GitHub's releases API listed no APK asset in v1.0.0-dev.1 or the releases before it.
- `tests/test_android_release.py`: the release and test APK names the signing job checks and uploads; that `publish` requires `istaryo-ranyar-arm64.apk` and no other APK; and, running the `publish` check step's own script in a temporary folder with stand-in assets, that `SHA256SUMS` lists that one APK once with its checksum, and that the step fails without writing `SHA256SUMS` when the APK is missing.
- `site/scripts/android-app.test.mjs`: the website's link is the newest stable release's `istaryo-ranyar-arm64.apk`, ignores a release that carries only `istaryo-android-arm64.apk`, and opens the releases page when no stable release carries the APK.
- The site's `npm run build`.
- `UpdateTest` in `PushUpdateTest.kt` (the asset match, which ignores other APK names, the checksum lines and the refusal reasons), compiled with the Gradle cache's Kotlin 2.2.21 compiler and run with JUnit 4.13.2 and org.json 20240303 outside Gradle: its 5 tests passed, and restoring the old name or matching asset names by prefix made them fail.
- `Updates.kt` compiled against Android 36's `android.jar` and WorkManager 2.9.1, with stand-ins for the app's other classes.

The Gradle build, its lint and the app's whole unit test task run only in the release workflow's `android` job.
Not run: a release-signed app updating to a release, since no such app exists yet, and how a launcher shows the label "Ranyar".
