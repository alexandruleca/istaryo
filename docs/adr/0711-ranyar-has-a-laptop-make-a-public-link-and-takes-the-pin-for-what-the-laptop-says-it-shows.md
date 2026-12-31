---
title: ADR 0711 — Ranyar has a laptop make a Public link and takes the PIN for what the laptop says it shows
description: From an Artifact on the phone, the person makes a Public link through a paired laptop that holds the Version and the relay's share token; Android asks for it after the PIN, whose screen shows the laptop's answer, and listing, copying and revoking links work from the phone's own synced records.
---

- Status: Accepted
- Date: 2026-12-31
- Scope: the Android app, Istaryo Ranyar, and any satellite; the dashboard's own Share is unchanged
- Amends: [ADR 0412](0412-public-links-pass-through-a-relay-that-keeps-nothing.md) — where the person shares from: Ranyar too, beside the dashboard
- Related: [ADR 0413](0413-only-devices-holding-the-relay-operators-share-token-may-share-through-it.md) (the share token), [ADR 0408](0408-artifacts-sync-to-paired-devices-as-an-eager-dataset.md) (a link's events sync), [ADR 0506](0506-public-links-open-in-an-independent-viewer.md), [ADR 0611](0611-public-links-open-at-a-path-on-the-share-domain.md) and [ADR 0625](0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md) (addresses, previews and link names), [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) (what a laptop does for a satellite), [ADR 0614](0614-the-person-picks-ranyars-default-device-and-recordings-and-new-sessions-follow-it.md) (the default device), [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) and [ADR 0693](0693-the-person-chooses-how-long-ranyars-pin-counts.md) (the PIN), [ADR 0701](0701-ranyar-controls-a-laptops-dispatcher-and-takes-the-pin-for-what-the-laptop-says-a-change-turns-on.md) (the same shape for the Dispatcher), [ADR 0627](0627-a-long-press-on-a-link-in-ranyar-offers-to-open-copy-or-share-it.md) (Android's share sheet), [ADR 0707](0707-ranyars-apk-leaves-out-python-the-phone-cannot-reach.md) (what the APK leaves out), [Android](../android.md#page-by-page), [threat model](../threat-model.md#a-satellite-device)

## Context

Ranyar showed that an Artifact has a live Public link, and could neither make, copy nor end one.
The person asked to make them from the phone.

A phone cannot serve a link.
Visitors are answered by a device that is online, holds the Version's files and is connected to the relay's share channel with the operator's share token, and Android stops an app's network soon after it leaves the screen.

Making a link publishes something, so it needs the person.
On the phone, the page knows what they tapped, and it is also the part that could be wrong or tampered with.

## Decision

- **A laptop makes the link.**
  A new live-link op, `artifact_share`, takes an Artifact, a Version and a number of hours, and calls the same `links.create` as the dashboard.
  It is served only to a peer that paired as a satellite, over a pair active both ways, checked again right before the link is made.
  Without hours it makes nothing and says what a link would show and through which host, or why it can make none.
- **The phone picks the laptop and names it.**
  It asks the default device first, then the others by when they were last heard, until one can make the link, and that one then makes it.
  When none can, each laptop has a line of its own with what to do: offline, an earlier release, paused, paired one way, no Public links on its relay, or a Version that has not reached it.
- **Only Android asks for a link, once the PIN counts.**
  As for the Dispatcher, the page hands Android the request; without a PIN that counts, the laptop is asked first and Android's PIN screen shows its answer, such as "Make v3 public for 24 hours from Studio PC? “Garden plan”".
  The Artifact's title stands last, in quotes, because an agent may have written it: quotes inside it, control and direction characters are taken out, and it is cut to 80 characters.
  The phone's local server has no route that makes a link.
- **Listing, copying and revoking are the phone's own.**
  A link's records sync with the Artifact, so they work offline and need no PIN: revoking only closes access, and copying gives an address the person already made.
  The page gets an address only when the person makes, copies or shares that link.
- **No switch on the laptop.**
  The Dispatcher and agents' answers have one for each pairing. A link does not, because a device paired both ways can already bring one about: sync takes its record of a link as the person's, and every laptop that holds the Version then serves it.
  A switch on the op alone would promise a protection it does not give.
- **The dashboard's own dialogs** show all this over the phone's data, without a preview's fields and without a [link name](0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md).
- **The laptop asks for an exchange as it makes the link,** as the phone does, so the phone lists it within seconds rather than at the laptop's next minute.

## Rejected alternatives

- **The phone writes the link's record itself and lets sync carry it.** It needs no new op, but the phone would have to guess the relay's host and address format, no laptop might be able to serve it, and the person would hold an address that leads nowhere until the next exchange.
- **The phone serves the link.** It would need the share token and would answer only while Ranyar is on the screen.
- **A switch for each pairing, as for the Dispatcher.** See above. If a pairing can one day be kept from sending links by sync, both can follow one switch.
- **Take the PIN for revoking too.** Whoever wants a link gone should not be held up, and a wrongly revoked link can be made again.
- **Let the page supply the words for the PIN's screen.** A tampered page could name another Artifact or a shorter time.
- **Offer link names and previews at once.** Both put text of the person's in public, and need their own words on the PIN's screen. They can follow when someone misses them.

## Consequences

- The person can make a link from the phone only while a laptop is online, and visitors can open it only while one is.
- A phone whose app was changed can have a laptop publish any Version of a workspace they share, for 7 days at most, since the laptop cannot check the PIN.
- A revocation made on the phone reaches a laptop with the next exchange, about a minute at most while both are online. A laptop that was off then may serve the link again when it comes back, until its first exchange.
- If the laptop's answer is lost after the PIN, nobody can say whether the link exists; the phone says so, and the list shows the link once the two have synced.
- A laptop of an earlier release refuses the op, and Ranyar asks to update it.
- `links._wake_provider` looks its module up instead of importing it, because the APK does not carry `share_provider.py`.
- The laptop's log says who shared which Version and for how long, without the address.

## Invalidation conditions

- If a pairing gets a setting that keeps a satellite's link records out of sync, then this op needs the same setting.
- If laptops come to check a proof of the phone's PIN, then the op should require it.
- If the phone can keep a share connection open while it is in a pocket, then it could serve links itself.
- If people often need a preview or their link name from the phone, then both can be offered with their words on the PIN's screen.

## Validation

On Linux:

- `test_android_satellite_share.py`, against a laptop's own code and stores: the default device first; each laptop's reason; nothing made without the PIN, and the words for its screen; a title that tries to end its quotes or turn the text around; an unanswered request; one address at a time; revoking offline; and no route of the phone's server that makes a link.
- `test_artifacts_links.py`, unchanged: an agent can neither make nor revoke one.
- `test_live_link_home.py`: the op over a real live link between two devices: only the shared workspace, only over a two-way pair, only the exact Version, at most 7 days, and neither the link nor its key in the laptop's logs.
- `AgentActionsTest`: the laptop is asked to make a link only after the PIN.
- `satellite-artifact-sharing.spec.ts`, in Chromium with a stand-in for Android, at a phone's and a tablet's size.
- The app on an Android 16 emulator of a phone's size, linked through a local relay to a scratch laptop, with the PIN asked every time: the PIN screen's words, a cancelled PIN made nothing, the right one made the link; it was in the phone's list 2.5 seconds later; Android's share sheet held the address; a visitor's request got the Version, and 410 about 30 seconds after the link was revoked on the phone; with the laptop stopped, Share said that it is offline; and, before that, that its relay has no HTTPS for the official viewer.

Not checked: a real phone or tablet, a link through the public relay made from the phone, two laptops at once outside the tests, and a laptop of an earlier release outside the tests.
