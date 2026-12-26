---
title: ADR 0568 — A Dispatched Grok session starts only once Grok lists Istaryo's tools
description: Before a Dispatched Grok session starts, and in the check of whether Grok can work here, Grok lists Istaryo's tools from the run's Grok home inside both sandboxes, connecting twice as a session does; without tasks, task_edit and search no session starts.
---

- Status: Amended
- Date: 2026-12-22
- Scope: Dispatched Grok sessions. Hosted Grok sessions, which the person watches, and the other clients are unchanged. The check runs on a Mac too, where it has not been tried.
- Amends:
  - [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) — its "Istaryo's tools" and its "Availability": Grok lists the tools before each session and in each check, and without them Grok is unavailable and no session starts
- Amended by: [ADR 0600](0600-a-grok-launch-checks-istaryos-tools-once-in-the-session-home.md) — the launch checks tools in the session home and clears cached availability on a failed check
- Related: [ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md) (each connection gets a server of its own), [ADR 0228](0228-a-dispatched-session-that-fails-to-start-ends-the-pass-and-counts-toward-switching-off.md) (a failed start), [ADR 0510](0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md) (Grok on a Mac), Task T-rj94b

## Context

From 2026-12-17 to 2026-12-22 every Dispatched Grok session on the Windows PC started without Istaryo's tools; [ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md) gives the cause.
Grok went on without them.
Its runs, half of Mend's on 2026-12-22 among them, worked for minutes or hours without the Board, recorded nothing there, and each ended as a failure that said only what Grok last wrote.

No check caught it.
The check of whether Grok can work here had Grok list its models inside both sandboxes with Istaryo's server started, but no Grok command connected to the server.
Before a start, only the sandbox was tried.

The cause was first thought to be that Grok reads `mcp_servers` in `requirements.toml` as a policy only and starts nothing from it.
On 2026-12-22 Grok 2.0.25 showed otherwise: `grok inspect` lists the run's server with the source `requirements`, `grok mcp list-tools imprint` starts it inside Grok's sandbox, and a session lists its tools once the connection holds.

## Decision

**Grok lists the tools first.** Before a session starts, once its Grok home is laid out, Grok runs `grok --sandbox istaryo mcp list-tools imprint` twice from that home, inside Istaryo's sandbox with the server the session gets, as a session connects twice.
When a listing fails, or `tasks`, `task_edit` or `search` is missing from either, the session does not start.
The start ends with "could not start: Istaryo's tools do not reach it: …", which the run records, and like any failed start its claim is released and the Task's comment says why ([ADR 0228](0228-a-dispatched-session-that-fails-to-start-ends-the-pass-and-counts-toward-switching-off.md)).

**The check of whether Grok can work here lists them too.** The hourly check and the check before each claim list them the same way after Grok's models.
So Grok leaves the client list with the reason before it claims a Task, and a failure that lasts does not fail one start after another.
Where Istaryo is not connected to Grok they are not listed: the client list says to connect it.

**The server's entry stays where it was.** Istaryo's server keeps its entry in the run's `requirements.toml`, which Grok starts and which no project's entry of the same name replaces.

## Rejected alternatives

- **Watch a session's first minutes for `mcp_auth` or a missing tool.** The session would already hold the claim and have run its first turn, and what to watch for is Grok's own wording, which changes between versions. The Task asked for a check before the start where one is possible.
- **Move the server's entry to `config.toml`.** It was the first guess at the cause. Grok 2.0.25 starts the entry from `requirements.toml`, where no project's entry of the same name replaces it ([ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md)).
- **List the tools once.** One listing makes one connection, and passes where a session's second connection fails: that is what failed on the Windows PC.
- **Check only before a session.** A failure that lasts would claim a Task and fail at every start until the hourly check, and enough failed starts in a row switch the Dispatcher off.

## Consequences

- No Dispatched Grok session runs without the Board: one whose tools do not come fails at its start with the reason, and its Task is left for another client.
- The reason says what Grok said, for example "Failed to list tools: MCP server 'imprint' handshake failed: connection closed: initialize response".
- A start takes a few seconds longer. Each listing starts Istaryo's server three times (two connections and the server that waits ahead, [ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md)), before the claim and again before the session. The models check no longer starts Istaryo's server, since the listing does.
- The listing is read in Grok 2.0.25's form: a heading `Tools for imprint (N):` and a line `- name (…)` for each tool. A Grok that prints it otherwise is unavailable, saying its list lacks the tools, until the reading follows.

## Invalidation conditions

- If Grok can be told that a session needs an MCP server and then ends a session that cannot reach it, then let Grok hold that and drop the listing before a start.
- If Grok prints `mcp list-tools` in another form, then read the new one.
- If Grok no longer connects twice as a session starts, then list the tools once.

## Validation

- `tests/test_dispatch_grok.py`: the run's home names Istaryo's server in `requirements.toml` and not in `config.toml`; the listing runs twice inside both sandboxes, from the run's home with the session's server, and stops at the first that fails; a list without the tools, a failed listing and a missing server each give their reason; a session starts only after its home is laid out and the tools are listed, on Linux and on a Mac.
  Whole runs through Istaryo's real sandbox and server, with a stand-in Grok that connects to the server and lists its tools as Grok 2.0.25 prints them: two Tasks reach Review. A Grok whose list has only `mcp_auth`, or no `imprint` server, is off the client list with the reason. A start whose listing went wrong after the check before the claim ends with "could not start: Istaryo's tools do not reach it: …", with no session, the Task Ready and unclaimed, and the reason in its comment.
- On the Windows PC on 2026-12-22, with Grok 2.0.25, the person's sign-in, a Grok home made by `grok.files()`, Istaryo's sandbox and Istaryo's server from Windows: both listings found Istaryo's thirteen tools. With the sandbox script before [ADR 0567](0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md), the second listing failed with "Failed to list tools: MCP server 'imprint' handshake failed: connection closed: initialize response", the failure the Windows PC's sessions had, and the check said so.
- Not verified: a Mac, and a whole Dispatched run started by the Dispatcher on Windows in WSL, which needs a release.
