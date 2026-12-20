---
title: ADR 0536 — The Android app is named Ranyar, and each 1.x release carries its APK under both names
description: The Android app's launcher label is Ranyar and it names itself Istaryo Ranyar in full, with its package id unchanged; releases publish istaryo-ranyar-arm64.apk and, through every 1.x release, the same signed file as istaryo-android-arm64.apk with both in SHA256SUMS, and the updater looks for the new name first and falls back to the old one.
---

- Status: Accepted
- Date: 2026-12-20
- Amends:
  - [ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md) — the APK's asset name: `istaryo-ranyar-arm64.apk`, with the same file also attached as `istaryo-android-arm64.apk` in every 1.x release
  - [ADR 0521](0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md) — which asset the phone downloads: the new name first, the old one as a fallback, checked against the `SHA256SUMS` line under the name it downloaded
- Related: [ADR 0517](0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md) (the release key and the test build), [Istaryo Ranyar](../android.md), [building](../building.md#android-app)

## Context

On 2026-12-20 the person asked for the Android app to be named Ranyar and shown on the website as "Istaryo Ranyar", as Istaryo Forge and Istaryo Imprint are (Task T-236ps).
Until then the app's launcher label was "Istaryo", the docs called it "Istaryo for Android", and every release was to carry it as `istaryo-android-arm64.apk` ([ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)).

The updater on `dev` (`Releases.APK` in `android/app/src/main/kotlin/com/istaryo/satellite/Updates.kt`) takes a release only when it has an asset of exactly that name and a `SHA256SUMS` line for it ([ADR 0521](0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md)).
No published release carried an APK yet: on 2026-12-20, GitHub's releases API listed none for v1.0.0-dev.1 or the releases before it.
But a release published from `dev` before the rename lands would carry the APK under the old name, and the app it installs would never see a release that carried only a new name: it would stay on its build until the person reinstalled by hand.

The package id `com.istaryo.satellite` is what installs, the Firebase registration ([ADR 0520](0520-the-fcm-client-configuration-enters-the-build-from-a-git-ignored-file-or-a-ci-secret.md)) and Android's same-signer update check are tied to.

## Decision

**The name.**
The app's launcher label (`app_name`) is **Ranyar**, because "Istaryo Ranyar" is cut short under a launcher icon.
Where the app names itself in full, as in its update status, update dialog and update notification and the version line on Devices, it says **Istaryo Ranyar**.
Where a short message names it, or sends the person to find it among Android's apps, it uses the label: "Unlock Ranyar", "Open Ranyar to install the update", "Allow Ranyar to install apps".
The website, the docs and the dashboard's pairing QR call it Istaryo Ranyar, the Android app.
The package id stays `com.istaryo.satellite`, and so do the signing key and the Firebase registration.

**The asset names.**
A release's APK is `istaryo-ranyar-arm64.apk`; a test build's is `istaryo-ranyar-arm64-test.apk`.
Every 1.x release also attaches the same signed file as `istaryo-android-arm64.apk`: `publish` copies it under that name before it checks the asset set, and `SHA256SUMS` lists both names with the same checksum.

**The updater.**
The app knows both names, `istaryo-ranyar-arm64.apk` first.
Of a release's APK assets it downloads the first that the release's `SHA256SUMS` lists exactly once, and checks the file against that line, so the checksum is always the one listed under the name it downloaded.
A release made before the rename, which carries only the old name, still updates a phone, and so does a release whose `SHA256SUMS` lists only one of the two.

**When the old name stops.**
Releases keep the old name at least until 2.0.
Dropping it needs a release that has carried the new updater for long enough that phones still looking only for the old name are not expected; that is decided, with the updater's fallback, in a later record.

## Rejected alternatives

- **"Istaryo Ranyar" as the launcher label.** Android cuts a label of that length under the icon.
- **A new package id for the new name.** The app would install beside the old one instead of updating it, lose its Firebase registration and need its pairings made again.
- **Only the new asset name from the next release.** An app installed from a release made before the rename looks only for `istaryo-android-arm64.apk` and would never update by itself. Whether any such release will exist depends on when this change lands, and attaching the file twice costs only release storage.
- **Renaming in the updater only, keeping the old asset name.** The file name is what the person downloads and sees, and the person asked for the APK to carry the name.

## Consequences

- An app installed from any release, made before the rename or after, finds the next release's APK, and from this change on looks for the new name first.
- Each 1.x release carries one APK twice; the spike's release APK was 25.3 MiB ([the spike's report](../evidence/2026-12-19-android-spike.md)).
- The website's download link finds `istaryo-ranyar-arm64.apk`, or `istaryo-android-arm64.apk` in a stable release made before the rename.
- `rootProject.name` in `android/settings.gradle.kts` stays `istaryo-android`; it is not shown to anyone and the build does not depend on it.
- Strings that name Istaryo as the destination, such as the share target "Save to Istaryo", are unchanged, since the share goes to the person's memory on their laptop.

## Invalidation conditions

- If no phone that looks only for `istaryo-android-arm64.apk` is expected any more (from 2.0 at the earliest), then `publish` stops attaching the old name, and a record says when.
- If the app moves to Google Play as its main channel ([ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)), then the listing's name follows this record, and the asset names matter only for sideloaded installs.
- If Android stops cutting labels of "Istaryo Ranyar"'s length on common launchers, then the launcher label can become the full name without changing the package or the assets.

## Validation

Executed on 2026-12-20 in WSL (Linux) on the branch of Task T-236ps:

- `tests/test_android_release.py`: the release and test APK names the signing job checks and uploads; that `publish` requires both names; and, running the `publish` check step's own script in a temporary folder with stand-in assets, that it attaches the release APK under both names with the same checksum in `SHA256SUMS`, and fails without writing `SHA256SUMS` when the release APK is missing.
- `site/scripts/android-app.test.mjs`: the website's link picks the new name in a release that carries both, the old name in a release made before the rename, and the releases page when no stable release carries either.
- The site's `npm run build`.

- `UpdateTest` in `PushUpdateTest.kt` (the name order, the fallback to the old name, a `SHA256SUMS` that lists only one of the two, a release that carries only the new name), compiled with the Gradle cache's Kotlin 2.2.21 compiler and run with JUnit 4.13.2 and org.json 20240303 outside Gradle: its 6 tests passed, and dropping the old name from the list or swapping the order made them fail.
- `Updates.kt` compiled against Android 36's `android.jar` and WorkManager 2.9.1, with stand-ins for the app's other classes.

The Gradle build, its lint and the app's whole unit test task run only in the release workflow's `android` job.
GitHub's releases API, read on 2026-12-20, listed no APK asset in v1.0.0-dev.1 or the nine releases before it.
Not run: a phone with a release-signed app updating to a release that carries both names, since no such app exists yet, and how a launcher shows the label "Ranyar".
