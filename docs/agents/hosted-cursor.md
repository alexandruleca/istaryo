---
title: Hosted sessions
---

A hosted session is an agent that Istaryo runs and you talk to on the dashboard, without a terminal.
**New session**, above the cards on **Live**, starts one in Cursor, Grok, OpenCode, Claude Code or Codex.
`istaryo rc start <client> [folder]` opens **New session** on your dashboard with that client, the folder's project (the current folder or the one you name) and **Remote control** filled in: write the first message and press Start ([ADR 0530](../adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
The form opens on whatever page your dashboard shows, and the desktop app comes forward for it; with no dashboard open, run `istaryo ui open` within ten minutes.
Only your dashboard holds the secret that starts one ([ADR 0320](../adr/0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md)), so nothing starts until you press Start, and Ctrl+C in the terminal stops nothing.
Where the dashboard's secret is set in the terminal's environment, as in a container, the command starts the session itself with the first message from its input.
Only you start one: no agent tool can.

## Start one

1. Choose a project this device knows a folder for: one you mapped, or one where an agent session last worked.
2. Choose the agent. The form shows those installed where the project lives; with only one, it names it.
   One that cannot run there is switched off, with the reason.
3. Optionally choose a model from the agent's own list, else it uses your default, and a mode: **Agent**, **Plan** or **Ask** (OpenCode, Claude Code and Codex have no Ask).
4. Optionally turn on **Remote control** to let your browser controllers drive the session.
   It is on when `istaryo rc start` filled the form in; left off, `remote.sessions` decides. **Work on this** has no such switch.
5. Type the first message and choose **Start**. The panel opens at once.

A browser controller with the **start** permission starts one too, from **New session** on its page ([Live](live.md), [ADR 0531](../adr/0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)).
It starts on the device it paired with, or on a linked device that grants **Let `<device>` start sessions here**, in a project or on a new idea, which gets a fresh git repository under `remote.ideas_dir`.
Remote control is on for it, and a passkey confirms each start.
The Android app starts one on a paired device that grants that switch, from its own start sheet, after Android's fingerprint or screen-lock confirmation instead of a passkey ([Android](../android.md#what-the-phone-does), [ADR 0542](../adr/0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md)).
Your own dashboard starts one on a linked device that grants it too, from that device's section on [Live](live.md#start-a-session-on-a-linked-device) ([ADR 0698](../adr/0698-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md)).

When you start a project from Ranyar, the agent works on the device you chose, in the folder mapped to that project or, without a mapping, the most recent session folder outside linked Git worktrees.
For a Git project, this uses the main checkout and leaves its current branch in place.
**New session** skips linked worktrees wherever they live, even in `~/code` or `/tmp`.
If a mapping points to a linked worktree, map the project to its main checkout with `istaryo workspace map <project> <dir>`.
While a WSL distribution is stopped, the list shows only its mapped projects and checks their folders at launch.
**New idea** starts in a fresh repository under `~/istaryo-ideas` by default.

