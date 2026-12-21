---
title: ADR 0553 — The phone serves an Artifact's files to its frames under a per-Version key, at an opaque origin
description: Ranyar's loopback dashboard serves each Version's files read only at an address holding an HMAC of the Artifact and Version under a secret drawn at each unlock, with the desktop origin's policy and the sandbox allow-scripts, so the viewer's frames run an Artifact's scripts without reaching the page, its API or another Version.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: Checked by the phone's Python server in `tests/test_android_satellite.py` and by the satellite page in Playwright with a fake server; the WebView's handling of the frames and the packaged `deck.js` and `canvas.js` wait for the tablet check (Task T-7v3qd).
- Related: [ADR 0407](0407-artifacts-run-on-a-second-loopback-origin-in-a-sandbox.md) (the desktop's Artifact origin, whose policy this reuses), [ADR 0457](0457-a-deck-is-html-slides-shown-one-at-a-time.md) (`deck.js` and the speaker notes), [ADR 0487](0487-the-dashboard-draws-a-canvas-and-runs-the-screens-in-view.md) (a canvas's screens), [ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) (the phone's loopback dashboard), [ADR 0537](0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md) (the app's shell), [Android](../android.md#what-the-phone-does), [Artifacts](../artifacts.md#the-sandbox)

## Context

Until now Ranyar showed an Artifact as one file at a time: the page's `read/artifact` returned the file's text and the viewer put it in an `<iframe sandbox="" srcdoc>`.
No script ran, so a deck could not move between slides, a canvas could not draw its screens, a page's interactive parts did nothing, and a page's own CSS, scripts and images in other files never loaded.
The Versions the satellite listed had `view: null`, since the phone has no Artifact origin.

Task T-x3qvx asked for the desktop's viewer on the phone and tablet: a deck one slide at a time with swipe and Previous and Next, a canvas with its screens, and pages, diagrams, drawings and images by Kind.
The desktop does this with frames on its second loopback origin ([ADR 0407](0407-artifacts-run-on-a-second-loopback-origin-in-a-sandbox.md)): a token in the address, a content security policy limiting what the page loads, and a sandbox without `allow-same-origin`, so the page's scripts run at an opaque origin that cannot read the dashboard or its API.

The phone's constraints differ:

- Its WebView (`MainActivity.kt`) answers every request outside the dashboard's own origin with an empty response, and stopped every navigation.
- The dashboard's POST routes (`/api/satellite/{read,change,ask,note}/…`) need the dashboard token header and the page's own `Origin` ([ADR 0518](0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md)).
- Another app on the phone can reach the loopback port, so an address must not be guessable.
- The app's prompt bridge (`onJsPrompt`) answers only the page's exact address in the main frame.
- The phone ships only Imprint's Python files through Chaquopy, without pygments or markdown-it, so the desktop's viewer pages for documents and code cannot render there.

## Decision

The phone's dashboard serves each Version's files to the viewer's frames itself:

- **One read-only route on the page's own server.** `GET /artifact/<key>/<artifact>/<version>/<path>` (`satellite_files.py`), where `key` is the HMAC-SHA256 of `<artifact>/<version>` under 32 random bytes drawn at each unlock and never sent.
  Only `read/artifact`'s answer names an address: each Version's `view` is its entry's.
  The route answers only GET, needs no token, sets no cookie, and serves a file only when the key matches, the ids name that exact Artifact and Version, the Version is not pruned, and the path is one of the Version's own files after `files.clean_path`.
  Anything else is 404; a file still on its way from a laptop is 503; a pruned Version is 410.
  The speaker notes (`notes.json`) are never among those files.
- **Every answer is inert to the page.** Each carries `origin.policy` with the Version's folder as its own, the page's origin as `frame-ancestors`, and the sandbox `allow-scripts`, plus `nosniff`, `no-referrer` and `no-store`.
  The page frames it with `sandbox="allow-scripts"` and no `allow-same-origin` too, so the Artifact's scripts run at an opaque origin even if it is opened on its own.
  Its requests then carry `Origin: null` and no token, which the API refuses; `connect-src` keeps its fetches to its own Version's folder; without `allow-modals` it cannot call `prompt()`, the app's bridge.
- **As on the desktop.** A deck's entry opened as a document gets `deck.js`, a canvas screen played as a prototype gets `canvas.js`, and `?view` of an SVG, image or diagram entry is Imprint's viewer page around it (`origin.py`, `render.view`, packaged in the APK).
  The phone renders documents and code in the page from `read/artifact`'s text.
  The desktop's deck and canvas stages read the speaker notes and the board through `read/artifact`, never through the frame's server.
- **The WebView lets just this through.** `PageLoads.kt` lets a frame, never the page, navigate among `/artifact/` addresses, and fetches one address outside the origin: the pinned Mermaid that diagrams draw with (`render.MERMAID_URL`, which its integrity hash checks).

## Rejected alternatives

- **A second loopback listener, as on the desktop:** the WebView would have to let a second origin through `shouldInterceptRequest`, the page's own policy would have to frame it, and both would follow its port; the sandbox header already gives the frames an opaque origin on the page's port, and a per-Version key in the path does what the desktop's per-process token does.
- **Keep `srcdoc` and inline every file:** a page's other files, a deck's script and a canvas's screens would need rewriting into one document, and `srcdoc` inherits the page's origin unless sandboxed, where relative paths no longer resolve.
- **One key per unlock for every Version, as the desktop's token:** a frame that knows its own address could then name any other Version's files on the phone; a key per Version keeps each Artifact to its own.
- **Render documents and code on the phone's server:** it needs pygments and markdown-it in the APK; the page already ships a Markdown renderer.

## Consequences

- Decks, canvases, pages, drawings, pictures and diagrams run on the phone and tablet as on the desktop, scripts and their own files included.
- An address works only until the app locks: the next unlock draws a new secret, so the page reads `read/artifact` again, as it does on opening a Version.
- A page that loads a library from cdnjs, jsDelivr, unpkg or Google Fonts runs without it on the phone: the WebView fetches nothing outside its origin but the pinned Mermaid.
- A diagram draws only while the phone reaches jsDelivr.
- The route adds one GET branch to the dashboard's handler, under the same Host check; the POST API is unchanged.
- `origin.py` gains `with_canvas_script`, shared by the desktop's origin and the phone's route.

## Invalidation conditions

- If Android's WebView stops applying a response's `sandbox` directive or the frame's `sandbox` attribute to a subframe, then the frames would share the page's origin: serve them from a second listener instead.
- If people need Artifacts that load libraries from the allowed CDNs on the phone, then let the WebView fetch those hosts for frames, or bundle the libraries with the Version.
- If the phone ships pygments and markdown-it, then serve documents and code through `render.view` like the other Kinds, so they look as on the desktop.

## Validation

- `tests/test_android_satellite.py` starts the phone's dashboard over a disposable data folder and checks that a Version's files are served with the policy, `sandbox allow-scripts` without `allow-same-origin`, `nosniff`, `no-referrer` and `no-store`; that a POST from the frame's `Origin: null` to `read` or `change` gets 403 and adds no Comment; that `notes.json`, path traversal, a missing file, another Version or Artifact under the same key, a version number, a wrong or uppercase key and a key from another unlock all get 404; that `deck.js` goes only into a deck's entry opened as a document, `canvas.js` only into a screen played as a prototype, and `?view` of a diagram or drawing is the viewer page; and that a file still on its way gets 503.
- `imprint/ui/tests/satellite-artifact-viewer.spec.ts` (Playwright) checks the page's frames carry `sandbox="allow-scripts"`, that a page's script cannot reach the page around it, and that the speaker notes come from `read/artifact`, never from the file route.
- `SatelliteTest.kt` checks `PageLoads`: the page's origin and the pinned Mermaid load, nothing else does, and only a frame moves, among `/artifact/` addresses.
- Not yet run on a device: the WebView's handling of the frames, their navigation and Mermaid, and the APK's packaging of `deck.js` and `canvas.js` (Task T-7v3qd).
