---
title: ADR 0574 — The dashboard secret guards every remote agent action
description: The local dashboard API checks its launch secret before forwarding prompt and cancel to a paired device, just as it does for answer, message and stop.
---

- Status: Accepted
- Date: 2026-12-23
- Amends: [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) — the remote actions that require the dashboard secret now include `prompt` and `cancel`
- Related: [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md), [ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md), T-0frk6

## Context

A paired device can send the person's next turn to a hosted session or cancel its running turn.
The dashboard API added both actions to its handler while its secret check still named only `answer`, `message` and `stop`.
Any local process could therefore use the device's grant to control a turn.

## Decision

Require `X-Imprint-Dashboard` for every action the API forwards at `POST /api/agents/remote/{fingerprint}/{id}/actions/{action}`.
The handler and the secret check share one list of actions.

## Rejected alternatives

The grant alone identifies the paired device but says nothing about which local process requested the action.
Adding the two names to a second list would let the lists diverge again.

## Consequences

The API returns 403 for a missing or wrong secret before the request reaches the live link.
The agent's device still checks its grant, workspace and target.
Reading a remote conversation stays open on the local API.

## Invalidation conditions

If a caller needs to act on a remote agent independently of the person, define its authority separately before allowing it to forward actions.

## Validation

On Linux in WSL, `tests/test_dashboard_auth.py` reproduced both omissions and passed after the fix, including forwarding all five actions with the correct secret.
`tests/test_live_link.py` passed, including a prompt and a cancellation over a local relay with two device processes.
A Node.js check of `promptRemoteAgent` and `cancelRemoteTurn` in `imprint/ui/src/lib/api.ts` with a mock `fetch` confirmed that both requests carry the header.
Native Windows and macOS were untested.
