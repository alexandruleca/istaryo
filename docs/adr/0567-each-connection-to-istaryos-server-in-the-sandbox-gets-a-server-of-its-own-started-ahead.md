---
title: ADR 0567 — Each connection to Istaryo's server in the sandbox gets a server of its own, started ahead
description: On Linux and in WSL, Istaryo's sandbox gives each MCP connection of a confined client its own pipes and a server started before the connection comes, so a client that connects again never meets the server of the connection before it.
---

- Status: Amended
- Date: 2026-12-22
- Scope: Istaryo's sandbox on Linux and in WSL (`imprint/sandbox.sh`), which Dispatched Grok and OpenCode sessions and hosted sessions run in. The Seatbelt sandbox on macOS and the sandbox on native Windows keep one pair of pipes and are not decided here.
- Amends:
  - [ADR 0448](0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md) — its "Istaryo's tools": each connection has pipes of its own in the read-only folder, and the next server starts as soon as a connection takes one
- Amended by:
  - [ADR 0592](0592-a-dispatched-opencode-session-starts-only-once-istaryos-server-lists-its-tools-in-time.md) — its scope: on macOS too each connection gets a server of its own, started ahead
  - [ADR 0599](0599-a-sandbox-retires-its-unused-spare-server-after-60-seconds.md) — the spare waits for a connection for at most 60 seconds
- Related: [ADR 0455](0455-dispatched-opencode-works-on-copies-with-a-model-the-person-set.md) (the client starts once the first server answers), [ADR 0463](0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md) (Dispatched Grok), [ADR 0568](0568-a-dispatched-grok-session-starts-only-once-grok-lists-istaryos-tools.md) (Grok lists the tools before a session starts), Task T-rj94b

## Context

Every Dispatched Grok session on the Windows PC's WSL (Ubuntu 26.04, Grok 2.0.25, Istaryo on Windows) started without Istaryo's tools, from the first one on 2026-12-17 (run `d8fca8609bcb`) to those of 2026-12-22 (`7614ec9105f3`, `770216e50aec`, `f571aa3ca133`).
Grok's `search_tool` for `imprint` found only `mcp_auth`, with "This MCP server failed during live tool discovery", and `McpAuth` was refused with "No one is at the terminal to sign in".

On 2026-12-22 on the Windows PC, a real `grok -p` session ran with a Grok home made by `grok.files()`, inside Istaryo's sandbox, with the person's sign-in shown read-only as a Dispatched session gets it.
It showed:

- **Grok connects twice.** A session connects to the server once to list its tools, closes that connection about a second later, and connects again to work.
- **The sandbox served one connection at a time.** It had one pair of named pipes and started the next server only once the one before had ended. Istaryo's server from Windows ended about 1.8 seconds after its input closed, and answered its first message about 3.4 seconds after it started.
- **The second connection met the first server.** It opened `out` while the first server was still ending, read the rest of that server's output and closed with it. Grok then offered only `mcp_auth` for the server for the rest of the session.
- **A stand-in server showed the same.** One that ended at once gave the session its tools. One that waited two seconds before it ended gave only `mcp_auth`, as Istaryo's real server did.
- **A server that still starts is not waited for.** When the second connection waited for a server that took ten seconds to start, the first `search_tool` found the server "still loading" and no tools.

## Decision

**Pipes of its own for each connection.** The read-only folder `.tools` in the run's temp folder holds a folder for each connection, `1`, `2` and on, each with its own `in` and `out`, and a file `now` that names the folder the next connection uses.
The client's entry stays `sh <tmp>/.tools/connect`: the script reads `now` and joins that folder's pipes.
A connection that comes while the one before has just taken that folder, and before `now` names the next, waits for it, at most 30 seconds.

**The next server starts ahead.** Each server starts before its connection comes and first answers a ping, as before.
As soon as a connection takes a folder, the next folder is made, `now` names it, and its server starts.
So a client that connects again finds a server that answers at once, never the one before, which may still be ending.
A server that does not answer is tried again in a new folder after a second.

**The first server still holds the start.** The client starts only once the first server answers ([ADR 0455](0455-dispatched-opencode-works-on-copies-with-a-model-the-person-set.md)), and the sandbox fails as before when it does not.

## Rejected alternatives

- **One pair of pipes, and wait for the server before to end.** What the sandbox did: the second connection met the ending server's output.
- **Start the next server only when a connection ends.** No server would wait beside the one in use, but a client that connects again would wait for a server to start, about 3.4 seconds from Windows, and Grok's first turn does not wait for one ("still loading").
- **A spare server that stops after a while, with one started on demand later.** It would save the idle server, but stopping it safely while a client may be opening its pipes was more than the fix needed. It was not tried.
- **Have Grok connect once.** Grok decides when it connects, and a later version may connect otherwise: the sandbox has to serve a client that connects again either way. No setting for it was looked for.

## Consequences

- A client that connects again gets a server at once, whatever the server before it does while it ends.
- One more server waits beside the one in use for the whole session. Istaryo's server from Windows took 158 MB of memory on the Windows PC while it waited.
- Two connections opened at the same moment, before the first has taken its folder, could still share a server. Grok's two connections come one after the other.
- When the run ends, every folder still there is woken, so no server outlives the run.
- macOS and native Windows still have one pair of pipes. A Grok that connects twice there may meet the same failure; [ADR 0568](0568-a-dispatched-grok-session-starts-only-once-grok-lists-istaryos-tools.md)'s check then keeps Grok from starting, with the reason.

## Invalidation conditions

- If the clients confined here connect to Istaryo's server once per session, then drop the server that waits ahead and start each one on demand.
- If two connections at once are seen sharing a server, then give each connection its folder in a way two clients cannot race for.
- If an idle Istaryo server costs enough to matter on the devices that run sessions, then stop the waiting server once a session has settled and start one on demand.

## Validation

- `tests/test_sandbox.py` in WSL (Ubuntu 26.04, bubblewrap): a client that goes once it has its answer, then one that connects at once, with a server that takes two seconds to end, each get an answer from a server of their own, the second started before the first had ended. With the earlier script the second got nothing. A session cannot replace `now` or a folder's pipes with a link, every server ends with the run, and the first server still holds the start.
- On the Windows PC on 2026-12-22, with Grok 2.0.25, the person's sign-in, a Grok home from `grok.files()`, Istaryo's sandbox and Istaryo's server from Windows: with the earlier script the session's first `search_tool` found only `mcp_auth`; with this one it found Istaryo's thirteen tools, `tasks`, `task_edit` and `search` among them.
- Not verified: macOS and native Windows, which this record does not change, and a whole Dispatched run started by the Dispatcher on Windows, which needs a release.
