---
title: ADR 0592 — A Dispatched OpenCode session starts only once Istaryo's server lists its tools in time
description: Before a Dispatched OpenCode session starts, and in the check of whether OpenCode can work here, Istaryo's server has to list tasks, task_edit and search inside the sandbox within the two seconds OpenCode waits, and on macOS each connection gets a server of its own, started ahead.
---

- Status: Amended
- Date: 2026-12-22
- Scope: Dispatched OpenCode sessions on Linux, in WSL and on macOS, and the pipes of Istaryo's macOS launcher (`imprint/sandbox_macos.py`), which Dispatched Grok uses too. Hosted OpenCode sessions, which the person watches, are not checked.
- Amends:
  - [ADR 0455](0455-dispatched-opencode-works-on-copies-with-a-model-the-person-set.md) — its availability: Istaryo's tools are listed before each session and in each check, and without them OpenCode is unavailable and no session starts
  - [ADR 0510](0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md) — its "Istaryo's tools and the sign-in": each connection has two pipes of its own instead of the run's two
  - [ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md) — its scope: macOS gives each connection a server of its own too
- Amended by: [ADR 0599](0599-a-sandbox-retires-its-unused-spare-server-after-60-seconds.md) — the spare on macOS waits for a connection for at most 60 seconds
- Related: [ADR 0568](0568-a-dispatched-grok-session-starts-only-once-grok-lists-istaryos-tools.md) (the same for Grok), [ADR 0499](0499-seatbelt-confines-dispatched-clients-on-apple-silicon.md) (the Seatbelt profile), [ADR 0228](0228-a-dispatched-session-that-fails-to-start-ends-the-pass-and-counts-toward-switching-off.md) (a failed start), Task T-z9prf

## Context

On 2026-12-19 a Dispatched OpenCode 2.5.1 session on a Mac (run `2cd9b2929cd6`) was offered none of Istaryo's tools.
It looked for them for 26 minutes, until they came in, and nothing had said that they were missing.

On 2026-12-22 OpenCode 2.5.1 ran in WSL on the Windows PC with a stand-in MCP server and a stand-in model on a local port, which recorded the tools each request offered.
It showed:

- **OpenCode waits about two seconds.** A server that had listed its tools within 1.7 seconds of its start was in the first turn. One that took 1.8 seconds or more was not, whether `initialize` or `tools/list` was late. OpenCode says nothing about it, and T-z9prf found that a longer `timeout` on the server's entry changes nothing.
- **Istaryo's server makes that only when it already runs.** Istaryo's server from Windows answered OpenCode's handshake, `tools/list` included, in 0.7 to 0.9 seconds once it had answered a ping, and in 3.9 seconds when it had just been started.
- **No OpenCode command lists a server's tools.** `opencode mcp list` and `GET /api/mcp` name the servers and their state, and found none in a fresh `--standalone` server.

On Linux and in WSL each connection finds a server that already answered ([ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md)).
On macOS there was one pair of pipes, and the next server started a second after the one before had ended, so a client that connected again met a server that still started.

## Decision

**Istaryo's server lists its tools first, in OpenCode's time.** Before a session starts, once its folders are laid out, a shell in the session's sandbox joins Istaryo's server through the session's own MCP entry and says what OpenCode says: `server/discover`, `initialize`, `tools/list`.
When `tasks`, `task_edit` or `search` has not been listed within two seconds, the session does not start.
The start ends with "could not start: Istaryo's tools do not reach it: its server did not list … within 2 seconds", and like any failed start its claim is released and the Task's comment says why ([ADR 0228](0228-a-dispatched-session-that-fails-to-start-ends-the-pass-and-counts-toward-switching-off.md)).
The hourly check and the check before each claim do the same after OpenCode's models, so OpenCode leaves the client list before it claims a Task.
Where Istaryo is not connected to OpenCode they do not: the client list says to connect it.

**On macOS each connection gets a server of its own, started ahead.** The launcher makes 200 pairs of pipes before the client starts, and a file `now` that names the pair the next connection uses.
Each server answers a ping before its connection comes, and the next one starts as soon as a connection takes one, as on Linux.
OpenCode in Istaryo's Seatbelt profile and Grok in its own share one broker.
Its flags, its log and the record of its pipes lie in a folder both profiles deny.

**Nothing outside makes a file where a session can write.** Grok's profile lets a session change the pipes' folder.
So every pipe is there before the session starts, and the broker opens a pipe or writes `now` only when it is the very file the launcher made, and never through a link.

## Rejected alternatives

- **Give OpenCode longer.** Its `timeout` setting does not change how long the first turn waits.
- **Have OpenCode itself show the tools, with a stand-in model.** It is how the two seconds were measured, and it is the closest to a session. It needs a server that speaks a model's protocol inside the sandbox, where no program for that is sure to be there.
- **Wait longer than OpenCode does.** The check would pass where the session then lacks the tools.
- **Make a pair of pipes for each connection as it comes, as on Linux.** There the folder is read-only for the client. Under Grok's profile it is not, and the broker would make files in a folder a session may have replaced.

## Consequences

- No Dispatched OpenCode session starts where Istaryo's server is too slow for it, and the reason is on the Board.
- A start takes some seconds longer, and so does each check: about ten seconds on the Windows PC, most of it Istaryo's server from Windows starting and ending.
- The check and the session start separate servers. One that is fast in the check and slow a moment later still gives a session without tools.
- A computer so busy that a running server needs more than two seconds is without OpenCode until the next check.
- On a Mac one more server waits beside the one in use, and a session has at most 200 connections; the next is refused at once.

## Invalidation conditions

- If OpenCode waits for its MCP servers before the first turn, or gets a setting for it, then use that and drop the time limit.
- If OpenCode waits longer or shorter than two seconds, then change `PATIENCE` to it.
- If an OpenCode command lists the tools of a server, then have OpenCode list them, as Grok does.
- If a session is seen to use up its 200 connections, then find out why it connects so often before raising the number.

## Validation

- `tests/test_dispatch_opencode.py`: what the check asks and where, which answers count, and that a server late at `server/discover`, `initialize` or `tools/list` lists nothing in time. In a whole run through Istaryo's real sandbox with a server that answers `initialize` after four seconds, no session starts, the Task is Ready and unclaimed, and its comment names the tools; before this change the session started.
- `tests/test_seatbelt_grok.py`, on Linux and in macOS CI: the broker gives three connections three servers, the second started before the first had ended; a server that does not answer is let go and tried again; none outlives the run; pipes and names that were replaced are not opened or written.
- `tests/test_seatbelt.py`, in bubblewrap on Linux and in Seatbelt in macOS CI: two connections get two servers, twice in the same temp folder, and the client can change neither the pipes nor `now`.
- On the Windows PC in WSL on 2026-12-22, with OpenCode 2.5.1 inside Istaryo's sandbox on settings made by `opencode.settings()` and a stand-in model: with Istaryo's server from Windows the check passed and the first turn offered 28 of its tools; with a server that answered `initialize` after four seconds the check refused, and an OpenCode started all the same was offered none.
- Not verified: a real OpenCode or Grok session on a Mac, which is Task T-1skh7.
