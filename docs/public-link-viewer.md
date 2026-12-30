---
title: Independent Public link viewer
description: Choose the code that opens links, operate an HTTPS relay and release an independent viewer.
---

[ADR 0506](adr/0506-public-links-open-in-an-independent-viewer.md) separates the application that can read a link from the relay carrying its encrypted data.

## Sharing and trust

In Settings → Public links, choose External (the default) and a trusted viewer DNS suffix.
The official suffix is `quentistaryo.com`.
An operator running only a [relay](docker.md#public-links-on-your-relay) needs one public HTTPS origin and no viewer, bucket, DNS wildcard or Cloudflare credentials.
Use `istaryo config set share.viewer_host viewer.example.com` for your own separately secured deployment.
That host's operator can read the key.
For an older relay, upgrade or deliberately select `istaryo config set share.viewer_mode embedded` to trust the relay operator to supply the viewer.
External mode never falls back to embedded code.
Return to it with `istaryo config set share.viewer_mode external`.
The settings are local and do not move existing links.
A paired device needs the same trusted suffix to copy an existing external link.

### Addresses and previews

The official service [enabled short links](#enable-short-links) on 2026-12-24.
With an updated client, a new link through the official viewer and relay looks like `https://quentistaryo.com/<id>#<key>` ([ADR 0611](adr/0611-public-links-open-at-a-path-on-the-share-domain.md)).
The sharing device builds the address, so v1.4.0 still creates the earlier format.
Copy the whole link, including the part after `#`.
With a [link name](artifacts.md#your-name-in-links) set and a relay that announces named links, it is `https://quentistaryo.com/<name>-<code>/<id>#<key>` ([ADR 0625](adr/0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md)).
The gateway checks the form of that part and reads only the id: the name proves nothing about who made the link, and the link opens under any well-formed name.
It answers a malformed name, or one that contains "istaryo", as it does any other malformed path.
The browser omits the [fragment](https://developer.mozilla.org/en-US/docs/Web/URI/Reference/Fragment) from requests.
Anyone who gets the whole link, including a chat service, can read and retain the Version.

The dashboard starts with **Publish a link preview** checked.
Edit the public title and description up to 100 and 200 characters or clear the checkbox for a generic Istaryo card.
A path link has no query fields.
The device sends the public text and expiry with its proof to the relay.
The gateway reads that text from the fixed sync host and includes escaped Open Graph and Twitter summary tags in the first HTML response.
If a preview is unavailable, expired, malformed or slow, the page still opens with a generic card.
Some apps omit text-only cards or keep them after revocation.
The decrypted title comes from the authenticated bundle.

Existing and custom external links keep the v2 format, such as `https://v-<id>-<tag>.quentistaryo.com/?r=https%3A%2F%2Fsync.quentistaryo.com#v=2&key=<key>`.
On those links, `title` and `description` are optional public query fields that can be changed by editing the URL.

### Origin isolation

The id still comes from the separate proof.
The public tag is lowercase unpadded base32 of the first 16 bytes of SHA-256 over `istaryo-viewer-origin-v2`, the id, canonical relay origin and 32 raw key bytes separated by single zero bytes.
Use only random keys.
For a path link the apex entry script computes this tag locally and restricts framing to `s-<id>-<tag>.<viewer host>` before it opens that viewer.
The viewer verifies the tag before requesting data or framing the fresh page origin, whose first label adds `-p`.
The [frame policy checks every ancestor](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/frame-ancestors), so only path links include the apex as an additional ancestor.
Messages from the page still go to the per-link viewer.
The key, page files, service worker, Comment identity and Presentation controls remain separate from other links.
The viewer requests temporary browser storage for the page, Canvas screens and Presentation replay ([ADR 0612](adr/0612-public-link-pages-use-temporary-frames-and-clear-old-cookies.md)).
The page bootstrap expires script-visible root cookies on that link's page host, including on a later visit to a revoked link.
Existing parent-domain cookies and cookies on other hosts stay in place.
The viewer suppresses ordinary cookie APIs in shared HTML, but browsers without temporary frame support cannot guarantee isolation from domain cookies.
Credentials are omitted from HTTP fetches and redirects fail.
Browser WebSockets can carry ambient cookies, so keep relay origins cookie-free and never authenticate visitors by cookie or Origin.
The gateway and relay require fully qualified ASCII DNS hosts without local suffixes, IP literals or IDNA labels.
Explicit non-default ports are supported.
DNS syntax cannot prevent rebinding.
Preserve browser private-network controls.
No server fetches the locator.

## Compatibility and transport

The client pins the paired secure relay and locally chosen viewer in a `shared_external` event with `link_format: 2`, a `shared_path` event with `link_format: 3` or a `shared_named` event with `link_format: 4` and its `link_name`.
Legacy readers preserve unknown events without generating an address.
Update all serving devices before issuance so they also retain the Version and understand visitor Comments.
Legacy `shared` events keep their original URLs.
An external provider must still be paired with the pinned origin and its matching sharing domain.
The host returned by health cannot change the viewer trust root.

Set `--public-links-api-origin https://sync.example.com` with the existing access flags.
This enables `public_links_api_version: 2` in health.
On an API-only relay, `public_links_scope` reports the sharing domain and the legacy `public_links` field is absent so old clients cannot issue broken links.
By default the relay permits the official viewer.
Repeat `--public-links-viewer-host` to give the complete allowed list of suffixes with optional ports.
The exact per-link viewer Origin is mandatory for bundles, Comments and Presentations, including native clients.
It identifies a browser origin, without proving possession of the key.
The relay checks id and label syntax and cannot verify the tag.
Use GET on `/api/public-links/v2/<id>/bundle`, POST sealed bytes to its `comment` sibling and upgrade its `present` sibling to WSS.
The [encrypted channels](public-link-channels.md), quotas, admission, blocks and home routing stay in effect.
Keep Host, Origin and Upgrade at the proxy, disable caching on the API and omit credentials from logs.

For a path link, a provider may include a `previews` map in its `announce` frame.
Only ids derived from proofs in that frame count.
Each value supplies `title`, `description` and `expires_at` in Unix seconds.
The relay holds a card in memory on its provider connection.
A withdrawal, disconnect or reannouncement without the card removes it.
On revocation a device reannounces without the card while it can still answer 410.
Other devices can answer until they learn of the revocation or the link expires.
Only the matching apex Origin can request `GET /api/public-links/v2/<id>/preview` on its sync host.
This lookup follows the usual cluster route and block list without counting a view or opening a bundle.
The gateway accepts at most 4 KiB of JSON within 1.5 seconds and never follows a redirect.

Existing deployments without the new API flag keep embedded service with a warning.
Add `--public-links-embedded-viewer` alongside the API flag to keep old links alive.
Only after old issuance has ceased and all links have expired (up to seven days), remove that flag and disable legacy forwarding.
Rolling back a viewer means redeploying its trusted release with active release manifests retained.
Keep the API and viewer routes in place.
Do not redirect v2 hosts to a relay.

For a cluster, check the [peer TLS migration](relay-peer-tls.md) before updating the relay image.
The viewer API can roll out on a cluster with compatible peers.
Moving from HMAC-only peers to a release requiring mutual TLS needs a separate cutover with a certificate for each instance.
Check the peer count and both link modes on every instance after the change.

## Build and self-host

```bash
make viewer-dist VERSION=v2-$(git rev-parse --short HEAD)
(cd dist/viewer && sha256sum -c SHA256SUMS)
node --test cmd/share/testdata/*.test.mjs viewer/gateway.test.mjs
go build -o build/imprint .
node viewer/browser.mjs
node viewer/browser.mjs --without-credentialless
```

To exercise the packaged Worker with the Cloudflare runtime, install Miniflare in a temporary directory and run the test from the repository root.

```bash
edge=$(mktemp -d)
npm install --prefix "$edge" --ignore-scripts --no-audit --no-fund miniflare@4.20260730.0
NODE_PATH="$edge/node_modules" node viewer/workerd.cjs
```

The browser smoke needs Node 22+, dashboard dependencies and Chromium, OpenSSL and the Python environment.
Use `RELAY`, `CHROMIUM` and `PLAYWRIGHT_PATH` for alternate paths.
It tests only synthetic links.
Use `EXISTING_RELAY=1` to test an isolated relay already listening on the loopback port immediately above `LOCAL_HTTPS_PORT` (default 19447).
For that local check, configure the share host and viewer as `viewer.example.com:19447`, the API origin as `https://sync.viewer.example.com:19447` and enable open admission and the path viewer.
Use `LIVE_VIEWER=1 node viewer/browser.mjs --hosts` for the two exact staging route names.
After binding them, `LIVE_VIEWER=1 node viewer/browser.mjs` opens them against the local independent test relay.
The temporary Chromium session grants the synthetic staging viewer origin local network access so it can reach the loopback test proxy.
The public viewer and visitors' browsers receive no such grant.

Extract `dist/istaryo-viewer-<version>.tar.gz` in a fresh directory, verify its checksums and run `VIEWER_HOST=viewer.example.com node server.mjs` there.
For example, use this Caddy configuration with wildcard DNS and a provisioned wildcard certificate.

```caddyfile
*.viewer.example.com {
    tls /etc/caddy/fullchain.pem /etc/caddy/key.pem
    reverse_proxy 127.0.0.1:8080
}
```

Nginx can forward the same requests with the original Host to this loopback server.
Keep the per-request connection and framing policies.
A plain file server with broad HTTPS and WSS permissions weakens those restrictions.
The standalone server reads only local release objects.
Keep earlier release directories alongside the current one and build with `RETAIN="path/to/old/manifest.json"` for rolling updates.
All browser scripts and styles use the reserved `/.imprint/viewer/<release>/` path.
The pinned service worker is revalidated and has root scope on the page origin only.
An Artifact still has its documented script, CDN and local file capabilities.

### The controller page

The same release carries the remote-control controller page ([sync](sync.md#remote-control-channel), [ADR 0534](adr/0534-the-controller-page-is-served-on-the-viewers-remote-host-and-reaches-only-its-relays.md)).
The gateway serves it on `remote.<suffix>` only: `/remote`, its service worker `/remote-sw.js`, and its files under `/.imprint/viewer/<release>/`.
Its Content-Security-Policy connects only to `wss://<relay>/_remote/` for each relay in its `?r=` query, at most four, and the page asks for that address itself.
A wildcard certificate and route for the suffix cover it.

Test it from the repository root after building the release and the relay:

```bash
python3 scripts/viewer-dist.py --release v2-$(git rev-parse --short HEAD)
go build -o build/ .
node --test viewer/gateway.test.mjs viewer/remote/channel.test.mjs viewer/remote/limits.test.mjs viewer/remote/devices.test.mjs viewer/remote/start.test.mjs
node --test viewer/remote/browser.test.mjs
```

`channel.test.mjs` checks the page's WebCrypto against vectors from [`remote_crypto.py`](../imprint/remote_crypto.py).
`browser.test.mjs` runs the relay, the device's remote host ([`device.py`](../viewer/remote/testdata/device.py)) and the page behind a loopback TLS proxy, in Chromium at phone size with a virtual WebAuthn authenticator.
Both need the Python environment, named by `PYTHON`; `RELAY`, `CHROMIUM` and `PLAYWRIGHT_PATH` name other binaries, and `REMOTE_SCREENSHOTS` a folder for the look test's screenshots.

## Release operations

Create a dedicated bucket, preferably in a separate Hetzner project.
Grant anonymous `s3:GetObject` only on `releases/*`.
Deny anonymous listing, writes and deletes.
Use a release-specific writer and keep it out of the Worker, relay, browser and untrusted builds.
The initial deployment uses an existing storage project with project credentials accessible to the server administrator.
It does not isolate a compromised server from storage.
The gateway checks object length, MIME and SHA-256 against its independently built manifest even on cache hits.
A writer can still deny access.

### After each stable release

[`viewer.yml`](../.github/workflows/viewer.yml) publishes the official viewer after a stable release that changes it ([ADR 0708](adr/0708-a-stable-release-publishes-the-public-link-viewer-when-it-changed.md)).
It compares the released commit with the live Worker, keeps the releases that Worker still serves, tests the new one on staging in Chromium and then replaces the live one.
When the public site does not answer as it should within eight minutes, it puts the previous version back and fails.
Start it by hand from `main` with `gh workflow run viewer.yml --ref main`, and add `-f force=true` to publish a release of the same files.

It needs, once:

1. A GitHub environment named `viewer` that only the branch `main` may use, with the variable `VIEWER_ACCOUNT` (the Cloudflare account ID).
2. In that environment, the secret `VIEWER_CF_TOKEN`: a Cloudflare API token with the one permission **Account → Workers Scripts → Edit**, for that account only.
   It needs no access to routes or DNS.
3. In that environment, the secret `VIEWER_PUBLISH_SSH_KEY`: a private SSH key used for nothing else.
   `RELAY_DEPLOY_SSH_TARGET` and `RELAY_DEPLOY_KNOWN_HOSTS` name the node, as for the relay's deploy.
4. On the node, the script behind that key and the file that says where it stores:

```sh
install -m 700 viewer-publish.py /root/stacks/
cat > /root/stacks/viewer-publish.json <<'JSON'
{"bucket": "<bucket>", "region": "<region>", "access_key_secret": "<Docker secret>", "secret_key_secret": "<Docker secret>"}
JSON
# In /root/.ssh/authorized_keys, on one line:
# restrict,command="/root/stacks/viewer-publish.py" ssh-ed25519 <public key> viewer-publish
```

To go back by hand, run `python viewer/publish.py restore --version <version ID>` with `VIEWER_ACCOUNT` and `VIEWER_CF_TOKEN` set.
Cloudflare lists the versions under the Worker's deployments.
Check first that no link is live that the older viewer cannot open, as under [Names in links](#names-in-links).

An operator whose bucket has a key of its own can store the files with `viewer/upload.py` instead of the node's script.

### First deployment and routes

Provision the routes separately from routine script uploads.
Cloudflare [requires Worker editing rights and Workers Routes Write for each affected zone](https://developers.cloudflare.com/workers/authorization/workers/).
A successful script upload or route listing alone does not establish that the credential can bind a route.
Give the administrator Zone Read to identify the correct zone and account.
Keep route and DNS privileges out of the normal release jobs.

Run `LIVE_VIEWER=1 node viewer/browser.mjs --hosts` with the default test port.
Bind only those two names, each followed by `/*`, to `istaryo-viewer-staging`.
Check that the two staging origins return the expected `X-Viewer-Release` before promoting.
If either route is unavailable, keep production unchanged.
After the staging smoke passes, deploy `istaryo-viewer`, configure exclusions before the wildcard and test the public gateway before enabling the relay API.
Check a legacy viewer and page, the apex, Sync health and a malformed v2 address with synthetic data.
Keep the staging routes more specific than the wildcard.

Upload only manifest objects under an unused release prefix and verify anonymous reads at the regional bucket endpoint.
Use a proxied wildcard with first-level TLS, HTTPS enforcement and fail-closed routing.
Initially exclude the apex, sync and every other named service with [more specific routes](https://developers.cloudflare.com/workers/configuration/routing/routes/) before binding `*.quentistaryo.com/*`.
Do not exclude `remote`: the controller page lives there.
Keep the reverse proxy restricted to legacy labels.
Disable analytics, Rocket Loader and script rewriting on viewer names.
Do not log request URLs or headers.

### Enable short links

1. Deploy the compatible relay to every instance, initially without `--public-links-path-viewer`.
   Keep the existing API, token, block list and embedded viewer settings.
   Upgrade the devices that will serve the new links.
2. Run the synthetic browser and workerd tests above and the staged release checks.
   Deploy the verified viewer with `PATH_VIEWER = "on"` and retain active manifests.
   The wildcard still handles isolated viewer and page frames.
3. On the existing proxied apex, replace the exclusion for `quentistaryo.com/*` with the `istaryo-viewer` Worker.
   Keep the sync and push exclusions, the remote controller and the more specific staging routes.
   The entire apex must serve only the trusted gateway, even for errors.
   It serves the pinned home page at `/` without analytics.
   Use `sync.quentistaryo.com` for the relay page with operator settings, sync connections and health checks.
4. Check the home page, a synthetic 24-character lowercase base32 path, its release header and script, a malformed path, the old viewer and Sync health.
   Confirm that the gateway can reach the preview endpoint and that no script injection, redirects or challenge pages occur.
   Only then add `--public-links-path-viewer` to the relay and check `public_links_path_viewer: true` in its health response.
   The official client requires that flag, `quentistaryo.com` for both viewer and share host and `https://sync.quentistaryo.com` for the paired relay.
   Check a new link with and without preview text, a Comment, a Presentation and revocation.

To stop new issuance, remove the relay flag first.
Devices may cache health for ten minutes.
Keep the trusted apex, wildcard and API routes serving issued links, even during rollback.
Use a compatible trusted release and never return the apex to a relay while links can still be opened.

### Names in links

A viewer released before [ADR 0625](adr/0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md) refuses the path of a named link, so the relay announces it last.

1. Build and deploy the viewer release that reads names, with the earlier manifests retained, as in [Enable short links](#enable-short-links).
2. Open a synthetic link at `/ada-4k7m2x/<id>` on the live gateway, and check that `/ada/<id>` and `/istaryo-4k7m2x/<id>` get the page for a malformed address.
3. Add `--public-links-named-paths` beside `--public-links-path-viewer` on every relay instance, and check `public_links_named_paths: true` in its health response.

Remove that flag to stop new named links.
The ones already made need a gateway that reads names until they end, seven days at most, so do not roll the viewer back past that release before then.

### Storage traffic

The gateway uses [Cloudflare's per-location cache](https://developers.cloudflare.com/workers/reference/how-the-cache-works/) for unmodified release bytes by checksum.
Check `X-Viewer-Release` and `X-Viewer-Cache` on a repeated synthetic GET.
Expect a MISS on a cold edge and HIT after the background write at that location.
A build uses the same cache entry for a file across link hosts, with no preview fields, cookies or relay locator in the cache key.
Cache misses and evictions still incur reads.
HTML, service worker responses and personalized policies bypass browser caching.
Static filenames pinned to an immutable release can be cached for a year.
If an object cannot be verified or fetched on a miss, the viewer returns 503.
Sync and local work continue independently.
