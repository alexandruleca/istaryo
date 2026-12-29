---
title: Workspaces & Projects
description: Istaryo workspaces isolate memory collections, SQLite graphs, and config per-context. How projects are detected from manifest files and how to switch between them.
---
## Project Detection

When you run `istaryo ingest ~/code`, it recursively finds real project roots by looking for manifest files — not just top-level directories:

```mermaid
graph LR
    DIR[~/code/myorg] --> SCAN[Recursive scan]
    SCAN --> PJ1[frontend<br/><small>package.json → my-web-app</small>]
    SCAN --> PJ2[backend<br/><small>go.mod → api-server</small>]
    SCAN --> PJ3[services/auth<br/><small>package.json → auth-service</small>]
    SCAN --> PJ4[ml-pipeline<br/><small>requirements.txt → ml-pipeline</small>]
    SCAN --> PJ5[platform<br/><small>composer.json → platform-core</small>]
    SCAN --> MORE[... more projects]

    style PJ1 fill:#1a1a3a,stroke:#60a5fa,color:#fff
    style PJ2 fill:#1a1a3a,stroke:#60a5fa,color:#fff
    style PJ3 fill:#1a1a3a,stroke:#60a5fa,color:#fff
    style PJ4 fill:#1a1a3a,stroke:#4ecdc4,color:#fff
    style PJ5 fill:#1a1a3a,stroke:#ff8c42,color:#fff
```

| Manifest | Type | Name extracted from |
|---|---|---|
| `package.json` | Node.js | `name` field |
| `go.mod` | Go | `module` path |
| `pyproject.toml` / `setup.py` | Python | `name` field or dir name |
| `requirements.txt` | Python | directory name |
| `composer.json` | PHP | `name` field |
| `Cargo.toml` | Rust | `name` field |
| `pom.xml` / `build.gradle` | Java | directory name |
| `Gemfile` | Ruby | directory name |

Projects are identified by **canonical name** from the manifest, not the file path. The same project at different paths on different machines gets the same identity — this makes sync work across machines.

Files outside any manifest go into a fallback project named after the ingested folder: ingesting `~/Desktop` creates a project `Desktop`.

## Associate one source with several projects

On **Projects → Project associations…**, or from a source's menu on Projects or Sources, inspect suggested project links
and the source passages supporting them. Accept a link to make the conversation
or file appear in that project's sources and retrieval results. Reject a
suggestion to keep it out. Select any source to add an existing or new project
manually, or remove an accepted link. Manual decisions survive re-ingestion.
The source's primary project, IDs, vectors and provenance stay unchanged.
Linked sources are readable in the related project; move them from their primary
project. Project counts can overlap, while the total memory count remains unique.

Name and registered-path suggestions run automatically after a full snapshot is
published. **Analyze existing sources** queues a retroactive pass, useful after
adding a project. Optionally enable **Use installed local helper** for ambiguous
passages. It runs locally, without tools or model downloads, and requires the
tagging helper to be installed. Follow the job in Queue, then refresh suggestions.
The same command is available on Commands, or with the installed Python runtime:
`python -m imprint.project_associations [--model]`.

Project analysis continues after a local-helper timeout on one source, logging
the incomplete analysis and saving identifier matches. Rerun to retry that
source’s model analysis. Commands started from the dashboard continue in Queue
when you navigate away; use Cancel to stop them.

These are whole-source links. Supporting passages explain the link; they do not
partition its membership. Topics stay independent shared themes. A model result
always needs review. Settings can opt into automatic exact registered-path
matches. Associations are local to a device and workspace, are not synced, and
never decide workspace ownership. Existing sources without snapshots must be
refreshed or learned before analysis. See [ADR 0099](adr/0099-sources-can-belong-to-several-projects.md).

### Conversations without a directory

In **Settings → Project associations → Unassigned workspace**, choose an explicit
inbox workspace to include directory-free client conversations on the next
learning run. The default is **Off**. This covers unresolved Cursor folders and
other known client transcripts with no cwd evidence. New imports enter the
`unassigned` primary project. Existing identity is preserved on refresh.
Conflicting or relative cwd evidence is still rejected. This setting does not
approve filesystem roots, run ingestion, move prior imports or follow the active
workspace. Changing the inbox changes future imports; it does not erase sources
already imported into the previous workspace. See [ADR 0100](adr/0100-explicit-workspace-inbox-for-unassigned-conversations.md).

### Conversations from Dispatcher worktrees

A conversation recorded under `~/.imprint/worktrees/<project>/<task>` uses the Dispatcher project's name, including in review and landing worktrees or after the worktree has been removed.
Istaryo maps the folder name back to a known Board project or an approved local project mapping.
It uses the folder name when neither source identifies the project and leaves ambiguous names unassigned.
The Stop hook uses the same working-directory rule when it extracts memories from a session.

