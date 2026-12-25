---
title: ADR 0555 — A Dispatched Grok session gets the time its sign-in leaves
description: When Grok's sign-in ends before a session's time limit would, the Dispatcher still starts Grok, with a limit of what the sign-in leaves less ten minutes, down to half an hour, and every check of the limit keeps to it.
---

- Status: Amended
- Date: 2026-12-21
- Scope: Dispatched Grok sessions. Hosted Grok sessions, which end with their sign-in, are unchanged.
- Amends:
  - [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) — its sign-in shown read-only: a session that would outlast the sign-in is shortened to what it leaves instead of not started, and Grok is unavailable only when not even half an hour fits
- Amended by: [ADR 0595](0595-a-dispatched-run-keeps-the-time-limit-it-was-given.md) — closes the known gap for `--minutes` in the session's deadline and the check of unwatched runs
- Related: [ADR 0220](0220-a-dispatcher-starts-agent-sessions-for-board-tasks-when-the-person-switches-it-on.md) (`dispatch.session_minutes`), [ADR 0376](0376-dispatch-limits-hold-without-a-live-watcher-and-renamed-tasks-keep-their-run.md) (the limit holds without a watcher), [ADR 0228](0228-a-dispatched-session-that-fails-to-start-ends-the-pass-and-counts-toward-switching-off.md) (a failed start counts), [ADR 0510](0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md) (the sign-in on a Mac)

## Context

T-b8hdz, found on T-51qaf on 2026-12-19 on the Mac with Grok 1.0.116.
`dispatch.session_minutes` was 360 there, and a fresh Grok sign-in lasted about six hours.
[ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) starts a session only when the sign-in lasts ten minutes beyond the session's time limit, and at the hourly check an hour and a half beyond it.
Grok needed seven and a half hours there and was never offered.
The client list said to run `grok login`, which gives another sign-in of the same length, so its advice could not help.
The live run on T-51qaf needed `IMPRINT_DISPATCH_SESSION_MINUTES=60`.

The Task's acceptance allowed either a shorter session or a client list that names the setting as the reason.
The person delegated the choice, and it was made for them on 2026-12-21.

## Decision

**A session gets what the sign-in leaves.**
When the sign-in ends before the session's time limit (`dispatch.session_minutes`, or the limit the run was given) and ten minutes more, the session's limit becomes the whole minutes the sign-in leaves, less those ten minutes.

**Half an hour is the shortest session worth starting.**
A session is never shortened below it, and one whose limit is shorter than half an hour is never shortened at all.
When not even that fits, Grok is not started.
The hourly check and the check before a claim offer Grok while such a session still fits an hour and a half from now: the next check is an hour away, and a claim travels before a start.

**Every check of the limit keeps to it.**
The run records its shortened limit, and the Dispatcher that watches it, one that takes it on after a restart, the check of runs nobody watches, and the session's own Istaryo server (`IMPRINT_DISPATCH_DEADLINE`) stop the session there.
So no session runs past its sign-in's end.

**The run says so.**
The first line of the session's log and the Dispatcher's log say, for example, "Grok's sign-in ends on 2026-12-21 at 18:40, so this session has 95 minutes, not the 360 of dispatch.session_minutes".

**The reason names what helps.**
When Grok is unavailable, the client list says when the sign-in ends and that it is too soon for a half-hour session.
It says to run `grok login`, or to open Grok once, only when the sign-in has ended or has less than half an hour left, because only then does a new sign-in help; otherwise it says to open Grok once the sign-in has ended.
It names `dispatch.session_minutes` only when the setting is under half an hour, since only then would a shorter setting fit.

## Rejected alternatives

- **Keep Grok unavailable and name the setting as the reason.** The Task's other option. It leaves Grok unused for hours on a device with long sessions while its sign-in could still hold a session of several hours.
- **Keep telling the person to run `grok login`.** What the client list said before: a new sign-in lasts as long as the one it replaces, so the advice cannot help while the sign-in still has time left.

## Consequences

- With `dispatch.session_minutes` at 360 and a fresh six-hour sign-in, Grok gets a session of up to 350 minutes, then shorter ones as the sign-in runs down, and leaves the client list for its last two hours.
- With the default 60 minutes, Grok leaves the client list with two hours left instead of two and a half, and a session that starts in the last 70 minutes of a sign-in is shortened.
- A shortened session stopped at its limit says so on the Board with its own number ("ran past its 95-minute limit"), or "reached its session time limit" when its own server stopped it first.
- The Dispatcher's run store gains a `minutes` column, added to an existing store when it is opened. A run recorded before it has none and keeps to the limit it had.
- Known gap: a limit given with `istaryo tasks dispatch run --minutes` still reaches only the Dispatcher that watches the run, as before; the session's own server and the check of unwatched runs keep to `dispatch.session_minutes`.
- How long a fresh Grok sign-in lasts was seen once, about six hours, on one account.

## Invalidation conditions

- If Grok gets a way to run a session without renewing the sign-in, or saves a renewal from another command, the shortening goes, with [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md)'s check of the sign-in's end.
- If most shortened Grok sessions of under an hour end at their limit without a checkpoint, the shortest session worth starting is raised.

## Validation

- `tests/test_dispatch_grok.py`, with `dispatch.session_minutes` at 360: a sign-in with seven hours left gives a full session; three hours, a 169-minute session that says so; 100 minutes, off the client list without `grok login` while a start now gets 89 minutes; 25 minutes and an ended sign-in, off the list with `grok login`; and a setting of 20 minutes is the shortest session and is named.
  A whole run through Istaryo's real sandbox and server, with a stand-in for Grok and a sign-in with three hours left, reaches Review with the shortened limit recorded and named on its log's first line.
- `tests/test_dispatch_ytc4j.py`: a limit a client shortened reaches the watcher, a Dispatcher that takes the run on, the session's deadline variable and the check of unwatched runs.
- Run in WSL (Ubuntu 26.04) with bubblewrap.
- Not verified: a real Grok sign-in, how long one lasts on other accounts, and macOS.
