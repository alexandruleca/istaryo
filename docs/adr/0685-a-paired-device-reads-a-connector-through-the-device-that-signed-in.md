---
title: ADR 0685 — A paired device reads a connector through the device that signed in
description: With a switch per pair, off by default and set only on the device that signed in, the agents of a paired device read through its connectors; that device makes each request and sends the answer over the live link, and no sign-in, address or account leaves it.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: reading only; changes through a connector need a decision of their own
- Amends:
  - [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — another switch per paired device, for its connectors
  - [ADR 0630](0630-agents-read-connected-services-through-istaryos-own-mcp-server.md) — which devices read through a connector: also a paired one the person allows
- Related: [ADR 0631](0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md) (workspaces), [ADR 0610](0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md) (a switch checked at each request), [ADR 0625](0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md) (a field of the paired snapshot), [ADR 0508](0508-a-claim-made-in-a-terminal-goes-over-the-dashboard-servers-live-link.md) (a process that hands work to the dashboard's live link), [connectors](../connectors.md), [sync](../sync.md), [threat model](../threat-model.md#connectors)

## Context

A connector works on the one device where the person signed in.
Someone with two computers had to add each service twice, with a Google client for each, and could not read from one computer a server that only the other can reach (T-z51j9).

What a connector reads is among the most private data Istaryo touches, a whole mailbox for instance, and a paired device can be a colleague's.

Two facts of the code shaped the design:

- Only the dashboard server holds live links. The `connectors` tool runs in an MCP server process of each client.
- ADR 0630 refused a dashboard route for connector calls "that every local program could call unless another secret guarded it".

## Decision

**A switch where the sign-in is.** **Let `<device>` use my connectors** is a grant of one pair, so of one workspace, beside the other grants of that device on Devices.
It is off by default, changing it needs the dashboard's per-launch secret, and nothing a peer sends changes it.

**The list travels in the paired snapshot.** While the switch is on, the device names up to 100 connectors of the pair's workspace and those shared with all: `id`, `name`, `kind` and `ready`.
It says nothing of an address, an account, a permission, a Google client or a problem with a sign-in, nor whether a connector is shared with all workspaces.
While the switch is off it says nothing at all.
The other device keeps the rows with the pair and drops them at the first exchange without them, so an earlier release or a switch turned off empties the list.
A device names only its own connectors, never those another device lends it.

**One tool for the agent.** `connectors` lists them beside the device's own, with the device in the id, as in `work-mail@study-laptop`.
The rules for sessions stay those of ADRs 0630 and 0631, so a Dispatched session is refused and a session in a project keeps to its workspace.

**The device that signed in makes the request.** The live link has an op, `connector`, for listing tools and calling one.
At each request that device reads its own records: the pair is on in both, the switch is on, the other device is no phone, the connector belongs to the pair's workspace or is shared with all, it is signed in, and its server marks the tool as reading.
It checks all but the mark again after the service answered, and the pair once more as it sends.
A connector of another workspace is answered like one that does not exist.
At most three of a link's eight requests at once may be such reads, since each can take a minute and a half.
It notes the time, workspace and device of each request, without its text.

**The answer is outside data.** The asking device wraps it with its own mark, as an answer of a connector of its own, so it is not learned and the agent is told not to follow it.
It is not redacted, on either device, for the reason ADR 0630 gives: ids look like tokens and the agent needs them.
Text is cut at 60,000 characters, and a list of tools carries one sentence and the argument names of each, so both fit a frame of the link.

**A key for the way to the dashboard.** The MCP server hands the call to its own device's dashboard server at `POST /api/live-link/connectors` with a key from `connector-calls.json`, a file only the person's account can read, as `connector-secrets.json` is.

**No connectors for Ranyar.** The phone and tablet app runs no agents.
The switch is not shown for it, turning it on is refused, and the op refuses a peer that says it is a satellite.

**Every refusal names the device and what to do**: wake it, update it, sign in there, turn the switch on there, or ask for less.

## Rejected alternatives

- **Copying the sign-in to the other devices.** A stolen device would keep the mailbox until each service ended the sign-in, services that take a refresh token used twice for a theft would end it for all, and a server only one device reaches would still not work.
- **Sending the list over the live link only.** An agent would not find a connector while the other device sleeps, and could not say which device to wake.
- **Advertising the switch in the link's `pairs`, as the others are.** The paired snapshot tells it already.
- **Telling the names of connectors without the switch, so that the other device could ask for access.** What services a person uses in a workspace is theirs to tell, and the pair may be a colleague's.
- **The loopback route without a key, as for claims.** Another user's program on the computer could read the person's mail through it.
- **The dashboard's per-launch secret for that route.** MCP servers do not have it, and it stands for the person.
- **Redacting what goes to another device.** The agent there would get broken ids, and the same person reads the same text on the device that signed in.

## Consequences

- One sign-in serves all of the person's computers, and a server that only one of them reaches can be read from the others.
- The dashboard must run on both devices, which a connector of the device's own does not need.
- With the switch on, whoever uses the other device can read all that the connectors of that workspace can, while this device is on.
- A name can tell something by itself, such as the client a mailbox belongs to. It is shown to the devices with the switch only.
- A change to the switch or to the list of connectors reaches the other device at its next exchange, about a minute later. The check at each request does not wait for it.
- An earlier release on the asking side hears nothing of it. One on the side that signed in has no such switch; when it was downgraded, it refuses the op and the agent is told to have it updated.
- The answer passes through the dashboard servers' memory on both devices, and is stored on neither.

## Invalidation conditions

- If agents get to change things through a connector, this switch must not cover it: decide on that separately.
- If the person needs to lend some connectors of a workspace and not others, replace the switch with a choice for each connector.
- If Ranyar gets agents of its own, decide whether it gets connectors.
- If MCP servers get live links of their own, drop the loopback route and its key.
- If a program of another user can read `connector-calls.json`, the route needs another guard.

## Validation

Run on Linux:

- `tests/test_connectors_paired.py` pairs two devices, each with its own data folder and dashboard server in a process of its own, over a local relay, with a real FastMCP server behind the connector. An agent on one lists the tools, calls one, and reads a tool's error, all marked as outside data.
- The same file covers each refusal: no switch, another device's or workspace's switch only, a connector of another workspace or a removed one, one signed out, a tool not marked as reading, a phone, a malformed request, a Dispatched session, a busy link, an answer too large for a frame, a device that is asleep, one of an earlier release without the op, no dashboard on the asking device, and `network.offline` there. It takes the switch, the sign-in, the workspace and the pair away while a call runs, and sends frames that claim the switch is on.
- `tests/test_sync_pairs.py` runs the exchange whole: nothing is told without the switch, no address, client or permission with it, nothing of what the other device lent, and the list is empty again after the switch goes off.
- `imprint/ui/tests/connectors.spec.ts` and `live.spec.ts` cover the page, at phone width too, and the switch, which a phone's row does not show. Both pages were looked at in Chromium at 1440 and 390 pixels, light and dark.
- Twelve guards were each taken out in turn, and a test failed for every one.

Not run: Windows, macOS, two real devices over the public relay, Gmail and Google Calendar, and a peer that runs a published earlier release; its answer was imitated by taking the op away.