To fix previously indexed worktree conversations in the active workspace, preview the project moves and apply them once the listed sources look right.

```bash
istaryo learn --repair-worktrees
istaryo learn --repair-worktrees --apply
```

The preview checks available transcripts in the configured coding-client stores and shows the source keys and their current and destination projects.
It can find conversations stored with an empty project.
It leaves ordinary checkouts, unreadable transcripts and conflicting source keys alone.
Preview and apply run in the foreground. If another operation holds the queue lock, the command reports the holder and exits.
A conversation needs an available transcript with a recorded working directory to be repaired.
Apply uses the [source-specific placement rules](adr/0134-placement-rules-and-organize-proposals-sync.md) and can be run again after an interrupted move.

## Move memories between projects

A catch-all project such as `Desktop` can be sorted afterwards. On the dashboard's **Projects** page, pick a project, select sources on its **Sources** tab and choose **Move N to…**; **Sources** does the same for sources of one project. Use **Move or merge…** to move the whole project; moving into an existing project merges into it. Either way you review what moves before confirming. From the CLI:

```bash
istaryo move Desktop branding --source "Desktop/Naming Questionnaire.pdf"           # preview
istaryo move Desktop branding --source "Desktop/Naming Questionnaire.pdf" --apply
istaryo move imprint-memory-layer imprint --apply                                   # merge a whole project
```

The project a memory's writer named (ingestion from the folder, learning from the conversation's directory, an agent from its argument) is its *origin project*. A move records a rule in this workspace's policy: the origin project, or one of its sources, goes to the target. Every write applies these rules, so refresh, learning and sync keep moved memories where you put them. Merging a whole project also sends memories saved later under its old name to the target.

- Source keys do not change. A moved file keeps `Desktop/<file>`, which records where it was indexed. Graph facts, purge and `file_chunks` keep working. The file stays where it is, so refresh the folder it lives in to pick up edits.
- Vectors are reused, but logical IDs change, because they include the project.
- Rules belong to this device's workspace, like roots and exclusions, and are not synced. A paired device keeps its own layout. Copies it sends back are placed by your rules, so they do not undo the move. Make the same move there for the same layout.
- To undo, move the sources back. For a merge, move back the sources whose keys start with the old project's name.

Moves preview by default, share the ingestion lock, and apply only to the workspace that was previewed. See [ADR 0036](adr/0036-move-memories-between-projects.md).

## Workspaces

