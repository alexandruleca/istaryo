---
title: ADR 0607 — An OpenCode session whose model cannot be reached is stopped after five minutes
description: The Dispatcher stops an OpenCode session once OpenCode has reported for five minutes, before the first turn, that it cannot reach the model's provider; the failure does not count against the Task, and a try under way is never cut off.
---

- Status: Accepted
- Date: 2026-12-24
- Scope: Dispatched OpenCode sessions on Linux, in WSL and on macOS. Not run on macOS (see Validation).
- Amends: [ADR 0255](0255-four-review-rounds-before-the-person-and-failures-that-are-not-the-tasks-do-not-count.md) — what does not count as a failure: also a session whose model's provider was never reached, whether the Dispatcher stopped it or OpenCode gave up
- Related: [ADR 0455](0455-dispatched-opencode-works-on-copies-with-a-model-the-person-set.md) (Dispatched OpenCode), [ADR 0237](0237-a-devices-dispatcher-does-only-the-roles-the-person-switches-on.md) (failures in a row), Task T-9c8kv

## Context

On 2026-12-22 a Dispatched refinement on a Mac (run `de89afcb8d29`) held its Task and a session's place for an hour.
Its log has one `step_start`, 130 `retry` events and a last `error`, all `provider.transport` with EHOSTUNREACH for the computer the model runs on.
The run ended as "ended without refining the Task", which counted against the Task.

On 2026-12-24 OpenCode 2.5.1 ran on Linux with a home of its own against providers made for the purpose.
It showed:

- **A provider without a network** gives `retry` events of `provider.transport`, each with its time and that of the next try. They come after 2, 5, 9 and 13 seconds, then every 30, and reach the log as they happen.
- **A server that drops the connection** gives `provider.transport` too.
- **A server that answers 503 while it loads a model** gives `provider.internal`.
- **A model at work** gives nothing: its text and its tool calls are printed once they are complete.

So silence says nothing, and only OpenCode's own reports can tell an unreachable provider from a slow one.

## Decision

**Five minutes of reported failures end the session.** The Dispatcher's watcher reads the log of an OpenCode session as it grows.
It stops the session when, before the first turn, OpenCode has reported at least three failed tries of `provider.transport` in a row, the last at least five minutes after the first.
The run fails with "could not reach the provider of its model for 5 minutes and was stopped: …" and OpenCode's own reason.

**What the provider answers starts the count again or ends the watch.** Text, a tool call, a finished step or any event the watcher does not know ends it for the rest of the session.
A failure of another kind, such as a 503, starts the count again.
So does a try that lasted more than three minutes: by default Linux gives up connecting after about 130 seconds and macOS after about 75, so the try had one, perhaps to a slow model.

**A try under way is never cut off.** The session is stopped only while OpenCode waits for its next try.

**The failure is not the Task's.** The claim is released, a refinement's Task goes back to Backlog, and the note at the run's end is tagged `counted: false` as in ADR 0255.
The same holds when OpenCode gives up by itself with `provider.transport` before the first turn.
In the device's row of failures (`dispatch.failure_limit`) it counts, as other failures outside the Task do.

## Rejected alternatives

- **Ask the model something before each session.** It costs a request, a local model may take minutes to load for it, and the provider can go away a moment later. The Task asked to watch the real run instead.
- **Limit the time to the first answer.** A slow local model that works would be cut off, and OpenCode prints nothing that tells it from a silent provider.

## Consequences

- An unreachable provider holds a Task and a session's place for about five and a half minutes instead of an hour. Where connections time out instead of being refused, each try takes up to two minutes more, and it can be about ten.
- An outage of up to five minutes, such as a computer that restarts, still costs nothing: OpenCode goes on when the provider is back.
- Because each failure is shorter, three in a row now switch the Dispatcher's roles off on the device sooner.
- OpenCode stays in the client list, since the check of whether it can work lists models and reaches no provider. The next session may meet the same outage.
- A provider that drops every connection after more than three minutes keeps the session until its time limit.
- The time of the next try is OpenCode's and is compared with the watcher's clock. Where the clock of a WSL distribution is behind that of Windows by more than the wait, the session is not stopped early and runs as before.

## Invalidation conditions

- If OpenCode gets a setting that limits its retries before the first turn, then use it and drop the watch.
- If OpenCode reports a model that works as `provider.transport`, or renames that kind or the `retry` event, then read what it reports instead.
- If sessions are seen to be stopped whose provider came back within minutes, then raise `UNREACHED_FOR`.

## Validation

- `tests/test_dispatch_opencode.py`, `StartupTests`, with the events OpenCode 2.5.1 printed: when the session is stopped, and that an answer, a 503, a try under way and a long try prevent it.
- `tests/test_dispatch_opencode.py`, `RunTests`, whole runs in bubblewrap on Linux with a stand-in for OpenCode, with the five minutes shortened: two runs that only fail to reach the provider end early, name the cause, leave the Task Ready, unclaimed and not assigned to the person, and leave no process; two refinements OpenCode gives up on leave the Task in Backlog in the same way; a run whose provider comes back reaches Review.
- The events and their times come from OpenCode 2.5.1 on Linux in WSL, on 2026-12-24.
- The watch at its full five minutes on the log of a real OpenCode 2.5.1 without a network, on Linux in WSL on 2026-12-24: it asked for the stop after 310 seconds and 15 failed tries.
- **Not verified:** macOS. No Dispatched session with an unreachable provider ran there since this change; the Mac's evidence is the log of 2026-12-22 above. Neither was a real OpenCode stopped by the Dispatcher, on any system, nor was the time after which connecting gives up measured.
