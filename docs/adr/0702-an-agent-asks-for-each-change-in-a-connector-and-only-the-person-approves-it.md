---
title: ADR 0702 — An agent asks for each change in a connector, and only the person approves it
description: Behind a switch per connector, off by default and turned on with a sign-in that asks for more, an agent can ask to change something in a service; the person sees the account, the tool and every argument, and their approval in Istaryo makes that very change, once.
---

- Status: Accepted
- Date: 2026-12-29
- Scope: the device that signed in; its paired devices still only read, and Google was not tried for real
- Amends:
  - [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — what the switch for answering allows: a phone with it also decides on the changes this device's agents ask to make in a connector
  - [ADR 0630](0630-agents-read-connected-services-through-istaryos-own-mcp-server.md) — its "Reading only": an agent may ask for a change where the person allows it, and a service's own mark no longer suffices for Google once the sign-in allows more
- Related: [ADR 0685](0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md) (its switch is for reading, and stays so), [ADR 0631](0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md) (whose connector it is), [ADR 0678](0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md) (an approval that names what was shown), [ADR 0554](0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md) and [ADR 0609](0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md) (automode and kept answers, which do not reach here), [ADR 0622](0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md) (the PIN), [ADR 0513](0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md) (notifications), [threat model](../threat-model.md#connectors)

## Context

Agents read the person's mail, calendar and other services through Istaryo, and can change nothing there.
The person wants them to write a draft, move an event or add an entry in an application of their own (T-0kbkq).

What an agent reads in a mail was written by a stranger, and may tell it to send, invite or delete.
So the agent's word that the person wants a change is worth nothing, and neither is an approval that was given for something else or by a rule.

What Google's documentation says on 2026-12-29:

- The addresses that end in `/mcp/v1` offer sending, replying, forwarding and deleting events, and ask the person themselves when a call needs approval: it returns `resultType: "input_required"` with Google's own message and choices, which the client must show, and a client without the elicitation capability gets the error -32021.
- The addresses that end in `/mcp/v1self`, which Istaryo uses, leave those tools out and ask nothing.
- Drafts and labels need `gmail.modify`, for which Google's page says that it may read, compose and send. Changing events needs `calendar.events`.

A server's `readOnlyHint` and `destructiveHint` are its own word, and both may be missing.

## Decision

**A switch per connector, off by default.** Turning it on starts a new sign-in that asks for reading and changing together: `gmail.modify`, `calendar.events`, or the permissions of a server that the person ticks.
The switch is on only once the service granted them; until then, and when it does not, the sign-in there was goes on reading.
Where the sign-in allows it already, or the server needs none, it is on at once.
Turning it off holds at once and refuses what waits.
The service keeps the wider permission until the person signs out and in again, and the page says so.
A sign-in that ends takes the switch with it.
Only the dashboard's per-launch secret moves the switch: no MCP tool, no paired device, no phone.

**What counts as changing.** Everything Istaryo does not know as reading.
At Google those are the tools on a list in the code once the sign-in allows more, since a wrong mark is then no longer harmless.
For another server the mark `readOnlyHint: true` is believed as before, and a tool without it counts as changing.
`connectors` lists such tools apart, only while the switch is on, and never calls one.

**Every change is asked for.** There is no milder class for now, for a label or a draft either.
An agent calls `connector_change` with the tool and its arguments, and that is a row of `connector-changes.sqlite3`, not a prompt of its client.
So what answers prompts cannot answer it: automode, "always allow", learned guidelines and Mend act on other records, and the Dispatcher has no part in it.
A Dispatched session is refused, since nobody is there.

**What the person sees.** The connector, the account Google names or the server's address, the tool, what its server says of it, whether that says it may delete or overwrite, and every argument in full.
Arguments the tool does not know are refused, and those left out are listed with the server's defaults, because either could make the change another than it looks.
A character that does not show is spelled out, numbers travel as text so that no browser rounds them, and long content must be opened before **Approve this once** works.
When the same change was asked for within the last day, the entry says what became of it.

**What an approval is.** It carries a seal over the row: connector, sign-in, tool, arguments, time.
It is taken once, within an hour, while the switch, the sign-in and the workspace are those it was asked with.
The dashboard's server then makes the call itself; the agent's process never holds an approval.
It is given in the dashboard, or in Ranyar with its PIN on a phone that may answer this device's agents.
Such a phone gets the arguments over the live link, unredacted, because the person decides on what they see; no other device is sent the change, and a notification says only that a client asks.

**Once, or unknown.** The request leaves at most once.
A sign-in is renewed before it leaves, not after.
When the connection breaks, or the server answers with a fault that says nothing of the change, the change is **lost**: the person and the agent are told that it may have been made, and nothing sends it again.
Only an error that shows the call was not begun counts as not made.

**Google stays at `/mcp/v1self`.** The person's one approval is the one in Istaryo.
So agents still send no mail and delete no event; they write drafts.
`create_filter` is left out, since it needs a further permission.
A server that asks for input in the middle of a call is told no, and the change counts as not made.

**What is kept.** What a change would do is erased when it is decided or over, what the service answered an hour later, and the row after a day.
The store is not synced, and learning a session leaves out both the arguments and the answer.
That now holds for the sessions Istaryo hosts too, whose own way of learning had missed what a connector returned.
A client's own prompt for the tool, which paired devices see and Istaryo keeps, names the tool without the arguments.

**Paired devices only read.** "Let `<device>` use my connectors" was given for reading, so a change asked for from another device is refused, and the agent is told where to have it made.
To add it would take:

- a switch of its own for the pair, set on the device that signed in, beside the one for reading;
- the approval on the device that signed in, or on a phone of its own, never on the one that asks, naming that device and its agent's client;
- the change stored and made where the sign-in is, with the asking device told only the outcome;
- the pair, both switches and the workspace read again when it is asked, approved and made;
- limits per pair, so that another device cannot fill the list.

## Rejected alternatives

- **The client's own permission prompt.** Each client shows arguments its own way, some shorten them, and "always allow", automode and a flag at the start answer them without the person.
- **MCP elicitation in the agent's client.** Few clients support it, and what the person clicks reaches Istaryo through the agent's process.
- **Google's `/mcp/v1` with its own prompts.** It would allow sending, but the person would answer twice, once for Istaryo and once for Google, whose choices also include allowing a tool for good. It can be added later.
- **Asking only for tools marked destructive.** A sent invitation is not destructive by any mark and cannot be taken back, and the mark is the server's word.
- **An approval for a tool, a recipient or a time.** The next call may come from another mail.
- **Trying again after a lost answer.** An event or a payment could be made twice.
- **One sign-in for both, asked for at the start.** Everybody who only reads would give Google's widest mail permission.
- **Giving up the wider permission by itself when the switch goes off.** Ending it at Google ends every sign-in of the same client, the calendar's too, and leaves the person signed out.

## Consequences

- An agent can prepare a mail, an appointment or an entry elsewhere, and the person approves each with one press.
- Work that needs many changes needs many approvals, at most ten at a time.
- The person reads arguments as the service names them, such as `startTime`. That is less friendly than a sentence, and cannot say something else than what is sent.
- The dashboard has to run for a change to be made.
- One more tool, only where the switch is on: 18 in the core profile and 33 in the full one.
- A tool Google adds that only reads is asked for like a change, while the switch is on, until Istaryo lists it.
- Where a Google project is in testing, its sign-ins end after a week, and the switch has to be turned on again each time.
- What an agent sends and hears also stands in its client's transcript, and for a session Istaryo hosts in its conversation, which paired devices can open on Live, as for every tool.
- Not covered: letters of different alphabets that look alike, a server that lies about its own tool, and programs of the same user, which can use the sign-in without asking.

## Invalidation conditions

- If Google drops `/mcp/v1self` or makes it ask as well, or the person wants agents to send mail, decide on `/mcp/v1` and its second prompt.
- If the person approves harmless changes without reading them, consider a milder rule for tools whose effect is private and can be undone, such as a label or a draft, by a list in the code and never by a server's mark.
- If agents of paired devices need to change things, build what the decision above lists.
- If a client learns to show an MCP server's own request to the person in a way no rule can answer, reconsider where the approval is given.
- If services accept a key that makes a repeated call harmless, a lost answer can be settled by asking again with the same key.

## Validation

Run on Linux, with stand-ins for the services: a real FastMCP server behind a sign-in of its own, one of them answering as Google.

- `tests/test_connectors_changes.py` covers the switch (what the sign-in asks for, not granted, cancelled, already allowed, ended, off, a server without a sign-in), and that neither a request without the dashboard's secret nor a Dispatched session moves it.
- It also covers the approval: nothing leaves before it, two at once make one change, another seal counts for nothing, and the hour, the switch, the sign-in and the workspace each end it. A lost answer, a fault, a time out, a refusal and a request for input are each told as what they are, and the call is never repeated. Nothing asked for or answered is learned, and what is over is erased.
- The same file has a phone decide over the live link, and refuses a phone without the switch, a computer with it, and another workspace.
- `tests/test_connectors_paired.py` refuses a change from a paired device while the switch is on here, and `tests/test_mcp_contract.py` has a connected client's list of tools follow the switch.
- `imprint/ui/tests/connector-change.spec.ts`, `connectors.spec.ts` and `satellite-needs.spec.ts` cover the pages. The switch, its dialogs and the approval were looked at in Chromium at 1440 and 390 pixels, light and dark, and Ranyar's list at 412 pixels, light and dark.
- Once from end to end: the built dashboard, a browser and the MCP server as a separate process. The tool appeared with the switch, one of three changes was approved in Needs you and reached the service once with exactly its arguments, one was declined, and one went on waiting.
- Twenty-five guards were each taken out in turn, and a test failed for every one, for three of them only after a test was added or made stricter.
- Kotlin's unit tests for the confirmation and the notification.

Not run: Windows, macOS, a real Google account (its wider sign-in, the names and marks of its tools, and what `/mcp/v1self` answers), Ranyar on a real phone, a real notification, and two real devices over the public relay.