The session works in the project's folder, inside its WSL distribution on Windows and natively on Linux; Cursor also on macOS, where Claude Code and Codex are unchecked.
A project with its folder on Windows itself is listed but cannot be chosen.
A session runs only here: a terminal cannot continue it.
The other way works for Claude Code and Codex: a conversation you had in a terminal can go on here ([below](#continue-a-terminal-conversation)).
At most `agents.hosted_max` (4 by default) run at once on this device; the form says when that many run.

On the [Board](board.md), **Work on this** offers the clients found for the Task's project ([ADR 0485](../adr/0485-hosted-task-sessions-use-linked-worktrees.md)).
Cursor works in the project folder.
Grok and OpenCode need a Git repository and access to Istaryo's Board tools.
Each works in its own linked checkout on the Task branch, which must be free when a new session starts.
At the end, Istaryo removes a clean checkout when the session made no commits or the remote Task branch contains its work.
If the checkout has local files, is locked or its publication cannot be verified, the session reports where to find it.
Reopening the session returns to that checkout or recreates it on the branch.

## What confines it

The form and the panel say what confines a session.
Claude Code and Codex run as they do in your terminal ([below](#claude-code-and-codex)).

| | Cursor | Grok and OpenCode |
| --- | --- | --- |
| Sandbox | Cursor's own helper, where it runs; else none, and the panel says why | Istaryo's, always: where it does not hold, the session does not start |
| Writes | the project, temporary folders, Cursor's sign-in folder and what Cursor keeps of its sessions; your Cursor settings are read-only | the project and a folder of the session's own |
| Commits | yes | only in a linked worktree on a branch with a slash in its name, such as `fix/rounding`: a main checkout's git folder is read-only, and a branch without a slash lies beside `main` |
| Your key files and sign-ins | can be read | hidden, except what the agent itself signs in with; API keys in environment variables can be read |
| Other files, network | can be read; open | can be read; open |
| Istaryo's tools | no, except in a session on a Task, which runs without a sandbox | yes |
| Your other MCP servers | yes, inside the sandbox | no |
| Your hooks and plugins | yes, inside the sandbox | Grok: no; OpenCode: its plugins, inside the sandbox |

### Cursor

Cursor ignores its own sandbox in this mode, so Istaryo starts the whole session inside Cursor's sandbox helper, `cursorsandbox`, beside Cursor's binary ([ADR 0322](../adr/0322-a-hosted-cursor-session-runs-inside-cursors-own-sandbox-helper.md)).
In `~/.cursor` the session writes only `acp-sessions/`, `projects/` and `credential-locks/`, which Cursor needs while it runs.
Everything else there stays read-only, such as your allowlist, `mcp.json`, `hooks.json` and `rules/`, also when a file is replaced while the session runs or did not exist when it started ([ADR 0703](../adr/0703-a-hosted-cursor-session-cannot-write-cursors-settings-and-istaryo-saves-allow-always.md)).
Cursor saves its own settings in a folder of the session's, `~/.imprint/tmp/<session id>`, which goes when the session ends.
On native Linux with `XDG_CONFIG_HOME` set, Cursor keeps your allowlist in its sign-in folder, which it must be able to write: the session could change it there, and its notice says so.
Windows programs do not start from WSL, and even a command you allow fails to write anywhere else.
Each start checks the sandbox first.
Where it cannot confine (no helper, no Landlock, a test command that did not run, as with Cursor CLI 2026.12.15 in WSL, or a test write that got through), the session runs without it.
A session from **Work on this in Cursor** also runs without it, because it needs Istaryo's tools to claim its Task.
Istaryo never passes `--force`.
A command, an edit, a read outside the project, a web request or an MCP tool outside your Cursor allowlist asks first.

### Grok and OpenCode

Both run inside [Istaryo's sandbox](../adr/0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md), as their Dispatched sessions do, with copies of your settings in a folder of the session's own ([ADR 0477](../adr/0477-hosted-grok-and-opencode-run-in-istaryos-sandbox-and-keep-only-the-conversation.md)).
Preparing that takes some seconds, so **Start** takes longer than for Cursor.

- **Grok** works with the permission mode you set in its `config.toml`: it asks you (`default`), or its reviewer decides and asks you when unsure (`auto`, also where you set it to approve everything).
  It uses your sign-in without changing it.
  When that sign-in is about to end, the session is closed and says so: open Grok once, send a message, and reopen the session.
- **OpenCode** asks what your own permission rules have it ask.
  It uses the `model` in your `opencode.json`; without one, the form has you choose.
  Its own question tool is switched off, because OpenCode cannot show it here, so it asks in its reply instead.
  A session whose model uses a sign-in through a browser is closed shortly before that sign-in ends, as Grok's is; an API key has no such end.

Both have Istaryo's tools where Istaryo is connected to them (in WSL, `istaryo wsl setup --target grok` or `opencode`), and OpenCode asks before each one unless your rules allow it.

### Claude Code and Codex

Istaryo runs each through its adapter for the Agent Client Protocol, `claude-agent-acp` and `codex-acp` from npm at pinned versions, on your own `claude` or `codex` and its sign-in, a subscription included ([ADR 0530](../adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
They need Node.js 22 or later where the project lives; the form says when it is missing.
Istaryo tries every Node it finds there and runs the first that is 22 or later: the one on the login shell's PATH, then nvm's default alias, then Homebrew's folders on a Mac and the folders installers use under your home, nvm's newest install first.
An older one met first, such as a system Node or nvm's oldest install where the Mac app's short PATH has none, no longer stops it.
In WSL one call lists them with their versions.
The first start fetches the adapter through `npx`, which takes some seconds.

- **Claude Code** runs without a sandbox, as in your terminal, with your settings, hooks, MCP servers and permission rules, and the panel says so.
  Istaryo sets its **Default** mode, which asks before what your rules do not allow, or **Plan**.
- **Codex** runs in its own `workspace-write` sandbox: it writes in the project and asks before what needs more, such as the network.
  **Plan** is its plan collaboration mode.
- Neither runs in a mode that acts without asking you: Claude Code's `bypassPermissions`, `acceptEdits` and `auto`, and Codex's Auto review and full access.
  Istaryo never sets one, leaves out the choices that leave a plan for one, and ends a session that switches to one by itself.
  For the same reason Claude Code's **Yes, allow all edits during this session** is not offered when it writes a file (Write, Edit or NotebookEdit): it switches Claude Code to `acceptEdits`.
  Allow once still answers the edit, and the "always" of a command or another tool stays.
- Istaryo's own hooks step aside in both, so a request waits only once, here.

## Its requests and questions

They wait where Claude Code's prompts do ([ADR 0281](../adr/0281-a-hosted-sessions-requests-and-questions-wait-in-the-prompt-store-with-cursors-own-choices.md)): on its Live card, in its panel, and in **Needs you** as, for example, "Cursor (hosted) in `<project>`".
They count toward the floating button's and the tray's number, and the first answer from any of them counts.

- A request offers **Allow once** and **Reject** when the agent offers those choices.
- **Always allow** differs by agent.
  - In Cursor it reads **Always allow `<entry>` (adds it to Cursor's allowlist for every session)**, such as `Shell(npm)` or `Write(<path>)`.
    The entry goes into your `~/.cursor/cli-config.json`, so later sessions stop asking for it, those in your terminal too.
    A session in Cursor's sandbox cannot write that file, so Istaryo adds the entry you were shown, and changes nothing else in it.
    If it cannot, for example because the file is not valid JSON, the entry holds for this session and the conversation says why it was not saved.
    Without the sandbox, Cursor saves the entry itself.
    Where a request names no entry (an empty shell allowlist, an MCP tool), or one that would allow more than you see (a `*` in a path, a shell such as `bash`), the dashboard says that it is unavailable, and **Allow once** still works.
  - In Grok and OpenCode it is named as the agent words it, and it ends with the session.
  - In Claude Code and Codex it is named as the agent words it too, such as **Yes, allow all edits during this session** or **Yes, and don't ask again for commands that start with …**.
- A question shows its options like Claude Code's, single or multiple choice, without a typed answer, and with **Skip**, which leaves it unanswered.
  Hosted Claude Code and Codex ask theirs the same way; Codex adds **None of the above**, and a form that needs a typed answer is refused, and the agent is told why.
- A plan Grok finished is shown in the conversation and asks what to do: **Start building**, **Change it** or **Drop it**.
- A request waits as long as its turn: stopping the turn or the session answers it as cancelled.
  In Codex, **No** also ends the turn, as it does in Codex's terminal.

## The panel

It reads Istaryo's own record of the conversation: your messages, the replies streaming in, each tool call as one line that opens to its input and result, your answers to its requests and the end of each turn.
Thinking is left out and everything is redacted.
It reads what changed every second while the agent works.

A message you send while a turn runs waits below the conversation and goes when the turn ends; **Stop and send now** cancels the turn and sends it at once.
You can keep typing and attaching while a send is pending, and your edits stay in the message box when the send finishes.
**Stop session** ends the agent and everything it started.

### Images and files

A message takes up to six files, with or without a text: images up to 2 MB, text files up to 256 KB and documents such as PDF or DOCX up to 10 MB, under 16 MB together ([ADR 0596](../adr/0596-a-hosted-session-takes-images-and-files-with-a-message.md)).
The panel's message box attaches them as [Chat's](../dashboard.md#chat) does: its paperclip, a pasted picture and files dropped on the conversation wait as chips above the text, a picture made at most 1568 px on its long side first.
**Send** and **Stop and send now** carry them, and either goes with files alone.
While the session starts, or when its client takes no pictures, the box refuses a picture as you attach it, with the reason.
A failed send leaves the text and the files in the box; a sent one empties it of what it sent, and keeps what you added meanwhile.

- The agent gets the text of files and documents in its prompt, with secrets replaced ([redaction](../redaction.md#text-sent-to-models)).
- It gets images as they are, when its client says it takes them; Claude Code, Codex, Grok, OpenCode and Cursor CLI do.
  Whether the model you chose reads them is up to that model: when it does not, the conversation shows what the agent said.
- When one file is refused, nothing of the message is sent.
- Files wait with their message while a turn runs.
  The waiting message and, once it went, the conversation show its pictures as thumbnails that open full size and its other files as downloads.
- Istaryo keeps the originals for 30 days after the session ended.
  Files of a message that was never sent go when the session ends, or at the next start when the dashboard server ended first.
- A paired device that may answer your agents can send them too from its conversation panel, once both run a release that has this; there they show by name, kind and size.

The first message of a session, **Work on this**, a continued terminal conversation and browser controllers take no files.

## While it runs, and after

While it runs it is a **Live card**, such as Cursor (hosted): project, Board name and held Task when it named itself, and Working / Waiting for you / Idle from the stream.
Its Istaryo MCP process is not shown as a separate terminal card.
The session belongs to the dashboard server: closing or reloading the page leaves it running; stopping the server ends it.
After two hours with no turn it is closed ([ADR 0283](../adr/0283-hosted-cursor-sessions-show-on-live-and-history-close-when-idle-and-reopen.md)).

When it ends it appears on **History**.
**Open conversation** reads the panel from Istaryo's record, and **Reopen** starts a new process that continues the conversation.
It is learned into memory as `conversation/<first 8 of its id>`.

When a Grok or OpenCode session ends, Istaryo empties its folder and keeps only what reopening needs, for 30 days; after that the conversation can still be read, but not reopened.
A reopened session asks again for what you had always allowed in it.

### Continue a terminal conversation

**Continue in a hosted session**, on the History row of a Claude Code or Codex conversation you had in a terminal, opens it again as a hosted session in the folder it ran in, so it knows what was said there, and sends the message you write ([ADR 0530](../adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
- The terminal session must have ended, and Istaryo must have found its transcript.
- It is not offered for a session that ran in a worktree Istaryo keeps for its agents, which may be gone or in use.
- The panel starts from there: the earlier turns stay in History under the terminal session.
- Resuming the same conversation in a terminal while it runs here would split it.
- Codex holds a conversation for about a minute after its terminal closes.
  The panel says so, and your message goes once Codex lets go.
- A Codex conversation goes on in Codex's own sandbox and asks before it leaves it, whatever you had allowed in the terminal.

`istaryo rc take` asks for the same from the terminal ([ADR 0697](../adr/0697-istaryo-rc-take-leaves-an-ended-terminal-conversation-for-the-person-to-continue.md)).
It opens **Continue in a hosted session** on your dashboard, whichever page that shows, with **Remote control** on; nothing goes on until you write the next message there and press Continue.
Without an argument it takes the conversation that ended last in the current folder.
`istaryo rc take <session>` takes the one with that id from any folder: Istaryo's id of the agent session, or the id Claude Code or Codex gives the conversation.
In a container, whose terminal holds the dashboard's secret, it opens the dialog all the same: unlike `istaryo rc start`, it never carries on by itself.

## On a paired device

A paired device sees the running session and its pending requests and questions under this device's name on **Live**, when the pair shares the session's workspace.
**Conversation** reads Istaryo's record on the host over the live link ([ADR 0251](../adr/0251-paired-devices-show-each-others-agents-over-a-live-link.md)).
The host's **Let `<device>` answer my agents** switch enables the peer's answer controls for that workspace.
With the switch off, the peer can still read the requests and choices.
The first accepted answer counts, whether it comes from the host or a paired device, and a remote answer names the device in the conversation ([ADR 0252](../adr/0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)).
With the switch on, the peer's message box also sends the session a prompt, which is your next turn: it starts one at once when the session is idle and waits for the turn that runs, as a message typed here does.
Its **Stop** stops the running turn as **Stop and send now** does, answering the requests it waits on as cancelled, and leaves the session open.
A message sent from Ranyar under its PIN says so in its first line instead, where this device takes that phone's messages as your own words ([ADR 0629](../adr/0629-a-message-confirmed-with-ranyars-pin-reaches-claude-code-as-the-persons-own-words.md)).
The conversation names the device on its prompts and on a turn it stopped ([ADR 0530](../adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
A controller does the same from the controller page with its `write` and `stop` permissions, for a session whose **Remote control** switch is on ([sync](../sync.md#remote-control-channel)).

## How it works

[`hosted_api.py`](../../imprint/hosted_api.py) serves `/api/agents/hosted` for the [ACP client](../../imprint/hosted/__init__.py).
What differs between agents is in [`clients.py`](../../imprint/hosted/clients.py) (Cursor), [`inside.py`](../../imprint/hosted/inside.py) (Grok and OpenCode) and [`adapters.py`](../../imprint/hosted/adapters.py) (Claude Code and Codex).
The hosted process receives `IMPRINT_WORKSPACE` and `IMPRINT_HOSTED_SESSION`.
[`attachments.py`](../../imprint/hosted/attachments.py) checks and keeps the files sent with a message, in `data/hosted/<id>.files`.
[`from_task.py`](../../imprint/hosted/from_task.py) starts the session from a Board Task.
The conversation panel checks the version of its redacted `data/hosted/<id>.jsonl` record every second during a turn.
**Stop and send now** uses `session/cancel`, and **Reopen** and **Continue in a hosted session** use `session/load` in a new process.
Claude Code and Codex ask their questions as `elicitation/create` forms, which Istaryo offers in `initialize`.
The server stores `session/request_permission` and each agent's own questions in the shared prompt store with a `hosted` marker and no expiry.
When a request ends, its record is deleted; if Windows refuses because a listing holds the file open, the server leaves it out of the prompts it lists and deletes it on a later listing.
The next dashboard server start ends processes left by a crash, and puts their folders away.
