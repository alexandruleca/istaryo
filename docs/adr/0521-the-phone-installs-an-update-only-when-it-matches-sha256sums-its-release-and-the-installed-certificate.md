---
title: ADR 0521 — The phone installs an update only when it matches SHA256SUMS, its release and the installed certificate
description: The Android app checks the GitHub releases of its update channel every six hours, downloads the APK, refuses it unless SHA256SUMS lists its checksum, its package and version code are its release's and newer, and its signing certificates are the installed app's, and installs it through PackageInstaller after the person confirms in the app and in Android's installer.
---

- Status: Amended
- Date: 2026-12-19
- Scope: The Android satellite app
- Amended by: [ADR 0536](0536-the-android-app-is-named-ranyar-and-each-1x-release-carries-its-apk-under-both-names.md) — which asset the phone downloads: the new name first, the old one as a fallback, checked against the `SHA256SUMS` line under the name it downloaded
- Related: [ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md) (the APK in each release and its version code), [ADR 0517](0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md) (the release key), [ADR 0108](0108-installations-opt-in-to-dev-builds-in-settings.md) (the update channel)

## Context

[ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md) attaches `istaryo-android-arm64.apk` and its line in `SHA256SUMS` to every release, and says the app offers updates on its channel.
Outside a store, the app itself has to find, verify and install updates.
Android refuses an update signed with another key, but only after the person has confirmed, and with a generic error. Android's check also does not catch a mismatched asset, an older build or another package.

## Decision

**Where and when.**
The app reads `update.channel` (`stable` or `dev`) from its settings, as a desktop does.
A stable check asks the GitHub API for `releases/latest`, skipping prereleases and `-dev.` tags. A dev check reads the last 30 releases.
The highest version code wins, using [ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)'s formula.
The source is `alexandruleca/istaryo` in every release build; only a debug build can point elsewhere (`-PistaryoDebugReleasesApi`), for tests.
WorkManager checks every six hours when a network is available and the battery is not low. Devices also has a "Check for updates" button and a channel picker.

**What must match.**
The APK downloads into no-backup storage, up to 64 MB, and is hashed as it arrives.
`SHA256SUMS` must list exactly one checksum of 64 hexadecimal characters for the asset, and the checksum must match.
Android must be able to read the file as an APK. Its package must be `com.istaryo.satellite`, its version code must equal the tag's and be higher than the installed one, and its set of signing-certificate SHA-256 digests must equal the installed app's.
Any mismatch deletes the file. Devices then shows "Refused *version*: *reason*", and the app logs the same.

**How it installs.**
A matching APK is offered in Devices and with a notification.
Installing takes the person's confirmation in the app, then Android's permission to install from this app (asked once), then Android's own installer prompt (`USER_ACTION_REQUIRED` from Android 12).
The app hashes the file again while streaming it into the `PackageInstaller` session, and abandons the session if the checksum changed.

## Rejected alternatives

- **HTTPS alone.** It protects the transfer but not against a mismatched or truncated asset. `SHA256SUMS` is the check the desktop updater already makes.
- **Leaving the certificate check to Android.** The person would confirm first and then get a generic failure, and an older build or another package signed with the same key would pass.
- **Installing without asking.** Android requires the person's action for an app that is not a store, and an unattended install would replace the app that guards the pair secrets.

## Consequences

- An update needs two taps and, the first time, a settings toggle.
- `SHA256SUMS` comes from the same release as the APK. It catches corrupted, truncated or swapped assets. Against someone who can edit the release, the certificate check is the protection, because they would also need the release key.
- A phone that switches from dev to stable stays on its dev build until a stable release has a higher version code.

## Invalidation conditions

- If the app ships through a store, then updates come from the store and this path is limited to sideloaded installs.
- If releases stop carrying `SHA256SUMS` or start signing with a rotated key (APK signature scheme v3 rotation), then the certificate comparison has to accept the rotation lineage.

## Validation

- JVM unit tests (`UpdateTest`): version codes match ADR 0516's examples; channel picks skip drafts, prereleases and `-dev.` tags on stable; checksum lines are read exactly as the desktop reads them; every refusal reason is reported.
- Emulator (Pixel 9 image, Android 16, Google Play services, 2026-12-19), checked against a stand-in release server:
  - SHA256SUMS listing another checksum: "Refused 0.0.1: its SHA-256 does not match SHA256SUMS".
  - The same APK re-signed with a throwaway key: "Refused 0.0.1: it is signed with another certificate".
  - The matching APK: Devices offered "Install 0.0.1"; the app asked "Update Istaryo to 0.0.1?"; Android opened its install-from-this-source setting; and after the toggle, Android's installer asked "Do you want to update this app?", which the run accepted.
    Google Play Protect then asked to upload the unrecognised APK for a scan. The run declined, so the install ended with status 3 (aborted), and the app reported it.
  - With an update ready, "Check for updates" queried the releases again and reported the ready update again.
- Emulator without the Play Store (`android-36;google_apis;x86_64`, Android 16, the arm64-v8a APK through ARM translation, `primaryCpuAbi=arm64-v8a`), 2026-12-19:
  - Both refusals came out the same: "its SHA-256 does not match SHA256SUMS" and "it is signed with another certificate".
  - The matching APK: "Install 0.0.1", then "Update Istaryo to 0.0.1?", then Android's "Do you want to update this app?", which the run accepted at 20:20:19. No Play Protect step followed.
    The app logged "Update installed", and `dumpsys package` showed `versionName=0.0.1`, `versionCode=199`, `lastUpdateTime=2026-12-19 20:20:18`.
    The app reopened on 0.0.1, and Devices read "Istaryo 0.0.1 is installed" with the download removed.
- Not run: a physical arm64 phone, and an update between two real prereleases (Task T-679g4).
