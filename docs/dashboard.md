---
title: Dashboard
description: What each page of the local dashboard shows and does, in a browser and in the desktop app.
---

The dashboard is Istaryo's local web interface.
It shows what your AI tools remember and where it came from, adds new sources, and runs the same commands as the CLI through the [queue](queue.md).
`istaryo ui open` opens it in a browser; the desktop app shows the same pages in its own window.
Every action goes through the [HTTP API](api.md), and every job runs in the active [workspace](workspaces.md).

## Layout

Two rows at the top of every page lead to the others ([ADR 0442](adr/0442-the-dashboard-navigates-by-a-top-row-of-tabs-with-no-sidebar.md)).

**Top row.** The logo is Home.
Beside it are three tabs, **Imprint**, **Forge** and **Artifacts**; on the right are the **Echo** button, the [controls](#controls) and the gear.

| Opened from | Advanced pages | Simple names |
| --- | --- | --- |
| Imprint | Search, Notes, Projects, Sources, Core memories, Decisions, Organize, Topics, Graph | Search, Notes, Library, About you, Decisions |
| Forge | Live, Needs you, Board, Features, History, Mend, Skills | Live, Needs you, Board, Features, Skills |
| Artifacts | Artifacts | Artifacts |
| Echo | Chat, Voice, Reminders, Recordings | Chat, Voice, Reminders, Recordings |
| The gear | Settings, Devices and sync, Queue, Commands | Settings, Devices |

- A tab opens the page you last used there, which this browser remembers.
- **Echo** opens a box to ask a question, which starts a new chat, and its four pages.
- The gear lists its pages, the installed version and, in the desktop app, **Quit Istaryo**.

**Second row.** The open page and the others opened from the same place, with the open one marked, so each is one click away.
Live, Needs you (with how many entries wait), Board, Features, History and Mend are the [Agents](#agents) page's tabs, each at its own address.
Artifacts is one page and has no second row.
Home's row, **Jump to**, has the daily pages: Search, Notes, Projects, Chat, Live agents, Needs you, Board and Artifacts.

On a phone a button at the start of the second row holds Home and the five places, and the pages scroll sideways beside it: the open one is in view, and an arrow on a fading edge shows that more follow.

[Istaryo Ranyar](android.md#what-the-phone-does), the phone and tablet app, shows a subset of these pages in a shell of its own: a sidebar from 1024 px, a rail from 768 px and a bar at the bottom on a phone ([ADR 0537](adr/0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md)).
On a tablet most of its pages are this dashboard's own page components, under their page header, at their width and on their cards ([ADR 0559](adr/0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md)), reading the phone's own views instead of `/api` ([ADR 0556](adr/0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md)); [Android](android.md#page-by-page) says what each page shows there and what stays on the laptop.

### Controls

On every page, on the right of the top row; below 1400 pixels wide most of them shorten to icons:

- While a job runs, a pill shows it, for example `Learn conversations · embedding · 3/112 conversations`, and links to Queue.
- While Echo is being set up, a pill shows its progress and links to Voice.
- In the desktop app, while Istaryo listens for “Listen Echo”, a pill says so, with **1 hour** (pause) and **Off** ([Echo voice](live-voice.md#listen-echo)).
- **Update to vX.Y.Z** appears when a newer release exists on the update channel: stable releases, or dev builds as well once **Settings → Updates** is set to dev, which the dialog marks as a dev build ([ADR 0108](adr/0108-installations-opt-in-to-dev-builds-in-settings.md)).
  Its dialog explains the steps for this kind of installation, starts the update, shows the updater's log and reloads once the new version runs.
  If you decline the reload to finish a note, choose **Reload to vX.Y.Z** and then **Reload dashboard** when you are ready ([ADR 0459](adr/0459-a-dashboard-update-attempts-one-automatic-reload.md)).
  Memories, workspaces and settings are kept, and running jobs finish first.
  An installation that cannot update itself says why ([ADR 0023](adr/0023-update-by-installation-type.md), [ADR 0050](adr/0050-registered-dashboard-server-and-supervised-restart.md)).
- **Dashboard: Simple** or **Advanced** switches between the two dashboards ([Simple and advanced](#simple-and-advanced)).
- The help menu shows the open page's tutorial again, or the welcome, and turns tutorials that start by themselves off or on ([Tutorials](#tutorials)).
- The theme menu chooses **Light**, **Dark** or **System** (follows the operating system as it changes).
  The choice is kept in this browser or desktop app and applied before the page first paints; every page open in the same browser or app follows a change at once ([ADR 0154](adr/0154-the-dashboard-and-desktop-app-follow-a-light-dark-or-system-theme.md)).
- The workspace switcher names the active workspace.
  Search by name and choose a workspace to switch to it and reload the dashboard.
  **New workspace…** and **Manage workspaces…** stay above the results as you type.
  Creating a workspace switches to it.
  The simple dashboard leaves it out while there is one workspace.

**Connection and job notices.** When the local service misses three checks in a row, a banner says so and offers **Retry connection**; the dashboard reconnects on its own.
A job this tab saw waiting or running is announced when it finishes, fails or is cancelled, whichever page is open; a failure says why and offers **Retry** and **Open queue**.

## Simple and advanced

[`ui_mode.py`](../imprint/ui_mode.py) settles the initial mode once per installation.
[`pages.ts`](../imprint/ui/src/lib/pages.ts) defines the simple navigation, and [`config_simple.py`](../imprint/config_simple.py) serves its settings through `GET` and `PUT /api/settings/simple`.

The dashboard comes in two forms over the same pages, memory and settings ([ADR 0182](adr/0182-the-dashboard-has-a-simple-and-an-advanced-form.md)).
**Advanced** is every page and every setting, as the rest of this document describes.
**Simple** is for people who use Istaryo without setting it up in detail: fewer pages, plainer words, and a short list of settings.
Nothing is turned off in either, and every address works in both.

- **Which one shows** is the `ui.mode` setting of this device, so the browser, the desktop app and Echo's window agree.
  The first start of a version that has it chooses once: Advanced for an installation that had already run a job or served an agent session, Simple for a new one.
  The top-bar menu, the welcome and Settings switch it at any time; another open window follows at once.
- **Simple lists fewer pages**, under plain names, in the same [two rows](#layout): Library is Projects, About you is Core memories, Devices is Devices and sync and Home is the Dashboard.
  The Agents page has Live, Needs you, the Board and Features there ([ADR 0217](adr/0217-the-simple-dashboard-lists-the-board-as-tasks.md)).
  Graph, Topics, Sources, Organize, History, Mend, Tokens, Queue and Commands are not listed.
  Opened by their address they work, under a note that says the page belongs to the advanced dashboard and offers **Switch to Advanced**.
- **What Simple leaves out of the shared pages:**
  - *Home:* the commands behind **Add to memory** and its fetch-again and link-following options, the **Tokens** card, the Topics and Languages tiles, and **What is in memory**.
    **Needs your review** takes the place of **Needs attention**: a job that did not finish in the last day (**Try again**), clients whose conversations keep failing to be learned (**Try again**), up to three sources Organize would move (**Move to …**, **Keep where it is**), up to three guidelines it drafted (**Yes, remember this**, **No, that is wrong**) and up to three contradictions (**Use the newer**, **Keep the earlier**, **Keep both**), each with **Undo** in its toast; more than three link to the full list.
    These are the writes Organize and Core memories make.
    A move or an approval applies only to the version shown: one that changed meanwhile comes back with its new text, marked as changed, for a new decision ([ADR 0382](adr/0382-a-review-decision-applies-only-to-the-version-the-person-was-shown.md)).
  - *The running job,* on Home and in the top bar, is named in plain words ("Reading your AI conversations") without its phase and counts; the top-bar pill opens a panel with its progress and what waits, and links to Queue.
  - *Search:* the memory type and method filters, **Open in graph**, the match type, the content fingerprint and the similarity.
  - *Chat:* a memory lookup is a line saying what was looked up, not a row that expands to the raw result.
  - *Reminders:* scheduled jobs.
  - *Library:* **Project associations…**, **Graph**, **Copy to workspace…**, chunk counts and chunks, and a source's menu, which becomes **Read** and **Move**; the overview shows the project's profile, what it holds and its topics.
  - *About you:* the session budget and the Recorded and Retired tabs; the others are **To settle**, **Known about you** and **Suggested**.
    `#recorded` and `#retired` still open their tab.
  - *Devices:* the relay field and **Snapshots** (`#snapshots` still opens them); Live sync is **Connect a device**, with **Show a code** and **Enter a code**.
  - *Notes, Voice, Recordings* and *Skills:* nothing.
- **Needs you**, at the top of Home in both dashboards, shows what waits for you on every paired device in the workspace ([ADR 0566](adr/0566-needs-you-lists-what-waits-on-every-paired-device.md)).
  While a device is linked, its waiting agents, folder requests, Dispatcher Symptoms and Mend digests appear with its name.
  Answer a prompt here if the agent's device allows it.
  Otherwise **Answer on Studio-Mac**, for example, tells you where to answer.
  A Symptom reported by two devices appears once.
  You can read and dismiss a Symptom or a digest on either desktop.
  The list also shows comments agents or Istaryo wrote to you, tasks assigned to you and tasks in Review while no device's Dispatcher reviews.
  Tasks a Dispatched session working on a follow-up made or moved wait until you move or edit them ([ADR 0259](adr/0259-work-a-dispatched-session-creates-is-dispatched-for-one-generation.md)).
  Stale tasks wait if their work is on another device or exists only here under a session still running ([ADR 0316](adr/0316-unasked-takeovers-leave-a-quiet-local-holders-unpushed-work-to-the-person.md)).
  You also see blockers whose work still has to land in a task's base.
  Dispatcher **Symptoms** include a recorded automatic switch-off until you turn a role on again ([ADR 0309](adr/0309-needs-you-shows-a-dispatcher-switch-off-once.md)).
  Each ended day's **Mend digest** shows what Mend did on that device and stays until dismissed ([ADR 0315](adr/0315-the-person-reads-what-mend-did-in-the-mend-log-and-one-digest-a-day.md)).
  Only on the device with the folder can you **Approve** or **Decline** an agent's request to use a workspace for it ([ADR 0386](adr/0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md)).
  Answer Claude Code prompts and hosted sessions' requests and questions in the entry ([ADR 0241](adr/0241-a-needs-you-list-shows-what-waits-for-the-person.md), [ADR 0249](adr/0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md), [ADR 0281](adr/0281-a-hosted-sessions-requests-and-questions-wait-in-the-prompt-store-with-cursors-own-choices.md)).
  You can deny a Cursor CLI call or allow or deny a Codex request before the client asks in its terminal ([ADR 0277](adr/0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md), [ADR 0533](adr/0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md)).
  A Task's reasons are one entry, the newest reason first and the others under **N more** ([ADR 0248](adr/0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md)).
  Agents waiting for an answer come first, with [each agent's first prompt](agents/needs-you.md) ready to answer in the same Task entry.
  Home shows the first five entries, with a count per reason that opens the Agents page's **Needs you** tab filtered to it, and **See all**.
  With **Decides for you** on, an entry says why it needs you, and Home says how many more Mend looks at before they reach you ([ADR 0497](adr/0497-needs-you-says-why-an-entry-needs-the-person-and-lists-what-mend-settled.md)).
  An entry opens its Task.
  **×** dismisses its reasons, marking a comment read or declining a local folder request.
  Other reasons stay hidden until they start again, such as when a task is assigned to you again.
  Read marks reach your paired devices.
  Every unread comment is listed, and nothing of a Cancelled task; a Done task appears under **Waiting to land** when its landing answer confirms its work is still waiting to land, with its reason and next action, and after a day it counts on the orb and tray ([ADR 0288](adr/0288-landing-is-shown-on-done-tasks-and-needs-you-lists-what-waits-to-land.md), [ADR 0265](adr/0265-what-waits-for-the-person-ends-with-its-task-and-a-dismissal-holds-until-its-reason-starts-again.md)).
  Done cards on the Board show **landed** or **not landed** with the reason.
  **Ready for pickup** (the forward arrow) hands the entry's task back to agents: it takes you off it, marks its comments to you read, clears its block, releases a Stale claim and moves it to Ready, or leaves it in Review for an agent to review; the Dispatcher then counts its failures and review rounds from zero ([ADR 0266](adr/0266-ready-for-pickup-hands-a-task-back-to-agents-and-the-dispatchers-counts-start-again.md)).
  The Board's "What needs you" chips gain **comments for you**.
- **Settings in Simple** is one page of choices in eight groups: Assistant, Echo, Recordings, Keeping memory tidy, Privacy, Agents, Devices and App.
  Agents holds what agents take from the Board without being asked and the Dispatcher's limits: agents at once, agents a day, how long one may run, failures before it switches itself off, and the agent for tasks assigned to none; the advanced page has them under Dispatcher and Board, and the Board's Dispatcher strip shows today's count against them with a link there.
  Each is a switch or a choice among a few options and is saved as it is made.
  A choice writes settings the advanced page shows too: one of them under plainer names (transcription quality is `audio.model`), or several at once (how far the assistant looks before answering sets `chat.research_timeout_sec` and `chat.research_token_budget`).
  Values set in the advanced settings that match no option show as **Custom** and stay until an option is picked.
  Your [model connections](configuration.md#model-connections) are options of **Where the assistant runs** and **What writes the recaps**, and **Model connections** adds, tests, edits and removes them.
  A company whose API key this computer does not have cannot be chosen until you add it there or set the variable it names; a setting an environment variable holds is read-only and names it.
  **What leaves this computer** says which of chat, labels and session recaps send text elsewhere and to whom, from the settings as they are.
  Each group links to its sections of the advanced settings, which open on the same page under a note with **Back to the short list**; **All settings (Advanced)** switches the dashboard.
  The list and its words are `imprint/config_simple.py`, served by `GET /api/settings/simple`.

## Tutorials

Every page has a short tutorial: up to six steps, each a card beside the control it describes, which is outlined while the rest of the page dims ([ADR 0183](adr/0183-each-page-has-a-short-tutorial-that-can-be-skipped.md)).
The page stays usable under it.

- **The welcome** starts on a new installation: it offers the Simple or Advanced dashboard, which applies as it is chosen, then points at the rows that lead to the pages, the dashboard switch and the help menu.
- **A page's tutorial** starts the first time the page opens, in the words of the dashboard that is showing; Advanced has steps for what Simple leaves out.
  A step whose control is not on the page (a list without rows, something only the desktop app has) is left out.
- **Skip**, the ✕ or Escape ends a tutorial; nothing else then starts until another page opens.
  **Skip all tutorials** turns them off (`ui.tutorials`).
  Moving to another page ends a tutorial without counting it as seen.
- **The help menu** in the top bar shows the open page's tutorial or the welcome again whenever asked, switches **Start tutorials by themselves**, and **Show every tutorial again** forgets which were seen.
- A tutorial does not start over an open dialog or during a recording, and hides while a dialog is open.
  On a phone a step is a sheet at the bottom of the window.
- Which tutorials were seen is kept per browser or desktop app.
  An installation that was already in use when tutorials arrived starts with them off.

The steps are `imprint/ui/src/lib/tours.ts`; a control is named by a `data-tour` attribute.
A test keeps one tutorial per page and checks that every step not marked optional points at a control the page shows.

## Pages

Each page is described as the advanced dashboard shows it; [Simple and advanced](#simple-and-advanced) lists what the simple one leaves out.

### Dashboard

- **Add to memory** indexes something new: a **Folder**, a **Document**, an **Audio** file, a **Web page** (with an optional project, fetch-again and link-following options) or **Conversations** (`istaryo learn`).
  Each choice shows the command it runs.
  The job is queued; the card says whether it started now, waits at a position, or joined an identical job that was already waiting ([ADR 0068](adr/0068-merge-identical-waiting-jobs.md)).
  Refresh, retag and the rest live in Commands.
- The running job is shown with its phase, progress, time so far and left, and **Cancel**.
- **Tokens**, below the newest Artifacts, shows today's tokens on this device and its linked devices, the output tokens per second of the agents working now, and a column for each of the last 7 days.
  It opens the Agents page's [Tokens](agents/tokens.md) tab, and it does not show until some token use has been counted.
- **Memories**: the total, how many arrived in the last 7 days, and a column per calendar month for the last year (hover a column for its count; screen readers get the table).
  Beside it, the number of projects, sources, topics and languages; each opens its page.
- **Needs attention**: a job that failed in the last day, clients whose conversations failed to be learned three times or more since they last were, with the reason and since when (**Learn now** learns them again in their workspace; the notice goes once they are learned, or a week after the last try), memories waiting for LLM tagging and what background tagging is doing about them, or "Nothing needs you right now".
  **Recently added** lists the sources of the newest memories, named by a conversation's first question, and opens their project.
- **What is in memory**: the largest projects, topics, types, languages, domains and layers, each with its count and share of all memories; a project opens on Projects.
- An empty workspace shows the steps to build a first memory.
  A memory index built with a different embedding model says it needs rebuilding.
- The page reads one summary that the service keeps per workspace and rebuilds in the background after changes, so it opens at once even in a large workspace.
  The header says how old it is, or **Updating…** while a newer one is prepared; the refresh button asks for an up-to-date one.
  A reload shows the last summary of the same workspace until the new one arrives ([ADR 0152](adr/0152-dashboard-summaries-are-served-stale-while-they-refresh.md)).

### Search

- A query box (Ctrl/⌘+K focuses it) with filters for project, memory type, and method: **Semantic + exact terms** (hybrid, the default) or **Semantic only**.
- Results show their match type, project and type; the first is selected.
  Its details show when the source was modified, its content fingerprint, the semantic similarity (a ranking signal, not confidence) and a warning when the source may be stale.
- **Open full memory** shows the whole memory, and **Read in context** opens its source at that point.
- **Open in graph** shows the results, with their sources, projects and topics, as a graph scope ([Graph](#graph)).
  A link to `/search/?q=…` (with `project`, `type` or `mode`) searches on arrival.

### Notes

Your own notes: [Notes](notes.md) says what they are, who can read them and how they are filed.

- **The list**, newest first under Today, Yesterday and earlier dates, has **New note**, a search in the words of your notes, a project filter and the **Trash**.
  The arrow keys move through it.
  On a phone the list and the note are two steps, with a button back.
  A note you asked Echo or Chat to take is marked **Echo** here and **Taken by Echo** when it is open.
- **The note** is a title and its text, saved as you type.
  Leave the title empty and the local model writes one, marked **Title by Istaryo** until you type over it.
  Above it are the project it is filed under, which you can change, and **Undo** when Istaryo moved it there or **Move to …?** when it suggests one.
- **The bar** at the bottom has **Summarize** and **Tidy up**, and says when the note was saved.
  The summary appears above the text, and says when the note has changed since it was written.
  After Tidy up, **Bring back my words** undoes it.
  Without the [local model](local-models.md) the bar has no buttons, and nothing is downloaded.
- **Versions**, the clock at the top, shows the note's last ten texts with what is gone from it since marked, and **Restore** brings one back.
- **The Trash** shows how long each note in it has left, and restores it or deletes it for good.
- A link to `/notes/?note=<id>` opens that note.

### Chat

- A message can carry up to six pictures, text files or documents, even without a typed question ([ADR 0570](adr/0570-chat-keeps-attachments-with-the-message.md)).
  Each picture can be up to 2 MiB, each UTF-8 text file 256 KiB and each document 10 MiB, within a 16 MiB request including encoding.
  Chat keeps the originals and up to 256 KiB of text per document on this computer until you delete the chat.
  It redacts the files' text and names before sending them to the model; what you type goes as written, as in any Chat message.
  Check pictures for private details yourself, because Chat sends them as received to the remote model you chose.
  Only the three most recent turns with pictures can resend them, and they stay out of memory searches.
  The local model cannot read pictures or stand in for an image question.
- The paperclip beside the **+** attaches pictures (PNG, JPEG, WebP, GIF), text and code files, and documents such as PDF, Word and Excel files when this computer has a reader for them.
  With a mouse, a pasted picture and files dropped on the conversation are attached too.
  They wait as chips above the text, each with its remove button.
  A picture is made at most 1568 px on its long side and encoded again in the browser (JPEG, or PNG when it has transparency; a GIF keeps its first frame), which also drops its metadata.
  A file over its limit, of another type, past the sixth or beyond the request's 16 MiB is refused with a notice naming it; a laptop whose `GET /api/chat/status` names no limits shows no paperclip.
  A model that reads no pictures refuses one with the reason and a link to the chat settings.
  A sent message shows its pictures, which open full size, and its other files, which download.
- The conversation reads as ChatGPT's does: your messages in bubbles, replies as plain Markdown with a cursor while one is written, and **Jump to latest** once you scroll up.
  A reply you select text in stays as it is until you let the selection go, then shows what was written meanwhile ([ADR 0626](adr/0626-a-conversation-holds-still-what-the-person-has-selected.md)).
  The **+** in the message box holds **New chat**, **Talk with Echo** and **Chat settings**.
  Enter sends and Shift+Enter adds a line; on a touch screen Enter adds a line and **Send** sends.
  Live's conversation panel and the [phone and tablet app](android.md#what-the-phone-does) use the same view, and the message boxes of [agents' conversations](#agents) attach files the same way.
- The microphone beside the message box [dictates into the draft](notes.md#dictating).
  Stop dictation, check the text and press **Send** when ready.
- Chats are listed by date; each can be renamed or deleted (deleting asks first).
  The last open chat is reopened.
  A conversation with Echo is a chat too, marked with a sound-wave icon ([ADR 0146](adr/0146-echo-saves-its-conversations-in-chat-history-and-carries-chats-on.md)).
- **Continue with Echo**, above the open chat, opens Voice ready to carry that chat on by voice; what is said there is added to it.
- Replies come from the configured chat model: this computer's, a [model connection](configuration.md#model-connections) or a company's.
  When a connection is away and the question has no pictures, this computer's model can answer and a line under the reply says so ([rules](configuration.md#when-a-connection-is-away)).
  Memory searches and reads it makes show as rows that expand to their results.
  Three or more in a row fold into one row with their count, the count of each kind and the lines they changed, which opens to each of them and stays open while the reply is written; while the run still grows, its newest call shows under it, and a failed call always does.
  The first message to a local model sets it up and shows the download and load progress.
- A notice says when the model chats without tools, with a link to the chat settings.
  A reply can be stopped, copied or retried.
- A reply goes on when you open another chat, leave the page or lose the connection; the list marks a chat still answering, and opening it shows the reply so far and the rest as it comes.
  Only **Stop reply** stops it.
  Replies are written one at a time: a question in another chat waits, and says so ([ADR 0145](adr/0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md)).
- A reply can ask you a clarifying question and wait: it shows as a card in the reply, with a button per choice and, when allowed, a box for your own words; the card takes the focus and Enter sends.
  While it waits, the message box answers it too.
  Any window, including one opened later, can answer; after 30 minutes without an answer the reply goes on with its stated assumption.
  Chat history shows the question with its answer ([ADR 0159](adr/0159-a-reply-can-ask-the-user-and-wait-for-the-answer.md)).
- Ask for a [workspace about one subject](workspaces.md#ask-an-agent-for-a-workspace-about-a-subject) and the list of what would be copied shows under the reply, for you to trim and approve.
- When a long chat no longer fits the model's context, its oldest exchanges are summarized ("Summarizing the earlier conversation…" shows meanwhile).
  A divider after the last summarized exchange, **Summary of earlier conversation**, opens the summary the model now reads in their place.
  The model can still look up anything said earlier in the chat; that step shows as "Searched earlier in this conversation for …" ([ADR 0141](adr/0141-chat-summarizes-what-no-longer-fits-and-can-look-back.md)).

### Topics

- Every topic with its memory count and largest projects, 50 a page, searched and sorted (by size or name) on the server; the count beside the title is the workspace's ([ADR 0150](adr/0150-topics-page-on-the-server-and-workspace-copies-are-previewed.md)).
  Choosing a topic lists the conversations and files it came from, named by a conversation's first question, 20 a page (10 or 50 by choice), with a search and a project filter when the topic spans projects.
- **Read** opens the source whole with the topic's passages marked; clicking an excerpt opens it at that passage.
  A source's menu moves it to another project, copies or moves it to another workspace, or shows it in the graph.
- Checkboxes select sources across pages: **Move to project…** moves those of one project together ([ADR 0036](adr/0036-move-memories-between-projects.md)), and **Copy to workspace…** copies or moves any of them.
- **Graph** shows the topic in the graph; **Copy to workspace…** copies or moves its memories to another workspace.
  `?topic=NAME` links to a topic.

### Core memories

[`core_memories.py`](../imprint/core_memories.py) stores records and guidelines in `data/core-memories.sqlite3`, outside the workspaces.
Sync carries them as a separate dataset to peers that support both tiers.

Statements about you, in two layers ([ADR 0129](adr/0129-core-memories-are-user-approved-and-start-every-session.md), [ADR 0143](adr/0143-agents-receive-generalised-guidelines-core-memories-are-kept-as-records.md)).
**Recorded** core memories are the specific ones agents (a stored `preference`) and Organize find; they are kept for reference and need no approval, and no session receives them.
Organize finds them in memories of type `preference`; a learned conversation has that type where you say what an agent may do without asking you, such as "push to dev without asking".
Organize also records what you decide when an agent asks you ([ADR 0696](adr/0696-what-the-person-decides-becomes-records-that-name-their-decisions.md)): a choice against the recommendation, an answer or a reason in your own words, a change to what Mend decided, and the same choice made three times in a row.
It reads the prompts and questions you answered on this device and the Questions you answered on every workspace's Board.
A single **Allow** and an answer that took the recommendation are not recorded unless you say why, and nothing recorded allows a request, answers a Question or tells Mend what it may decide.
**Guidelines** generalise them: Organize drafts them from groups of alike records and you approve them, or you write one.
Records of one project are drafted together and only for that project.
Every agent session receives the active guidelines, through the MCP server's handshake instructions, the dashboard's chat and Echo.
Cursor and Grok sessions also get them in the session-start hook's context, for the conversation's folder, since Cursor shows the handshake's instructions only as text about Istaryo's tools ([ADR 0709](adr/0709-cursor-and-grok-sessions-get-the-guidelines-from-the-session-start-hook.md)).
Both layers sync to paired devices.
A guideline that arrives active without your approval stamp waits under **Proposed** instead ([ADR 0381](adr/0381-received-core-memories-keep-their-tier-and-a-guideline-is-active-only-with-its-approval.md)).

- The strip under the title shows how many of a session's 3,000 estimated tokens the guidelines for every project take, and says when some no longer fit.
  Records never count.
- **Write a guideline** (`n`) writes one, active at once, for every project or one project.
- **Conflicts** (opens first while any wait) shows newer information that contradicts an older core memory, the earlier and newer text with the reason ([ADR 0144](adr/0144-newer-core-memories-that-contradict-older-ones-wait-for-the-user.md)).
  A newer record against an older one: **Use the newer** (retires the older, `a`), **Keep the earlier** (retires the newer, `r`) or **Keep both** (`b`).
  Organize's rewrite of a guideline you approved: **Overwrite** (`a`) or **Leave as is** (`r`).
- **Guidelines** lists the active ones; each says how many recorded core memories it generalises and lists them.
- **Proposed** lists Organize's drafts, with the records they generalise and how many tokens each would add.
  A draft that rewrites a guideline shows the one it **Replaces**; approving it retires that one.
  Each can be edited, given another kind or scope, approved or rejected.
- **Recorded** lists the records: edit or retire one, or **Make a guideline** from one or several selected (`g`).
  Open one made from your decisions to see which they were, when, what the agent asked and recommended, and what you chose or said; a guideline shows the same for each record it generalises.
  Retiring such a record keeps it from being made again from the same decisions; deleting a decision on the [Decisions](#decisions) page leaves the record it already made.
  A record a guideline already covers says so, and one with an open conflict is marked.
- **Retired** lists retired and rejected guidelines and records, labelled by layer; restore any.
- The lists work like Organize's: search, filters, 20 rows a page, select several for bulk actions, and **Undo** in the toast or `z`.
  Undoing an approval or a rejection returns the guideline to the proposals ([ADR 0136](adr/0136-review-pages-use-paged-tabs-and-decisions-reopen.md)); undoing a settlement reopens the conflict and restores what it retired.
- Approving or restoring applies only to the version on screen: one that changed since, for example a draft Organize revised on a paired device, stays as it was and comes back with its new text and the reason, and **Retry** decides on the new version ([ADR 0382](adr/0382-a-review-decision-applies-only-to-the-version-the-person-was-shown.md)).
  `/core/#conflicts`, `#guidelines`, `#proposed`, `#recorded` and `#retired` link to a tab; `1`–`5` switch.

### Decisions

[`decision_diary.py`](../imprint/decision_diary.py) joins the answers kept in `data/person-decisions.sqlite3` with what you decided on every workspace's Board ([`decided.py`](../imprint/tasks/decided.py)).

What you decided when an agent asked you, day by day, newest first ([ADR 0705](adr/0705-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md)):

- requests you allowed or denied, and questions you answered, declined or skipped, from Istaryo or in Claude Code's terminal ([which answers are kept](agents/live.md));
- your answers to the Board's Questions, but not what Istaryo assumed or Mend settled;
- what you changed after Mend had decided.

Each is a sentence, with your reason and what was learned from it under it.
Click it for all that was asked: the whole command, or every option with the recommended one and yours marked, who asked, and the Task.
A day's plain allows are one line, **3 routine allows**, which opens to them all.

- **Add why** gives a decision a reason, and the pencil changes it: Enter saves, Escape leaves it as it was, and an empty one takes it away.
  Your reason is redacted before it is kept, and no agent is told of one you add here.
- A reason you add later counts as if you had given it at the time.
  The next [Organize](#organize) pass records it as a core memory, or puts it into the one this decision already made, unless you edited or retired that one.
  Taking a reason away leaves what was already recorded.
- **Delete** asks first.
  A prompt's answer is deleted with what was asked and your reason.
  An answer on the Board leaves this page and is no longer learned from, while its Task keeps it.
  What was already learned from a decision stays under Core memories, where you can retire it.
- **Not as recommended**, **With why** and **Learned from** show only those, **Project** one project's, and **Find a decision** searches what was asked, your answer and your reason.
  **Show older** reads on.

You never have to say why.
**Why?** beside the buttons that answer an agent opens a field for it below them, on [Live](agents/live.md) and [Needs you](agents/needs-you.md).
After an answer without a reason, the notice offers **Add why**, which opens the decision here.

Decisions and reasons stay on the device that kept them: they are not synced, not sent over the live link and not in Istaryo Ranyar.
A core memory made from one does reach your paired devices, and quotes your reason.
Two devices that share a Board each show its answers, with the reasons given and the deletions made on that device.
Nothing on this page allows an agent anything; an **Allow always** is a rule its own client keeps, and deleting the decision does not end it.
The page opens only in your own dashboard, not in a browser tab that has lost its access ([ADR 0320](adr/0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md)).

### Organize

[`organize.py`](../imprint/organize.py) writes each profile as `profile/<project>`, and background Organize runs on the device that tags for its pair.
[`placement_sync.py`](../imprint/placement_sync.py) applies newer rules to the receiving device's own copies.

**Run Organize** queues a job that writes a short profile of each project, finds a project for memories sitting in catch-alls (no project, Desktop, Code, unassigned, URLs, desktop conversations), records core memories and drafts guidelines from them, noting newer ones that contradict older ones ([ADR 0130](adr/0130-reorganization-is-proposed-by-a-background-job-and-reviewed.md), [ADR 0143](adr/0143-agents-receive-generalised-guidelines-core-memories-are-kept-as-records.md), [ADR 0144](adr/0144-newer-core-memories-that-contradict-older-ones-wait-for-the-user.md));
its menu runs it **without the local helper**, which keeps to the folder-path and project-name evidence and drafts no guideline.
Either way it records what you decided, in every workspace.
With `organize.background` on, Organize also runs by itself when the queue is idle, after background tagging, and looks only at what changed ([ADR 0132](adr/0132-organize-runs-in-the-idle-slot-after-background-tagging.md)).
Your [Notes](notes.md#where-a-note-is-filed) that still sit in the project `notes` are looked at too, and each also soon after you save it, whether or not this is on.

The strip under the title says whether it runs by itself and when it last passed, whether strong matches move by themselves, the progress of a running pass, and what holds moves back.
It also gives the last run and links to the guideline proposals and the conflicts waiting on Core memories.
When a run ends, its proposals come in by themselves.
The page reviews in four tabs ([ADR 0136](adr/0136-review-pages-use-paged-tabs-and-decisions-reopen.md)); `/organize/#review`, `#moved`, `#decided` and `#profiles` link to one.

- **To review** lists the proposals that wait, by target project: a rail of projects by count (a select in a narrow window), the largest open first.
  Each row shows the conversation's first question or the source, where it is from, the evidence (the project's folder path, its name, or a quote the local model found, with the project's name marked) and, with `organize.auto_move` off, **Strong evidence**.
  **Move** or **Keep here** decides one; **Move all** or **Keep all** the project's group; a finished group offers the next.
  Click a row or press Enter for its preview, the whole quote, the project's profile and **Read source**.
  A move is a placement rule, so it holds through refreshes.
  A move applies only to the proposal as shown: one revised since, by a later pass or a paired device, stays in review with its new evidence and the reason, and **Retry** moves the new version ([ADR 0382](adr/0382-a-review-decision-applies-only-to-the-version-the-person-was-shown.md)).
- **Moved automatically** lists the sources Organize moved by itself because the evidence was strong: the source names exactly one project's folder, or one distinctive project name at least twice and no other, early in what it says ([ADR 0133](adr/0133-strong-placements-apply-by-themselves.md)).
  **New since you last looked** shows those after the last **Mark all as seen** in this browser.
  **Move back** moves one back and keeps it there; **Move back all** a project's group, after a confirmation.
  `organize.auto_move` off sends these to review instead.
- **Decided** lists your moves and keeps, and moves back, newest first; **Reopen** returns one to review, moving it back first if it was moved.
- **Profiles** shows what Organize thinks each project is, with links to the sources waiting to move there and those moved there by themselves; search and chat find the profiles too.
- Every list has a search, filters, 20 rows a page (10 or 50 are remembered in this browser) and checkboxes for deciding many rows at once.
  A decision shows at once with **Undo** in its toast; writes go to the server one request at a time, and one that fails comes back with its error and **Retry**.
  While a job holds the ingestion lock, **Move** and **Move back** wait; **Keep here** still works.
- Keyboard: `j`/`k` move between rows, `a` moves, `r` keeps, `u` moves back or reopens, `x` selects, Enter opens a row, `o` reads its source, `z` undoes, `[`/`]` change page, `/` searches, `1`–`4` switch tabs, and `?` lists them all, with a switch that turns single-key shortcuts off.
- Moves, proposals and decisions reach paired devices ([ADR 0134](adr/0134-placement-rules-and-organize-proposals-sync.md)).

### Projects

Projects and Sources work like Organize: tabs linked from the address, paged lists with a search, filters and checkboxes, and the same keys ([ADR 0139](adr/0139-projects-and-sources-browse-in-paged-tabs.md)).

- A rail lists the projects by memory count (a select in a narrow window), with a filter.
  The open project is in the address (`/projects/?project=NAME`); without one, the last project opened in this browser opens, else the largest.
  `J` and `K` step through them.
- The project's line gives its memories and sources, **Graph**, **Move or merge…**, which moves or merges the whole project into another after a review of what moves ([ADR 0036](adr/0036-move-memories-between-projects.md)), and **Copy to workspace…**, which copies or moves it to another workspace.
- **Overview** (`#overview`) shows what Organize's profile says the project is, its sources by kind (each opens them on the Sources tab), and its topics (each opens in Topics), kinds of memory, domains and languages as proportional bars.
- **Sources** (`#sources`) lists the project's sources as the Sources page does, with **Move N to…** for the selected ones.
  A source linked from another project shows where it belongs and cannot be moved from here.
- **Project associations…** lists suggested links from sources to other projects; each can be accepted, rejected or removed, and **Analyze existing sources** queues a new analysis ([ADR 0099](adr/0099-sources-can-belong-to-several-projects.md)).
  A source's menu opens them for just that source.

### Sources

Three tabs, linked as `/sources/#indexed`, `#excluded` and `#roots`; they act on the workspace the top bar shows.

- **Indexed** lists every source of the workspace, largest first, 20 a page (10 or 50 are remembered in this browser): a conversation by its first question, a file by its name and folder, with its project, kind, age and chunks.
  Search titles and paths; filter by kind (conversations, files, documents, web pages, pasted content, and memories without a snapshot) and project; sort by size, recency or name.
- **Read** (`o`) opens the source whole.
  A click or Enter opens its details: where it was recorded, its tags and topics, and its chunks a few at a time, each readable in place.
  Its menu shows it in the graph, moves it to another project, links it to another, copies or moves it to another workspace, or purges it.
- Select sources of one project to move them together.
  When an ingest, a move or sync changes the workspace while the list is open, a note offers **Refresh** instead of moving rows under the cursor.
- **Excluded** lists what purges keep out of ingestion, each with **Allow re-ingestion**.
  **Purge a path…**, or **Purge…** in a source's menu, previews what matches a source key or a file or directory path, and applies once the workspace's name is typed ([ADR 0015](adr/0015-workspace-roots-and-source-purge.md)).
- **Roots** edits the folders the workspace may ingest from.
- Keyboard: `j`/`k` move between rows, `x` selects, Enter opens a row, `o` reads it, `m` moves it, `a` allows an excluded path again, `[`/`]` change page, `/` searches, `1`–`3` switch tabs, and `?` lists them all.

### Graph

- Projects, topics, sources and chunks as a graph.
  Click selects a node and shows its details; double-click opens it.
  Breadcrumbs lead back up, and the scope is in the URL (`?scope=project:X`, `topic:X`, `source:X`, `chunk:X` or `search:X`), so back, forward and links work.
  Each scope shows the largest items of each kind; the legend says when there are more, and **Show more** raises "Items per group".
- **Find or search** (`/` focuses it): typing marks matching names in the graph, and Enter and Shift+Enter step through them; Escape clears.
  With no match on screen, or with Ctrl/⌘+Enter, Enter searches all memories with the Search page's hybrid search.
  The hits, their sources, projects and topics become a scope of their own with a ranked list beside it: a result focuses its node, a selected node marks its result, and double-clicking either reads the chunk.
  The list links to the Search page, whose **Open in graph** opens its query and filters here ([ADR 0149](adr/0149-graph-search-is-a-scope-of-its-own.md)).
- The details list a node's connections by kind, copy a source's path, read a source in full and can limit the graph to a node's connections.
  On phones they, and search results, are a bottom sheet.
- The legend hides or shows each kind of node.
  The toolbar switches between **Graph view** and **Star view** and opens **Graph settings**.
  The controls at the bottom zoom, fit all nodes and re-run the layout.
- In **Graph settings → Design**, choose **Atlas** (the default) or **Iris**.
  This browser remembers one design for both views.
  **Reset to defaults** restores Atlas and keeps your current view ([ADR 0504](adr/0504-atlas-and-iris-share-a-graph-design-setting.md)).
  - **Atlas** groups the overview around up to seven projects with the widest topic coverage.
    A shared topic follows its strongest link to one of these projects, with project size breaking ties.
    Choose a group in **Groups** to isolate it, or **All groups** to see everything, including ungrouped nodes.
    On the topic map the same control lists the existing topic groups.
  - **Iris** centres the graph on the opened item or a well-connected, sizeable node in the overview.
    An eye marks it in Graph view and Echo's iris follows the pointer in Star view.
- **Topic map:** hiding projects in the overview makes topics the main nodes.
  The overview is then asked for again as the topic map (`GET /api/graph?scope=root&lens=topics`), marked by a **Topic map** chip beside the breadcrumbs: topics linked to the topics they share memories with ("Related topic"; heavier, more opaque and shorter the stronger the two go together) and gathered into groups.
  Each group has a main topic, its hub, drawn as a larger solid node whose label always shows, and its members share the hub's colour and are drawn towards it.
  "Items per group" lists 60, 80 or 100 topics.
  A topic's tooltip and details name the projects holding most of it (the details open them), and a hub's say it is the main topic of a group of N topics.
  Showing projects again returns to the usual overview.
  A topic's own scope also lists up to eight related topics ([ADR 0199](adr/0199-topics-form-a-map-of-their-own.md)).
- The graph view draws on one canvas from a layout that runs a few milliseconds per frame, so it stays responsive at any workspace size; it follows the light or dark theme.
  Drag the background to pan, drag a node to move it, and scroll or pinch to zoom ([ADR 0148](adr/0148-the-graph-draws-itself-on-a-canvas-and-as-a-star-system.md)).
- The star view shows the same scope as a slowly turning star system on its own night sky: projects as suns, topics, sources and chunks as smaller stars, connections as faint filaments with electric impulses running along them, as around Echo.
  Dragging turns it, scrolling zooms, and hover, click, double-click and find work as in the graph.
  In a search, hits glow and the impulses run from the query to them.
  On the topic map each hub is a sun in its group's colour on the middle plane, with its members, tinted towards it, around it.
  **Pause motion** stops the ambient animation until you resume it or leave the page.
  Star view loads only when chosen, pauses while the page is hidden and stands still with reduced motion.
  Without WebGL the page returns to Graph view and keeps the design.

### Queue

Istaryo runs one job at a time ([ADR 0064](adr/0064-single-slot-command-queue-and-shared-lock.md)).

- **Running** shows the current job with its progress, newest output line, full output on request, **Details** and **Cancel**, which asks first.
  When nothing runs or waits, one line says the queue is idle, and **Run a command** opens Commands.
- **Up next** lists waiting jobs; each can be removed.
  A job that absorbed identical requests shows how many.
- **Background work** shows the state of LLM tagging and background Organize, which fill idle time: memories waiting for tagging, workspaces Organize has not seen as they are, and **Resume now** when it waits after a cancel or failure ([ADR 0067](adr/0067-background-llm-tagging-that-yields-to-every-job.md), [ADR 0132](adr/0132-organize-runs-in-the-idle-slot-after-background-tagging.md)).
- **History** lists finished jobs 25 a page, newest first, grouped as Today, Yesterday, This week, Last week, This month, Last month and Older in your time zone, each group with its count; **Newer** and **Older** page through it and **Failed** shows only failures.
  A failed job shows why and has **Retry**, which queues the same command, arguments and workspace again; when an identical job already waits or runs, the row says so instead ([ADR 0068](adr/0068-merge-identical-waiting-jobs.md)).
  Any job opens a panel with **Retry** or **Run again**, its error, parameters, workspace, times, process, command and output, which can be copied.

### Agents

- [Live](agents/live.md)
- [Needs you](agents/needs-you.md)
- [Board](agents/board.md)
- [Features](agents/features.md)
- [History](agents/history.md)
- [Mend](agents/mend.md)
- [Tokens](agents/tokens.md)
- [Hosted sessions](agents/hosted-cursor.md)

The message box of an agent's conversation attaches pictures and files as [Chat's](#chat) does, up to six under 16 MB together, also without text.
A [hosted session](agents/hosted-cursor.md#images-and-files) gets them in its prompt, a [session started in a terminal](agents/live.md) as paths outside its project, and a [paired device's agent](agents/live.md) through that device when its release takes them.
A box whose session or device takes no files, or no pictures, refuses them as you attach them and says why.

### Commands

The CLI's commands as forms, grouped as the CLI lists them.
The catalog comes from the server (`GET /api/commands`), so a command added to the CLI appears here without a dashboard change.

- **Index:** Find project associations, Learn conversations, Ingest directory (a folder or a file), Refresh files, Ingest URL, Refresh URLs.
- **Maintain:** Retag memories, Scrub secrets, Export snapshot.
- **Clients:** Connect clients and Disconnect clients, for one client or all, with each client's connection state; **Settings → Connected agents** runs the same commands one row per client.
  They only change client settings: connecting installs and starts nothing, and disconnecting stops neither the dashboard nor Qdrant ([ADR 0053](adr/0053-connect-clients-without-touching-the-runtime.md)).
  Disconnecting asks first.
- **Inspect:** Status, Diagnose and Show config.

**Run** queues the command, and its output streams into the panel beside it.
Leaving the page does not cancel the job.

### Devices and sync

- **Live sync** serves a workspace (two-way, send only or receive only, optionally through a relay) and shows a code to enter on the other device, or receives with such a code.
  The serving device accepts or rejects each request; a push asks before it sends ([sync](sync.md)).
  Serving two-way with automatic sync also shows the code as a QR for [Istaryo Ranyar](android.md#pair-with-a-laptop), the Android app, to scan, with a link to where to get the app.
- **Paired devices** lists devices paired for automatic sync, with their state and when each was last seen, and counts pairings, devices and those that need attention (removal pending, not seen for a week, or a failed connection).
  A device is one row, however many workspaces it is paired in; each of them then has its own state, sync line and actions menu.
  More than eight devices are searched (device, workspace, relay), filtered by state and paged.
  **What `<device>` may do here**, in each row, says what you allow that device on this one, and opens the switches: a row for each permission with its explanation, and a switch for each workspace.
  All are off until you turn them on here ([what each one allows](agents/live.md)).
  Automatic sync can be paused and resumed; a device can be forgotten on both devices or removed from this one, each confirmed first ([ADR 0020](adr/0020-explicit-pairing-and-automatic-workspace-sync.md), [ADR 0073](adr/0073-remove-a-pairing-from-one-device.md)).
- **Controllers**, below them, are the browsers that drive this device's agents from a phone or another computer ([ADR 0528](adr/0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
  **Add a controller** shows a QR code valid for 10 minutes; once a browser proves it holds the token, the dialog shows a 6-character code, and the person ticks that the phone shows the same one, names the controller and chooses its permissions and workspaces.
  If the relay uses `ws://`, an IP address or a local name, the dialog explains how to switch to a public `wss://` relay before pairing.
  The QR opens the controller page on `remote.<viewer suffix>` ([sync](sync.md#remote-control-channel)), which sets up the passkey right after the person confirms, on that same page.
  An active controller without a passkey shows **Waiting for its passkey** during the registration window and **Pair again to add a passkey** afterwards.
  To pair an active controller again, revoke it first.
  Each row shows when the controller was last seen and when it expires, or when it expired or was revoked.
  **Edit permissions** and **Revoke** act at once.
  Only revoked and expired controllers offer **Forget**, which removes the local record, saved passkey and push subscription after confirmation.
  In a terminal, `istaryo rc pair`, `controllers` and `revoke` pair, list and revoke controllers.
  A controller also reaches the switched-on sessions of the devices linked with this one, each of which lets this device answer its agents ([ADR 0535](adr/0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md)).
- **Snapshots** downloads a workspace snapshot or imports one.
  **Desktop App Exports** scans Downloads for Claude Desktop and ChatGPT Desktop exports and lists those indexed, ten a page.

### Settings

One section at a time, chosen from a list; `#settings-chat`, `#wsl` and the other section ids link to a section.
The filter searches every section and counts the matches in each.
The simple dashboard shows its short list instead, and an address that names a section still opens it ([Simple and advanced](#simple-and-advanced)).

Each setting has a one-line description and, under **What is this for?**, what it controls, what changing it does (speed, memory, what leaves the machine, what has to be reindexed) and a worked example.
The text lives in [`imprint/config_help.py`](../imprint/config_help.py), which a test keeps complete for every setting; the filter searches it too.
Settings that currently have no effect say so.

- **Configuration** edits the same values as `istaryo config`, in this device's `config.json` ([configuration](configuration.md)).
  A value set by an environment variable is read-only.
  Reset (Remove, for a secret) deletes the `config.json` override.
  Running servers apply changes when they restart.
- **This device:** **Connected agents** (`#connected-agents`) lists every AI agent `istaryo clients --json` reports, through `GET /api/commands`, with whether it uses Istaryo on this computer, the WSL profiles it is registered in and any error reading its state.
  **Connect** and **Disconnect** (asked first) queue `istaryo connect <name>` or `istaryo disconnect <name>`, the Commands page's own commands, so connecting installs and starts nothing ([ADR 0053](adr/0053-connect-clients-without-touching-the-runtime.md)).
  The row shows that it is working, then the agent's new state.
  A failed run keeps its reason on that row and leaves the other rows as they are; a run that ends without the state it asked for, such as connecting an agent that is not installed or leaving a user-managed server as the person wrote it, says so with the run's failure, warning or skip, or with its last line when it printed none of those.
  A run that was cancelled in the Queue, or could not start, says so.
  A row whose job stream ends without saying how the run ended asks the queue how the job ended, reads its whole log for the reason and shows that, without running it again; when the queue does not answer either, the row says that the outcome is unknown, with the run's last message.
  The message of a run that failed or changed nothing goes once a later list shows the state the run asked for.
  If the queue refuses a request, the row shows why and **Check again** clears the message as soon as the list confirms the requested state.
  If a queued run fails, its reason stays when the first list that could read the agent's state already shows it as asked, because an agent's server entry is written before the rest of its setup.
  An unknown outcome stays whatever the list shows, since the run may still be going, until you connect or disconnect that agent again or leave the page.
  Disconnecting names any agent that shares the agent's settings and would stop using Istaryo too, such as Codex beside ChatGPT Desktop.
  It also removes the agent from its WSL profiles: **WSL profiles** enrolls a distribution's default-user profile again, while a profile for another user or a custom home is enrolled again from the CLI with `istaryo wsl setup` and the same options; the dialog says which is which.
  **Disconnect** and its confirmation wait when the list could not be checked again, so the dialog cannot omit a WSL profile the last list did not name.
  A WSL profile whose setup failed reads **Setup did not finish in WSL …** and does not count as connected; **Disconnect in WSL** removes what the setup left there, and **WSL profiles** offers **Enroll** again.
  When a WSL profile stays registered, because WSL did not answer for one, the row keeps **Disconnect in WSL** beside **Connect** so you can try again.
  The simple dashboard links to it from **Settings → App**.
  **Workspaces** creates, switches, edits the roots of, wipes and deletes workspaces, and copies or moves memories between them; wiping and deleting are confirmed by typing, and the default and active workspaces cannot be deleted.
  [Deleting](workspaces.md#deleting-a-workspace) takes the workspace's chats too, and says how many; wiping keeps them.
  **Model connections** holds the servers and company APIs that Chat, Echo and session recaps can use ([how to add one](configuration.md#model-connections)).
  **Connectors** holds the services agents can read from, such as Gmail, with the sign-in of each, a switch to share it with all workspaces and one to let agents ask to change things in it ([connectors](connectors.md)); those your paired devices let this one use are listed below them. The simple dashboard has it too.
  **WSL profiles** appears only on a Windows installation; macOS and Linux omit it from navigation and settings search and ignore its deep link.
  On Windows it checks each distribution's clients (checking starts stopped distributions) and enrolls or removes them through the queue.

### Recordings

[`recordings.py`](../imprint/recordings.py) keeps each recording in `data/recordings/<id>/` and transcribes the microphone on the left and computer audio on the right through the [local audio pipeline](audio-ingestion.md).
[`diarize.py`](../imprint/diarize.py) tells speakers apart within each channel using a port of pyannote's diarization pipeline.
`recordings.index_audio` builds the seek index when recording stops, at API startup and when audio arrives through sync.
The hidden desktop dashboard receives the orb's start and stop actions through [`recording-relay.js`](../ui-electron/recording-relay.js).

Records a call or meeting: your microphone and, if you choose, what this computer plays ([ADR 0131](adr/0131-meetings-are-recorded-by-channel-and-transcribed-locally.md)).

- **Start recording** needs a title and project (default `meetings`) and your confirmation that everyone on the call knows it is being recorded.
  The desktop app records what the computer plays directly, without a picker and without capturing the screen.
  A browser asks which tab or screen to share, with its audio; shared without audio, only the microphone is recorded, and the page says so.
- On macOS 14.2 and later, the desktop app needs the System Audio Recording permission.
  macOS asks the first time.
  If it was refused, starting says so: allow Istaryo under System Settings → Privacy & Security → Screen & System Audio Recording, in System Audio Recording Only, or record the microphone only.
  The macOS app is signed ad hoc, so macOS may keep showing an older version as allowed after an update while refusing the new one: remove Istaryo from that list with −, or run `tccutil reset AudioCapture com.alexandruleca.imprint` (the app the installer puts in Applications; `com.alexandruleca.imprint.desktop` for the standalone app), then start a recording and allow it when macOS asks.
  On Linux the computer's audio depends on PulseAudio or PipeWire's PulseAudio service, and is not yet confirmed.
- While recording, the top bar shows the time and **Stop** on every page.
  Stopping queues the transcription.
- In the desktop app, with the dashboard hidden, the floating Istaryo button's **Record** satellite opens a small panel with the same title, project, computer-audio switch and confirmation.
  The dashboard records in the background, moving to Recordings first.
  While recording, the button shows the time and a red rim, and its actions offer **Stop** and the levels.
  Quitting during a recording asks first and saves what was recorded ([ADR 0135](adr/0135-the-floating-launcher-is-a-handle-with-its-actions-around-it.md)).
- Each recording lists its state, its transcript (who spoke, with times, a paragraph per turn; the microphone's echo of a call is left out, [ADR 0173](adr/0173-a-transcript-leaves-out-the-microphones-echo-of-the-call.md), and so are sentences the speech model likely invented, such as a "Thank you." in silence, [ADR 0181](adr/0181-a-recordings-transcript-leaves-out-what-whisper-likely-invented.md); the transcript's first lines count both), **Listen**, **Download** (the audio as a `.webm` file), **Transcribe again**, **Delete audio** (keeping the transcript) and delete.
  On the desktop and in Ranyar, the list shows lengths under a minute in seconds and rounds the rest to the nearest minute.
  With **Settings → Device sync → Sync recordings** on here and on a paired device, recordings appear on both, and deleting one, or its audio, does so on both ([ADR 0177](adr/0177-recordings-travel-between-devices-that-both-turned-it-on.md)).
  A recording whose window closed shows **Finish and transcribe**.
- Voices are told apart within each channel ([ADR 0180](adr/0180-a-recordings-transcript-tells-voices-apart-within-each-channel.md)).
  On the microphone, the voice that spoke most is "You" and anyone else in the room is "In the room 1", "In the room 2"…, while a voice heard only when the computer's audio speaks is that audio through the speakers and is left out; in the computer's audio, one voice is "Others" and several are "Speaker 1", "Speaker 2"…, in the order they first speak.
  The transcript's **Speakers** fields rename them: the transcript and its memories are written again, without transcribing again.
  Give two speakers the same name to merge them.
  The first transcription downloads the two diarization models (about 32 MB); with `audio.diarize` off, or when they cannot run, the transcript says only "You" and "Others".
  A recording transcribed before this can be renamed after **Transcribe again**.
- The audio stays in `data/recordings/` on this device; the transcript is the source `recording/<id>` and syncs like other memories.
- The browser records the audio as a live stream, without its length or an index to seek by.
  When a recording stops, Istaryo copies the audio into a file that has both, without encoding it again, so **Listen** shows the length and seeks and the download plays in other players.
  Recordings made before this get it when the dashboard starts ([ADR 0184](adr/0184-a-recordings-audio-states-its-length-and-can-be-sought.md)).

### Reminders

[`schedule.py`](../imprint/schedule.py) runs the scheduler thread in the dashboard API and records each occurrence once across restarts.
The `personal` tools are available to Chat and Echo and, with `take_note` for a new [Note](notes.md), supply the only writes that read-only voice can make.
The scheduler looks every two seconds whether another process, such as an agent's MCP server, changed its store.
`take_note` saves one Note per reply ([ADR 0480](adr/0480-a-reply-saves-one-note.md)).
The current local time follows the question in each chat request, keeping the instructions as a reusable prefix that the local model can restore from its in-memory checkpoint.

Reminders, timers, scheduled jobs and questions for Istaryo ([ADR 0158](adr/0158-reminders-timers-and-scheduled-jobs-fire-from-the-api-process.md), [ADR 0515](adr/0515-reminders-sync-between-paired-devices.md)).
They can also be set in Chat, by voice with Echo, or by a connected agent (reminders and timers only, [MCP](mcp.md#notes-and-reminders)): "remind me at 10 to call Dan", "set a timer for 10 minutes", "every weekday at 9 re-index my code folder", "tomorrow at 8 summarize what I worked on yesterday".

- **New** sets a reminder (a message), a timer (a duration), a scheduled job (re-index or index a folder, learn conversations, organize, refresh URLs, retag) or a question for Istaryo, at a date and time or in a duration, once or repeating every day, every weekday, weekly on chosen days, or every so many minutes or hours.
  Entries made here keep the browser's time zone, except that a daily, weekday or weekly reminder follows a paired phone that leaves that zone ([ADR 0589](adr/0589-a-phone-that-changes-time-zone-takes-its-daily-reminders-to-the-new-clock.md)).
- **Now** lists what rang and waits for you: **Done**, **Snooze** 5, 10 or 30 minutes, or **Open chat** for an answered question.
- **Upcoming** groups entries by day (Today, Tomorrow, This week, Later); a timer counts down.
  Each can be edited or cancelled.
  **Past** lists what rang, was done, cancelled or missed, by period.
  Both lists show how and where you set each reminder, for example “from chat on Studio PC”, “from voice on Studio PC” or “from dashboard on Kitchen phone”.
  One that an agent set also names the agent, in both lists and in its alert ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).
  Agents can take back only what agents set, and one you change is yours from then on.
- Setting, changing, snoozing or finishing one needs the dashboard that the desktop app or `istaryo ui open` opens.
  A page opened at its plain address shows what rang, and says how to reopen it ([ADR 0686](adr/0686-changing-reminders-on-the-dashboard-api-needs-the-dashboards-secret.md)).
- Whichever page is open, a reminder or timer that rings shows a toast with the snooze choices and **Done** until you choose; a job reports it was queued and a question links to the new chat with its answer.
  In the desktop app, a reminder also shows a system notification while the dashboard is hidden or in the background; clicking it opens the reminder here.
- Entries live in `data/schedule.sqlite3` and sync to paired devices as the extra dataset `reminders` ([ADR 0515](adr/0515-reminders-sync-between-paired-devices.md)).
  A reminder or timer that comes due alerts on every device that holds it.
  Marking it done on one device clears it on the others at their next exchange; a later snooze from a device that had not heard yet does not reopen it.
  A job or question runs only on the device that created it; the other devices name that device.
  A satellite cannot schedule a job, because it runs no queue.
  They ring only while Istaryo's service runs; one missed while it was stopped rings once, marked late, on the next start unless another device already marked it done, and a job or question missed by more than 12 hours is not run late.

### Artifacts

What agents published for you to look at ([Artifacts](artifacts.md)).

- The library shows the workspace's Artifacts as cards, pinned first and then the most recently changed: a thumbnail (or the Kind and description until one is rendered), the title, Kind, Project, the agent that made it and when.
- The search box ranks Artifacts by memory search over their contents; filters narrow them by Project, Kind, the agent or client that made them, device and tag.
- A card opens the Artifact: its latest Version in a sandboxed frame served by the Artifact origin, with **Pin**, **Compare**, **Download**, **Copy link** (the Artifact's, or this Version's) and, under **⋯**, rename, description, tags, move to a project and **Delete**, which asks first.
  The frame's button opens it full screen.
- **History** lists every Version with its number, note, author, time, device and Task; Versions two devices published at the same time sit side by side.
  Each one opens, downloads, copies its link, is kept from pruning (**Keep**) or restored as the newest Version.
  An older Version says so above the frame, with **Open the latest** and **Restore this Version**.
- **Compare** shows two Versions of a text file line by line, removed lines red and added lines green, with three unchanged lines around each change.
- A canvas opens as a board of live screens beside a list of its pages and screens, and any screen opens alone at its real size ([Looking at a canvas](artifacts.md#looking-at-a-canvas)).
- Home shows the four newest Artifacts.

### Voice

Echo, the voice companion ([live voice](live-voice.md)).

- The first visit sets Echo up: **Download & set up Echo** fetches its runtime and models, with its progress.
- **Start conversation** starts talking, by push to talk or hands-free, and a thought can also be typed.
  Switching between them, speaking or typing during a reply never cancels it: the new question waits its turn, shown as waiting with **Remove**.
  **Stop reply**, beside the talk button, or "stop" said alone, is the one way to cancel a reply; **End conversation** forgets the conversation; what was saved stays in Chat history.
  A failed reply offers **Try again**, and a finished one **Play again** ([ADR 0145](adr/0145-a-request-runs-until-it-is-answered-or-explicitly-stopped.md)).
- **Earlier chats**, beside **Start conversation**, lists recent chats from Chat history; choosing one carries it on by voice ([saved conversations](live-voice.md#saved-conversations)).
- **Companion settings** picks the reasoning model (the chat model, or the small LFM voice model), the microphone and speaker, the microphone options, and whether conversations are saved in Chat history (on by default; text only, on this device); the picker chooses Echo's look and voice.
  The status line says "saved in Chat" or "not saved".
- **Float Echo** opens Echo in its own small window: the desktop companion window, or a browser popup.
  Hiding the page, floating Echo or closing it releases the microphone; the conversation goes on in the service, and the next window picks up a reply in progress or shows one that finished meanwhile, without turning the microphone on.

## Shared behavior

Chat replies in [`chat_replies.py`](../imprint/chat_replies.py) and Echo conversations in [`voice_api.py`](../imprint/voice_api.py) belong to the dashboard API.
Disconnecting leaves a reply running and a returning window can pick it up.
A clarification pauses the reply's research timer while it waits for an answer.

**Approving a root.** Ingest and refresh only read inside a workspace's approved roots.
When a job from any page asks for a folder outside them, the dashboard asks "Approve `<folder>` as a root of workspace `<name>`?" and names any other workspace that already has it, so approving confirms that sharing.
Approving adds the root and submits the job again; cancelling queues nothing ([ADR 0015](adr/0015-workspace-roots-and-source-purge.md)).

**Reading a whole source.** Topics, Projects, Sources, Graph and a memory's **Read in context** open a conversation or file whole from its stored snapshot.
A conversation shows its messages in order, with tool calls and their output, thinking and injected context folded between them; opened for a topic, its passages are marked and stepped through ([ADR 0094](adr/0094-the-dashboard-reads-whole-sources-from-their-snapshots.md)).

**Lists and details.** Topics, Commands and Settings show a list beside the details; Projects shows its rail beside the open project.
On wide screens both scroll on their own and the header stays put; below that they stack and the page scrolls.

**Picking a path.** Folder and file pickers browse the server's filesystem, so paths are the service's own: on a Windows installation, WSL folders are under `\\wsl.localhost\<distribution>`.

**Choosing from a long list.** Pickers of projects, workspaces, devices, clients, models, Features, Versions and other lists from your data open with a search box.
Search ignores case and accents and highlights matches in both the name and the extra details, such as a Version's author.
Press Enter to choose the first match or use the arrow keys to pick another.
On a touch screen the list opens as a sheet at the top of the screen.

**Copying or moving between workspaces.** **Copy to workspace…** on Topics and Projects and for selected sources, **Copy or move to a workspace…** in a source's menu, and **Copy or move memories…** in Workspaces open one dialog: what (any number of projects, topics or sources, searched, from the workspace the dashboard shows), where to (another workspace or a new one, created by the run) and how (copy, the default, or move).
A preview counts the memories and sources it takes, how many the target already holds (updated in place, not duplicated) and what a move removes, before anything runs.
Each selection then runs as a queued `migrate` job with its own progress and result; after a move, **Move back…** previews the reverse ([ADR 0150](adr/0150-topics-page-on-the-server-and-workspace-copies-are-previewed.md)).

## Desktop app

The floating button also acts as a drag handle.
[`companion.js`](../ui-electron/companion.js) positions its transparent action window and folds Echo into the orb by hiding Echo's window.

- The window opens a splash while the local service starts, with the startup log and **Try again** when it fails ([ADR 0025](adr/0025-desktop-owned-background-service.md)).
  If the service stops while a [Note](notes.md#writing) has unsaved words, **Try again** lets the dashboard save them before it reloads.
- Closing hides the window to the tray and leaves Istaryo running; minimizing leaves it in the taskbar.
  **Settings → Desktop app → Floating orb** (off by default) adds a small floating button while the dashboard is hidden, and then minimizing hides to the tray as well; the button also appears during a recording, whatever the setting, and goes when it ends ([ADR 0174](adr/0174-the-floating-orb-is-off-unless-the-user-turns-it-on.md)).
  Hidden, the dashboard leaves the taskbar, and on macOS the Dock; the floating button and Echo never show there.
  **Quit Istaryo** (the gear, the tray, or the floating button's menu) stops the app and its background service.
  With words a Note could not save, it asks first ([Notes](notes.md#writing)).
- The tray offers what the floating button does, shown or not: **Open Dashboard**, **Open Agents**, **New recording…** (the floating button's panel when it is up, otherwise the Recordings page with its consent box) or **Stop recording**, **Float Echo**, **Turn on “Listen Echo”…** (the explanation first, on the Voice page), a **Floating button** checkbox (the `desktop.floating_orb` setting) and **Quit Istaryo**.
  While “Listen Echo” is on, its first line says whether Istaryo listens, with pause, resume and off.
  The top bar's **Floating Echo** switch shows or hides Echo's window.
- **The Agents window.** **Open Agents** in the tray, or the floating button's **Agents** action, opens the Agents page in a window of its own, with the page's tabs as its only navigation, or brings it forward ([ADR 0232](adr/0232-agents-get-their-own-desktop-window-and-a-fourth-orb-action.md)).
  It keeps its size and place.
  Switching workspaces, pressing F5 or using Ctrl+R or Cmd+R reloads the document on the first attempt.
  A trusted desktop window retrieves the person-acting secret from the launcher over IPC, so answering prompts and switching roles keep working ([ADR 0368](adr/0368-desktop-seeds-person-acting-over-ipc-when-the-fragment-is-gone.md)).
  A browser tab that reloads without the launcher stays read-only and says to reopen from the app or `istaryo ui open` ([ADR 0330](adr/0330-desktop-reload-restores-person-acting-browser-tabs-stay-read-only.md)).
  Closing it closes only it: the dashboard, the floating button and Istaryo stay.
  A Task alert (a comment for you, a Task reaching Review) opens the Task there, and the Agents window raises no alerts of its own, so nothing is told twice.
  Recordings, updates and Echo stay with the main window.
- **A session to start.** When `istaryo rc start` leaves a request, the dashboard window comes forward with **New session** filled in, and for `istaryo rc take` with **Continue in a hosted session** on the conversation it chose; nothing starts until you press Start or Continue ([ADR 0530](adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md), [ADR 0697](adr/0697-istaryo-rc-take-leaves-an-ended-terminal-conversation-for-the-person-to-continue.md)).
- **The floating button's ring** fans out **Dashboard**, **Echo**, **Record** and **Agents** toward free space, with Record in the third place, where its capsule shows while recording.
- **Agents waiting for you.** The floating button (an amber count at its upper-left), its Agents action, the tray's tooltip and its **Open Agents** entry show how many agents wait for you, by the Agents page's Live rules, read every 30 seconds, and with them the rows of **Needs you** beyond those agents ("3 things need you"), counted one per Task as the list shows them;
  while the Needs-you tab lists anything, an agent's question included, **Open Agents** opens it, otherwise Live ([ADR 0241](adr/0241-a-needs-you-list-shows-what-waits-for-the-person.md), [ADR 0248](adr/0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md)).
  **`desktop.notify_waiting`** (off by default) adds a notification each time an agent starts waiting; a click opens the Agents window.
- The app follows the dashboard's theme choice: its windows, the splash, the floating button's ring and the operating system's own menus and dialogs turn light or dark with it, and the next start opens in it ([ADR 0154](adr/0154-the-dashboard-and-desktop-app-follow-a-light-dark-or-system-theme.md)).
  Echo's floating window keeps its dark glass in both, since it sits over other windows.
- The empty space of the two rows at the top moves the window.
  While a dialog, menu or popover is open they do not, so the overlay stays usable ([ADR 0039](adr/0039-shadcn-overlays-and-desktop-drag-handles.md)).

The [Native voice workflow](../.github/workflows/voice-native.yml) runs five Electron smoke tests with [a shared launcher](../ui-electron/smoke-desktop.mjs).
The microphone, companion controls, orb and wake tests serve their fixtures in Node, while the voice test uses the [driver's disposable Python API](../scripts/smoke-voice-desktop.py).
For each test, Electron starts a temporary `imprint.desktop_server` on a separate loopback port ([ADR 0336](adr/0336-the-desktop-app-takes-over-a-dashboard-server-it-did-not-start.md)).
It forwards HTTP and WebSocket traffic to the fixture, including the startup check at `/api/ping`, and exits when Electron closes its pipe.
Set `IMPRINT_SMOKE_PYTHON` to the Python executable if it is outside `PATH`.

## Design and tests

**Caching reads.** Pages read through `useCached(key, fetcher, options)` in `imprint/ui/src/lib/use-cached.ts`: the last answer for a key shows at once (memory, then `sessionStorage` after a reload), scoped to the active workspace and never shown before the tab knows which workspace is active;
it is fetched again on mount, focus, a job starting or ending, and optionally on an interval, on `/api/stream` updates or while the server marks the answer `stale`.
`loading` means nothing to show yet, `refreshing` that a newer answer is on its way ([ADR 0152](adr/0152-dashboard-summaries-are-served-stale-while-they-refresh.md)).
A late refresh uses the most recent request for its original workspace and key, even if the viewer has changed filters or pages.
Projects, Sources, Topics, Agents, Queue history, Settings, Commands, Recordings, Chat's list and paired devices read this way, so returning to a page shows what it last showed; the project pickers on every page share one cached list (`useProjectNames`, `GET /api/projects`, every project rather than the 20 largest).
A page shows **Updating…** beside its title while it shows an earlier answer and asks for a newer one; pages that poll every few seconds (Agents, Queue) do not.
Lists a reader works through (Sources, a project's sources) are fetched again only when opened or on **Refresh**, and a data change offers **Refresh** instead of moving rows.
Answers that hold settings or conversation titles stay in memory only.
Core memories and Organize keep reading directly: they reload after every decision they send.

**Where a component's data comes from.** A page component takes its readers and writers from `useApi()` (`imprint/ui/src/lib/data-source.tsx`) rather than importing them from `lib/api.ts`: on the desktop it is `lib/api` itself.
Ranyar, the phone and tablet app, renders the same components inside a `PhoneSource` that answers the functions a page names from the phone's own views; any other function refuses without a request, and `useCached` there neither asks which workspace is active nor polls the queue or `/api/stream` ([ADR 0556](adr/0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md)).
Home, Devices, the Board, Needs you, Search, Shared, Recordings, Reminders, Core memories and Skills and personas read this way ([Android](android.md#page-by-page)); Notes keeps its own store seam ([ADR 0538](adr/0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md)), and Ranyar's Artifacts page builds its library and viewer from the desktop's Artifact components over the phone's own reader.
Search's body is `components/memory-search.tsx`, which the `/search` page renders as it is; Ranyar renders it with `remote`, where a result's details read the memory from the laptop that found it and the graph, source reader and indexing links are left out.
**Add to memory** (`components/quick-ingest.tsx`) takes the ways it offers, and on Ranyar sends them through the phone's share outbox.
Inside a phone source `useUiMode` answers the advanced dashboard without asking `/api`.

**Themes.** Colours are tokens in `imprint/ui/src/app/globals.css`, with dark values under `.dark` on `<html>`; Tailwind's `dark:` variant keys on that class.
`src/lib/theme.ts` keeps the choice (`imprint.theme` in `localStorage`) and an inline script in `src/app/layout.tsx` applies it before first paint and again when another window changes it.
Use tokens rather than fixed colours so both themes work: besides shadcn's, `success` and `warning` colour status text and icons (and their 10% tints), and `mark`, `mark-strong` and `mark-edge` mark passages in a source; each keeps text at WCAG AA (4.5:1) in both themes.
The desktop app is told the choice through `window.electronAPI.setTheme` ([ADR 0154](adr/0154-the-dashboard-and-desktop-app-follow-a-light-dark-or-system-theme.md)).

The dashboard uses one component kit, vendored shadcn components on Base UI ([ADR 0039](adr/0039-shadcn-overlays-and-desktop-drag-handles.md)), with a black-and-white theme, light or dark, and the bundled Inter font ([ADR 0008](adr/0008-dashboard-retrieval-and-accessibility.md)).
Playwright tests under `imprint/ui/tests` drive the pages against mocked API responses, at desktop, tablet and phone widths.
They are not an accessibility certification or a native desktop check; see [platform validation](platform-validation.md) for what has run on each platform.
