---
title: ADR 0625 — A Public link may carry the name the person chose, with a random code
description: The person sets a link name on the Artifacts page; new official links show it with six random characters before the id, and it can be shared with chosen paired devices.
---

- Status: Accepted
- Date: 2026-12-26
- Scope: New Public links through the official viewer and its matching relay, once the operator announces named links.
- Amends:
  - [ADR 0611](0611-public-links-open-at-a-path-on-the-share-domain.md) — the path may hold a name before the id, and a fourth share event records it
- Related: [ADR 0610](0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md) (a switch per paired device)

## Context

The person asked for a name of their own in the links they send, set where they work with Artifacts and shown as the link will look.
Istaryo has no accounts, so nothing can promise that one name belongs to one person.
A person with several devices wants the same name on them, by a switch for each device as for other permissions.
The name is for looks: opening a link must not depend on it.

## Decision

A new link through the official pair is `https://quentistaryo.com/<name>-<code>/<id>#<key>`.

- **The name** has 2 to 30 lower-case letters and digits, with single hyphens between them.
- **The code** is six random characters from the id's alphabet, drawn once on the first name and kept when the name changes.
- **The id, the key and the isolation** stay as ADR 0611 has them.
  The gateway and the browser read the id and the key alone, so a link opens the same under any well-formed name and code.
- **Refused names.** The device and the gateway refuse a name that contains "istaryo", also with hyphens between its letters, since such a link would look official.

The name is stored in `data/link-name.sqlite3`, once per device and for every workspace.
Share puts it in the address unless the person clears **Put my link name in the address**.
A link records the name it was made with in a `shared_named` event with format 4, so a later rename or removal leaves it as it was, and an older device keeps the event without inventing an address.

The relay announces `public_links_named_paths` when its operator starts it with `--public-links-named-paths`, which needs `--public-links-path-viewer`.
Without it, devices make the links of ADR 0611 and the dialog says that the name is left out.

**Share my link name with `<device>`** is off by default and belongs to the sending device.
While it is on, each paired exchange carries the name, its code and when it was set.
The other device takes it when it is newer than its own and either no name was typed there or that device shares its name back.
With the switch on at both ends the newest name wins on both, a removal included.
A name set more than a day ahead of the receiving device's clock is refused.
Satellites make no links and are not told.

## Rejected alternatives

- **The name in the hostname** (`<name>.quentistaryo.com`), designed first and cancelled: it needs a certificate and routes per name, and pages of one name would share a site with each other instead of standing apart by link.
- **Unique names in a registry at the relay:** it needs accounts or keys to prove who owns a name, and the relay would keep a list of people.
- **A code derived from the device's fingerprint:** it differs between the person's devices, and it would let anyone with two links tell that one device made them even after the person changed the name on purpose.
- **A new code with each name:** the person's links would look like someone else's after a correction of the name.
- **Checking the name against the id in the gateway:** the gateway would need the relay's word for each link, for a part that grants nothing.
- **A name sent over the live link too:** the paired exchange already runs every minute.

## Consequences

Everyone who sees an address reads the name: visitors, chat services, and the gateway in its request path.
It ties the links of one person together, which a bare id does not, so Share can leave it out of one link and the dialog says that it is public.
Anyone can put any name into an address by editing it, or choose the name of another person.
The code tells two people's links apart only for someone who already knows the right one, and the dialog says that the name proves nothing.
The gateway takes a link under a changed name because refusing it would suggest that the name had been checked.
Addresses grow by the name and eight characters.
A viewer released before this record refuses a named path, so the flag comes last in the [rollout](../public-link-viewer.md#names-in-links).
Turning the switch off leaves the name the other device already has.

## Invalidation conditions

- If a link's name comes to grant or select anything, then it needs proof of its owner and this record no longer holds.
- If names are used to pass links off as another person's or a company's, then the gateway stops reading names or the operator needs a list of refused ones.
- If Istaryo gains accounts, then the code can go.

## Validation

On Linux, Python tests covered the form of names and codes, the store, renames, removal, what a paired device takes and refuses, issuing, copying and older formats, and a paired exchange between two devices.
Go tests covered the flag and the health response.
Node tests covered the address parser and the gateway with well-formed, malformed and official-looking names.
Chromium opened a named link through a local TLS proxy, gateway and relay, checked the same isolation as for the short address and sent a Comment.
Browser tests covered the dialog, the switch per device and Share with and without the name.
The live service, native Windows and macOS remain unverified.
