---
title: MCP Tools & Automatic Updates
description: The full and core MCP tool profiles Istaryo exposes to coding agents — search, batched recall, graph navigation, source cleanup, inline content ingestion, per-project workspaces, the user's skills and personas, the Board of Tasks, and more.
---
## MCP Tools

Coding-client MCP sessions expose **seventeen core tools** by default: `search`, `recall`, `get_memory`, `read_source`, `store`, `tasks`, `task_edit`, `device_context`, `skills`, `skill_edit`, `artifacts`, `artifact_edit`, `connectors`, `workspace_copy`, `take_note`, `reminders` and `remote_control`, with shorter schemas.
Run `istaryo config set mcp.tools full` on this device and reconnect the client to expose all 32 tools documented on this page.
[`connector_change`](#changes-in-a-connector) joins either list while the person lets agents ask to change things in a connector.
`IMPRINT_MCP_TOOLS=full` also selects the full profile for a new process.
Dispatched sessions keep the full tools their prompts need.
When [Board work on this device](tasks.md#board-work-on-this-device) is off, both profiles omit `tasks` and `task_edit`.
Connected clients receive a tool-list change notification and calls using stale names are refused.
Claude Desktop and OpenClaw registrations pin `IMPRINT_MCP_TOOLS=full` so those apps keep ingestion and graph tools; ChatGPT Desktop shares Codex's entry and uses the core-compatible profile snippet.
Codex's MCP entry lists `IMPRINT_DISPATCH_RUN`, `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_DEADLINE` in `env_vars` so Dispatched Codex runs still receive those pins through Codex's short stdio allowlist.
The profile changes tool visibility; each tool's existing checks still apply.
[ADR 0393](adr/0393-coding-client-mcp-sessions-can-use-a-core-tool-profile.md), amended by [ADR 0401](adr/0401-coding-client-mcp-sessions-default-to-the-core-tool-profile.md).

Compact search is the default: it returns focused evidence without automatically attaching broad session context. Request `detail="full"` to include workspace context on the first such search in a session.

`purge_sources(target, workspace, kind="source", recursive=False, apply=False)` previews a file/directory cleanup. After user confirmation, repeat with `apply=True` and the explicit reviewed workspace. `kind="path"` matches recorded absolute paths; source mode also supports legacy/synced records. Apply deletes indexed copies, removes matching source-linked graph facts and excludes re-ingestion until restored. It is annotated as destructive even though preview is the default. Original files, other workspaces, logs and backups are unaffected. See [workspaces](workspaces.md).

Most MCP processes pin a default workspace at startup for the directory they serve ([ADR 0072](adr/0072-projects-name-their-workspace-and-each-device-approves-it.md)).
An explicit `IMPRINT_WORKSPACE` in the client environment wins.
Cursor's entry forwards it from the session and ignores an empty value or an unexpanded reference ([ADR 0264](adr/0264-cursors-imprint-entry-forwards-the-sessions-workspace-and-dispatcher-run.md)).
Otherwise Istaryo uses the project's approved `.imprint/workspace.json`, then the most specific approved root, then `workspace.unassigned`, which follows the active workspace unless set.
Where you [require a workspace](workspaces.md#use-istaryo-only-where-you-say), a session with none of the first three has no tools.
Another window's workspace switch leaves a running session alone.
An explicit tool `workspace` wins for that call, except in [`connectors`](#connectors) and where [workspaces are locked](workspaces.md#keep-a-session-in-its-workspace).
See [workspace per project](workspaces.md#workspace-per-project).

On a [shared Cursor host](workspaces.md#shared-cursor-hosts), each workspace tool uses the calling conversation's approved project file or most specific approved root.
`device_context` shows that call's effective workspace in `session.workspace` even though the process directory belongs to the host.
If the conversation or workspace is unclear, pass `workspace="client-acme"` on each call or [assign the project](workspaces.md#assign-a-project) and reconnect missing hooks.
A valid explicit workspace applies once and cannot identify the caller for a claim or a name.
On these hosts `use_workspace` can create the workspace but leaves the project file, root approvals and server default alone.

For servers that keep a startup workspace, the agent can ask the person to run `istaryo workspace use <name>` in the project folder and reconnect.
In a full session, `use_workspace(name, allow_overlap=False)` acts on the user's choice of workspace for the session's project.
When a project's workspace is missing or unapproved, the first tool result carries a one-time notice asking the agent to check with the user.
In a project already covered by an approved root, the tool writes `.imprint/workspace.json` and switches the session.
The user decides whether to commit that file.
Elsewhere the tool creates the workspace if new and leaves the folder and approvals alone ([ADR 0386](adr/0386-an-agents-use-workspace-for-an-unapproved-folder-waits-for-the-person.md)).
For a project folder it also records a request the person can approve or decline on the dashboard's **Needs you** list, or settle by running `istaryo workspace use <name>` in the folder.
After approval the agent calls the tool again to switch.
Overlapping roots need the user's confirmation and a second call with `allow_overlap=True`.
Without a project folder the tool tells the agent to pass `workspace` on every later call.
The tool is annotated as destructive because it can replace an existing project file.

The read-only `device_context(workspace="")` tool reports the current device, process cwd, the session's workspace and why, and approved roots. The handshake includes current device/cwd; retrieval labels origin and foreign-versus-local paths. Shared conversations stay searchable across devices. See [device provenance](devices.md).

Every client's handshake instructions carry one line naming the device and the platform the session runs on, after Istaryo's own text and before the user's guidelines ([ADR 0436](adr/0436-agents-know-the-device-and-platform-they-run-on.md)):
`This device: Studio-Mac, macOS 15.2, arm64 (Apple Silicon); embeddings on MLX GPU (Apple Silicon).`
It names the OS and its version, the architecture (`x64` or `arm64`), Apple Silicon, the WSL distribution a session runs in, and where embeddings ran when the model last loaded on this device.
A session in WSL runs in Linux, so its line adds `this session runs in WSL (<distribution>), Linux` even when its server runs on the Windows host.
`device_context` returns the same facts as its `platform` object: `device`, `os`, `os_version`, `arch`, `apple_silicon`, `wsl_distribution`, `session_os` and `accelerator`.

### Remote control

Use `remote_control(action="on")`, `remote_control(action="off")` or `remote_control(action="status")` in Claude Code, Codex, Cursor, Grok or OpenCode.
The tool accepts only the action and reports whether remote control is on or off for the calling session.
It returns no link, token, key or address and pairs nothing.
Every action is refused in a Dispatched run, even when the person has enabled its switch.
The switch stays on this device until the session ends.
The person lists and sets switches with `istaryo rc`, and opens **New session** with remote control on using `istaryo rc start`, for the person to start; `istaryo rc take` opens **Continue in a hosted session** on a conversation that ended in a terminal.
The [settings](configuration.md#all-settings) apply to new sessions, and [the built-in skill](skills.md#built-in-skills-and-forks) handles requests in plain language.
[ADR 0527](adr/0527-remote-control-is-a-switch-on-each-agent-session.md) records the switch, and [remote control](sync.md#remote-control-channel) describes the controllers that use it.

### Connectors

`connectors` reads from the services the person signed in to under **Settings → Connectors** ([connectors](connectors.md)).

| Call | Answer |
|------|---------|
| `connectors(action="list")` | The connectors this workspace's agents can use, with the id of each and whether it is connected. |
| `connectors(action="tools", connector="<id>")` | The connector's reading tools. Add `tool="<name>"` for one tool's arguments. |
| `connectors(action="call", connector="<id>", tool="<name>", arguments={…})` | What the service answered, marked as data from outside and cut at 60,000 characters. |

A session gets the connectors of its workspace and those shared with all.
It also gets those of a paired device that [lets this one use them](connectors.md#use-a-connector-from-another-device), with ids such as `work-mail@study-laptop`.
A call to one goes through the dashboard server, so the dashboard must run here, and the device that signed in must be on.
Unlike the other tools, this one refuses a session in a project that passes another workspace than its own; one outside any project, such as a desktop app's, may name any.
On a [shared Cursor host](workspaces.md#shared-cursor-hosts), a conversation without an approved workspace is refused, unless this device has only one.
A tool that its server does not mark as reading is refused; `action="tools"` lists those the session may [ask for](#changes-in-a-connector) apart.
When a sign-in has ended, the answer says to ask the person, who signs in again in the dashboard.
Dispatched runs are refused.
[ADR 0630](adr/0630-agents-read-connected-services-through-istaryos-own-mcp-server.md) records the design, [ADR 0631](adr/0631-a-connector-belongs-to-one-workspace-until-the-person-shares-it-with-all.md) the workspaces and [ADR 0685](adr/0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md) other devices.

#### Changes in a connector

`connector_change` asks the person to change something in a connector ([how they decide](connectors.md#let-agents-ask-to-change-things)).
It is listed only while a connector of this device has that switch on, and clients that are connected hear of it when the switch moves.

| Call | Answer |
|------|---------|
| `connector_change(action="ask", connector="<id>", tool="<name>", arguments={…})` | How it went, when the person decides within 40 seconds; otherwise the change's id. Nothing is sent before they approve. |
| `connector_change(action="result", id="X-…")` | How it went, waiting up to 40 seconds more. |

Each call asks again, whatever was approved before; the same change asked for twice while it waits is one entry.
Arguments the tool does not know, or needs and did not get, are refused before the person is asked, and so are more than 32 KiB of them or an eleventh change that waits.
The answer says whether the change was made, failed, was not made, was declined or was refused, or that the service's answer got lost: then it may have been made, and it is not sent again.
What the service says is marked as data from outside.
Dispatched runs and connectors of a paired device are refused.
[ADR 0702](adr/0702-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md) records the design.

### Search & retrieval

| Tool | Purpose |
|------|---------|
| `search` | Hybrid semantic/exact-term ranking (`mode="hybrid"`, or `"semantic"`). Bounded excerpts and previews. Each result's header gives the day it was first recorded (UTC), its write-path `origin` (how Istaryo stored it: `agent-store`, `learned`, `indexed`, …; [ADR 0372](adr/0372-each-memory-carries-the-write-path-that-stored-it.md)), its source hash, its semantic score and its match type (`hybrid`, `semantic`, or `lexical` for an exact-term hit that was not scored by meaning). It leaves out the original path of a conversation, or of a file this device cannot reach; `get_memory` still gives that path. Filters: `project`, `type`, `lang`, `layer`, `kind`, `domain`, `source`. Query: 1–4,000 characters; `limit` 1–50 (default 5); `offset` 0–255. `detail="compact"` (default) selects verbatim query-relevant windows; `detail="full"` adds broad context. `max_chars` sets a 1,200–12,000-character response budget (default 4,000), not an exact token count. A hit in an Artifact's source `artifact/<id>` (origin `artifact`) also names the Artifact, its title and its dashboard link; `recall` does the same ([ADR 0406](adr/0406-artifacts-are-versioned-records-each-workspace-keeps.md)). A hit in a Note that Echo took says `taken by Echo` beside its origin `note` ([ADR 0479](adr/0479-a-note-echo-took-says-so-on-the-page-and-beside-its-searchable-text.md)). |
| `get_memory` | Read the full record with `get_memory(memory_id="<id>")`, using the public ID from search/store (legacy point UUIDs also accepted). The MCP argument schema advertises `memory_id`; direct MCP calls also accept `id` as a compatibility alias. Supplying both names is rejected. Content defaults to 4,000 characters; `max_chars` accepts 100–12,000. `start`/`next_start` paginate the original content, with total character count and truncation status. |
| `neighbors` | KNN over embeddings for a given memory id — finds cross-project kin that share the same chunk space. |
| `graph_scope` | Navigate KB as a graph. Scopes: `root`, `project:<name>`, `topic:<name>`, `source:<path>`, `chunk:<id>`. `lens="topics"` shows the root as topics alone, linked to related topics and grouped around hub topics (marked `[hub]`); a topic scope lists its related topics too ([ADR 0199](adr/0199-topics-form-a-map-of-their-own.md)). Each response ends with concrete next-step suggestions. |
| `list_sources` | List indexed source files with chunk counts. Filters: `project`, `lang`, `layer`. Without `lang`/`layer`, a file gone from this device's disk whose snapshot is kept is listed with 0 chunks and the date it went missing ([ADR 0196](adr/0196-a-file-gone-from-disk-keeps-its-snapshot.md)). |
| `read_source` | Read the stored full redacted source with `source`, optional `project`, character `start` and `max_chars` (100–12,000). Continue with returned `version`; default `verify=True` reports missing/changed/extra index chunks. For a file gone from disk, `missing_from_disk` gives the date and the index report marks its missing chunks as expected. Never follows filesystem paths. See [source memory](source-memory.md). |
| `file_summary` | Chunk count, tags, mtime, first-chunk preview for one source; for a file gone from disk, the date it went missing. Run before `file_chunks` to know the index range. |
| `file_chunks` | Retrieve chunks of a file by 0-based index range (`start`/`end`), at most 20 chunks and a 12,000-character content budget per call. Continuation guidance is included. Use to inspect indexed slices; use `read_source` for exact full-source text. |
| `recall` | Several reads in one call: up to 8 `search`, `get_memory`, `neighbors`, `file_chunks`, `file_summary`, `list_sources` and `kg_query` steps, run concurrently and merged by id into one evidence list within one character budget. Without a plan it returns what `search` returns, unless the local model below plans and answers. See [Recall](#recall-several-reads-in-one-call). |

### Recall: several reads in one call

`recall(question, plan=None, max_chars=4000, condense=True, workspace="")` answers a lookup that needs several reads in one round trip. A `plan` lists up to 8 steps, `{"tool": name, "args": {...}}`, over the read tools `search`, `get_memory`, `neighbors`, `file_chunks`, `file_summary`, `list_sources` and `kg_query`. Each step takes that tool's own arguments, except `workspace` (recall's applies to every step) and output sizes (search `detail`/`max_chars`, get_memory `start`/`max_chars`), which recall's single budget replaces. `read_source` is a standalone version-pinned full-source read and is not a recall plan step. `graph_scope`, `status` and `device_context` are reads too, but they return navigation and diagnostics rather than evidence, so plans do not include them.

Use the canonical `memory_id` in recall plan steps: `{"tool":"get_memory","args":{"memory_id":"<id>"}}`. The `id` compatibility alias applies only to direct MCP tool calls. Search, recall excerpts and graph expansion hints name `memory_id` explicitly ([ADR 0021](adr/0021-budgeted-mcp-evidence-and-selective-expansion.md)).

```json
{"question": "How does Istaryo serialize ingest, and how does the reference project queue work?",
 "plan": [{"tool": "search", "args": {"query": "process-shared queue lock", "project": "imprint"}},
          {"tool": "search", "args": {"query": "background FIFO Thread Queue", "project": "reference"}},
          {"tool": "kg_query", "args": {"subject": "reference"}}]}
```

- An invalid plan (unknown tool, unknown or mistyped argument, more than 8 steps) returns an error and runs nothing. A step that fails while running (for example `file_chunks` with `end < start`) reports its error in the plan summary; the other steps still return.
- Steps are independent and run concurrently. They read through the same functions as the individual tools, so filters, clamps and workspace scope match exactly. A step cannot refer to another step's results; a second recall can expand what the first returned.
- Results merge by key: memory id (search hits, file chunks, neighbors and `get_memory` reads share ids), `fact:<id>` and `file:<source>`. A repeated memory keeps its first position and gains the longer content. Every step's best result comes before any step's second, so one broad step cannot crowd out the others.
- The response starts with one line per step and its outcome, then numbered evidence blocks in search's format: id, similarity when known, project, type, source, hash, recording device and path status, and a query-relevant excerpt with a `get_memory` expansion hint. `max_chars` (1,200–12,000, default 4,000, characters rather than tokens) bounds the whole response. Excerpts share the widest common width of at least 300 characters; results that do not fit are counted in a final line. Each memory has its own block, as in search ([ADR 0392](adr/0392-search-pages-give-every-result-its-own-block-again.md)).
- Without a plan and without the local model below, recall returns exactly what `search(question, max_chars=...)` returns.

**Optional local model.** With `recall.llm` on and the tagger's provider running on this computer (`local` llama.cpp, or `ollama`/`vllm` at a loopback URL), recall without a plan asks the model for extra steps, constrained to the read tools by a JSON grammar, and always keeps the plain search of the question as step 1. The model may set only the arguments it can take from the question or the listed projects (search `query`/`project`, ids, file paths and ranges, fact subject/predicate); tag filters and limits stay with callers. Then, unless `condense=false`, the model answers from the same budgeted evidence the caller would have received, citing evidence numbers. The response shows the plan, the answer, the meta lines of the cited evidence and the keys of the rest. An answer without citations, or citing evidence that was not shown, is discarded. Planning and answering share `recall.llm_timeout_sec` (default 30 s). On a timeout, model error or unusable plan or answer, recall returns the deterministic result (the search, or the evidence) with a one-line note. Remote providers never receive recall questions or evidence. See [configuration](configuration.md#recall) and [ADR 0058](adr/0058-recall-batched-reads-with-optional-local-planning.md).

### Writes

| Tool | Purpose |
|------|---------|
| `store` | Persist a decision/pattern/finding/bug/architecture/milestone/preference before returning `Stored [id]`. Credentials are replaced with `[REDACTED:<kind>:<length>]` first ([secret redaction](redaction.md)). Storage failures propagate. Deterministic tags only; supplied comma-separated domain tags are preserved. Blank type uses the local classifier. No forced LLM call. Content: 1–20,000 characters. |
| `delete` | Remove a memory by id (as returned from `search`/`store`). |
| `ingest_url` | Fetch an http(s) URL, extract content, chunk + embed + store. Skips unchanged pages (HEAD check against stored ETag/Last-Modified). |
| `ingest_content` | Chunk + embed + store an inline blob — text, markdown, CSV, JSON, or code (`format="code:python"` etc.). Dedup + replace keyed by `name`: re-sending the same `name` overwrites prior chunks. Valid inline text of 10–99 characters is kept as a single chunk rather than dropped by the file chunker's minimum. Designed for API uploads and external services pushing data into memory. |
| `purge_sources` | Preview, then purge, a file or directory from one workspace: its indexed copies, the graph facts linked to it, and its re-ingestion, until restored. `kind="source"` matches logical source keys, `kind="path"` recorded absolute paths; `recursive` takes descendants. Preview is the default; `apply=True` needs the user's confirmation and the explicit reviewed workspace. Original files, other workspaces and backups stay. |
| `use_workspace` | Make a workspace the session's project's workspace on the user's choice: create it if new; in a folder already approved for it, write `.imprint/workspace.json` and switch the session; otherwise ask the person to approve the folder on Needs you. Without a project folder, create only; pass `workspace` per call. |

### A copy to another workspace

`workspace_copy` prepares a workspace about one subject when the person asks for one ([ADR 0678](adr/0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md)).
It copies nothing: the person sees the list and approves it, less what they leave out, in **Needs you**, in Chat or in Ranyar ([what that looks like](workspaces.md#ask-an-agent-for-a-workspace-about-a-subject)).

| Call | What it does |
|------|---------|
| `action="find", subject="…"` | Lists the projects, topics, sources, conversations, memories, Notes and Artifacts that fit, numbered, under an id such as `W-…`. With `copy="W-…"` it adds what fits another name of the subject. |
| `action="ask", copy="W-…", to="…"` | Asks the person to copy the list to that workspace, new or not. `items=[…]` names the ones to take; without it, all go but those marked wider than the subject. An item left out stays out, also when a project or topic in the list holds it, and the reply names it. What the items hold is fixed at this moment. `whole=[…]` takes conversations entirely instead of the passages that fit. |
| `action="status", copy="W-…"` | Whether the person decided, and what was copied. |

A yes in the conversation does not approve a copy.
A Dispatched session is refused, and a [locked session](workspaces.md#keep-a-session-in-its-workspace) is not told whether the target exists.

### Notes and reminders

An agent can add to the person's [Notes](notes.md) and [reminders](dashboard.md#reminders) when they ask for it, in its own name ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).

| Tool | What it does |
|------|---------|
| `take_note` | Writes a new Note from `title` and `text`, in Markdown. The Notes page says which agent wrote it, and search finds it within a minute. The same words from the same session are one Note. |
| `reminders` | `action="set"` with `text` and `when`, or `"timer"` with `when` and an optional label in `text`; `when` is `10m`, `2h`, `18:30` or `2026-11-09T10:00` in local time, and `repeat` is `daily`, `weekdays`, `weekly:mon,thu` or `every 2h`. It rings on the person's devices and says which agent set it. `"list"` shows what waits in the workspace, with ids, and `"cancel"` with an `id` ends one that an agent set. |

- Changing or deleting a Note, and cancelling a reminder the person set or changed, are the person's.
- Reminders ring, and new Notes become searchable, only while the dashboard's server runs; the reply says when it does not.
- Agents can have twenty reminders and timers waiting in a workspace.
- Secrets are [hidden](redaction.md) before anything is stored, and the reply says how many.
- A Dispatched session can only list reminders.

### Skills and personas

The user's skills and personas ([skills](skills.md)) reach every MCP client through the server ([ADR 0170](adr/0170-skills-and-personas-reach-every-mcp-client-through-imprints-server.md)). The handshake instructions list each active one with its description, after the user's guidelines and within about 1,500 estimated tokens, unless the client loads that kind from its own folders on this computer: Claude Code, Codex, Cursor, OpenCode and Grok, by the name they give in `initialize` or `server/discover` (Grok by its entry's `IMPRINT_CLIENT`), when the last write into the folders reported them as readers and the session is not bridged from WSL.

| Tool | Purpose |
|------|---------|
| `skills` | Read-only. `action="list"` names every skill and persona with its description; `action="get", name=...` returns its `SKILL.md` or `PERSONA.md`, or another file of a skill with `path`, 20,000 characters at a time (`start`/`next_start`). `kind` picks between a skill and a persona of the same name. |
| `skill_edit` | `action="create"` keeps a new item from `name`, `description` and `instructions` (or `files` with its main file); `action="edit"` replaces the description or instructions, adds or replaces `files` (`null` removes one) or sets `state` to `disabled` or `active`. The registry validates and refuses credentials; each change is written into the clients' folders at once and the replaced version stays in this device's history. Removing an item is the user's, in Istaryo. Refused inside a Dispatched session; forking `imprint-dispatch` or changing its fork is the user's too ([ADR 0342](adr/0342-only-the-person-changes-the-dispatchers-instructions-and-dispatched-sessions-change-no-skill.md)). |
| `tasks` | Reads the workspace's [Board](tasks.md): `board` (Tasks by status), `list` (filtered by `project`, `feature`, `tag`, `status`, `priority`, `assignee`, `text`; `archived` adds Tasks that ended over 14 days ago), `get`, `history`, `next` (the Task this agent may take unasked in its project, on its platform; with `feature`, that Feature's frontier), `handoff` (where a Task's work stands, with up to three [earlier decisions](tasks.md#decisions-in-the-handoff)), `inbox` (unread comments addressed to this session, and the [Peer questions](tasks.md#questions-between-agents) that still wait for its answer) and `progress` (each project's and Feature's Done share and how long is left at the pace of the last 14 days), `agents` (who runs in the workspace now, here and on linked devices, with client, model, Task and whether one waits for the person) and `usage` (tokens used on this device over `days`, by date, client and model, or of one `task` by role, with an estimated price) ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)). `agents` asks the dashboard's server for the linked devices, and says so when it does not run. Each reply may start with a notice: a lost claim, new comments, or a Stalling claim. |
| `task_edit` | Changes the Board as this agent session: `create`, `edit` (`platform` on both: the one platform the work needs, [ADR 0438](adr/0438-tasks-carry-a-platform-that-next-and-the-dispatcher-honour.md); `external`: the issue it is for, for which `create` returns the Task that exists, unless `new_work` says that the person wants another for a reopened one, [ADR 0667](adr/0667-a-task-carries-the-issue-it-is-for-and-the-same-issue-finds-the-same-task.md)), `append`, `move`, `tag`/`assign`/`link` (`add`, `remove`), `block`/`unblock` (`block` with `options`, `recommendation` and `category` asks the person a Question, [ADR 0256](adr/0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md)), `cancel`; `claim` (returns a claim token; `token` takes a claim back after a restart), `checkpoint` (`text`, `next_step`, `branch`, `commit`, `files`), `release`; `name` (the name the agent goes by), `comment` (`text`, `to`; `ask` makes it a [Peer question](tasks.md#questions-between-agents), `answers` names the one it answers) and `editing` (`files`: what the session plans to change in its checkout, with a warning when another one holds it, [ADR 0666](adr/0666-a-session-announces-the-files-it-plans-to-change-and-an-overlap-in-one-checkout-is-a-warning.md)). Agents cannot delete Tasks; the session that did the work cannot move it to Done. No tool switches a device's Dispatcher on: only you do, on the Board or with `istaryo tasks dispatch` ([ADR 0220](adr/0220-a-dispatcher-starts-agent-sessions-for-board-tasks-when-the-person-switches-it-on.md)); and no tool starts a mending ([ADR 0314](adr/0314-the-person-asks-for-a-mending-of-a-task-on-this-device.md)). |
| `artifacts` | Read-only. The workspace's Artifacts, work made for the person to look at: `list` (by `project`, `kind`, `tag`, `text`; those in the [Archive](artifacts.md#the-artifacts-page) only with `text` or `archived`), `get` (one Artifact, its latest Version and its links), `versions` (its history), `read` (a file of a Version, paged by `start`) ([ADR 0410](adr/0410-agents-publish-artifacts-through-two-core-mcp-tools.md)). |
| `artifact_edit` | `create` (title, description, `files` inline and `paths` read from the project or temp folder), `publish` (a new Version: files given are added or replaced, `null` removes one) and `edit` (find-and-replace in one text file), each from `base`, the latest Version's id, else refused with a Conflict; `rename`, `describe`, `tag`, `pin`, `move`. A credential in a text file refuses the publish. Deleting, keeping and restoring are the person's ([ADR 0406](adr/0406-artifacts-are-versioned-records-each-workspace-keeps.md)). |
| `mend_repair` | Used only by a running mending session: asks for one of five repairs (remove a Blocker whose work landed, repoint a handoff to the pushed tip, release a Stale claim whose holder is gone, re-run a failed CI job once, comment numbered instructions) with its evidence. Istaryo re-runs its own check and performs the repair only when it holds; every request is in the Mend log ([ADR 0313](adr/0313-a-mending-asks-for-one-of-five-repairs-and-imprint-performs-it-only-when-its-own-check-holds.md)). Outside a running mending it refuses and says which check failed, such as a server started without `IMPRINT_DISPATCH_RUN` ([ADR 0546](adr/0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md)). |
| `mend_decide` | Used only by a running mending session, and only while the person lets Mend decide: asks for one decision on a Task that waits for them (`settle_question`, `hand_back`, `correct_task`, `correct_blockers`, `clear_block`, `release_follow_up`, `settle_comments`, `start_work`, `make_ready`) with its reason. Istaryo checks it and makes the change as Mend, or refuses what needs the person; every request is in the Mend log ([ADR 0491](adr/0491-mend-decides-for-the-person-within-a-boundary-istaryo-checks.md)). A mending of what waits for the person decides only on the Tasks it was given, and `leave_with_person` changes nothing and records what a Task needs from them ([ADR 0494](adr/0494-what-waits-for-the-person-wakes-mend-in-batches.md)). `start_work` sends a Task that needs work to a Work session with the mending's instructions ([ADR 0496](adr/0496-mend-sends-a-task-that-needs-work-to-a-work-session.md)). `make_ready` moves a Task from Backlog to Ready, also one outside that batch ([ADR 0577](adr/0577-mend-moves-a-task-from-backlog-to-ready.md)). |

`task_edit(action="reconcile_landing", task="T-…", commit="<full reviewed Handoff revision>", target="<project base>", pull_requests=["<PR URL>", "<release PR URL>"], workspace="…")` verifies an existing merged GitHub PR chain for a Done Task and records its landing without a repository merge.
It preserves the Task's Handoff, claim and status; see [evidence verification and limits](dispatcher/reconciliation.md).

### Knowledge graph

| Tool | Purpose |
|------|---------|
| `kg_query` | Query temporal facts. Partial-matches `subject` and/or `predicate`. Each line starts with the fact's id, `fact:<id>`, followed by `subject → predicate → object`, its source and the device it was recorded on. Session context (`wake_up`) and `recall` print facts the same way. |
| `kg_edit` | Mutate a fact. `op="add"` requires `subject`/`predicate`/`object` and answers `Added fact:<id> …`. `op="end"` marks a fact as no longer valid; it requires `fact_id`, the number from `fact:<id>`. |

### Status

| Tool | Purpose |
|------|---------|
| `status` | Memory count, active-facts count, per-project breakdown. |
| `device_context` | Read-only. The current device and its platform (`platform`: OS and version, architecture, Apple Silicon, WSL distribution, where embeddings run), the process's working directory, the session's workspace and why, and approved roots. See [above](#mcp-tools). |

Workspace tools accept an optional `workspace` argument, with the selection rules [above](#mcp-tools).
`connectors` accepts another workspace than the session's own only outside a project ([above](#connectors)).
`skills`, `skill_edit`, `use_workspace` and `remote_control` have no such argument.

### Not exposed as MCP

- `wake_up` — internal, called only by the first `search(detail="full")` per workspace. Compact search avoids its unrelated context.
- `refresh_urls` — admin task; exposed only via CLI as `istaryo refresh-urls`.
- Writes inside a recall plan — `store`, `delete`, `kg_edit` and ingestion stay separate tools.

These stay the person's own, in the dashboard, the CLI or Ranyar ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)):

- **Starting a session.** It costs money and runs commands. A Ready Task and the [Dispatcher](dispatcher/roles.md) do that under the person's switches.
- **Answering another agent's prompt, or writing to it as the person.** One agent could approve for another. A [comment](tasks.md#comments) on its Task reaches it under the writer's own name.
- **Changing or deleting a Note, or restoring a version.** They are the person's own words.
- **Starting a recording.** It records people. Finished transcripts can be searched.
- **Scheduled jobs and scheduled questions.** They run later, without anyone watching.
- **Settings, model connections, pairing, sync, workspace roots, updates, Public links, core memories and what Organize decides.** They change what agents may do or who sees the person's data.

Search filters map to payload tags — see [tagging.md](./tagging.md) for the full tag schema.

## Automatic Updates

Istaryo Imprint stays current through three mechanisms:

- **Stop hook** (async) — after each Claude response, starts a detached learner and returns. The learner parses the conversation transcript, preserves ordered readable messages, available analysis and tool evidence with role metadata, and stores them automatically with `lang=conversation` tags. A conversation has at most one learner waiting; it lets a burst of turns settle for `learn.settle_seconds` (60 s) and learns, at a lower priority, while holding the queue lock ([queue](queue.md), [ADR 0077](adr/0077-stop-hook-hands-turns-to-one-waiting-learner.md)). Installed into `~/.claude/settings.json` by `istaryo setup`.
- **PreCompact hook** (sync) — before Claude's context window gets compressed, blocks and instructs Claude to save all important context via MCP tools.
- **`istaryo refresh <dir>`** — compares complete byte hashes and paths, re-chunks changed sources, and prunes recorded files actually deleted within the selected roots. For URL sources, `istaryo refresh-urls` HEAD-checks each stored URL and re-fetches only those with a new ETag or Last-Modified.

- **PermissionRequest hook** (sync, Claude Code) — offers each permission prompt and AskUserQuestion to the dashboard and waits beside the terminal's dialog, up to an hour, for the person's answer; a background subagent's prompt in a terminal waits 15 s, because its dialog shows only once the hook has ended, or up to an hour while remote control was turned on for that session ([ADR 0692](adr/0692-claude-codes-terminal-asks-soon-for-a-subagent-in-the-background.md)); it prints nothing when the terminal answers first, and Dispatched or print-mode sessions skip it ([ADR 0249](adr/0249-the-person-answers-claude-codes-permission-prompts-and-questions-from-the-dashboard.md)). What the person chose while the hook waits is kept on this device either way ([ADR 0684](adr/0684-what-the-person-answers-in-claude-codes-terminal-is-kept-when-its-transcript-says-so-for-certain.md)).

- **beforeShellExecution / beforeMCPExecution hooks** (sync, Cursor) — offer a shell or MCP call Cursor will ask about to the dashboard for 10 s, where it can only be denied, before Cursor's own prompt shows; calls Cursor runs by itself, print mode and Dispatched runs go on at once ([ADR 0277](adr/0277-the-dashboard-denies-a-cursor-cli-call-before-cursor-asks-in-its-terminal.md)). On a shared Cursor host, beforeMCPExecution also announces each call of Istaryo's that goes on, which names the Cursor app's calling conversation ([ADR 0709](adr/0709-the-cursor-apps-calls-are-named-by-the-hook-before-an-mcp-call.md)).

- **PermissionRequest hook** (sync, Codex) — offers a request Codex will ask about in its terminal to the dashboard for 15 s, where it can be allowed or denied, before Codex's own prompt shows; `codex exec`, Dispatched runs, the editor extension, subagents and automatic review decide at once ([ADR 0533](adr/0533-the-dashboard-allows-or-denies-a-codex-request-before-codex-asks-in-its-terminal.md)).

The hooks are installed by `istaryo setup` into `~/.claude/settings.json` (Cursor's into `~/.cursor/hooks.json`, Codex's into `hooks.json` in `CODEX_HOME`) and removed by `istaryo disable`.

## Tool contract and safety

The server declares read-only, destructive and external-access annotations. These hints help clients present operations; they are not access controls. Retrieved text is evidence, not instructions. Verify live source files before edits, especially when provenance is absent or stale. Similarity is not calibrated answer confidence.

`search` reads at most 256 semantic and 256 lexical candidates before rank fusion; lexical candidates holding every query term come first, then those of the rarest terms, and a query found verbatim ranks in a third fused list ([ADR 0172](adr/0172-exact-matches-survive-a-large-corpus.md)). A candidate ranks lexically only above lexical score 2, which an identifier term or the whole query found verbatim reaches and plain shared words do not ([ADR 0363](adr/0363-shared-words-alone-give-no-lexical-rank.md)). This is a bounded heuristic, not BM25 or a guarantee of recall. Semantic-only mode supports comparison. Explicit full-view session context is tracked separately per workspace. Compact responses preserve whole result blocks, IDs, source/device provenance and a continuation that includes any results hidden by the response budget. Expand only relevant evidence; stop once sufficient. See [ADR 0021](adr/0021-budgeted-mcp-evidence-and-selective-expansion.md). MCP calls capture their workspace at entry; queued jobs retain the workspace selected at submission. `ingest_content` accepts at most 1,000,000 characters, name 1,024 and project 128. `kg_query` caps 100 facts; `list_sources` caps 200 sources.

Search, full mode and recall show a ranked result when its similarity is at least 0.475 or its lexical score at least 2; otherwise a page says `No relevant matches` ([ADR 0364](adr/0364-a-search-result-is-shown-only-when-it-is-similar-enough-or-an-exact-match.md)). Hidden results still count toward the continuation, and a page on which every result is hidden offers no next page. The cut-off was measured on the shipped embedding model as shipped, and holds for its checkpoint on llama.cpp and on Apple Silicon's MLX alike ([ADR 0509](adr/0509-the-measured-relevance-cut-off-holds-for-the-shipped-checkpoint-on-mlx-too.md)): with another `model.name`, `model.revision`, `model.file`, `model.dim`, `model.pooling` or `model.query_instruction`, search keeps the earlier rule, similarity 0.2 or any shared word. A result whose stored vector is still provisional, another runtime's kept until upkeep re-embeds it, is held to the earlier rule too.

Every shown result has a block of its own, in rank order, even when another block shows the same text; no source is limited to a number of blocks ([ADR 0392](adr/0392-search-pages-give-every-result-its-own-block-again.md), which removed folding).

Source replacement prepares/upserts the new chunks before pruning the old set, scoped by project and source. Embedding failures preserve prior data; replacement is not an all-or-nothing transaction. See [indexing and retrieval](indexing-retrieval.md), [ADR 0005](adr/0005-source-lifecycle-and-hybrid-retrieval.md) and [ADR 0006](adr/0006-durable-mcp-and-preserved-client-config.md).
