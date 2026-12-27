---
title: ADR 0663 — A Task budget warns once and holds new Dispatched starts only when the person asks
description: The person can set a budget for a Task on a device, in tokens or estimated dollars; Istaryo tells them once near it, holds new Dispatched sessions at it if they asked for that, and stops nothing that runs.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: one Task's recorded use on one device ([ADR 0661](0661-each-token-use-is-recorded-once-with-the-session-and-task-it-belongs-to.md)); not a Feature, a project or a client's plan
- Related: [ADR 0220](0220-a-dispatcher-starts-agent-sessions-for-board-tasks-when-the-person-switches-it-on.md) (the Dispatcher's daily limit), [ADR 0299](0299-mend-symptoms-are-detected-and-shown-whether-or-not-mend-is-on.md) (pass-overs and symptoms), [ADR 0662](0662-token-cost-is-an-estimate-from-a-dated-table-of-api-prices.md)

## Context

The Dispatcher can work, review, return and rework one Task many times.
Its limits count sessions a day and minutes a session, so a Task that goes round in circles is noticed only by someone who looks at its tokens (T-ewh4m).

## Decision

- **A budget is off until the person sets one** in the Task's drawer, in tokens or in dollars estimated at API prices. It counts everything given to the Task on this device: its Dispatched runs, its claims and their sub-agents.
- **One warning a budget.** When the use reaches `tasks.budget_warn_percent` (80 by default), Istaryo writes one comment addressed to `user`. The warning is marked before it is written, so two passes give one. A changed budget has a warning of its own, and one set when the use is already past the threshold gives none, since the person sees it there.
- **Holding is a second choice, off by default.** With it, no new Dispatched session starts on the Task at the limit: work, review, refining, an agent's landing or a mending, by the Dispatcher or by hand. Land and Deploy without an agent use no tokens and go on. The review of a whole Feature belongs to the Feature, so a Task's budget does not hold it.
- **The Board says why the Task waits.** The Dispatcher passes it over with the reason and takes others. That wait is not a symptom, because no mending can end it. It ends on the next pass after the person raises or removes the budget.
- **A running session is never stopped for it.** It may use more than what was left, and so may a request under way.
- **Only the person changes it.** The dashboard's routes for it are person actions, no MCP tool or command has it, and an agent that passes one to `task_edit` is told that it was ignored.
- **What is not counted is said beside it:** missing use, claims on other devices, tokens without a price, and an old count. Nothing recorded shows as a dash, not as 0%.
- **Budgets that cannot be read hold** Dispatched starts, with that as the reason: a limit the person set is not passed over in silence.

## Rejected alternatives

- **Stopping the session at the limit.** Its unpushed work and the tokens spent on it would be lost, to save the rest of one session.
- **A default budget for every Task.** Sizes differ too much for one number, and warnings nobody asked for would be ignored.
- **Holding a Task whose use is missing or old.** A client that reports no tokens would then never be started on a Task with a budget.
- **One budget over every device.** Uses are not synced, so no device knows the sum. A paired device goes by its own.
- **Holding interactive sessions.** The person starts those and sees them.

## Consequences

- The meter runs once a minute, so a session can start in the minute before the use of the last one is counted.
- A Task worked on two devices can use its budget on each.
- In dollars, use without a price is not in the sum. The drawer and the warning say so, and a budget in tokens has no such gap.
- What a budget in dollars counts depends on the price table of the installed release.
- A Done Task whose landing needs an agent waits as well. The Board shows it as not landed, and its drawer says that the budget is used up.

## Invalidation conditions

- If uses are synced between paired devices, a budget should count them all.
- If a client reports its use while a request runs, the check can come before the next request and not only before the next session.

## Validation

- `tests/test_task_budgets.py`: off by default, one warning for a sub-agent that crosses the threshold, runs added up, a raised budget, the setting, dollars with a part that has no price, a comment that failed, who may change it, refused values.
- `tests/test_dispatch_budgets.py`: the pass-over and its end, a start by hand, a session that goes on past the limit, no mending.
- `imprint/ui/tests/task-cost.spec.ts`: set, change, remove, what is held and what is left out.
- Not run: a real Dispatched session against a budget.
