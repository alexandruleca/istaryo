---
title: ADR 0534 — The controller page is served on the viewer's remote host and reaches only its relays
description: The controller page lives at https://remote.<viewer suffix>/remote, served by the independent viewer's gateway from the same pinned release as Public link viewers, and its Content-Security-Policy lets it connect only to the /_remote path of the relays its public address names.
---

- Status: Accepted
- Date: 2026-12-19
- Related: [ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md) (the controller and its pairing; it left the page's name open), [ADR 0506](0506-public-links-open-in-an-independent-viewer.md) (the independent viewer, its pinned releases and its gateway), [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md) (the relay's `/_remote`), [public link viewer](../public-link-viewer.md), [threat model](../threat-model.md#remote-control); Task T-ykma5 of Feature T-cm4yh (remote control)

## Context

[ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md) puts the controller page on the independent viewer's domain and never on the relay, and leaves its name open.
A non-extractable key in IndexedDB and a passkey both belong to one origin, so the page needs one name that does not change.

The names the viewer's domain already has:

- The apex, `quentistaryo.com`, is the relay: Sync, Public link transport and `/_remote` ([ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md)).
  The viewer's Worker routes exclude it ([public link viewer](../public-link-viewer.md#first-deployment-and-routes)).
  Remote control 06 (Task T-d286x) had built pairing URLs on `https://<viewer suffix>`, which is that apex.
- Each Public link has hosts of its own, `v-<id>-<tag>.<suffix>` for its viewer and `…-p.<suffix>` for the Artifact page, whose scripts are the Artifact's ([ADR 0506](0506-public-links-open-in-an-independent-viewer.md)).
- Everything else under `*.quentistaryo.com` reaches the viewer's gateway, which refuses names it does not know.

The gateway serves only files of a release it built itself, each checked against the release's manifest by length, type and SHA-256, and sets each response's Content-Security-Policy.
A v2 viewer already learns its relay from its public query (`?r=`), and its policy names that relay alone.

A page served over HTTPS opens only `wss://` connections, and Chromium asks the person before a public page reaches a private address.
The controller page has to reach the relay a device uses, which may be the person's own: [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md) lets any relay offer `/_remote`.

## Decision

The controller page is served at `https://remote.<viewer suffix>` (`https://remote.quentistaryo.com` in production), by the viewer's gateway, from the same release as Public link viewers.

1. **Its address.** A pairing QR opens `https://remote.<suffix>/remote#v=1&r=…&d=…&t=…` (`remote_controllers.viewer_origin()`).
   The passkey's relying party is that host.
2. **What that host serves.** `/remote` is the page and `/remote-sw.js` its service worker, from the current release, never cached (`Cache-Control: no-store`).
   Its scripts, styles, manifest and icons come from `/.imprint/viewer/<release>/`, immutable, and only files the manifest gives the `remote` role.
   Anything else on that host is a 404, and none of its files is served on a Public link's hosts.
3. **What it may reach.** The page's policy is `default-src 'none'` with scripts, styles, images and the manifest from its release's path only, its worker at `/remote-sw.js` only, no frames, forms or base URL, and `frame-ancestors 'none'`.
   Its `connect-src` names `wss://<relay>/_remote/` for each `r=` in the page's public query and nothing else, or `'none'` without one.
   Each `r=` must be a `wss://` relay with a public DNS name, in its canonical spelling, sorted, once, and at most four; the gateway refuses any other query.
4. **How the page gets that address.** The page asks for itself again with the relays of the QR it was opened with and of the devices it holds keys for, then drops the fragment from the address bar.
   It reserves the QR's relay first, replacing that device's old relay if no other device needs it, then sorts the selected relays for the gateway.
   The device before issuing a QR and the page on reading it both refuse `ws://`, IP addresses and local names.
5. **What it runs.** Plain ES modules with no build step, written for this page, with Live's tokens, wording and per-client logic ported from `imprint/ui`.
   Its service worker caches nothing. It shows an offline notice when a navigation fails, and shows a device's notifications and opens their session ([ADR 0532](0532-remote-sessions-send-encrypted-web-push-when-they-need-the-person-or-finish.md)); the page registers it once for itself and once per paired device for push.

## Rejected alternatives

- **The apex, `quentistaryo.com/remote`.** The apex is the relay, and [ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md) keeps the page away from the relay: a relay that serves it could replace its script.
- **A Public link's host.** Those names change with every link, so neither the key nor the passkey would be found again.
  The Artifact page's host runs the Artifact's own scripts.
- **`connect-src wss:`, or the relay's whole origin.** Any script that got into the page could then send what it decrypts to any server, or use other relay paths such as `/_share`.
  The relays are no secret, since the QR carries them, so naming them in the public address keeps the gateway without state.
- **Only the production relay in the release.** A device on its own relay could not be controlled, though [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md) lets every relay offer `/_remote`.
- **Building the page from Live's React components.** The dashboard is a Next.js export that calls the dashboard's loopback API.
  A viewer release is a list of static files that `scripts/viewer-dist.py` copies and hashes one by one, with no bundler.
  Bundling React and Next into it would add a build toolchain and a large bundle to the code a person has to trust.
- **A service worker that caches the page for offline use.** A cached page keeps running an old release after the gateway has moved on, and without the relay the page can do nothing.

## Consequences

- The viewer's wildcard route must cover `remote.<suffix>`.
  Unlike the apex and `sync`, it is not excluded, and a self-hosted gateway behind a wildcard certificate serves it unchanged.
- The page reaches at most four relays at once and shows that limit as a pairing error if the devices would require a fifth.
- A device whose relay is `ws://`, an IP address or a local name cannot be paired from the page, which says why.
- A browser's key and passkey belong to `remote.<suffix>`: a new viewer suffix means pairing again.
- No other site can use the passkey, Public link pages on the same domain included, since its relying party is the `remote` host itself.
  The page uses no cookies, so a cookie that an Artifact page sets for the whole domain changes nothing for it.
- The gateway sees the relay names in the page's address, as it sees a v2 viewer's relay; [its operations](../public-link-viewer.md#first-deployment-and-routes) keep request URLs out of logs.
- Pairing QR codes from before this change opened the apex; the feature was not released, so none were in use.

## Invalidation conditions

- If a supported phone browser keeps no IndexedDB data or refuses WebAuthn on `remote.<suffix>`, then where the page lives reopens.
- If a person needs to control devices on more than four relays at once, then the gateway's and the page's limit rise together.
- If the viewer's domain gets a public suffix entry, making each subdomain a site of its own, then the cookie argument above no longer matters, and nothing else changes.
- If the gateway stops building releases itself or stops checking each file, then the page's trust follows ADR 0506's, and this record reopens with it.

## Validation

The Task sessions that built and extended the page (T-ykma5, T-x8ysj, T-r5gts, T-ntay2 and T-2vxtz) ran these tests on Linux (WSL, Ubuntu 26.04).
Branch tests ran the Python ones on the self-hosted Linux runner.

- `viewer/gateway.test.mjs`, test "the controller page has its own origin, this release only and no connection but its relays":
  - `/remote` gets the policy built from its `?r=` query, whose `connect-src` names each relay's `/_remote/`, and `'none'` without a query;
  - the page and its worker are sent with `no-store`, and the release's files are immutable and served only with the `remote` role;
  - other paths, malformed, unsorted or repeated queries, `ws://`, IP addresses, a fifth relay, the page's files on a Public link's hosts and look-alike hosts get 404.
- `viewer/remote/channel.test.mjs`, test "a pairing fragment is read strictly and names only a public TLS relay".
- `viewer/remote/devices.test.mjs`, test "the QR gets a relay slot before sorting and only a fifth distinct relay hits the limit".
- `tests/test_remote_host.py`: the pairing URL opens `https://remote.<suffix>/remote` (`test_the_controller_page_has_an_origin_of_its_own_on_the_viewers_suffix`), and the device refuses `ws://`, IP addresses and local names before it issues a QR (`test_pairing_accepts_only_the_controller_pages_public_tls_relays`, `test_a_lan_relay_returns_advice_instead_of_a_qr`).
- `imprint/ui/tests/remote-controllers.spec.ts`, test "a refused relay shows the pairing advice in place of a QR".
- `viewer/remote/browser.test.mjs`, in headless Chromium 156 through playwright-core 1.64.1, with the page from a release built by `scripts/viewer-dist.py` and served by `gateway.mjs` behind a loopback TLS proxy whose self-signed certificate is pinned:
  - the page asks for itself with its relay and drops the token from the address bar;
  - its policy names only `wss://<relay>/_remote/`;
  - a fetch to the relay's `/health`, a fetch to another site and a WebSocket to `/_share` are each blocked as a `connect-src` violation;
  - every request that reached the proxy for the relay was a `/_remote/` join;
  - Chromium reports no manifest or installability errors, and the worker at `/remote-sw.js` controls the page;
  - a QR's relay takes the slot of its device's old one, and a fifth relay shows the limit.

CI has not run these yet: its Linux job for the Node and browser tests, and its Windows and macOS matrix for the Python ones, run once the Feature reaches dev.

Not yet run:
- The Cloudflare Worker on `remote.quentistaryo.com`: the viewer workflow deploys only from `main`, which does not have the page yet.
- `viewer/workerd.cjs`, which runs the packaged Worker, requests no `remote.<suffix>` address.
- Safari on a real phone; Chrome on Android was checked on 2026-12-20, with the passkey on `remote.<suffix>` and the page installed as an app, in Task T-3f98w ([the tablet run](../evidence/2026-12-20-remote-control-tablet.md)).
- A deployed relay with a public certificate, and the public relay after release (Task T-7te98).
