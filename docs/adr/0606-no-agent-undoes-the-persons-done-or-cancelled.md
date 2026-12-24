---
title: ADR 0606 — No agent undoes the person's Done or Cancelled
description: A Task the person moved to Done or Cancelled leaves it only by the person or Istaryo; an agent's move is refused, one made on a device that had not seen the close changes nothing, and logs from before this rule keep the status they had.
---

- Status: Accepted
- Date: 2026-12-24
- Amends:
  - [ADR 0209](0209-a-tasks-history-is-a-log-of-events-that-devices-merge-by-union.md) — "the last edit wins", for an agent's change of status after the person's close
  - [ADR 0225](0225-a-running-dispatched-session-stops-when-it-no-longer-holds-its-claim.md) — a claim whose device had not seen the person's close never holds, and its session is stopped as ended by the person
  - [ADR 0351](0351-only-the-live-holder-can-move-a-claimed-task-as-an-agent.md) — "once no claim is live, a session … may move the Task like any other non-holder", for a Task the person closed
- Related: [ADR 0295](0295-the-persons-done-means-land-it.md) (the person's Done approves landing), [ADR 0317](0317-a-session-hears-that-its-stale-claim-was-taken-over.md) (telling a session it lost its claim), [Tasks](../tasks.md#what-a-claim-guarantees)

## Context

On 2026-12-23 the person moved T-90vqp to Done from the CLI on one device while a Dispatched session held it on another.
The session moved it back to Review in the same minute, and the Dispatcher started a third review of finished work.
The person's move had ended the claim, and [ADR 0351](0351-only-the-live-holder-can-move-a-claimed-task-as-an-agent.md) lets any agent move a Task without a live claim.
Refusing the move where it is made is not enough: a device that has not received the close yet accepts it, and the later timestamp then won on every device.

## Decision

The person's move to Done or Cancelled is a **close** that only the person or Istaryo undoes.

- **Where an agent asks.** Its move away from the close, its claim (except a landing claim) and its checkpoint are refused, with or without a live claim, and the refusal names the person's move.
  This holds for closes recorded before this rule too.
- **In the log.** The person's move carries `stands: true`.
  After it, an agent's move or release changes no status and an agent's claim does not hold, wherever its event sorts after the close, until the person or Istaryo moves the Task on.
  A landing claim holds as before.
- **Earlier logs.** A close without `stands` keeps folding as it did, so a Task an agent reopened before this rule keeps its status.
- **The former holder** is told once that the person closed the Task and to stop.
- A close is a change of status, or a move to the same status that sets no position: dragging a card within its column does not make an agent's Done the person's.
- A Done or Cancelled an agent set stays open to other agents, as in ADR 0351.

## Rejected alternatives

- **Refusing only where the move is made.** The device that has not seen the close accepts the move, which is the order the incident may have had.
- **Applying the rule to every close in the log.** A Task that an agent properly reopened after the person's Done, under ADR 0351, would go back to Done the next time any event reached it.
- **A cut-off date instead of a field.** Devices update at different times and their clocks differ, so a date does not say which rule the writing device followed.

## Consequences

- An agent asked in conversation to reopen a Task the person closed cannot do it: the person moves it, or the agent comments to them.
  The same goes for a merge by hand that needed fixes after the person's Done and would go to Review.
- The history of a Task can show an agent's move that changed nothing.
- A device on an earlier release ignores `stands`: it accepts an agent's move, shows the Task there, and can start sessions on it, while updated devices keep it closed.
  Once it updates, its store projects the Tasks with such a close again and agrees.
- A close made on a device with an earlier release carries no `stands`, so it is protected only where updated devices refuse the move.

## Invalidation conditions

- If agents are often asked in conversation to reopen Tasks the person closed, let the person's word there open them, recorded as theirs.
- If a mechanism of Istaryo's needs an agent session itself to move a Task off the person's close, give that event an authority of its own instead of weakening the rule.

## Validation

- `tests/test_tasks.py` (`PersonsCloseTests`): refusal of every status, the person and Istaryo reopening, closes and moves in either arrival order and with equal timestamps, claims and releases unaware of the close, a landing claim, logs from before the rule, the projection on upgrade, and a Feature.
- `tests/test_tasks_tool.py`: the former holder's notice, refused checkpoint and move, for a close made here and one that arrived by sync.
- `tests/test_dispatch_claims.py`: a close that arrives while a session runs stops it.
- By hand on Linux: two processes with stores of their own, one running the release before this change, exchanged their Boards in both directions; 30,000 generated logs without `stands` folded the same in both releases.
- Not run: two real devices, Windows and macOS.
