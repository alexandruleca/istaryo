---
title: Connectors
description: Sign in to Gmail, Google Calendar or an MCP server once, and your agents on this computer, and on the paired devices you allow, can read from it. Let them ask to change things too, and you approve each change.
---

A **connector** is a service you sign in to once, so that your agents can read from it through Istaryo.
Every client that runs [Istaryo's MCP server](mcp.md) gets it, Claude Desktop and ChatGPT desktop included, without a connector of its own.
Istaryo connects from your computer, so a connector also works for a server that only your computer can reach, such as one on your own network or behind a VPN.

Agents can only read, until you [let them ask to change things](#let-agents-ask-to-change-things) in a connector.
Even then they change nothing by themselves: you see each change in full and approve or decline it.

You can connect:

| Service | What agents can read | What they can ask to change, once you allow it |
| --- | --- | --- |
| Gmail | Mail, drafts, labels and filters | Write drafts, change labels, move mail to spam or the trash |
| Google Calendar | Calendars and events, and free times | Create and change events, answer invitations |
| An MCP server, by its address | The tools the server marks as reading | Every other tool it has |

## Add a connector

Open **Settings → Connectors** in the dashboard and choose **Add a connector**.
Give it a name your agents will know it by, such as "Work mail".
Then choose **Open the sign-in page**: your browser opens the service's own page, where you sign in and allow it.
Istaryo never sees your password.
Use a browser on the computer Istaryo runs on, because the page comes back to an address on that computer.
For the same reason a sign-in does not work when Istaryo runs in [Docker](docker.md).

A connector is **Connected** until you sign out, remove it, or the service ends the sign-in.
When a sign-in ends, agents are told to ask you, and Connectors shows **Sign in again**.

### One workspace or all of them

A connector belongs to the [workspace](workspaces.md) that is open when you add it, and only the agents of that workspace can use it.
So an agent that works in one client's workspace does not reach the mail of another client.

Turn on **Shared with all workspaces** beside a connector to give it to the agents of every workspace.
Turn it off, and it belongs to the workspace that is open.
You see the switch once you have more than one workspace.

You can add the same service as often as you have accounts, each under its own name.
A name can be used once on a computer, in whichever workspace.
Below the list, Connectors names those of the other workspaces: open their workspace to change them.

Deleting a workspace signs out and removes its connectors, and keeps the shared ones.
`istaryo wipe` keeps connectors, except that `istaryo wipe --all` removes those of every workspace it deletes.

### Gmail and Google Calendar

Google lets only programs it knows read mail and calendars, so you make a client of your own once for each Google account, for both services.
It belongs to you, and no one else's mail or quota depends on it.

1. In the dialog choose **Gmail** or **Google Calendar**, then **Open Google's setup for personal use**, with the Google account you want to read.
   Use a new project: Google does not let a project leave personal use again.
2. Make a client of the type **Desktop app**, with **Use this client for an AI-powered agent** ticked.
   Without that, Google refuses Istaryo's requests.
3. Copy the client ID and the client secret into the dialog and choose **Continue**.
4. Choose **Open the sign-in page**, sign in with the same account and allow reading.

For the second service of that account, choose it under **Google account**, and there is nothing to copy.
For another account choose **Another Google account** and repeat the steps with it: Google lets a client for personal use sign in only the account that made it.

Istaryo asks for reading alone, `gmail.readonly` for Gmail and `calendar.readonly` for Google Calendar, until you [let agents ask to change things](#let-agents-ask-to-change-things).
The two are separate sign-ins, so you can have one without the other.
Google may end a sign-in after six months without use, or for Gmail when you change your password.

Google counts requests for each project and day, and a search in Gmail counts for more than reading one message.
When the day's requests are used up, agents are told to try later.

### An MCP server by its address

Enter a name and the address, such as `https://app.example.org/mcp`.
The address must start with `https://`, unless the server runs on this computer.

Istaryo finds out how to sign in from the server itself and registers with it.
The server must support that: OAuth with a description of its authorization server, dynamic client registration and PKCE.
A server that describes no sign-in and answers without one is connected at once.
A server that accepts only a fixed key cannot be connected yet.

When the server offers several permissions, the dialog lists them.
Those whose names sound like changing things start unticked, because this sign-in is for reading.

## Use a connector

Ask an agent about something kept there, such as "what is on my calendar tomorrow?".
Agents use one tool, [`connectors`](mcp.md#connectors), to see which connectors there are, which reading tools each has, and to call them.
An agent that works in a project sees the connectors of the workspace its project uses and the shared ones, and cannot name another workspace.
In Cursor, a project without a workspace cannot use connectors once you have several: [assign it one](workspaces.md#assign-a-project).
An app that works in no project, such as Claude Desktop, uses the default workspace, or the one you ask it to use.
[Dispatched sessions](dispatcher/sessions.md), which run without you, cannot use connectors.

A tool counts as reading when its server marks it so (`readOnlyHint`).
For Gmail and Google Calendar the sign-in itself allows nothing else; once it allows more, only the tools Istaryo knows to read count as reading.
For a server you added, the mark is that server's word, so add only servers you trust, and leave out permissions that allow changes unless you want them.

## Let agents ask to change things

Under each connector that is connected is a switch, off at first: **Agents only read**.
Turn it on, and an agent can ask you to change something there, such as writing a draft, moving an event or adding an entry in your own app.

1. Open **Settings → Connectors** and turn the switch on.
2. The dialog says what agents can then ask for and what the service's page will ask of you.
   For a server that offers permissions, tick those that changes need.
3. Choose **Open the sign-in page** and allow it there.
   When your sign-in allows it already, or the server needs none, choose **Let them ask**: there is no page.

If you do not allow it on the page, or close it, nothing changes: the switch stays off, and agents go on reading with the sign-in you had.
No agent can turn the switch on, and you cannot do it from another device.

### You approve each change

When an agent asks, a **Change to approve** entry appears in [Needs you](agents/needs-you.md) on Home, and your phone or tablet is notified if you [let it answer your agents](guides/answer-from-your-phone.md).
It shows which connector and which account, which tool, and every detail that would be sent: each recipient, date and id, in full.
What the agent left out is listed as well, because the service then decides it, such as whether guests are emailed.
A character that does not show, which could hide a second address, is spelled out, for example as `U+200B`.
When there is a lot, open all of it first; **Approve this once** works only then.

- **Approve this once** makes exactly that change, once.
  The agent hears how it went.
- **Decline** changes nothing, and the agent is told not to ask for the same again.
- Unanswered, it is refused after an hour.
- An agent that asks for the same again asks you again, and the entry says what became of it the last time.

Nothing answers for you: not automode, not a client's "always allow", not a guideline Istaryo learned, not [Mend](tasks.md#deciding-for-you) and not a "yes" you type to the agent.
A yes to the agent's own client does not count either; that client may ask you first whether the agent may use the tool at all.
[Dispatched sessions](dispatcher/sessions.md) cannot ask, because nobody is there to answer.

On your phone or tablet you decide in Ranyar's **Needs you**, with your PIN as for an agent's request.
The notification says only that an agent asks, not what.

**When no answer comes back**, for example because the connection broke, nobody here can know whether the change was made.
Istaryo does not send it again.
You and the agent are told to look in the service first.

### What agents still cannot do

- **Send, reply to or forward mail.** They write a draft, and you send it in Gmail.
- **Delete an event, or a mail for good.** Gmail empties its trash after 30 days.
- **Make mail filters.**

For these Google asks you itself, through the program that calls it, or wants a permission that Istaryo does not ask for.
Google has no smaller permission for drafts and labels, so its page asks to "read, compose, and send" mail; Istaryo has no tool that sends.
Google may email the guests of an event an agent creates or changes: the entry says so.

### Turn it off

Turn the switch off, and from then on agents only read; what waits for you is refused.
The service itself still allows changes with the sign-in you have, and the row says so.
To give that up there too, **sign out** and sign in again, which asks for reading alone.

Signing out, or a sign-in that ends, turns the switch off as well.


## Use a connector from another device

Agents on a [paired device](sync.md) can read through the connectors you signed in to here, so you sign in once for all your computers.
Nothing is lent until you allow it, on the computer that signed in:

1. Open **Settings → Devices** there, and under the other device open **What `<device>` may do here**.
2. Turn on **Let `<device>` use my connectors** beside the workspace.

The agents in that workspace on the other device then have the workspace's connectors and those shared with all workspaces, reading only, within about a minute.
They find them in the same list as their own, with the device in the id, such as `work-mail@study-laptop`.
**Settings → Connectors** on the other device lists them under **On your other devices**, and here it names the devices that may use yours.

The sign-in stays where you made it.
Each request goes to that computer over the encrypted [live link](sync.md#live-link-between-paired-devices), which asks the service and sends the answer back.
So Istaryo must be running on both, and paired both ways.
An agent on the other device cannot ask to change anything, also when an agent here can: it is told to have it done on the computer that signed in.
When the computer that signed in is asleep, runs an earlier Istaryo or no longer allows it, the agent is told which device it is and what to ask you.

The other device learns the name of each connector, which service it is and whether it is signed in.
It does not learn its address or its account, nor of connectors in workspaces it may not use.
It cannot pass them on to a third device.
Turn the switch off, and the next request is refused.

Anyone who uses the other device can have an agent read your mail through it, so think twice before you allow a colleague's computer.
Istaryo Ranyar, the Android app, runs no agents and gets no connectors.

## Your data

- **What an agent asks to change** is kept on this computer until you decide, an hour at most, and then erased.
  What the service answers to it can be read by your agents for an hour, and is erased within minutes after that while Istaryo runs.
  Until the next day Istaryo remembers which tool it was and how it ended, without the details.
  It is not learned, nor synced; a phone or tablet you let answer your agents shows it while it waits.
- **What a connector returns is not learned.** Istaryo leaves it out when it learns a session, so your mail and calendar do not end up in search or on your paired devices.
  An agent's own replies are learned as usual, including what it tells you from them.
  A client that saves a long answer to a file and reads that file again gets past this.
- **What agents read goes to their model**, as everything else in the session does.
- **A mail or an event can hold instructions for an agent**, written by whoever sent it.
  Istaryo marks every answer as data from outside, which does not make a model immune ([threat model](threat-model.md#connectors)).
- **Sign-ins stay on this computer.** They are in Windows Credential Manager or the macOS Keychain, and in `connector-secrets.json` in the data directory on Linux or when the keychain refuses.
  When the keychain that holds one is locked or does not start, Istaryo says so and keeps the sign-in.
  The list of connectors, `connectors.json`, holds no credential.
  Neither is synced to paired devices: one you allow hears only [what the connectors are called](#use-a-connector-from-another-device).
- **An answer for another device passes through this one** and is not kept here.
  `live-requests.jsonl` in the data directory notes the time, the workspace and the device, without the question or the answer.

**Sign out** deletes the sign-in here and asks the service to end it.
Google ends every sign-in of a client at once, so while another connector still uses the same client, Istaryo only deletes the sign-in here.
**Remove** does the same and takes the connector off the list.
A Google client goes with the last connector that uses it.
[Uninstalling](installation.md#uninstall) Istaryo removes all of them.

[ADR 0630](adr/0630-agents-read-connected-services-through-istaryos-own-mcp-server.md) records the reasons, [ADR 0631](adr/0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md) those for workspaces, [ADR 0685](adr/0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md) those for other devices, and [ADR 0697](adr/0697-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md) those for changes.
