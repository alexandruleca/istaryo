---
title: ADR 0680 — Agents may add Notes and reminders in their own name and see who works beside them
description: Over MCP an agent can write a new Note, set a reminder or timer and take back one that agents set, each marked with its name; it can also read who runs in its workspace and what tokens were used. What the person wrote or set stays theirs, and starting sessions, answering prompts, recordings, scheduled jobs and settings stay out of MCP.
---

- Status: Accepted
- Date: 2026-12-28
- Amends:
  - [ADR 0158](0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md) — agents set reminders and timers too, and the scheduler notices within two seconds what another process wrote
  - [ADR 0443](0443-echo-may-take-a-new-note-by-voice-and-nothing-more.md) — beside Echo, an agent may add a new Note
  - [ADR 0479](0479-a-note-echo-took-says-so-on-the-page-and-beside-its-searchable-text.md) — the mark also names an agent that wrote a Note
  - [ADR 0515](0515-reminders-sync-between-paired-devices.md) — an entry an agent set travels with the agent's name beside its maker
- Related: [ADR 0401](0401-coding-client-mcp-sessions-default-to-the-core-tool-profile.md) (the core tool profile), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (agents on linked devices), [ADR 0320](0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md) (the dashboard's secret), [ADR 0640](0640-a-locked-session-uses-only-its-own-workspace.md) (locked sessions), [ADR 0678](0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md) (copies to a workspace), [MCP](../mcp.md), [threat model](../threat-model.md#what-an-agent-may-write-among-your-own-things)

## Context

MCP covered memory, the Board, skills and Artifacts.
Notes, reminders, the list of running agents and token use existed only in the dashboard, Chat and Ranyar.
The person asked that MCP "support the agents and everything that is new besides the memory".

An agent is not the person, and text it reads can tell it what to do.
Everything the dashboard offers was therefore weighed on its own, and not simply passed on.

Two facts limited how a Note or reminder can say that an agent made it:

- A device on an earlier release drops a synced Note whose maker it does not know, and turns an unknown maker of a reminder into the dashboard.
- Search ranks the copy of a Note the person wrote as their own approved words.

The MCP server is a process of its own for each client session.
It holds no link to a paired device, and the scheduler, which waited up to a minute between looks at its store, did not learn of an entry that another process wrote.

## Decision

**An agent adds, and never changes what is the person's.**

- `take_note` writes a new Note, with a title and Markdown text. No tool changes, deletes or restores one. The same words from the same session are one Note, so a repeated call writes nothing twice, and a Note the person deleted is not written again.
- `reminders` sets a reminder or a timer, lists the ones that wait in the workspace, and cancels one by its id if an agent set it. The person's own are refused.
- A reminder the person changes is theirs from then on: it loses the agent's name, and no agent can cancel it.
- The reply says when the dashboard's server does not run here, because then nothing rings and a new Note is not yet searchable.
- At most twenty reminders and timers set by agents wait in a workspace.
- Secrets in either are replaced before anything is stored, and the reply says how many, so that the agent tells the person.
- A Dispatched session may list reminders, and is refused the rest: nobody asked it there.

**Both say who made them.**
The Notes page shows "Written by" and the agent's name with its client; the Reminders page, the alert and the phone's notification show "Set by" and the same.
The name is the one the agent goes by on the Board.

**A new field carries the name, and the known makers stay.**
A Note an agent wrote is stored and sent as Echo's, with the field `agent` beside it.
An earlier release accepts it and shows Echo's mark, which is wrong in name but right in what matters: not the person's words.
Its searchable copy says the same, so no device ranks it as the person's own.
A reminder has the maker `agent` and the same field; an earlier release shows the dashboard as its maker.
When it sends the entry back without the field, the agent's name stays if the words, the time and the repetition are the same, and goes if the person changed them there.
A device that only an earlier release told of an entry leaves the field out too, so that it takes no name away.

**Who runs and what was used are two more reads of `tasks`.**
`agents` lists the agents in the workspace, here and on linked devices, with client, model, project, Task and whether one waits for the person.
It asks the dashboard's server, which holds the links, and says so when that server does not run.
What an agent asks the person, messages, folders and commands are left out.
`usage` gives the tokens used on this device by day, client and model, or by role for one Task, with an estimated price.
Both cover one workspace, so a locked session learns of no other.

**The scheduler looks at its store's file every two seconds** and reads it when the file changed, so a timer that an agent sets rings on time.

**These stay out of MCP:**

- Starting a session. It costs money and runs commands; a Ready Task and the Dispatcher do that under the person's switches.
- Answering another agent's prompt, or writing to it as the person. One agent could approve for another; a Board comment reaches it under the writer's own name.
- Changing, deleting or restoring a Note.
- Starting a recording, which records people. Transcripts can be searched.
- Scheduled jobs and scheduled questions, which run later without anyone watching.
- Settings, model connections, pairing, sync, workspace roots, updates, Public links, core memories and the decisions of Organize.

## Rejected alternatives

- **A new maker `agent` in what a Note sends.** It is the clearest record, and an earlier release drops every such Note.
- **Leave the maker as the person.** Agents and search would take an agent's text for the person's approved words.
- **Let agents change Notes they wrote.** The person may have edited one since, and an agent that reads a misleading text could rewrite it.
- **Let agents cancel any reminder.** A text could talk an agent into removing the one that matters.
- **One tool for all of it, or a tool for each read.** One tool needs a long description to say what each action takes. Two more tools for `agents` and `usage` cost every session more tokens than two more actions of `tasks`.
- **Read the links' reports from a file** instead of asking the dashboard's server. The reports live in memory by design and change every few seconds.
- **Have the MCP server wake the scheduler over HTTP.** It works only while the caller finds the server; looking at the file covers every writer.

## Consequences

- "Remind me at six to call the bank" and "put that in a Note" work in any connected client.
- The core profile grows from fifteen tools to seventeen, and its schemas from about 15,600 characters to 17,050, which every session pays for.
- An agent can fill the Notes page with text nobody asked for. The mark shows whose it is, and the person deletes it.
- A device that received such a Note before its update shows Echo's mark until the Note changes.
  A reminder it received then, or through a device on an earlier release, shows as set on the dashboard until it changes, and agents there cannot cancel it.
- The list of reminders shows an agent the words of the person's own in that workspace.
- With [Board work on this device](../tasks.md#board-work-on-this-device) off, `tasks` is gone, and with it `agents` and `usage`.
- An agent that may run any command can still reach what other programs of the same user can, as before.

## Invalidation conditions

- If agents often write Notes or reminders nobody asked for, then each needs the person's confirmation, or the tools move to the full profile.
- If all supported releases know the field `agent`, then a Note can be sent with the maker `agent`.
- If the core profile's size costs more than these tools are used, then they move to the full profile.
- If MCP servers come to hold the live links themselves, then `agents` no longer needs the dashboard's server.

## Validation

- On Linux: `tests/test_agent_personal_tools.py` covers writing, repeating, the deleted Note, secrets, the refusals, the limit and cancelling; `tests/test_agents_tool.py` covers the two reads, linked devices, a server that does not run and another workspace's agents. `tests/test_schedule.py` writes an entry from outside the scheduler and waits for it. The sync tests exchange both kinds with their names.
- With the previous release's code as the other device: it took the Note, a reminder and a timer. After an edit there, the reminder was the person's, and the Note and the timer still named the agent.
- An independent review of the first version found that an agent could cancel a reminder the person had rewritten, that a repeated Note in the Trash was reported as saved, that a reminder was promised to ring with no server to ring it, and that a text with line breaks could pass for another entry of the list. Each has a test now.
- In Chromium: the marks on the Notes and Reminders pages and in the alert, on the desktop's pages and Ranyar's.
- `SatelliteTest` checks the name in the phone's alert.
- Not run: a real phone's notification, and clients other than the ones the tests imitate.