Workspaces provide separate memory environments. Each workspace gets its own Qdrant collection, SQLite knowledge graph, [Board](tasks.md) of Tasks, and change log (`wal.jsonl`, which records writes and is never replayed) on the same Qdrant server.
Workspaces separate storage, not access: an agent connected to Istaryo can name any workspace on a call, so they keep projects apart rather than keeping secrets from agents.
[Lock them](#keep-a-session-in-its-workspace) to refuse such calls.

```mermaid
graph LR
    subgraph "Qdrant Server (shared)"
        C1[(memories<br/><small>default workspace</small>)]
        C2[(memories_research<br/><small>research workspace</small>)]
        C3[(memories_staging<br/><small>staging workspace</small>)]
    end

    subgraph "SQLite (per workspace)"
        S1[(imprint_graph.sqlite3 + tasks.sqlite3<br/><small>default</small>)]
        S2[(imprint_graph_research.sqlite3)]
        S3[(imprint_graph_staging.sqlite3)]
    end

    MCP[MCP Server] -->|active workspace| C1
    MCP --> S1

    style C1 fill:#1a1a3a,stroke:#60a5fa,color:#fff
    style C2 fill:#1a1a3a,stroke:#60a5fa,color:#fff,stroke-dasharray: 5 5
    style C3 fill:#1a1a3a,stroke:#60a5fa,color:#fff,stroke-dasharray: 5 5
    style S1 fill:#1a1a3a,stroke:#4ecdc4,color:#fff
    style S2 fill:#1a1a3a,stroke:#4ecdc4,color:#fff,stroke-dasharray: 5 5
    style S3 fill:#1a1a3a,stroke:#4ecdc4,color:#fff,stroke-dasharray: 5 5
```

**Default workspace** (`default`) uses the same file and collection names as before — zero migration. Existing data is automatically in the default workspace.

```bash
# List workspaces
istaryo workspace
#   default (active)

# Create and switch to a new workspace
istaryo workspace switch research
#   [+] created and switched to workspace: research

# Ingest into the active workspace — data goes to `memories_research` collection
istaryo ingest ~/code/research-project

# Switch back
istaryo workspace switch default

# Delete a workspace with its chats (must not be active); --force skips the question
istaryo workspace delete research

# Make the project in this directory use a workspace (see "Workspace per project")
istaryo workspace use research
```

`istaryo workspace <name>` is short for `switch`, for a workspace that already exists. Any other word changes nothing and lists the commands, so a typo never creates a workspace.

In the dashboard, the workspace menu at the top right of every page shows the active workspace, switches to another one (the dashboard reloads) and creates one. **Manage workspaces** in that menu lists every workspace with its roots and lets you create, switch, edit roots, wipe, copy/move memories and delete. [Deleting](#deleting-a-workspace) requires typing the workspace name and is unavailable for `default` and for the active workspace.

**Naming rules:** lowercase alphanumeric + hyphens, max 40 characters, must start with letter or digit.

**Data per workspace:**

| Workspace | Collection | SQLite | Board | Change log |
|---|---|---|---|---|
| `default` | `memories` | `imprint_graph.sqlite3` | `tasks.sqlite3` | `wal.jsonl` |
| `research` | `memories_research` | `imprint_graph_research.sqlite3` | `tasks_research.sqlite3` | `wal_research.jsonl` |

`workspace switch` and the dashboard menu set the *active* workspace, stored in `data/workspace.json`.
Agent sessions and directory commands follow the project they run in instead, when the project has one; see [Workspace per project](#workspace-per-project).
Except on [shared Cursor hosts](#shared-cursor-hosts), each MCP process pins its workspace at startup, so another window's `workspace switch` cannot redirect it.
CLI ingestion captures its workspace before waiting/queueing.

## Deleting a workspace

`istaryo workspace delete <name>`, and **Delete** under **Manage workspaces**, remove a workspace for good, so that a later one with the same name starts empty ([ADR 0704](adr/0704-deleting-a-workspace-deletes-its-chats-and-a-wipe-keeps-them.md)).
Both say first what goes, with the number of chats and of sessions on the Agents page, and ask for the workspace's name.
Without a terminal to ask on, the command deletes nothing unless you add `--force`.

**These go:**

- its memories, facts, source snapshots, Board, Notes and Artifacts, its change log and the list of chat exports it learned;
- its chats, those of Echo included, with the files attached to them;
- its sessions on the Agents page with the files sent to them, their rows in History, and the messages you sent to its agents;
- its [connectors](connectors.md#one-workspace-or-all-of-them), which are signed out, except those shared with all workspaces;
- its approved folders, exclusions, project links and Organize's proposals, the browsers that save pages into it, and what you set for the [Dispatcher](dispatcher/roles.md) in it. A browser paired for remote control no longer reaches it.

**These stay**, because they belong to the device and not to one workspace: recordings, reminders, core memories, skills, your answers to agents, and the history of terminal agents, jobs and token use.

**Paired devices** keep their own copy of the workspace, and their own chats, which never sync.
The delete only [ends its sync](sync.md#automatic-sync-between-paired-devices): here at once, and on the other device when both next connect.
Pair a new workspace of that name with theirs and it receives their copy.

**While an agent session of the Agents page runs in the workspace**, it cannot be deleted: stop the session first.
A chat reply still being written is not saved.

**When something cannot be deleted**, such as a file another program has open, the command fails and says why, and the workspace stays in the list.
Solve that and run it again: it goes on with what is left.
On Windows, Istaryo itself keeps a workspace's databases open.
Such a database is emptied at once, and its file goes when the dashboard next starts.

A workspace deleted with an earlier release left its chats behind, and so does `istaryo wipe --all`.
To remove them, create a workspace of that name, look at its chats, and delete it.

## Wiping

```bash
istaryo wipe                       # wipe the active workspace
istaryo wipe --workspace research  # wipe a specific workspace
istaryo wipe --all                 # wipe the memories of every workspace
```

A wipe keeps every chat with the files attached to it; only [deleting the workspace](#deleting-a-workspace) removes those.
Each command lists what it deletes and asks you to type `wipe`; `--force` skips the question.
What is deleted comes back only from a bundle of `istaryo sync export` or from a paired device, as far as they hold it.
A paired device keeps its copy and sends it here again at the next sync, so [end that sync](sync.md#automatic-sync-between-paired-devices) first if you want the memories gone for good.

**One workspace** loses its memories, facts, source snapshots, Board, journal of stored notes, Notes and Artifacts, its change log, its project links, Organize's proposals and its lists of memories to copy elsewhere, and the list of chat exports it learned, so those exports can be learned again.
Qdrant keeps running, and the workspace stays, with its chats, its sessions on the Agents page, its connectors, its pairings and its approved folders.

**`--all`** stops Qdrant, deletes the following from the data folder and starts Qdrant again:

| What | In `data/` |
|---|---|
| The memories of every workspace | `qdrant_storage`, `qdrant_snapshots`, with `qdrant.pid` and `qdrant.started` |
| Facts, Boards, journals of stored notes and change logs | `imprint_graph*.sqlite3`, `tasks*.sqlite3`, `notes*.sqlite3`, `wal*.jsonl` |
| Your Notes | `person_notes*.sqlite3` |
| Artifacts and their files | `artifacts*.sqlite3`, `artifacts` |
| Source snapshots, and documents found to have no text | `source-snapshots.sqlite3`, `extraction-results.sqlite3` |
| Conversations read from Grok and OpenCode, and the list of chat exports already learned | `grok_sessions`, `opencode_sessions`, `desktop_exports_*.json` |
| Memories of a sync that did not finish | `sync-buffer.jsonl`, `sync-*.jsonl.tmp` |
| Project links, what Organize proposed and read, and lists of memories to copy to another workspace | `project-associations.sqlite3`, `organize.sqlite3`, `workspace-copies.sqlite3` |
| Your answers to agents' prompts and questions | `person-decisions.sqlite3` |
| Changes agents asked to make in a connector | `connector-changes.sqlite3` |
| The list of workspaces, with the connectors, pairings, approved folders, exclusions and settings of every workspace but `default` | `workspace.json` |
| Marks of running sessions | `.sessions` |

`default` is the only workspace on the list afterwards.
The chats of the others are still in the data folder, and a workspace made later with the same name shows them again.

These stay:

| What | In `data/` | Why |
|---|---|---|
| Chats, and the sessions and files of the Agents page | `chat*.sqlite3`, `chat*.attachments`, `hosted`, `message-files` | Your conversations, not memories, though they can quote one. Delete a chat on the Chat page, or all of a workspace's by [deleting the workspace](#deleting-a-workspace) |
| Recordings and their transcripts | `recordings` | The audio cannot be made again |
| Core memories and guidelines | `core-memories.sqlite3` | They describe you and belong to no workspace, though one recorded from an answer to an agent quotes it. Retire them on the Core memories page |
| Skills, personas and reminders | `registry.sqlite3`, `schedule.sqlite3` | You wrote them, and they belong to no workspace |
| Bundles from `istaryo sync export` | `exports` | They are your backup |
| The connectors of `default`, and those shared with all workspaces | `connectors.json`, `connector-secrets.json`, `connector-calls.json` | You signed in to them; remove them under Connectors |
| Settings, model connections, paired devices and browsers, your name on Public links, and the pairings, approved folders and purged sources of `default` | `config.json`, `connections.json`, `sync-pairs.sqlite3`, `browser-pairings.sqlite3`, `remote_controllers.sqlite3`, `link-name.sqlite3`, `workspace-policy.sqlite3` | They hold no memory. A purged source stays out when its folder is indexed again |
| Which memories of `default` you deleted, by key | `sync-deletions.sqlite3` | A paired device would otherwise send them again |
| What agents, the Dispatcher and jobs did, their messages and token use | `agent_activity.sqlite3`, `usage.sqlite3`, `dispatch.sqlite3`, `dispatch`, `queue.sqlite3`, `queue_logs`, `prompts` | The history of this device. Shortened calls and job logs in it can quote a memory |

Keys, logs, downloaded models and programs stay too.
To remove everything, uninstall Istaryo without `--keep-data` ([ADR 0683](adr/0683-wiping-all-workspaces-removes-memories-and-answers-and-names-what-stays.md), [ADR 0704](adr/0704-deleting-a-workspace-deletes-its-chats-and-a-wipe-keeps-them.md)).

## Workspace per project

A project chooses its workspace with a file in the project, `.imprint/workspace.json`:

```json
{"workspace": "client-acme"}
```

Your device decides whether to honour it: the file counts only when the directory that holds it is inside an [approved root](#approved-roots-and-sharing) of the workspace it names. A cloned repository can therefore propose a workspace but never move your sessions into one, such as a client's, on its own. Istaryo writes the file and leaves git alone; committing it, or ignoring it, is your choice.

### Assign a project

```bash
cd ~/code/acme-web
istaryo workspace use client-acme     # create if new, approve the project folder, write the file
istaryo workspace use                 # on a terminal: pick from a list or name a new workspace
istaryo workspace use client-acme --allow-overlap   # when another workspace's roots cover the folder
```

The file goes in the project folder: the nearest folder, from the current directory up, that holds a `.imprint/workspace.json` or is a git repository's root, else the current directory. A `.git` directory without `HEAD`, which git itself passes over, makes no repository root ([ADR 0263](adr/0263-a-git-entry-git-passes-over-makes-no-repository.md)). A home directory or a filesystem root is refused, since a file there would assign everything beneath it. `istaryo workspace use` changes neither the active workspace nor any running session; sessions started in the project afterwards use it. When `.imprint` or the file in it is a link, as a cloned repository can bring one, Istaryo writes nothing and names the link: check where it leads, remove it and repeat.

Agents ask through the `use_workspace` MCP tool. When a session starts in a project no workspace is assigned to, or whose file names a workspace this device has not approved, the session-start hook (Claude Code, Codex, GitHub Copilot) and the first Istaryo tool result tell the agent to ask you once: pick an existing workspace, confirm the proposed one or name a new one. The agent then calls `use_workspace` with your answer.

When a root of that workspace already contains the project folder, this device approved it before, so `use_workspace` writes the file and switches the running session without a restart.
Otherwise approving the folder is yours, not the agent's ([ADR 0386](adr/0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md)).
The tool creates the workspace if it is new, adds no root and writes no file, and puts a request on the dashboard's **Needs you** list (Home, the Board and the Agents page's Needs-you tab), then tells the agent so.
**Approve** there does what `istaryo workspace use` does in the folder; it reads **Approve and share** when other workspaces' roots cover the folder, and approving confirms that sharing.
**Decline**, or dismissing the entry, forgets the request and changes nothing.
Running `istaryo workspace use <name>` in the folder approves it too and clears the request.
Once you approve, the agent calls `use_workspace` again to switch its session; meanwhile it passes `workspace` on calls meant for that workspace.
Until then the session keeps its default, so nothing breaks.
Requests stay on this device, in `data/workspace-policy.sqlite3`, and are never synced.
Approve refuses when the folder's path now leads somewhere else than when the agent asked, for example after a link took its name.
The terminal is your path: `istaryo workspace use`, `istaryo workspace roots add` and `istaryo ingest` approve at once, and an agent that can run shell commands can run them too, as it can any other command.

### Which workspace a directory uses

Outside [shared Cursor hosts](#shared-cursor-hosts), the order is:

1. A tool call's explicit `workspace` argument (that call only).
2. `IMPRINT_WORKSPACE` in the environment, for example in a client's MCP server entry.
3. The nearest `.imprint/workspace.json` above the directory, when this device approved it. The search stops below your home directory and below the filesystem root; an unreadable or invalid file is ignored with a visible note.
4. The workspace whose approved root containing the directory is the most specific. When roots of several workspaces tie, nothing is assigned and agents ask.
5. The default: the active workspace for CLI commands; for agent sessions the `workspace.unassigned` setting, which follows the active workspace unless you set it, or [none at all](#use-istaryo-only-where-you-say).

`istaryo ingest` and `istaryo refresh` resolve the directory they index and print the result, for example `Workspace: client-acme (project file …/.imprint/workspace.json)`. `learn`, `move`, `purge` and the roots commands keep the active workspace or `--workspace`. Dashboard jobs carry the dashboard's workspace, as before.

A session has a project folder only inside a git repository or under a `.imprint/workspace.json`. Elsewhere, including a plain folder, your home directory, an application's own folder or `/`, the session uses the default and is not asked; run `istaryo workspace use` in a plain folder to make it a project.

### Shared Cursor hosts

Cursor's agent host (`agent-host-daemon`) and its editor (`cursor-vscode`) running a server in your home folder can share one server across projects.
On these hosts Istaryo checks each call separately ([ADR 0583](adr/0583-shared-cursor-hosts-route-each-mcp-call-by-conversation.md)).

1. Pass an existing `workspace` to choose it for this call alone.
   An invalid or unknown name stops the call.
2. Otherwise Istaryo needs the calling conversation from [Cursor's hooks](integrations.md#shared-cursor-hosts) and its recorded folder.
   A project file approved on this device wins, then the unique most specific approved root.
   An assignment change takes effect on the next call.
3. If the hooks are missing, the folder is unknown or no single workspace owns it, the call stops with instructions.
   The server's startup workspace, the active workspace and `workspace.unassigned` supply no fallback.

For example, run `istaryo workspace use client-acme` in the project folder to [assign it](#assign-a-project).
On the shared server the agent's `use_workspace` tool can create a workspace but cannot assign the folder or switch other conversations.
Without working hooks, keep passing `workspace="client-acme"` on every workspace call.
A workspace name alone cannot identify a conversation for a Board claim or deliver its private notices.
Ordinary Cursor CLI sessions, editor servers started in a project and Dispatched runs keep their startup workspace.

### Desktop apps

Claude Desktop starts one Istaryo server for the whole app, with no project folder, and every chat shares it; the server cannot tell chats apart. Its chats use **Settings → Workspace selection → Unassigned** (`workspace.unassigned`), the default for every session outside an assigned project. To use another workspace in one chat, name it: the agent passes `workspace` on every Istaryo call for the rest of that conversation. `use_workspace` there creates the workspace if needed but does not switch the shared server, which would move the other chats too.

The closest thing to a project file is a Project's instructions: in a Claude or ChatGPT Project, add a line such as

```text
Use Istaryo workspace `client-acme` for every Istaryo call.
```

Every chat in that Project then passes the workspace. ChatGPT Desktop runs local MCP servers through the Codex configuration it shares; a Codex thread with a project folder follows that folder like any coding session.

Which clients start their server in your project folder is listed in [ADR 0072](adr/0072-projects-name-their-workspace-and-each-device-approves-it.md): Claude Code, Codex and VS Code with Copilot do; Claude Desktop does not; Cursor's is undocumented and Cline's is its extension host's, so their sessions may count as having no project.

### Use Istaryo only where you say

A session in a folder you gave no workspace still uses one, the default in step 5 [above](#which-workspace-a-directory-uses).
To leave Istaryo out of every such folder, require a workspace:

```bash
istaryo config set workspace.required true
```

There the agent then gets no Istaryo tools, and nothing is searched, stored or learned.
The session is not listed under Agents either, and `workspace.unassigned` has no effect.
Turn a folder and its subfolders on with `istaryo workspace use <name>`, then start a new session.
A session that was open when you turned this on keeps its tools until it ends, but nothing more of it is learned.
A session the [Dispatcher](dispatcher/sessions.md) starts has the workspace of its Task, wherever its worktree is.

Your own commands and the dashboard still use the active workspace.
Apps that name no folder, such as Claude Desktop's chats, have no Istaryo while this is on.
See [ADR 0642](adr/0642-istaryo-stays-out-of-folders-without-a-workspace-where-one-is-required.md).

### Keep a session in its workspace

An agent can name another workspace in a tool call, for example when you ask it to look something up there.
To rule that out, lock workspaces:

```bash
istaryo config set workspace.locked true
```

A call that names another workspace is then refused before it reads or changes anything, `use_workspace` cannot move the session, and the session is not told which other workspaces exist.
A session keeps the workspace [its folder uses](#which-workspace-a-directory-uses); you change that with `istaryo workspace use` or in the dashboard.
Sessions already open follow the change on their next call.

The lock covers Istaryo's tools.
An agent that may run any command can still read files on this computer, including Istaryo's data folder, or run `istaryo` itself, so also deny it those in the client's permission settings.
Skills, personas and core memories are kept outside workspaces, so every session of this installation has them.
What Organize learns from your decisions in one project is drafted as a guideline for that project's sessions only, and while workspaces are locked it leaves out a decision whose project it does not know ([ADR 0696](adr/0696-what-the-person-decides-becomes-records-that-name-their-decisions.md)).
A project is told by its name, so two workspaces that each have a project of one name share its guidelines.
See [ADR 0640](adr/0640-a-locked-session-uses-only-its-own-workspace.md).

### Open one workspace to another

While workspaces are locked, you can open one to another's sessions.
Each workspace has two sides, and a session uses another workspace only when both allow it:

- **`--to`**: the workspaces its sessions may use.
- **`--from`**: the workspaces whose sessions it lets in.

Each side is a list of names, `all` or `none`, and starts as `none`.

```bash
istaryo workspace access home --to all            # home's sessions may read whoever lets them in
istaryo workspace access garden --from home       # garden lets home's sessions read it
istaryo workspace access garden --to shared:write
istaryo workspace access shared --from all
istaryo workspace access                          # both sides of each workspace, and what they come to
```

| A session of | may use | because |
|---|---|---|
| `home` | `garden`, `shared` (read) | it reaches for all, and both let it in |
| `garden` | `shared` (read) | it asks to change it, `shared` lets it read |
| any | not `client` | `client` lets nobody in |

An entry allows reading; `:write` after a name, or after `all`, allows changes too, and the lower of the two sides counts.
A name counts before `all`, and `all` includes workspaces you add later.
A list replaces what that side held before.
When only one side names the other, the command says which one is missing.

Access goes one way, and one step: if `home` reads `garden` and `garden` reads `shared`, `home` reads `shared` only when those two allow it as well.
The session's own searches stay in its own workspace; the agent names the other one when a request needs it.
It is told which ones are open to it, and nothing about the rest.

Reading moves information, though.
A session's conversation, with what its tools returned, is learned into its own workspace, so what `home` read in `garden` can be found in `home` afterwards.
To keep a workspace fully closed, leave both its `--from` at `none` and `:write` out of its `--to`.
See [ADR 0641](adr/0641-a-locked-workspace-opens-to-another-only-when-both-sides-allow-it.md).

## Copy, move and share a workspace

`istaryo migrate` transfers memories between workspaces by project, topic or exact source, keeping their vectors, so both workspaces need the same embedding profile. It moves by default. `--copy` leaves the source untouched, which is how you curate a workspace to share without taking anything out of your own:

```bash
istaryo migrate --from default --to team --project payments-api --copy --dry-run
istaryo migrate --from default --to team --project payments-api --copy
istaryo migrate --from default --to team --topic auth --copy
```

A real run registers a new target workspace without switching to it; a dry run changes nothing, not even the target. Project and source transfers also copy the knowledge-graph facts about the transferred memories' sources, including files moved into the project from another one (topic transfers copy none); facts are never removed from the source and facts the target already holds are skipped, so re-running a copy refreshes the curated workspace without duplicates. A copy does not delete: memories you later remove from the source stay in the target until you remove them there. The dashboard's **Copy / move memories…** dialog (workspace menu → **Manage workspaces**, or **Settings → Workspaces**) offers the same choice and defaults to **Copy**.

Live sync works on one workspace, end-to-end encrypted, and never switches the active one. `istaryo sync serve --workspace team --send-only` shares only `team`, read-only, and prints a share code; the joining machine runs `istaryo sync <code>` and picks its own destination with `--workspace` (created when the data arrives). Joining only receives unless it adds `--two-way` or `--send-only`, and then it is shown the serving device and asked before anything is sent. See [sync](sync.md#share-part-of-your-memory) and [ADR 0016](adr/0016-sync-direction-and-workspace-sharing.md).

### Ask an agent for a workspace about a subject

Tell an agent, or Istaryo's **Chat**, what you want: "make a new workspace `gateway` with everything about the payment gateway".
It searches the workspace it works in, and asks you to approve what it found ([ADR 0678](adr/0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md)).
Nothing is created or copied before you do.

The request shows in **Needs you**, and in Chat under the reply that asked:

- Each item says what it is and how much it holds: a project, a topic, a source, a conversation, a single memory, a Note or an Artifact.
- Untick what does not belong. **Copy** takes the rest; **Decline** takes nothing.
  What you untick stays out, also when a project or topic you leave ticked holds it.
- If the workspace syncs with other devices, their names are shown, because what you copy goes there too.

Read the list before you approve it.
Search can take something that only mentions the subject, and can miss what goes by another name; ask the agent to look for those names too.

- **Of a conversation** only the passages that fit are copied, because one conversation can cover several clients. Ask the agent to take one whole if you want it all.
- **Facts** go with whole projects and sources.
- **Notes and Artifacts** become their own in the new workspace. An Artifact brings its latest Version, without its history, Comments and Public links.
- **Tasks** stay on their Board, and a recording's audio stays where it is.

The originals stay.
Only what was there when the agent asked you is copied, so a memory added to a listed project while the request waits is not.
What changed or was removed meanwhile is left out, and the result says so.
To add what is new later, ask again: what is there already is not copied twice.
What you remove from the original stays in the copy until you remove it there.

You can approve in [Ranyar](android.md#page-by-page) too, if the workspace is shared with it and the laptop [lets it answer agents](sync.md#live-link-between-paired-devices).
A yes in the conversation with the agent does not count.
The lists stay on this device, in `data/workspace-copies.sqlite3`.

## Approved roots and sharing

The first ingest binds a directory (a single file binds its parent): in a terminal, or from the dashboard. A queued or scheduled job the person did not start there gives no workspace its first root ([ADR 0386](adr/0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md)). Later ingest/refresh targets must stay inside approved roots. Additional roots require explicit approval:

```bash
istaryo workspace roots
istaryo workspace roots add /code/my-project --workspace research
istaryo workspace roots add /code/shared --workspace research --allow-overlap
istaryo workspace roots remove /code/my-project --workspace research
```

Roots resolve symlinks and use path-component boundaries. An overlap error identifies the other workspaces; `--allow-overlap` explicitly confirms sharing. The dashboard offers the same action with confirmation under **Sources → Roots** for the active workspace, and under **Manage workspaces → Edit** for any workspace; like its other writes for you, it needs the dashboard opened from the desktop app or `istaryo ui open` ([ADR 0320](adr/0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md)). Removing a root retains indexed data. Policy is stored separately in `data/workspace-policy.sqlite3`.

An ingest or refresh started from the dashboard (quick actions, Commands) that the roots would refuse is checked before it is queued. Instead of a job that fails later, the dashboard asks whether to approve the folder as a root of the active workspace and names any other workspace that already has it, so approving confirms that sharing. Once approved, the job is submitted again. Declining queues nothing.

**Pick folder** browses the machine the Istaryo service runs on, with breadcrumbs in that machine's path syntax. On a Windows installation it lists each WSL distribution as a root (for example **WSL Ubuntu** at `\\wsl.localhost\Ubuntu\`), so Linux folders can be picked and approved. These are the same `\\wsl.localhost\<distro>\…` paths that WSL clients connected to the Windows runtime use (ADR 0026). A root typed as `\\wsl$\<distro>\…` is a different path for the comparison and does not cover them. Linux-style paths such as `/home/me` are not guessed on Windows.

Existing data is retained; old provenance does not automatically establish ownership. Approve intended roots and purge mistakes. Inline/URL content and deliberate migrations use the selected workspace directly.

### Learning needs no root

`istaryo learn` reads the stores of the clients Istaryo is integrated with, so it needs no approved root. These are Claude Code's transcripts and auto-memory files, Codex's sessions, Cursor's agent conversations, GitHub Copilot's sessions, Cline's sessions and OpenCode's sessions on this computer, the same from every client profile registered in WSL, and the Downloads folders where desktop exports land. Roots, and project files this device approved, decide which workspace each conversation belongs to. A working directory under an approved `.imprint/workspace.json` belongs to the workspace it names; any other belongs to every workspace whose roots contain it, or to none. A conversation is learned when every working directory it recorded belongs to this workspace or to none. Claude Code records a working directory with each entry, Codex records one per session and turn, and Copilot records one when a session starts, resumes or changes context. Cursor records none; its conversation folder's name counts as the working directory when exactly one existing directory has that name. Cline records a session's working directory and workspace root in the session's manifest. A WSL conversation's directories are compared in the `\\wsl.localhost\<distro>\…` and drive-path form the WSL bridge uses. Conversations about another workspace's projects stay there, and conversations with no recorded working directory are skipped. Auto-memory files and the Stop hook follow the same rule; the Stop hook learns in the session's workspace ([Workspace per project](#workspace-per-project)). Desktop exports are tracked per workspace. Extra export folders passed with `--path` must be inside approved roots. See [ADR 0034](adr/0034-learn-from-client-stores-by-conversation-ownership.md), [ADR 0072](adr/0072-projects-name-their-workspace-and-each-device-approves-it.md), [ADR 0037](adr/0037-learn-every-integrated-client-store.md), [ADR 0052](adr/0052-learn-cursor-conversations-from-their-folder-names.md), [ADR 0056](adr/0056-learn-cline-sessions-from-their-manifests.md) and [ADR 0057](adr/0057-copilot-home-as-store-config-and-hook-root.md).

Codex starts a second file when you take a thread back to an earlier point.
Istaryo learns the thread's files as one conversation, without the part you took back; the folders of each of them count, and purging one keeps the whole conversation out.

### Learn only the folders you choose

By default `istaryo learn` takes every conversation no other workspace claims.
To decide which projects it learns from:

```bash
istaryo learn --folders   # list the folders your conversations were held in, WSL profiles included; learn nothing
istaryo learn --choose    # pick from that list
```

The choice is kept in `learn.folders` and covers subfolders.
A conversation that was at any point outside the chosen folders, or that records no folder, is not learned, neither by `istaryo learn` nor when a session ends.
`none` learns nothing.
Workspaces still decide who owns a conversation, so [assign a folder](#assign-a-project) to its workspace before you learn it.
What was learned before stays until you forget it.
See [ADR 0639](adr/0639-only-conversations-held-in-chosen-folders-are-learned.md).

## Purge mistaken files or directories

Preview the scope/count, then apply to the same workspace:

```bash
istaryo purge /code/wrong-project --workspace research
istaryo purge /code/wrong-project --workspace research --apply
# Use --recursive for a deleted directory whose type cannot be detected.
istaryo purge /code/deleted --recursive --workspace research --apply
# Logical source keys also work for legacy or foreign-machine provenance.
istaryo purge project/private-dir --source --recursive --workspace research
istaryo purge project/private-dir --source --recursive --workspace research --apply
istaryo workspace exclusions --workspace research
istaryo workspace exclusions restore project/private-dir --source --workspace research
# One conversation, learned or not: it stays out when its session goes on, too.
istaryo purge ~/.claude/projects/-code-app/0f3c….jsonl --workspace research --apply
```

Purge removes indexed chunks and source-linked graph facts from that workspace. Original files and other workspaces stay intact. Directory matching preserves similarly named siblings. Apply records an exclusion so refresh and sync/import cannot silently restore those sources. **Allow re-ingestion** on the dashboard's **Sources → Excluded**, or `workspace exclusions restore`, removes that exact exclusion; reindex afterward.

The Sources panel supports path/source selection, recursion, count/sample preview and typed workspace confirmation. MCP `purge_sources` defaults to preview; agents must obtain user confirmation and name the reviewed workspace for apply. Cleanup does not load embeddings and works on old-model collections. Partial failures remain visible and preserve the protective exclusion for retry. Backups, exported bundles and logs are not erased. See [ADR 0015](adr/0015-workspace-roots-and-source-purge.md).

## Device-aware project paths

Shared conversation/project memories remain available on every device. `istaryo workspace map <project> <local-directory>` maps portable project-relative references to this device’s approved checkout; file ingestion sets the map automatically. Original paths stay labelled as references, and foreign paths are never pruned by probing this machine. See [devices and portable project paths](devices.md).
