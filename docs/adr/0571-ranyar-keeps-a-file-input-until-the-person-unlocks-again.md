---
title: ADR 0571 — Ranyar keeps a file input until the person unlocks again
description: A stopped Activity with a pending picker hides the page and blocks dashboard requests until a fresh unlock lets it deliver the result to the original WebView.
---

- Status: Accepted
- Date: 2026-12-22
- Scope: Ranyar's Android file chooser
- Amends: [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) — what survives a stop while the picker owns a pending file input
- Related: [ADR 0553](0553-the-phone-serves-an-artifacts-files-to-its-frames-under-a-per-version-key-at-an-opaque-origin.md), [Ask](../android.md#ask-a-laptop-search-chat-and-echo)

## Context

The owner wanted to attach a picture or file on the tablet.
Android can stop the Activity while a document picker or camera is in front.
Destroying the WebView then loses both the draft and the callback that can supply files to it.
The [WebChromeClient callback](https://developer.android.com/reference/android/webkit/WebChromeClient#onShowFileChooser(android.webkit.WebView,%20android.webkit.ValueCallback,%20android.webkit.WebChromeClient.FileChooserParams)) identifies a WebView but gives no calling frame URL.

## Decision

Only the current dashboard WebView at the satellite page can open a picker.
The host marks file inputs in the top document with a random MIME type per WebView and removes it from the types passed to Android.
An opaque Artifact frame cannot read the marker or send a click through the parent document.
The picker allows several files.
For images it can also offer capture to a temporary file under the app's cache through a private FileProvider.
The scanner already declares camera permission, so the app requests it before offering capture and still offers files on denial.

Only while a file callback is pending, the first stop hides and pauses that WebView and blocks new dashboard requests.
The secure window stays in force, pending confirmations are invalidated and the foreground sync service stops as usual.
A fresh authentication restores that page and releases the pending result.
Cancellation or replacement answers the old callback with null.
A failed unlock, another stop before unlock or destruction of the Activity closes the dashboard.

## Rejected alternatives

- Reopening the dashboard as after a QR scan would give a new page no way to complete the original input.
- Skipping authentication on return would let someone who took the device during the pick open the dashboard.
- Checking only the top URL would also admit an Artifact's file input in the same WebView.

## Consequences

The person may have to unlock again after a pick.
A successful camera capture stays in cache until the WebView finishes reading it or the dashboard closes.
The next Activity clears captures left by process death.
Android killing the process still loses the draft.

## Invalidation conditions

If WebView identifies the calling frame reliably in the chooser callback, replace the extra accept type with a check of that identity.

## Validation

Headless Chromium on Linux exercised the marker on repeated and detached inputs and its absence in a sandboxed frame.
The arm64 debug JVM tests exercised accept types, cancellation, replacement and results pending unlock.
The Python tests verified that the suspended dashboard rejects requests even with its token.
Android's system picker, camera and authentication on a device remain unverified.
