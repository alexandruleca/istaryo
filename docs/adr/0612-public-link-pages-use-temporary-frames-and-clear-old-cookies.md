---
title: ADR 0612 — Public link pages use temporary frames and clear old cookies
description: Isolate the page from the visitor's ordinary cookie jar where the browser supports it and clean up earlier visits without signing visitors out of sibling services.
---

- Status: Accepted
- Date: 2026-12-25
- Scope: The external and embedded Public link viewers, including Canvas screens and Presentation replay.
- Amends: [ADR 0432](0432-the-relay-and-public-links-move-to-quentistaryo-com.md) — reduce cookie sharing before a public suffix entry
- Related: [ADR 0412](0412-public-links-pass-through-a-relay-that-keeps-nothing.md), [ADR 0611](0611-public-links-open-at-a-path-on-the-share-domain.md)

## Context

The person wants the viewer to remove cookies a shared Artifact might set.
Each link has its own page host, but a page could use a parent-domain cookie that other links receive.
The page needs its own origin for its service worker and file cache.

## Decision

Set [credentialless](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/IFrame_credentialless) before loading each page, Canvas screen and Presentation replica.
Supporting browsers give these frames temporary storage scoped to the top-level document.
Keep the viewer's own controls and preferences outside that partition.

The trusted page bootstrap expires script-visible host cookies at the root path without setting a Domain attribute.
When using temporary frames, first run that bootstrap in an ordinary hidden frame so it can also clean up earlier visits.
Send no Artifact bytes to that cleanup frame.
On an ended link the ordinary bootstrap also removes the old file cache and service worker.

Before any Artifact HTML runs, suppress ordinary reads and writes through `document.cookie` and hide the window's Cookie Store API.
This also covers browsers that ignore the frame attribute.
Code in the same JavaScript realm cannot provide browser-enforced isolation.

## Rejected alternatives

[Clear-Site-Data with the cookies directive](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Clear-Site-Data) would also clear cookies and HTTP authentication across the registered domain, including unrelated services.
Expiring every parent-domain cookie by name cannot distinguish earlier Artifact writes from a visitor's existing cookies.
Removing the page's origin would prevent the service worker from serving its files.

## Consequences

Opening a link in a supporting browser can require an extra bootstrap load.
The cleanup waits at most three seconds before opening the isolated page.
Old cookies restricted to other paths, HTTP-only cookies and parent-domain cookies can remain.
An unsupported browser still relies on the page-level guard and the existing sandbox.
The viewer cannot erase another site's cookies.

## Invalidation conditions

If a browser supports temporary frames without the worker and cache needed for the page, revisit the file transport before enabling that combination.
If the share domain becomes a public suffix, reassess the scope of any browser-enforced cookie cleanup.

## Validation

On Linux, Chromium opened external and embedded links, loaded page files and rendered a Presentation in temporary frames.
The browser tests checked host cookie removal, preservation of same-named sibling and parent cookies, first-script writes and an HTML page encoded as UTF-16.
The external viewer test also exercised the fallback with Chromium's temporary frame feature disabled.
Native Safari, Firefox, Windows and macOS remain unverified.
