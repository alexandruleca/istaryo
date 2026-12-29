---
title: Agents Live
---

[`agents_live.py`](../../imprint/agents_live.py) serves `/api/agents/live`.
[`live_transcripts.py`](../../imprint/live_transcripts.py) tails new bytes on demand and labels actions by rule.
[`agent_conversation.py`](../../imprint/agent_conversation.py) reads the conversation panel, and [`agent_messages.py`](../../imprint/agent_messages.py) keeps messages redacted in `agent_activity.sqlite3`.
For paired devices the panel uses the [live link](../sync.md#live-link-between-paired-devices).
[`claude_inbox.py`](../../imprint/claude_inbox.py) handles Claude Code delivery and [`permission_prompts.py`](../../imprint/permission_prompts.py) records pending prompts in `data/prompts/`.
The Agents page (`/agents`) has six tabs, listed as pages under the dashboard's **Forge** tab: **Live** (the first), **Needs you**, **Board**, **Features**, **History** and **Mend**.
The address keeps the open one (`/agents/#live`, `#needs-you`, `#board`, `#features`, `#history`, `#mend`), the page's title names it, and going back in the browser returns to the one before.
The simple dashboard leaves History and [Mend](mend.md) out.
Older `#sessions` addresses open History, a `?task=T-…` link without a tab opens the Task on the Board, and a `?needs=<reason>` link opens Needs you filtered to that reason.
**Live** shows what each agent on this device is doing right now ([ADR 0233](../adr/0233-live-reads-running-agents-from-local-records-and-transcripts-without-a-model.md)), and on each paired device linked to it ([ADR 0251](../adr/0251-paired-devices-show-each-others-agents-over-a-live-link.md)).
It reads Istaryo's session records, the Board, the Dispatcher and the tail of each agent's own transcript every 3 seconds while open, and asks no model.

- A strip counts the agents that need your answer, waiting for you, working, idle and on other devices, linked devices' agents included; a count of none is left out, and clicking a count shows only those agents (**Show every agent** goes back).
  "On other devices" counts linked devices' agents and the Board-derived lines below.
  Beside it are today's tokens per client on this device with their cached share, and each client's rate-limit use, which belongs to the account rather than to one agent.
  **Cards** and **List** switch between a card per agent and a row per agent, kept in this browser.
- **Active projects** and **Idle projects** are two tabs with the number of projects in each.
  Live opens on the active ones: projects with an agent that works, waits for you, needs your answer or holds a Task, on this device or a linked one.
  A project whose agents are all idle is under **Idle projects** (`/agents/?projects=idle#live`), with every agent shown.
  While a count in the strip is chosen, its agents show from every project and the tabs are hidden.
- A card per agent, grouped by project, those that need your answer first, then those waiting for you:
  - its name, client and model, and how long it has run;
  - what it is doing and for how long: Editing *file*, Building, Testing, Running *command*, Reading code, Searching the web, Searching or Saving to Istaryo, Updating the Board, Delegating or Thinking, else Waiting for you (15 minutes after its turn ends), then Idle;
  - the Task it holds, as Working on, Reviewing or Taking over, with its last checkpoint's next step;
  - who started it, when that was another session or the Dispatcher, and the sub-agents it started ([below](#who-started-a-session));
  - its context in use (with a bar where the client reports its window, as Codex does), its tokens in one line (all input with its cached share, and output; the split and thinking in the tooltip), and its last three actions.
- Every Live card shows a Task only if the session holds it on the Board of the card's current workspace ([ADR 0251](../adr/0251-paired-devices-show-each-others-agents-over-a-live-link.md)).
  A card without a workspace shows no Task.
  If the session claims a Task in another workspace or switches workspaces after claiming it, the Task's Board still shows who holds it.
  When the session switches back, the Task appears on the card again if the session still holds it.
- Each local session has its own **Remote control** switch on its card and in its conversation panel when available ([ADR 0527](../adr/0527-remote-control-is-a-switch-on-each-agent-session.md)).
  When it is on, the line below the switch says who turned it on (you, the agent or a setting) and how long ago.
  If Istaryo does not know the session's folder, you can see the switch but cannot change it here.
  The switch lasts until the session ends and never appears for a paired device's agents.
  In Claude Code it stays on its window through `/clear`, and goes off where Istaryo cannot be sure of the window ([below](#clear-resume-and-compaction-in-claude-code)).
  Turning it on lets the browser controllers you paired on Devices and sync see and drive that session ([remote control](../sync.md#remote-control-channel)); paired devices see and act on your agents whether it is on or not.
  `istaryo rc on|off` sets it from a terminal, the agent sets its own with `remote_control` or `/istaryo-rc`, and `remote.sessions` and `remote.dispatched` turn it on for new sessions ([configuration](../configuration.md#all-settings)).
- A session that announced which files it plans to change shows them on its card ([ADR 0666](../adr/0666-a-session-announces-the-files-it-plans-to-change-and-an-overlap-in-one-checkout-is-a-warning.md)).
  When two sessions announced the same file or folder in one checkout, both cards name the other session, its Task and the files, and the row in **List** does too.
  It is a warning: no edit is stopped ([files in one checkout](../tasks.md#files-in-one-checkout)).
- A row in **List** shows the agent, what it is doing (or what it asks you), its Task, its context in use, and **Message**, **Conversation**, its menu and **Stop run** or **Stop the turn** where one applies, for many agents at a glance.
- An agent **needs your answer** by any of three rules, read from its transcript ([ADR 0246](../adr/0246-live-tells-which-agents-need-the-persons-answer-by-three-rules.md)): a choice question it asked is pending (Claude Code's AskUserQuestion or a plan to approve, Codex's request_user_input, Grok's AskQuestion, OpenCode's question), shown with its options and "Answer it in its terminal"; its turn ended on a question, shown as "Asked you something" with the question quoted, until you prompt it again;
  or a shell command, an edit or a web fetch has had no result for a minute, shown as "May be waiting for your permission in its terminal" with the call, which a long test run also triggers since the transcript cannot show a permission prompt.
  Questions are redacted and cut at 300 characters.
  The floating button, the tray and **Needs you** count these agents with those waiting for you.
- **Cursor CLI** sessions read the same way from Cursor's transcripts ([ADR 0262](../adr/0262-live-reads-cursor-transcripts-by-when-their-steps-were-written.md)).
  Cursor writes a step only once its tools have run, so a Cursor card shows Thinking while a turn runs, with the finished steps among its last actions, then Waiting for you.
  It shows no model and no tokens, which Cursor does not record.
  Istaryo pairs Cursor sessions with hook records by folder and start time.
  A paired record stays with its session through disconnect and across midnight while it is still in the matching window.
  A guess made before a session's own record arrives can give way to it.
- **Cursor's agent host and editor** each run one Istaryo server for all their conversations, outside the conversations' folders ([ADR 0549](../adr/0549-live-shows-each-conversation-of-a-cursor-host-that-serves-them-all-from-one-server.md)).
  Cursor 3 runs every agent in an agent host, a process named `grok-agents` whose server runs in `~/.grok/agent-host-daemon/daemon-cwd`; the editor's server runs in the home folder.
  Their conversations are found by the hook's records: each one that no session of its own holds, and that was written while the host ran, is the host's.
  The host's card shows its conversation at work, else the one its hooks named last, else the one written last, in that conversation's folder.
  Every other one written in the last 15 minutes, or in a turn under way, has a card of its own, with its conversation panel.
  A host that serves none has a card only if it holds a Task on the Board of its server's workspace.
  Each card is in the workspace of its conversation's folder, not the server's: a paired device sees it and reads its conversation only when that folder belongs to a workspace shared with that device.
  When a paired device or browser controller requests a trail page, Istaryo checks the workspace of the conversation's project folder and reads that conversation's transcript and messages together.
  If the host switches to a conversation in another workspace before the read, Istaryo refuses the page.
  A card whose folder no workspace claims, or whose project file asks for a workspace this device has not approved, shows on this device only, until you run `istaryo workspace use <name>` in that folder.
  A [shared Cursor host](../workspaces.md#shared-cursor-hosts) looks up each conversation's Board name and Task in the workspace that owns its folder.
  Each of those other cards goes by its own conversation, and so does the host's card once Cursor's hooks name conversations to its server ([ADR 0551](../adr/0551-a-message-to-a-cursor-hosts-conversation-names-it-and-waits-for-its-hook.md)).
  A message to one waits for that conversation, which hears it once the hook has named it to the server, after its next Istaryo call.
  A paired device can send a message only when the conversation's folder belongs to a workspace shared with that device.
  Istaryo checks the folder again when you send.
  Messages from a workspace wait while the conversation belongs to another workspace.
  If the folder has no clear workspace, you can still write locally.
  The message stays off the Board and waits for the folder to have an owner.
  A conversation whose hooks never ran takes no message, and the reason says to run `istaryo connect cursor` and restart Cursor.
  Until the hooks name any, the host's card goes by the server's process, and Message is off there, also when it shows the only conversation, since a message could reach another one.
  A message sent there all the same is refused, and the reason says to send it again once the agent has called Istaryo.
- **Grok** and **OpenCode** sessions read the same way from an export of their databases ([ADR 0478](../adr/0478-grok-and-opencode-sessions-are-read-as-exports-that-only-grow.md)).
  A question either asks with its own tool shows with its options; it is answered in the terminal.
  After `/new` in Grok the card and the panel go on with the new conversation, and so does the window's remote-control switch.
  OpenCode has one Istaryo server for all conversations in a folder.
  The card shows the one at work, else the one used last, and others at work or used in the last 15 minutes have a card each.
  A message to one of them waits for that conversation, which hears it once it has called Istaryo.
  OpenCode 2 names each call's conversation, so every card takes a message from the start ([ADR 0552](../adr/0552-opencode-2s-conversations-take-messages-before-any-has-called-istaryo.md)).
  With OpenCode 1, until one of them has called Istaryo for the first time, while more than one is open, none takes a message, because nothing says yet which would hear it.
  OpenCode runs commands without asking unless you set it otherwise, so one that runs long is not shown as waiting for your permission.
  Sessions of OpenCode 1 do not show their steps.
- A Claude Code permission prompt or question is answered on the card itself ([ADR 0249](../adr/0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md)): **Allow**, **Allow always** (Claude Code's own suggestion, named below the buttons), **Deny** with an optional reason the agent reads; a question's options, several where it allows, or your own typed answer.
  The terminal still asks too, and the first answer counts; one given in the terminal leaves the card within seconds.
  A subagent that runs in the background is different, because Claude Code shows its dialog in the terminal only once Istaryo stops waiting.
  So its request waits here for 15 seconds, and the card says so; then the terminal asks ([ADR 0692](../adr/0692-claude-codes-terminal-asks-soon-for-a-subagent-in-the-background.md)).
  Nothing is allowed because the time ran out, and from then on only the terminal can answer it.
  The card and **Needs you** then say that a subagent in the background waits in the terminal, and what it asks.
  Claude Code does not tell when you answer there, so they say it until the call has ended.
  To answer such requests from elsewhere, turn on **Remote control** for the session, or ask its agent to.
  They then wait here for up to an hour, and the terminal shows nothing of them meanwhile, so turn it off when you are back: the terminal asks within seconds.
  Remote control that `remote.sessions` turned on for every session does not change the wait.
  The editor extension asks at once for every subagent, so there the request waits here as the others do.
  The conversation panel shows the same controls below the conversation.
  **Why?** after the buttons takes a reason with any answer, and none is ever needed ([ADR 0705](../adr/0705-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md)).
  It is kept with your decision; the agent reads it only when you deny, and a hosted session's client is not told.
  A paired device's request and a Cursor CLI call have no **Why?**.
  What you answer from Istaryo, to any client, is kept on this device with what was asked and your reason, redacted, in `data/person-decisions.sqlite3` ([ADR 0609](../adr/0609-istaryo-keeps-what-the-person-decided-when-an-agent-asked.md)); what automode allows is not, and nothing is allowed because you allowed it before.
  The [Decisions](../dashboard.md#decisions) page shows them all, where you can add a reason later or delete one.
  Organize reads it for [recorded core memories](../dashboard.md#core-memories), which quote what was asked and what you said and reach your paired devices ([ADR 0696](../adr/0696-what-the-person-decides-becomes-records-that-name-their-decisions.md)); the answers themselves stay here.
  What you answer in Claude Code's own terminal is kept too, marked as from there, when its transcript says for certain what you chose ([ADR 0684](../adr/0684-what-the-person-answers-in-claude-codes-terminal-is-kept-when-its-transcript-says-so-for-certain.md)).
  **No** without a reason and **Esc** are not kept, because Claude Code records both alike, nor is an answer that may belong to another, identical call, nor what you answer there for a background subagent once its request can no longer be answered here.
  Dispatched sessions and print-mode runs keep deciding as before.
- A Cursor CLI session started in a terminal shows a shell or MCP call Cursor is about to ask about on its card, in its conversation panel and in **Needs you**, for 10 seconds before Cursor's own prompt appears in the terminal ([ADR 0277](../adr/0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md)): **Deny** refuses it, with an optional reason the agent sees, and **Ask in the terminal now** brings Cursor's prompt up at once.
  Allow is given only in the terminal, since Cursor's hooks cannot approve a call; after the 10 seconds the call leaves the dashboard and Cursor asks there as always.
  Calls Cursor runs by itself (allowlisted, sandboxed, Run Everything, Auto-review), print-mode runs and Dispatched sessions are not held.
- A Codex session started in a terminal shows a request Codex is about to ask you to approve (a command outside its sandbox, a patch, an MCP tool) on its card, in its conversation panel and in **Needs you**, for 15 seconds before Codex's own prompt appears in the terminal ([ADR 0533](../adr/0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md)).
  **Allow** lets it run, and **Deny** refuses it, with an optional reason the agent sees; a paired device you let answer your agents has the same two.
  Allow always is given only in the terminal, since Codex's hook cannot add to its rules; after the 15 seconds the request leaves the dashboard and Codex asks there as always.
  The terminal cannot answer during those seconds, but **Esc** there ends the turn and the request leaves the dashboard.
  Requests in `codex exec`, Dispatched runs, the editor extension, subagents and automatic review are not held.
- **Message** writes to any running agent on this device, with or without a Task ([ADR 0245](../adr/0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md)).
  The message is kept redacted with the session on this device and never synced.
  A Claude Code session whose client gave Istaryo its cross-session inbox, and whose transcript Istaryo finds on this device, gets it there within seconds, even mid-turn or idle at its prompt, framed as a message from another session; it counts as delivered once the transcript shows Claude Code queued it.
  A session without an inbox or a transcript, a message the transcript has not shown after 30 seconds (Claude Code held or refused it) or that could not be sent, and every message to another client, is told once [as a comment is](../tasks.md#comments), in most clients after the agent's next tool call: an agent idle at its prompt hears it only once someone types there.
  Do not count on a message as your approval, from here or from a paired laptop: Claude Code tells the agent that such a message came from another session, so an agent that asked "Shall I merge it?" may refuse your "yes" ([what counts](../threat-model.md#a-message-that-counts-as-approval)).
  Answer a permission request or a question on its card instead, or type in the terminal.
  A message you send from Ranyar under its PIN does count, once you turn on **Take what I confirm on `<device>` as my own words** for that phone here, beside **Let `<device>` answer my agents** ([ADR 0629](../adr/0629-a-message-confirmed-with-ranyars-pin-reaches-claude-code-as-the-persons-own-words.md)).
  A mod that Istaryo writes to Claude Code's `skills` folder while such a switch is on then submits it as your own words, with a first line that names the phone, the PIN and the time; restart the sessions that were open before.
  An idle session starts on it at once.
  A working one gets it at once as any other message, and again as your own words when its turn ends.
  A session without the mod, and a terminal session of another client, gets it as any other message; in Claude Code the message then says so.
  An agent holding a Task also gets the message there as your comment, already told, so the Task's history and your paired devices see it.
  When Istaryo first identifies a Codex or Cursor CLI conversation, messages already delivered to that session stay in its history and the agent hears them only once.
  On a shared server (OpenCode, Grok, Cursor's editor or a Cursor CLI whose hooks announced several conversations), Istaryo leaves those messages out of each conversation's history because it cannot tell which one received them.
  The card lists your last messages with how far each got: waiting for its next tool call, delivered (as a peer message, after its next tool call, with its next prompt or on its next Istaryo reply), held, refused or failed.
  A message can carry pictures and files, also without text ([ADR 0601](../adr/0601-a-session-in-a-terminal-gets-a-messages-files-as-paths.md)): up to six, pictures up to 2 MB, text files up to 256 KB and documents up to 10 MB, under 16 MB together, the kinds and limits of [a hosted session's](hosted-cursor.md#images-and-files).
  The message box of the conversation panel attaches them as [Chat's](../dashboard.md#chat) does: its paperclip, a pasted picture and files dropped on the conversation, as chips above the text, a picture made at most 1568 px on its long side first; the card's quick **Message** sends text only.
  Istaryo writes them to `~/.imprint/message-files/<message id>` where the session runs, in its WSL distribution or on this device, open to you alone and never in the project, and the agent gets each one's name and path.
  The conversation panel, paired devices and what Istaryo learns of the conversation show the files' names without that path.
  Text files, and the text read from documents, are redacted first; pictures are written as you sent them.
  The agent opens them with its own tools: Claude Code may ask you before it reads outside its project, and whether the agent sees a picture depends on its client and model.
  A message with files is refused, with the reason, when the session could not open them: it runs in Istaryo's sandbox (Dispatched OpenCode and Grok), its Istaryo server runs in a container or was started by an earlier release, or the files cannot be written there, also because that folder, or Istaryo's data folder where the dashboard keeps its copy, is inside its project.
  A Cursor host's card takes files only once its conversation has called Istaryo: until then it takes no message at all.
  So is one whose text and paths together are more than the session can be told at once, which takes a very long home folder.
  When the session was resumed where it cannot open files sent before, the agent is told the text and the files' names, and the message says so.
  The card says only that such a session takes no files, not which of these reasons holds: its message box refuses files as you attach them and names the cases.
  Istaryo does not know of a sandbox you set up yourself: an agent whose sandbox hides that folder cannot open the files.
  The files go 30 days after the agent was told, or after you sent them when its session ended first and no server that could still tell it runs; those in a WSL distribution that is not running go once it runs again.
  A message does not answer a permission prompt or close a choice dialog.
- **Conversation** opens a side panel with the agent's whole conversation, read from its client's transcript on this device while the panel is open ([ADR 0244](../adr/0244-an-agents-whole-conversation-shows-in-a-side-panel-while-it-is-open.md)): your prompts and its replies in full, each tool call as one line that opens to its input and result (cut at 2,000 characters), what the client added (another session's message, injected context) folded and named, and no thinking; everything redacted.
  Three or more tool calls in a row fold into one line, such as "40 tool calls · Read 20 · Search 10 · Edit 9 · Shell 1 · +18 −9", which opens to each of them and stays open while the agent works.
  While the run is the conversation's end, its newest call shows under that line, so you see what the agent does now; a failed call always shows there.
  Ranyar's Agents and the controller page fold them the same way.
  It shows the end first, **Load earlier** reads further back, and every 2.5 seconds it adds the complete lines written since.
  Your messages appear where you sent them with their state, marked **seen** once their text shows up in the transcript, and a box at the bottom sends another.
  A message's pictures show as thumbnails that open full size, and its other files download, from the copy this device keeps; a document comes as the text the agent got.
  A failed send leaves the text and the files in the box; a sent one empties it of what it sent, and keeps what you typed or attached meanwhile.
  Nothing read is kept, synced or sent to a model.
  Claude Code, Codex, Cursor CLI, Grok and OpenCode sessions have it.
  - A **Cursor CLI** session's panel ([ADR 0276](../adr/0276-the-conversation-panel-reads-cursor-cli-sessions-without-tool-results-or-seen-marks.md)) shows your words from Cursor's `<user_query>`, without its `<timestamp>`, and a line at each turn's end, in red with its status when the turn did not succeed.
    Cursor records no tool results, so a tool row opens to its input and says so, and is never shown as running.
    Cursor records no times either: a prompt shows when Cursor says it was sent (to the minute), what Cursor writes while the panel is open shows about when it was written, and the rest shows no time.
    Your messages show their state, but never **seen**: Cursor's transcript does not record the Istaryo reply that told them.
- **Message** and **Conversation** sit on the card's one row of actions; its **⋯** menu has **Open Task**, which opens it in the Board's drawer, and **History**, which opens the session in History.
  **Stop run** appears only on a Dispatched session, never on a terminal session Istaryo did not start.
  It asks first, lists the sub-agents that run used in the last 10 minutes (Claude Code, Codex and OpenCode report them), and ends that run's client and what it started; other sessions in the same folder keep running.
  Istaryo stops nothing when it cannot tell that the process is still the run's, and the toast says what came of it: stopped, already ended, or not stopped with the reason.
  Each request is kept with its outcome for 90 days on the device that runs it, and the session's conversation shows it.
- Agents idle for over 30 minutes (a client left open) are dimmed, and in an active project they fold under one line.
- **Linked devices' agents.** While the page is open, each paired device linked to this one pushes the agents of the workspaces both devices share every 3 seconds, over the pair's encrypted live link ([sync](../sync.md#live-link-between-paired-devices)); each request of the page asks for the next 15 seconds, so the pushes stop within seconds of closing it.
  Each online device that has reported gets a section under its name ("On studio-pc"), with the same cards and List rows, grouped by project; a report older than 30 seconds shows nothing.
  Nothing is stored.
  - **Conversation** opens an agent's trail from its own device.
    **Message**, **Stop run**, **Stop the turn** and prompt answers in cards, List rows and the conversation are available when that device has granted this device access for the agent's workspace.
    The disabled controls give the reason.
  - **New session** beside a device's name starts a hosted session on it ([below](#start-a-session-on-a-linked-device)).
    The message box sends a session that device hosts a prompt, its next turn, and a session started in a terminal a message; it says under the box how the text will arrive and in the toast which it sent ([ADR 0530](../adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
    Both carry pictures and files when that device runs a release that takes them and the agent can open them ([ADR 0596](../adr/0596-a-hosted-session-takes-images-and-files-with-a-message.md)); otherwise the box refuses them as you attach them and says why, such as that device asking to be updated, so no message goes without them.
    Files sent to another device's agent show by name, kind and size, since only that device keeps them.
    **Stop the turn** on a hosted session asks, then cancels its running turn and answers the requests it waits on as cancelled; the session stays open, and it is off while no turn runs.
    The **⋯** menu has **Open Task** because the Board syncs.
    History, the floating button and the tray use this device's own agents.
    The phone and tablet app shows the same sessions as chats, with the same actions ([Android](../android.md#what-the-phone-does)).
  - **Let `<device>` answer my agents** is off by default.
    Change it on Devices and sync: under **Paired devices**, open **What `<device>` may do here** ([what each device may do](../dashboard.md#devices-and-sync)).
    The switch applies to the workspace named beside it.
    Live only names the devices you let act on this one, with a link there.
    It lets that peer approve commands, answer questions, send messages, prompt the sessions this device hosts and stop their turns, and stop Dispatched runs here.
    A phone or tablet running Ranyar can also approve the [changes your agents ask to make in a connector](../connectors.md#let-agents-ask-to-change-things) ([ADR 0702](../adr/0702-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md)) and the copies to another workspace they prepare.
    Remote messages name their source in the conversation and the Task copy, and remote prompts and stopped turns in the hosted session's conversation.
    Remote prompt answers name their source in the trail, for up to 24 hours for terminal sessions.
    A Dispatched stop names its source and its outcome in the trail, and its source in the stop reason and the Task's end-of-run note. [ADR 0252](../adr/0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)
  - **Controllers through a linked device.** The same switch lets a browser controller paired with that peer reach this device's sessions whose **Remote control** switch is on, in the workspaces of that controller's scope ([ADR 0535](../adr/0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md)).
    The peer checks the controller and forwards each request over the live link; this device checks the grant, the switch and the workspace again before it acts.
    Its actions name both, as "`<controller>` (remote control) via `<device>`", in the conversation, the Task copy, the prompt's record, a hosted session's prompts and stopped turns, and the stop reason.
    Turning the switch off, or revoking the controller on the peer, stops the next request.
  - **Let `<device>` start sessions here** is a switch of its own in the same list, off by default, for the workspace named beside it ([ADR 0531](../adr/0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)).
    It lets a browser controller paired with that peer, with its **start** permission and its passkey, start a new hosted session here, with remote control on, in a project this device knows a folder for or on a new idea.
    It lets that peer itself start one too: the Android app does, from its start sheet, under the app's PIN while it counts ([ADR 0622](../adr/0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md), [ADR 0542](../adr/0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md)), and its dashboard does from [Live](#start-a-session-on-a-linked-device).
    A new idea gets a folder of its own under `remote.ideas_dir` (`~/istaryo-ideas` by default, [configuration](../configuration.md#all-settings)), named by the date and a few words of the idea, and made a fresh git repository.
    On Windows that folder is in WSL, where hosted sessions run: `~` is the default WSL distribution's home.
    The session counts against `agents.hosted_max`, and its conversation and first prompt name who started it, as "`<controller>` (remote control) via `<device>`", or as the device's name for its own start.
    The answer switch does not let a device start sessions, and this one does not let it answer: either can be on without the other.
    Turning it off refuses the next start, even one already on its way: the grant for the start's workspace is read again right before anything is made. Sessions started already run on.
    The controller page opens the new session only when this device also lets that peer answer its agents; otherwise it says the session started and names that switch.
    On the device a controller paired with, its **start** permission and passkey are what is checked, with no switch.
  - **Let `<device>` control this Dispatcher** is a switch of its own, off by default ([ADR 0610](../adr/0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md)).
    That device can then read and change this one's Dispatcher: the roles, pinned clients, **Decides for you** and **Keep to this device** in that workspace, and the limits, which are this whole device's and hold in every workspace.
    You do so there in the Board's [Dispatcher strip](board.md), by choosing this device ([ADR 0681](../adr/0681-the-persons-dashboard-controls-a-paired-devices-dispatcher.md)).
    On a phone or tablet running Ranyar you do so under **Agents**, with its PIN for what turns something on ([ADR 0701](../adr/0701-ranyar-controls-a-laptops-dispatcher-and-takes-the-pin-for-what-the-laptop-says-a-change-turns-on.md)).
    Turning it off refuses the next request; roles already switched stay as they are.
  - **Let `<device>` use my connectors** is a switch of its own, off by default, which a phone or tablet running Ranyar does not have ([ADR 0685](../adr/0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md)).
    That device's agents can then read through the [connectors](../connectors.md#use-a-connector-from-another-device) of that workspace and those shared with all, such as your mail.
    This device makes each request, and the sign-ins stay on it.
    It is for reading: that device's agents cannot ask to change anything there.
    Turning it off refuses the next request.
  - **Let `<device>` turn on automode** is a third switch, off by default, for a phone or tablet running Ranyar, which needs the answer switch beside it ([ADR 0554](../adr/0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md)).
    The phone can then turn on automode here for 1, 8 or 24 hours.
    **Extend** on the phone adds 1, 8 or 24 hours to the current end, up to 24 hours from now ([ADR 0565](../adr/0565-automode-also-runs-for-a-day-and-the-phone-extends-it-without-turning-it-off.md)).
    Android asks you to confirm each time.
    This device allows its agents' permission requests in that workspace by itself, once each, even while the phone is locked.
    Questions, plans, mode switches and Cursor CLI calls still wait for you, and each answer reads "Answered from `<phone>` (automode)".
    While it is on, Live says from which phone and until when, with **Turn off**; turning either switch off ends it too.
- **On other devices** lists, from the Board, the holders whose own device has not shown them: a device that is not linked, offline, still to report, or holding a Task in a workspace the link does not share.
  Each line has the agent's name, client, device (by name when linked), Task and next step, and linked devices that are offline are named with when they were last heard.
  It shows with the active projects.
- In the simple dashboard, Live has token figures behind **Details**.
  It has **Sessions you start here** and **New session** too, with the same form and panel ([ADR 0297](../adr/0297-work-on-this-in-cursor-starts-a-hosted-session-that-claims-the-task-itself.md)).
  `istaryo rc start <client> [folder]` opens **New session** on the dashboard with the client, the folder's project and remote control filled in, and the person's Start there starts it; where the terminal holds the dashboard's secret, as in a container, the command starts it itself ([hosted sessions](hosted-cursor.md)).
  `istaryo rc take` opens **Continue in a hosted session** there on a conversation that ended in this folder's terminal ([how it continues](hosted-cursor.md#continue-a-terminal-conversation)).

## Start a session on a linked device

**New session** beside a linked device's name on Live starts a hosted session on that device, and you talk to it here ([ADR 0698](../adr/0698-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md)).

1. On the other device, open **Devices**, then **What `<this device>` may do here**, and turn on **Let `<this device>` start sessions here**.
   Until then its section says so and has no **New session**.
2. Choose the workspace, a project or a new idea, the agent and its mode.
   All of them are what the other device has.
3. Write the first message and press **Start**.
   Nothing is asked on the other device.

The session opens here once that device reports it, in a few seconds, with remote control on.
To write to it from here, that device must also let this one answer its agents; the form says so when it does not.

- A start can take up to 90 seconds.
  You can close the form meanwhile; a message then says how it ended.
- When no answer comes, the session may run there all the same, and the form says so.
  Look for it under that device first.
  **Ask again** asks about the same start and never starts a second session.
  **Start another** starts a new one.
  A device of an earlier release has only that.
- A device that is offline starts nothing: open Istaryo on it.

## Who started a session

A card and a row of History say who started the session, as its client reports it, and list the session right after that one when both show ([ADR 0661](../adr/0661-each-token-use-is-recorded-once-with-the-session-and-task-it-belongs-to.md)).

- Claude Code, Codex and OpenCode report the sub-agents a session starts.
  Such a session shows how many it started, and theirs, with the tokens they used; click it for the last eight by type.
- **Started by an unknown session** means that the client says another session started it, and not which.
  Cursor and Grok never say, which a session's panel in History tells.
  Istaryo does not guess from a folder, a time or a Task.
- The relation is only shown.
  It gives no control over a session and moves no claim.
- [`session_children.py`](../../imprint/session_children.py) answers it from `data/usage.sqlite3`, which [`usage_collect.py`](../../imprint/usage_collect.py) fills from new bytes of the transcripts once a minute, with [`usage_log.py`](../../imprint/usage_log.py) for each client's format.

## Clear, resume and compaction in Claude Code

A Claude Code window can go on in another conversation without a new process.
Its session then stays on Live as one card, under the new conversation and its transcript, and takes messages there ([ADR 0699](../adr/0699-a-claude-code-window-keeps-its-session-in-its-next-conversation.md)).

What Claude Code 2.1.358 does, seen in a terminal on Linux:

| In the window | Conversation id | What its hooks are told |
| --- | --- | --- |
| `/clear` | a new one, with a new transcript file | SessionEnd for the old id (`clear`), then SessionStart for the new one (`clear`) |
| `/branch` | a new one | SessionEnd for the old id (`resume`), then SessionStart for the new one (`fork`) |
| `/resume` | the one you choose | SessionEnd for the old id (`resume`), then SessionStart for the chosen one (`resume`) |
| `/compact` | the same | PreCompact, SessionStart (`compact`), PostCompact |
| `/fork` | the window keeps its own; the copy runs in a process of its own, with a new id | SessionStart for the copy (`fork`) |

Compaction that Claude Code starts by itself has the same hooks as `/compact`, by its documentation.
In each of the first three the process and its MCP servers go on, and the servers are not told: `CLAUDE_CODE_SESSION_ID` in their environment stays what it was as they started, while each hook gets the new id.
A server started later, as by `/mcp` and **Reconnect**, gets the current id.
So Istaryo's SessionStart hook leaves the new id for the window's own server, which takes it within about two seconds.
The two find each other by the Claude Code process, which its hooks are told in `CLAUDE_PID` since Claude Code 2.1.214.

- After `/clear` and `/branch`, and when you go back to a conversation the window was in before, the same agent goes on: its name, its claims on the Board, the messages and comments it has not heard, and the files it announced go along.
- After `/resume` of any other conversation they stay with the one the window left, which its server still looks after for a day.
  They also stay with the former conversation when another window has it open, since they may be that window's.
- **Remote control** stays as it was on that window.
  It goes off when the conversation belongs to another project, when another running session has it open, or when Istaryo cannot tell where the window came from, and the terminal says so.
  `/istaryo-rc on` turns it on again.
- Nothing is guessed from a folder or a time.
  With an older Claude Code, or where the process cannot be told for certain, nothing moves, and the card stays under the conversation the server was started with.

[`claude_window.py`](../../imprint/claude_window.py) holds the rules.

## What agents see of each other

An agent reads who runs in its own workspace, and what tokens were used there on this device, with `tasks(action="agents")` and `tasks(action="usage")` ([the Board](../tasks.md#who-works-and-what-it-used), [ADR 0680](../adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).
It cannot start, answer, message or stop another agent; a comment on the Board reaches one under the writer's own name.

## Token use

`GET /api/agents/tokens` lists this device first, then each linked device ([ADR 0569](../adr/0569-devices-keep-daily-token-use-and-share-it-over-the-live-link.md)).
The 30 dates run from oldest to today on this device.
Each device gives new input, cached input and output by date and client, and by model for its last seven dates including today.
The combined totals add counts on matching dates for today and the last seven dates.
A device in another time zone counts a reply on its own local date.
An online device on an older release sends no token numbers: it comes with `unreported`, and the Tokens tab says so rather than showing zeros.

The output rate adds the output tokens per second across workspaces and devices, measured over about a minute.
Each device includes its number of working agents and up to 15 points of `[epoch, output_per_s]`, one per minute.
A restart or a new day starts the rate at zero.
A peer offline or without a fresh report in the last 30 seconds contributes no rate or working agents.
Its last known days and report time remain available in memory while the link exists.
An older device without token reports contributes no counts.

While the dashboard server runs, [the meter](../../imprint/token_days.py) reads today's usage once a minute and reuses Live's counts when you have it open.
On first start it fills up to 30 days from the transcripts still available and on later starts it catches up within that window.
It removes counts older than 400 days.
Missing transcripts and partial first reads can leave gaps.
Clients that record no usage contribute no tokens.
Only counts for [shared workspaces](../sync.md#live-link-between-paired-devices) go to a paired device.
