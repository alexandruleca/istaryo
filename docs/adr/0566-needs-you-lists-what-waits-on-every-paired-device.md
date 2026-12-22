---
title: ADR 0566 — Needs you lists what waits on every paired device
description: Needs you adds waiting agents, folder requests, Dispatcher Symptoms and Mend digests from paired devices while they are linked.
---

- Status: Accepted
- Date: 2026-12-22
- Amends: [ADR 0241](0241-a-needs-you-list-shows-what-waits-for-the-person.md) — the list includes what waits on each paired device over the live link
- Related: [ADR 0248](0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md), [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md), [ADR 0386](0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md), [ADR 0563](0563-ranyars-needs-you-is-the-desktops-list-over-the-phones-board-and-the-live-link-with-prompts-confirmed-natively.md)

## Context

The person asked for Needs you to be synced among devices (T-e0xk7).
The Board already shares Tasks, comments and read marks.
An agent could still be waiting on one laptop while Needs you on another said nothing waited.
Ranyar already showed waiting agents over the live link.
Only the device running a Dispatcher or holding a folder request knew what else waited there.

## Decision

Give the person one list wherever they look.
Each device adds its own Dispatcher Symptoms, Mend digests and requests for folder approval to its live report in `needs_you`.
It sends up to 50 undismissed rows from the workspaces the pair shares, each reason at most 240 characters.
A folder request names only the workspace, folder, client and time of the request in its approval details.
The link checks the scope again when it sends and when it receives.

Each desktop adds the agents in `needs_answer` from the same reports.
It prefixes each answer row's id with `remote:<fingerprint>:` so two sessions with the same id on different devices stay distinct.
The list offers to answer a prompt where the agent's device grants that workspace to this one.
The agent's device checks the grant again when the answer reaches it.
Otherwise the list says where to answer.
Only the device with the folder can approve or decline its use.

The other rows keep their ids.
A local row wins over a row with the same id from a peer, and an id from several peers appears once.
A desktop dismissal of a Symptom or digest reaches the other devices as a read mark on the corresponding Board.
Home, the tab, the orb and the tray count the same grouped entries, with the existing exceptions for what Mend looks at first and what waits to land.
Ranyar shows the extra rows read-only alongside its own Board and keeps its native confirmation for agent prompts.
Mend still looks only at the Board rows this device computes for its workspace.

While only Needs you watches, a device sends its report every 15 seconds instead of every 3.
The watch request names that interval in `every`, which the receiving device keeps between 3 and 15 seconds.
An older device ignores it and sends every 3 seconds.
When the Agents page starts polling, the reports come every 3 seconds again at once.

## Rejected alternatives

- **Merge the rows through the Board.** They describe a device's Dispatcher, Mend log and folder policy.
  The Board cannot tell when a reason on that device ends.
- **Show a count per device.** The person would have to find the other device to read the question or act on it.
- **Watch at the Agents page's pace.** The orb and tray poll for as long as the desktop app runs.
  Every paired device would read its agents, Symptoms and Mend log every 3 seconds all day.

## Consequences

The person sees which device needs them and can answer a permitted prompt where they are.
An offline device's live entries disappear until it reports again.
An older device that sends no `needs_you` contributes only its agents.
The shared Board remains available offline.
While the desktop app runs, its orb and tray keep each paired device sending a report every 15 seconds, even with Live closed.
A waiting agent on another device can take up to about 15 seconds to appear.

## Invalidation conditions

If a device regularly has more than 50 undismissed rows, page its rows over the link so the oldest ones remain reachable.
If the person needs to read a device's last report while it is offline, revisit how long a report may be kept and how to mark its age.

## Validation

On Linux, `tests/test_needs_you.py`, `tests/test_agents_live.py`, `tests/test_live_link.py`, `tests/test_live_link_home.py` and `tests/test_automode.py` passed, as did TypeScript and ESLint on the changed UI files.
`test_a_slow_watch_reports_less_often_and_a_fast_one_takes_over_at_once` and `test_a_watch_request_names_its_interval_within_bounds` cover the slow watch.
The desktop and Ranyar Playwright specs `needs-you.spec.ts` and `satellite-needs.spec.ts` passed, 28 tests on one worker.
Native Windows, macOS, Android and a pair of physical devices were not tested.
