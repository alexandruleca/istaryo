---
title: ADR 0545 — Cloudflare checks the public relay's origin certificate in Full (strict) mode
description: Traefik on the relay's node serves a Cloudflare Origin CA certificate for quentistaryo.com and its subdomains, and the zone's SSL mode is Full (strict), so Cloudflare verifies the server it forwards to.
---

- Status: Accepted
- Date: 2026-12-21
- Scope: the zone `quentistaryo.com` and Traefik on the public relay's node; the old address `imprintmcp.alexandruleca.com` keeps its own zone's setting
- Related: [ADR 0544](0544-the-public-relay-renews-its-peer-certificates-every-day-from-a-ca-kept-on-its-own-node.md), [ADR 0420](0420-the-relay-counts-cloudflare-visitors-by-the-address-cloudflare-names.md), [Docker: Public links on your relay](../docker.md#public-links-on-your-relay)

## Context

Cloudflare proxies every name of the public relay: `sync.`, the apex, `push.` and each Public link's share host.
Visitors get Cloudflare's Universal SSL certificate, which Cloudflare renews.
Between Cloudflare and the node, Traefik served its own self-signed certificate, and the zone ran in SSL mode Full.
In Full, Cloudflare encrypts the connection but checks no certificate, so anything that answered on the node's address could stand in for the relay.
The [Docker guide](../docker.md) already told self-hosters to use Full (strict) with an Origin CA certificate.
Traefik's Let's Encrypt resolver uses the TLS challenge, which cannot pass through Cloudflare's proxy or cover the share hosts' wildcard.

## Decision

The node made a P-256 key and a request for `quentistaryo.com` and `*.quentistaryo.com`.
Cloudflare's Origin CA signed it for 15 years, until 2041-12-17.
The key stays in `/root/stacks/traefik/config/certs`, root only.
Traefik's file provider loads the pair from `origin-certificates.yml` and serves it by SNI to the relay's routers, without a restart.
The zone's SSL mode is Full (strict), with automatic SSL/TLS mode switched to custom so it is not changed back.

## Rejected alternatives

- **Let's Encrypt through Traefik's DNS challenge.** It would renew every 60 to 90 days with a Cloudflare token on the node.
  The Origin CA certificate needs neither, and only Cloudflare connects to the node for these names.
- **Staying on Full.** It leaves the hop to the node unauthenticated, against the project's own guide.

## Consequences

- Cloudflare refuses to forward to a server without this certificate, and visitors see error 526 instead of a stand-in.
- A new name in the zone must be covered by the certificate, which covers the apex and one level of subdomain, and must be served by this node.
- Cloudflare's published Origin ECC root shows an end date of 2029-08-15. If Cloudflare stops accepting the certificate then, a new one is one API request and one file.

## Invalidation conditions

- If the relay leaves Cloudflare's proxy, then it needs a publicly trusted certificate and Traefik's ACME resolver instead.
- If Cloudflare stops accepting Origin CA certificates in Full (strict), then the origin moves to a public certificate renewed by DNS challenge.

## Validation

- On 2026-12-21, before switching the mode, `openssl s_client` verified the node's certificate against Cloudflare's Origin ECC root for the apex, `sync.`, `push.` and a share host's name.
  Other sites on the node still served their own certificates.
- After the switch, the public `/health` of `sync.` and `push.`, the apex and a share host each answered 200.
  The relay's `/health` reported v1.0.1 with `peers` 2 and `push` true.
