---
title: ADR 0574 — A Note's project travels with the Note
description: A paired device receives each Note's project and whether the person picked it, so Organize respects a choice made on the phone or the laptop.
---

- Status: Accepted
- Date: 2026-12-22
- Amends: [ADR 0538](0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md) — a phone records project picks and exchanges them with the Note
- Related: [ADR 0441](0441-notes-are-the-persons-documents-with-a-redacted-searchable-copy.md), [ADR 0444](0444-notes-sync-by-which-edits-each-device-has-seen.md), [ADR 0511](0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md), [Notes](../notes.md#where-a-note-is-filed), [sync](../sync.md)

## Context

A satellite exchanges Notes but skips the placement rules and Organize decisions that laptops exchange.
Only the mark that the person had picked a project travelled with the Note.
A phone therefore showed a laptop's Note under `notes` even when the person had filed it elsewhere.
The phone also withheld the mark on its own picks to avoid pinning the Note wherever the laptop happened to have it.
Task T-v0yt7 asks for a choice made on either device to hold on both.

## Decision

The `notes` dataset carries the effective `project` of the source `note/<id>` alongside `picked`.
The placement rules remain the local source of the name.
A phone marks a project chosen at creation, picked later or accepted from a suggestion just as a laptop does.
The Note publishes the new pick stamp only once the placement has been saved.

The pair of fields follows the later `picked_at`, independently of the words, summary and Trash.
A later edit to the words therefore leaves a more recent pick on the other device intact.
The receiver uses its local placement code and records a pick as a decision for Organize, including a choice to stay in `notes`.
A placement without a pick leaves the Note eligible for Organize.
When Organize moves a searchable copy after the Note has synced, the laptop offers the Note again with the new project and the placement rule's time as `project_at`.
Between automatic moves the later placement wins, including a move back to `notes` that removed the rule.
The receiver keeps that time when it applies the placement, so neither a delayed exchange nor an edit to the words can undo a newer move.
An automatic move leaves `picked_at` alone because it was not the person's action and should not keep a deleted Note alive.
The Note, placement rule and Organize decision keep the same pick time, even for an explicit choice of the default project.
Laptops exchange rules before Notes, so dating the rule on arrival could otherwise displace a later pick on a second laptop.
A laptop that already has a pick skips incoming rules for that Note's source and automatic moves from Organize.
Otherwise a newer automatic move could change the project just before the laptop sends the Note, making that move look like the person's choice.
The Note itself carries a later pick or a reopening, and a reopened proposal can still return to review.
The laptop's keeper refreshes an existing searchable copy after the Notes transaction releases its write lock.

## Rejected alternatives

Exchanging placements for Notes would require a satellite to filter the workspace's placement rules to one source family.
Sending the project with the Note keeps the satellite's dataset list unchanged and includes the project only when both devices exchange Notes.

## Consequences

An older release can send a Note without a project, even with a pick mark.
That record says nothing about the local project or pick.
Its words and other fields still merge.
An older receiver ignores the new field.

Devices may already have identical Note stamps and different placements.
On upgrade the devices offer their picked Notes again, changing their stamps by different amounts so they exchange even if one upgraded earlier.
A phone recovers the time of its own picks from the local decisions it saved under ADR 0538, since a laptop may have sent a later mark without its project.
The upgrade keeps the time of each choice and leaves the words, revision and versions alone.

## Invalidation conditions

If a phone has to exchange placements for sources other than Notes, reconsider the dataset boundary with ADR 0511.
If an edit on one device can undo a newer pick on another, revisit how the project and mark are compared before extending the record.

## Validation

On Linux under WSL with Python 3.12, `tests/test_satellite_sync.py` exchanged Notes in both directions over a local socket with a separate phone process that refuses the desktop's vector and model libraries.
Both devices showed the chosen project and Organize respected the pick.
The Android loopback API and Notes tests covered offline choices, competing picks and edits, older records, upgrade, an exchange during a pick, a delayed phone pick forwarded between laptops and the laptop's searchable copy.
The Notes sync tests also covered a later edit on the other device after an automatic move and a delayed move that arrived after a move back to `notes`.
With each laptop as the provider in turn, both laptops and the phone kept an offline phone pick after the laptops had shared a later automatic move.
Two laptops also kept an explicit choice of `notes` over an automatic move and shared a reopened suggestion.
A physical Android device and native Windows and macOS were not exercised.
