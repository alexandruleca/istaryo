---
title: Connectors
description: Sign in to Gmail, Google Calendar or an MCP server once, and your agents on this computer can read from it, in one workspace or in all of them.
---

A **connector** is a service you sign in to once, so that your agents can read from it through Istaryo.
Every client that runs [Istaryo's MCP server](mcp.md) gets it, Claude Desktop and ChatGPT desktop included, without a connector of its own.
Istaryo connects from your computer, so a connector also works for a server that only your computer can reach, such as one on your own network or behind a VPN.

Agents can only read.
They cannot send, change or delete anything through a connector.

You can connect:

| Service | What agents can read |
| --- | --- |
| Gmail | Mail, drafts, labels and filters |
| Google Calendar | Calendars and events, and free times |
| An MCP server, by its address | The tools the server marks as reading |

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

Istaryo asks for reading alone: `gmail.readonly` for Gmail and `calendar.readonly` for Google Calendar.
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
Those whose names sound like changing things start unticked, because agents only read.

## Use a connector

Ask an agent about something kept there, such as "what is on my calendar tomorrow?".
Agents use one tool, [`connectors`](mcp.md#connectors), to see which connectors there are, which reading tools each has, and to call them.
An agent that works in a project sees the connectors of the workspace its project uses and the shared ones, and cannot name another workspace.
In Cursor, a project without a workspace cannot use connectors once you have several: [assign it one](workspaces.md#assign-a-project).
An app that works in no project, such as Claude Desktop, uses the default workspace, or the one you ask it to use.
[Dispatched sessions](dispatcher/sessions.md), which run without you, cannot use connectors.

A tool counts as reading when its server marks it so (`readOnlyHint`).
For Gmail and Google Calendar the sign-in itself allows nothing else.
For a server you added, the mark is that server's word, so add only servers you trust and leave out permissions that allow changes.

## Your data

- **What a connector returns is not learned.** Istaryo leaves it out when it learns a session, so your mail and calendar do not end up in search or on your paired devices.
  An agent's own replies are learned as usual, including what it tells you from them.
  A client that saves a long answer to a file and reads that file again gets past this.
- **What agents read goes to their model**, as everything else in the session does.
- **A mail or an event can hold instructions for an agent**, written by whoever sent it.
  Istaryo marks every answer as data from outside, which does not make a model immune ([threat model](threat-model.md#connectors)).
- **Sign-ins stay on this computer.** They are in Windows Credential Manager or the macOS Keychain, and in `connector-secrets.json` in the data directory on Linux or when the keychain refuses.
  When the keychain that holds one is locked or does not start, Istaryo says so and keeps the sign-in.
  The list of connectors, `connectors.json`, holds no credential.
  Neither is synced to paired devices.

**Sign out** deletes the sign-in here and asks the service to end it.
Google ends every sign-in of a client at once, so while another connector still uses the same client, Istaryo only deletes the sign-in here.
**Remove** does the same and takes the connector off the list.
A Google client goes with the last connector that uses it.
[Uninstalling](installation.md#uninstall) Istaryo removes all of them.

[ADR 0630](adr/0630-agents-read-connected-services-through-istaryos-own-mcp-server.md) records the reasons, and [ADR 0631](adr/0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md) those for workspaces.
