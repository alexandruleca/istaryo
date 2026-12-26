---
title: ADR 0611 — Public links open at a path on the share domain
description: The official viewer opens a short path, keeps the key in the browser fragment and renders optional public previews from live devices.
---

- Status: Amended
- Date: 2026-12-24
- Scope: New Public links through the official external viewer and its matching relay, once the operator enables issuance.
- Amends:
  - [ADR 0412](0412-public-links-pass-through-a-relay-that-keeps-nothing.md) — a provider can include public preview text in a live announcement
  - [ADR 0432](0432-the-relay-and-public-links-move-to-quentistaryo-com.md) — the viewer gateway owns the apex including its home page
  - [ADR 0506](0506-public-links-open-in-an-independent-viewer.md) — shorter address, preview source and share event
- Amended by: [ADR 0625](0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md) — a name before the id

## Context

The person found the random hostname and long query hard to trust in a message.
The official viewer and relay have predictable addresses, so a link through that pair need not spell out either the relay or the preview.
A chat crawler needs the public text in the first HTML response.
The relay must remain unable to supply code that reads a Visitor's key.

## Decision

Use `https://quentistaryo.com/<id>#<key>` for the official pair when the relay advertises readiness.
Keep the existing 24-character proof-derived id and random key.
Record a `shared_path` event with format 3 so older devices preserve it without generating a different URL.
Keep embedded, custom and previously issued links in their original formats.

Serve the entire apex through the independent viewer gateway, including a pinned, script-free copy of the relay home page.
The browser derives the viewer's origin from the id, fixed relay origin and key using the existing tag calculation.
It opens the viewer inside the tab with the key in that frame's fragment.
The viewer verifies the binding and alone parents the isolated page.
Fresh `s-` names distinguish these frames from top-level v2 viewers.
The apex has no access to the data API except the public preview endpoint.

Only when the person publishes a preview, send the title, description and expiry with the proof announcement.
Keep them in memory on the announcing connection and serve them by id through existing cluster routing.
The gateway asks only the fixed sync origin, validates and escapes the response, and falls back to a generic card.
No preview request fetches an Artifact or counts as a view.

## Rejected alternatives

A single identifier that also unlocks the page would send the secret to the gateway on each request.
A redirect to a random hostname would leave that hostname in the address bar.
Running every Artifact on the apex would share storage and service workers across links.
Keeping the preview in the query would still make a long URL and let anyone edit its card.
A persistent shortener would add a second place to expire or revoke a link.

## Consequences

The viewer gateway and browser remain trusted with the key.
The relay learns any public preview and its expiry.
A chat service can retain the complete link and the card after revocation.
A device still serving an old state can supply a card until it learns of the revocation or the link expires.
Offline links can have generic previews.
Wildcard DNS and TLS are still needed for the internal frames.
The [rollout order](../public-link-viewer.md#enable-short-links) protects existing links and the separation between viewer and relay.

## Invalidation conditions

If any apex path serves relay-controlled scripts or a request carries the key, stop issuance and restore the trusted viewer.
If a page can read another link's storage, disable the affected viewer release and restore isolation before resuming.

## Validation

On Linux, Python exercised issuance, copying, sync, revocation and compatibility.
Go tests checked origin limits, proof ownership, expired and blocked cards and clearing previews while still answering for revoked links.
Three loopback relay instances returned the same preview and dropped it on reannouncement.
Local workerd exercised the packaged Worker with synthetic upstream responses.
Chromium opened the path through a local TLS proxy and relay, checked isolation, sent a Comment and showed a live Presentation.
On 2026-12-24 the live staging browser check passed on both viewer origins.
The production gateway took over `quentistaryo.com/*` with the earlier viewer manifest retained and the Sync and push exclusions unchanged.
After activation, twelve public health responses covered all three relay instances, each advertising path links with two peers.
In an isolated profile the updated client issued 93-character links through the live service.
Six preview requests returned the expected custom and generic cards without a bundle view.
Mobile-sized Chromium opened both address formats, sent a Comment, followed a Presentation and showed the ended state after revocation.
The revoked address returned a generic card.
Real chat clients, native Windows and macOS remain unverified for this rollout.
