---
title: ADR 0520 — The FCM client configuration enters the build from a git-ignored file or a CI secret
description: Gradle reads Firebase's four client values for com.istaryo.satellite from a google-services.json named by a build property or local.properties, or in release CI from the ANDROID_FIREBASE_CONFIG secret, and initialises Firebase in code; a build without it compiles and runs with FCM off.
---

- Status: Accepted
- Date: 2026-12-19
- Scope: The Android satellite app and its release workflow
- Related: [ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md) (push on the phone), [ADR 0516](0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md) (the release APK), [ADR 0517](0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md) (the signing secrets), [building](../building.md#android-app)

## Context

FCM needs the Firebase project's client values in the app: the application id, an API key, the project id and the sender id.
Firebase delivers them as `google-services.json`, which the Google services Gradle plugin expects in the app's source folder.
The repository is public. The file sits git-ignored outside the tree, and the task forbids committing or copying it into the repository.
Contributors and forks have no Firebase project, so their builds have to work without one.

## Decision

Gradle reads the file named by `-PistaryoFirebaseConfig=FILE`, or by `istaryo.firebaseConfig=FILE` in the git-ignored `local.properties`.
It takes only the client entry for `com.istaryo.satellite` and writes the four values to `BuildConfig`.
Each value must match `[A-Za-z0-9:._-]{1,200}`, and a build error names the problem without quoting any value.
The Google services plugin is not used. The app initialises Firebase in code (`FirebaseOptions`) when it starts, and only when the application id is present.
Without the file, the APK builds and runs with FCM off, using UnifiedPush and polling ([ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md)).

Release CI takes the whole JSON from the repository secret `ANDROID_FIREBASE_CONFIG`.
`build-release.yml` passes it to `android-apk.yml` for dev and stable releases alike, as an optional secret.
The build step writes it with mode 0600 under the runner's temporary folder and copies it into the build container only. A trap removes it when the step ends.
When the secret is missing, the job prints a notice and builds the APK without FCM.
It is not a signing secret: the signing step and its container never see it ([ADR 0517](0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md)).

## Rejected alternatives

- **The Google services plugin.** It needs the file inside the app's source folder, where `git add -A` could commit it, and it generates resources the build does not otherwise need.
- **Committing the configuration.** Google describes the API key as an identifier rather than a secret, but the task forbids it, and a fork would then send to the owner's Firebase project.
- **Fetching the configuration at runtime.** That needs a server to ask before push can work, and the gateway is meant to keep nothing.

## Consequences

- The four values end up inside the released APK, as they do in every Firebase app. They identify the project; Google Cloud API key restrictions limit what the key can be used for.
- A fork or a self-built APK has no FCM until its builder adds their own Firebase project and runs a gateway with that project's credentials.
- `tests/test_android_release.py` checks that the secret reaches only the build container and that the workflow removes it.

## Invalidation conditions

- If Firebase stops supporting initialisation from code, then the build has to generate the plugin's resources itself.
- If the repository becomes private, or Play App Signing builds the app elsewhere, then the configuration source should be revisited.

## Validation

- `./gradlew assembleArm64Debug` succeeds with and without `-PistaryoFirebaseConfig`, as does `assembleArm64Release` with it, and the build logs do not contain the values.
- The FCM build registered with FCM on the emulator and received messages.
- The build without the configuration started without FCM and registered through UnifiedPush instead (see [ADR 0519](0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md)).
- `actionlint` 1.7.12 passes on both workflows, and `tests/test_android_release.py` passes.
- The `ANDROID_FIREBASE_CONFIG` repository secret is set; `tests/test_android_release.py::test_the_firebase_config_reaches_only_the_build_container_and_is_removed` covers how the workflow handles it.
- Not run: a release workflow with the secret set, which waits for the Feature on `dev` (Task T-679g4).
