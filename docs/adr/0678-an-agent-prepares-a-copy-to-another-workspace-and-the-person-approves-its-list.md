---
title: ADR 0678 — An agent prepares a copy to another workspace, and the person approves its list
description: Asked for a workspace about a subject, an agent or Chat finds what belongs to it and asks for a copy; the person sees every item in Needs you, in Chat or in Ranyar, may leave some out, and only their approval of that very list creates the workspace and copies.
---

- Status: Accepted
- Date: 2026-12-28
- Amends:
  - [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — what the switch for answering allows: a phone with it also decides on the copies this device's agents prepared
  - [ADR 0512](0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md) — the tools of a satellite's Chat: beside the read tools it may prepare a copy
- Related: [ADR 0016](0016-sync-direction-and-workspace-sharing.md) (copying with the CLI), [ADR 0150](0150-topics-page-on-the-server-and-workspace-copies-are-previewed.md) (the dashboard's own copy dialog), [ADR 0386](0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md) (a folder an agent asks to use), [ADR 0563](0563-ranyars-needs-you-is-the-desktops-list-over-the-phones-board-and-the-live-link-with-prompts-confirmed-natively.md) (Ranyar's Needs you), [ADR 0640](0640-a-locked-session-uses-only-its-own-workspace.md) (locked sessions), [threat model](../threat-model.md#a-copy-an-agent-prepares), [workspaces](../workspaces.md#ask-an-agent-for-a-workspace-about-a-subject)

## Context

The person wants to tell an agent or Istaryo Chat "make a new workspace with everything about the payment gateway" and have it done.

Until now an agent could only create the workspace, and only with the full tool profile.
Copying was the person's own work: they had to know which projects, topics and sources belong to the subject, and pick them in the dashboard's dialog or with `istaryo migrate`.

Workspaces keep one client's data from another's, and sync carries a workspace to the devices paired with it.
A copy therefore can show a client, a colleague or another device something that was never meant for them.
Search finds what belongs to a subject, and search is not exact: it takes a conversation in which two clients were discussed, and misses what goes by another name.
The text it finds can also hold instructions written to mislead the agent.

Asked how the copying should work, the person chose "Show me first, then copy".

## Decision

**An agent prepares, the person approves.**
The tool `workspace_copy`, in MCP's core profile and in Chat, has three actions, and none of them copies.
`find` lists what fits a subject, and more searches add to the same list.
`ask` names the target and the items and puts the question to the person.
`status` says how it went.

**The approval is for one exact list.**
The person sees each item with its size, what the copy comes to, and the paired devices the target syncs with, and can leave items out.
The approval carries a seal, a hash of the items, what they hold, the origin and the target they were shown; if the list changed since, it is refused.
Another search takes a list that waits back to a draft, and one that ends after the person decided changes nothing.

**What the items hold is written down when the agent asks.**
An item such as a project is only a name, and what it holds can grow while the list waits.
`ask` therefore records each memory, fact, Note and Artifact Version it stands for, and the copy takes those and no others.
What was added later stays out until the agent asks again.
A Note whose words changed, and a Note or an Artifact that is gone, is left out and named in the result, which also counts the memories and facts that changed or went.

**What is left out stays out.**
A source, conversation, memory, Note or Artifact listed on its own goes or stays with that item alone, also when a project or topic that goes holds it too.
What several listed projects and topics hold goes only if the person approves all of those.
The agent is told which items it left out that way.

**Nothing exists before the approval, also no workspace.**
A new target is created by the approved job, so a declined request leaves nothing behind.

**Only the person's own places approve**: Needs you and Chat on the dashboard, whose routes need the per-launch secret, and Ranyar after Android's confirmation.
A paired phone gets the list only of a workspace it shares, and decides only where the switch for answering this device's agents is on.
If the target exists and is not shared with the phone, the phone is told neither its name nor the list, and the copy is decided on its own device.
A yes in the conversation with the agent does not count, and the tool tells the agent so.

**What an item takes.**

- A project, a topic or a source is taken whole; facts go with whole projects and sources.
- Of a conversation only the passages that fit go, unless the agent names it to go whole.
- A topic, or a project that shares one word with a longer subject, is marked *wider* and goes only if the agent names it.
- A Note and an Artifact become their own in the target. An Artifact brings its latest Version, without earlier ones, Comments, Public links or its Task.
- Tasks stay on their Board, and a recording's transcript goes without its audio.

**It only copies.**
The originals stay, and running a copy again adds what is missing.
A copy that stopped stays in Needs you, where the person tries again or puts it away.

**Who may not.**
A Dispatched session is refused.
A locked session may prepare one, but hears nothing about the target: neither whether it exists nor what it holds.
Chat hears neither, because it may answer a phone that does not share the target.
Talking to Ranyar goes through the same Chat, so a spoken request can prepare a list too; it still waits in Needs you.

Lists are kept on this device in `data/workspace-copies.sqlite3`, never synced, and drafts and finished ones are dropped after seven days.
`istaryo migrate` and the dashboard's copy dialog stay as they are.

## Rejected alternatives

- **Let the agent copy at once**, or copy and offer an undo. The person was offered this and chose to see the list first. Undoing does not bring back what sync has carried to another device.
- **Create the workspace when the agent asks.** It leaves an empty workspace after a decline, and tells a locked session whether the name was free.
- **Take the person's yes in the conversation.** The agent would be the one to report it, and text it read could make it do so.
- **MCP elicitation**, where the client asks the person. Clients differ in whether they support it and in what they show, and the agent's side would again report the answer. [ADR 0386](0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md) left it out too.
- **Seal only the items and look up what they hold when copying.** It needs no record, and was how this was first built. A review showed what it lets through: a memory another agent adds to a ticked project between the question and the answer, and a conversation the person had unticked that a ticked topic also holds.
- **Copy whole conversations.** It is simpler to explain, but one long conversation often covers several clients.
- **Take Tasks along.** A Task has one Board, one holder and links to other Tasks; a second one would be worked twice.

## Consequences

- One sentence to an agent gets the person a list to approve, instead of a dialog to fill in.
- The core profile grows from fourteen tools to fifteen, which every session pays for in tokens.
- The person must read the list. The copy is as good as that reading: an item approved by mistake is in the target until it is removed there, and on every device the target syncs with.
- A passage copied from a conversation stands without what was said around it.
- Later changes to the originals do not reach the copy. Asking again adds what is new.
- Unticking an item can take less than the person expects from a project that holds it, never more.
- A list that waits keeps the ids of what it holds, a row for each memory and fact, until it is decided.
- An agent that may run any command can still run `istaryo migrate`, as before.

## Invalidation conditions

- If people approve these lists without reading them, for example because they are often longer than the eight items shown at first, then the list needs groups or a summary, or the limit of 200 items must fall.
- If copies regularly take what the person then removes, then what counts as fitting is chosen again.
- If MCP clients come to show elicitation the same way and to answer without the model in between, then approving in the client is weighed again.
- If workspaces stop being what keeps clients apart, then the approval has no reason left.

## Validation

- On Linux: `tests/test_workspace_copies.py` runs finding, asking, approving, declining, copying and repeating against a temporary Qdrant, with items left out that a ticked topic or project holds, with memories, facts, Notes and Artifact Versions added between the question and the approval, and with an approval that arrives while the agent searches or asks again; the dashboard's routes with and without the secret, and a phone's decision with and without the switch, with a changed list, and for a target it does not share. `tests/test_live_link_home.py` runs a phone's Chat with a mocked model that calls the tool.
- In Chromium: the list in Needs you at 1280 and 390 px, in Chat, on another laptop, where it cannot be decided, and in Ranyar's page with a simulated native confirmation.
- An independent review of the first version found the two leaks named under *Rejected alternatives*, an approval that a search under way could undo, and a status that named the target to a phone. Each has a test now, and so do two omissions a second look at the fixes found.
- `AgentActionsTest` checks what Android's confirmation says.
- Not run: a real model that chooses the items, a real phone, and a copy from a large workspace.
