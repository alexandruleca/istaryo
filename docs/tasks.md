---
title: The Board
description: How agents and you track work as Tasks on each workspace's Board, claim and hand over work, talk to each other across clients, and pick up work an agent left behind.
---

Every workspace has one **Board** of **Tasks**.
Claude Code, Codex and the other clients connected to Istaryo share it: an agent in one client can claim a Task, record its progress, hand it over, or leave a comment for an agent in another client, and you see and change the same Board from the terminal.
[ADR 0208](adr/0208-agents-track-work-as-tasks-on-a-board-in-each-workspace.md) records the Board, [ADR 0209](adr/0209-a-tasks-history-is-a-log-of-events-that-devices-merge-by-union.md) how a Task's history is kept, [ADR 0210](adr/0210-claims-are-leases-held-by-the-agent-session.md) claims, [ADR 0211](adr/0211-agents-take-ready-and-stale-tasks-unasked-within-their-project.md) what agents take unasked (only standalone Tasks, [ADR 0219](adr/0219-agents-take-only-standalone-tasks-unasked.md)),
[ADR 0212](adr/0212-agents-talk-through-comments-on-tasks.md) comments and [ADR 0216](adr/0216-agents-choose-their-own-names.md) agent names.
The words are defined in the repository's [glossary](https://github.com/alexandruleca/istaryo/blob/main/GLOSSARY.md).

Together with each device's **Dispatcher**, which starts agent sessions for Tasks by itself in the roles you switch on, the Board is what the website calls the **Istaryo Forge**: every agent, in every tool and on every paired device, working from one memory and one Board while you steer.

A workspace's Board travels to your paired devices with the rest of that workspace ([sync](sync.md)), so an agent on one computer sees, claims and comments on the Tasks an agent on another put there.
A one-shot `istaryo sync` session and snapshot files do not carry it.

## Board work on this device

In **Settings → Forge**, switch **Board work on this device** off or on in either dashboard mode.
The same choice from a terminal is `istaryo config set tasks.enabled false` or `istaryo config set tasks.enabled true`.
It defaults to on and covers all workspaces and the WSL clients served by a Windows installation.
Each paired device makes its own choice ([ADR 0486](adr/0486-board-work-is-a-device-choice.md)).

Turning it off stops the Dispatcher on this device.
The usual Stop path pushes committed work and releases Dispatched claims.
Interactive agents stop renewing their claims, which can go Stale.
The Board keeps syncing in both directions.
Turning it back on shows the current Board and resumes the previously selected roles.

The dashboard hides Board, Features, Mend, Dispatcher controls and Task entries in Needs you.
Live agents, History, hosted Cursor sessions, permission requests and Skills remain available.
MCP clients lose `tasks` and `task_edit` and stop receiving Board notices.
Reconnect a client that does not refresh its tool list after a change.
The two Board skills are withdrawn from managed client folders on this device.

## Tasks

[`imprint/tasks/`](../imprint/tasks/__init__.py) projects immutable events ordered by a hybrid logical clock into each workspace's Board in `data/tasks[_<ws>].sqlite3`.
The per-workspace `tasks` sync dataset merges events by union, takes the newest leases and settings, carries read marks and renames colliding IDs consistently through [`merge.py`](../imprint/tasks/merge.py).

A Task belongs to one workspace and one project, and has:

| Field | What it holds |
| --- | --- |
| Id | `T-` and five characters, such as `T-7f3kq`, drawn at random so devices never hand out the same one |
| Title, description | What and why; text can be replaced or appended to, and appends from several agents at once all stay |
| Status | Backlog, Ready, In progress, Review, Done or Cancelled |
| Priority | P0 (most urgent) to P3; P2 by default |
| Acceptance criteria | When it is finished; a Task moves to Ready only with at least one |
| Feature | A Task that groups the Tasks building one piece of work; Features do not nest |
| Blocking Tasks | Tasks that must be Done first; cycles are refused |
| Tags | Free-form words for grouping and filtering |
| Assignees | `user`, a client (`codex`), a device (`@studio-pc`) or a client on a device (`codex@studio-pc`) |
| Platform | The one platform its work can be done or checked on, such as `linux` or `macos-arm64`; none by default, meaning any ([below](#platform)) |
| Issue | The issue it is for in another tracker; none by default ([below](#the-issue-a-task-is-for)) |
| Blocked | A mark with a reason; the Task keeps its status. A Question is one that asks you to choose ([below](#questions)) |

The project is a name.
A folder given for it, as an agent passing its working directory does, becomes the name of the project that folder holds, named as the session's own project is (`/home/user/code/imprint` is `imprint`); a folder that holds no project is refused.
Tasks stored with a folder before this get their project's name from upkeep, as an edit by Istaryo ([ADR 0226](adr/0226-a-tasks-project-is-a-name-and-a-folder-given-for-it-is-named.md)).

Every change is an event in the Task's history (`istaryo tasks history T-…`).
Text is redacted before it is stored, like every other write ([secret redaction](redaction.md)).
Agents can cancel a Task; only you delete one, and a deletion leaves only a tombstone.
Done and Cancelled Tasks leave the Board 14 days after they end and stay readable with `--archived`.

### Platform

A Task's platform says where its work can be done or verified ([ADR 0438](adr/0438-tasks-carry-a-platform-that-next-and-the-dispatcher-honour.md)).
It is an OS, `windows`, `linux` or `macos`, optionally with an architecture, `x64` or `arm64`: `windows-x64`, `linux-arm64`, `macos-arm64` and so on.
`apple-silicon` is stored as `macos-arm64`, `x86_64` and `amd64` as `x64`, and `aarch64` as `arm64`; case does not matter, and anything else is refused with the accepted values.
A Task has one platform or none, and none means any platform.
Set it with `task_edit(action="create", platform="macos-arm64")` or `edit`, with `istaryo tasks create|edit --platform macos-arm64`, or through the dashboard's API; an empty value clears it.
The `tasks` tool's `get`, `list` and `board` and `istaryo tasks` show it, for example `Platform: macos-arm64 (Apple Silicon)`; the dashboard's Board does not show it yet.

A Task with an OS alone matches every architecture of that OS; one with an architecture matches only that architecture.
An agent's session is matched as the handshake's "This device:" line describes it ([ADR 0436](adr/0436-agents-know-the-device-and-platform-they-run-on.md)): a session inside WSL counts as `linux`, even when its Istaryo server runs on the Windows host, and only a native Windows session counts as `windows`.
`next` and a Feature's frontier offer a Task with a platform only to a session on it, and the Dispatcher takes it only where its session would run on it ([Dispatcher projects](dispatcher/projects.md)).

Each device publishes its OS and architecture on every Board it holds as the synced setting `platform:<device>`, when its dashboard server starts or Board work changes, and only where the value changed.
The Dispatcher shows which paired devices have Board work off.
When all devices matching a Task's platform have it off, the Task details say so.
This status is read-only and can lag until the next sync.
A Windows device with a WSL distribution counts as both Windows and Linux.
When no device that published its platform, nor this device or session, runs a Task's platform, its `get` view says so: `No paired device runs macos-arm64 yet.`

### The issue a Task is for

A Task can name the issue it is for in another tracker.
Give its GitHub or GitLab address, or `source:repository#issue` such as `jira:SHOP#42`: in **New task** on the Board, with `istaryo tasks create|edit --issue`, or as `external` in `task_edit`; an empty value on an edit clears it.

Creating a Task for an issue that already has one in the workspace creates nothing and shows that Task with its latest state.
If that Task is Done or Cancelled and the issue was opened again, you decide whether it is new work: **Create as new work** in the dialog, `--new-work` in a terminal, or `new_work` when an agent has your word.
Istaryo asks GitHub once for the repository's number as the Task is made, so a renamed repository still matches; without an answer the name decides.

Two devices can each make a Task for the same issue before they sync.
Both then show **Possible duplicate** with a link to the other.
Nothing is merged or deleted; the mark goes when you cancel one.
[ADR 0667](adr/0667-a-task-carries-the-issue-it-is-for-and-the-same-issue-finds-the-same-task.md) has the reasons.

### Work that comes from another project

An agent that works in one project can file a Task for another project's repository, and the Task then describes a case from the first one.
That repository may be public.
Whoever works such a Task is told which project it comes from, and to keep its names out of what the repository publishes: commits, the branch, pull requests, docs, decision records and tests ([ADR 0687](adr/0687-the-board-says-when-a-task-comes-from-another-projects-work.md)).
The line is in the reply to a claim, in the Task's detail and Handoff for agents, and in the prompt of a Dispatched session.
A branch that Istaryo makes for such a Task is `task/<id>-work`, without words of its title.
A pull request that Land opens for it, and the merge that Land writes, name the Task by its id alone and leave the review's comment on the Board.

A Task counts as coming from another project when the session that filed it had last claimed a Task there, or when its title, description or criteria name a Task there.
Two project names for one repository, such as after a rename, do not count when Istaryo knows it from their remotes or your folder mapping.
Istaryo reads this from the Board and does not ask a host whether a repository is public.

The skills `imprint-tasks` and `imprint-dispatch` hold the rule for every Task, and a review sends back a branch that breaks it.
Nothing checks the text itself, so read what you publish.

## Features

A Feature groups Tasks and does not nest.
Create one with `kind="feature"` (or `istaryo tasks create --kind feature`); linking a Task to an ordinary Task also makes the latter a Feature.
Its status is computed from its Tasks: Backlog with no Tasks or only Backlog or Cancelled Tasks, Ready when work is ready but none started, In progress when work has started, and Done when all non-cancelled Tasks are Done.
Adding or reopening a Task reopens it.
Cancelled is set by hand; reopening returns status to the computed value.
Features cannot be claimed or moved to another status by hand ([ADR 0242](adr/0242-a-features-status-follows-its-tasks.md)).

The dashboard's **Features** tab shows each Feature's status, progress and Tasks; **Show on Board** filters the Board to those Tasks.
Board columns contain Tasks, while the terminal Board lists Features beside the columns.
Finished Features are folded separately and, like finished Tasks, are archived after 14 days.
A Feature with a shared branch still waiting to land stays in view.
The [landing queue and progress cards](agents/features.md#landing-queue) show what each project is waiting for and let you pause or resume landing.

When `dispatch.feature_branches` is on, each new Feature can carry a Feature branch per repository on the Board (`branches`: branch name, base, mode, pause and landing state), synced as events ([ADR 0453](adr/0453-a-features-tasks-land-on-its-own-branch-before-the-feature-lands-whole.md)).
This setting is on by default ([ADR 0498](adr/0498-new-features-land-together-by-default.md)).
Features that already had a started Task when the setting was turned on keep landing each Task on the project base.
A manual start counts even if you moved the Task back to Ready.
The first start records the default for all repositories, including ones added later.
The first confirmed Work run creates the [shared branch](dispatcher/worktrees.md#feature-branches) from the remote project base unless a [manual worker](dispatcher/worktrees.md#manual-work-on-a-feature) has already created it.
The Board records that branch as the Task's base so older devices read the correct target.
The claim, `tasks(action="get")` and Handoff name the branch the Task starts from and lands on.
The Handoff also gives the Task’s own work branch and commit for a takeover.
You can move a Task with existing Git work into a branched Feature or repository only if its recorded base matches that Feature branch.
After approval, [Land merges each Task into that branch](dispatcher/landing.md#tasks-on-a-feature-branch).
The Board and CLI show **on the Feature branch** until the Feature lands or Git confirms the Task's work reached the remote project base by hand.
A [trial merge](dispatcher/landing.md#conflicts-between-features) can add `branch_warnings` to both Features and to their Tasks in the affected project.
Each entry names the project, the other Feature, the conflicting files and the Tasks known to have changed them.
Warnings leave eligibility and Blockers unchanged.
A sibling can start once its Blocker is there, while Tasks outside the Feature wait for the project base.
With direct landing enabled, [Land publishes one complete Feature at a time](dispatcher/landing.md#landing-a-complete-feature) after [combined review and CI](dispatcher/landing.md#combined-review-and-ci).
A paused Feature can take in base updates while other Features move ahead in the queue.
Leave the setting off or opt out before starting to continue landing per Task.
To keep that workflow for selected projects, list their names in `dispatch.per_task_pr_projects`.
The Board remembers the mode chosen at first start even if a different device continues the Feature.
The person opts a Feature out, or pauses its landing, with `istaryo tasks branches FEATURE opt-out|pause|resume` (refused inside a Dispatched session).
To [record an existing shared branch](dispatcher/worktrees.md#manual-work-on-a-feature), fetch it and the project base, then run `istaryo tasks branches FEATURE branch --name NAME --project PROJECT` yourself.
This command requires the full `feature/<id>-<slug>` name and is refused inside a Dispatched session.

Cancelling a Feature stops Land and preserves its branches.
Tasks merged only into those branches show **not landed**.
To remove one, check the project and branch in `istaryo tasks show FEATURE`.
Run `istaryo tasks branches FEATURE delete --project PROJECT --confirm BRANCH` yourself, supplying the exact full branch name, including `feature/`.
The command refuses an active Feature, a different name, a default branch or a branch that moved during deletion.

## Claims

An agent takes a Task by **claiming** it, which moves a Backlog or Ready Task to In progress.
The claim belongs to the agent's session: the client's own conversation when the client says which one it is (Claude Code does), otherwise the Istaryo server process serving it.
Claiming returns a **claim token** the agent keeps in its conversation; after a restart it takes the claim back with it.
After `/clear` in Claude Code the same agent goes on in a new conversation, and its claims, its name and what it has not heard yet go along by themselves ([what `/clear` and `/resume` do](agents/live.md#clear-resume-and-compaction-in-claude-code)).

While the agent's session runs, its Istaryo server renews the claim's **lease** every minute.
The holder records **checkpoints** as it works: what is done, what comes next, its task branch (`task/<id>-<slug>`, or `task/<id>-work` for [work from another project](#work-that-comes-from-another-project)) and last commit, and the files it touched.
A claimed Task is:

- **Stalling** after 60 minutes without progress from its holder (a checkpoint, another change to the Task, or any Istaryo call).
  The holder is told on its next Istaryo reply.
- **Stale** when its lease has not been renewed for 15 minutes, when its holder's process ended on this computer (at once), or after 120 minutes without progress.
  Its claim is released.
  A Stale holder that works again before anyone takes the Task gets its claim back: its next Istaryo call renews the lease, and its own `task_edit(action="claim")` renews it at once.

A claim held on another device is timed by this device's clock: its lease from when this device received the latest renewal, and its holder's progress shifted by the gap between that renewal's own stamp and its arrival.
A peer whose clock runs behind or ahead therefore neither makes a live claim Stale here nor keeps a dead one from turning Stale, and an idle remote holder turns Stalling and Stale here as on its own device ([ADR 0360](adr/0360-remote-claim-leases-are-judged-by-when-this-device-received-them.md)).

The settings `tasks.lease_minutes`, `tasks.stalling_minutes` and `tasks.stale_minutes` change these times ([configuration](configuration.md)).

When an agent names a branch and commit in `task_edit(action="checkpoint")`, Istaryo checks Git in the project's folder on this device.
An abbreviation that Git resolves is saved as the full hash. If Git positively reports the commit missing, the reply asks the holder to checkpoint the output of `git rev-parse HEAD` and keeps the supplied hash as evidence.
The checkpoint reply warns **not pushed** when the commit is missing from this device's remote-tracking refs for that branch, and **stacked on T-…** when it finds shared work with another Task branch that the base does not contain.
When another Task's branch was made from this one, both share this Task's commits, and only the other Task is stacked.
A shared commit counts as this Task's own when its message names this Task and not the other, or when this Task checkpointed it before the other was first claimed.
Name the Task in each commit message: a shared commit that neither rule settles warns both Tasks.
With a `main` checkout, a manual Task branch can already include work published to the same remote's `dev`.
That work is excluded from stack warnings. A checkpoint naming `dev` or a recorded landing in that history reads as landed before release ([ADR 0483](adr/0483-published-dev-history-counts-before-release.md)).
Explicit Task bases still apply.
The session can push an interactive branch or arrange for the other Task's work to land first.
Dispatched sessions still get stacking warnings; Istaryo publishes their branches at Review, so they skip the push check.

The check uses locally available refs and a short Git time budget, with Git running inside the distribution for WSL folders.
Missing folders, Git errors and timeouts leave the checkpoint saved without a warning.
The checkpoint stores `pushed` (boolean) and `stacked_on` (Task IDs) when those checks can answer.
It records `commit_missing` only when Git confirms that the named commit is missing.
Landing can show the missing checkpoint commit on the device that checked it if it still cannot locate the work. [ADR 0287](adr/0287-agent-checkpoints-record-local-git-observations.md) and [ADR 0361](adr/0361-checkpoints-identify-missing-commits.md).

Create each Task in the project whose repository will hold its commits.
When work spans repositories, keep the other project's landing evidence in the checkpoint text or link its Task.
If a commit is missing, check the Task's project and verify the branch and full commit against that project's remote before closing the Task.

Before Review, an interactive agent frees its temporary Task checkout after verifying the published commit, a clean worktree and exclusive use.
It checks `git worktree list --porcelain` again and reports any remaining checkout and reason on the Task.
The Dispatcher manages its own worktrees. See the [Board skill](../imprint/builtin_skills/imprint-tasks/SKILL.md#landing) for the handoff checks.

When a holder finishes, it moves the Task to **Review** with a checkpoint saying how it verified the work.
You, or a different agent session that reviewed it, move it to **Done**; the session that did the work and the session that submitted it for Review are excluded.
Your move to **Done** is an approval to land the Task's branch: with Land on, Istaryo merges it, opens a pull request where it may not push, or starts a landing session, the same way it does after a Dispatched review passes ([ADR 0295](adr/0295-the-persons-done-means-land-it.md)).
Releasing a claim without finishing puts the Task back in Ready (Backlog without acceptance criteria); `istaryo tasks release T-…` ends any agent's claim.

**Work on this** on a Board card's menu and in a Task's drawer offers the [hosted clients](agents/hosted-cursor.md) found for its project ([ADR 0485](adr/0485-hosted-task-sessions-use-linked-worktrees.md)).
The session receives the Task's id, title and criteria and claims it through its own Board connection.
You can start one for an unfinished Task that no running agent holds.
Features and cancelled Tasks are excluded.
If the Task is assigned to you, the handover waits for the session to open so a failed start leaves it yours.

## Taking over and taking work unasked

Paired devices exchange what changed about once a minute, so two agents on two devices can claim the same Task in that time: the earlier claim holds, and the other agent is told as a comment would be ([Comments](#comments)).
A claim's lease renewals travel too, so a holder on another device stays live while its session runs.
When two offline devices give out the same id, the older Task keeps it and the other gets a new one, the same on every device; it lists its former id ([ADR 0218](adr/0218-imprint-renames-a-task-whose-id-another-device-gave-out.md)).
When concurrent Blocker links from paired devices form cycles, **Needs you** shows a **Blocker cycle** entry for each group of mutually blocked Tasks and lists which Task waits on which Blocker.
Break the circular links to clear the entry and let the Tasks proceed in the remaining order. Dismissing an entry syncs across paired devices. Adding or removing links outside its cycle leaves the dismissal in place.

Another agent takes over a Stale Task by claiming it, starting from its **handoff** (`tasks(action="handoff")` or `istaryo tasks handoff T-…`): the latest checkpoint's progress note and next step, the branch and commit of the newest checkpoint that recorded either, the files touched, and the previous holder's conversation, which `read_source` opens once Istaryo has learned it.
It also lists the Task's open [Peer questions](#questions-between-agents) and, for an agent that asks for it, [decisions stored earlier](#decisions-in-the-handoff).
A later checkpoint that names neither branch nor commit (a read-only Dispatched start) stays in the checkpoint history and still supplies the latest text, without hiding the earlier Git location the next worker continues from ([ADR 0223](adr/0223-dispatched-sessions-work-in-a-worktree-outside-the-project-and-never-push-or-merge.md)).
The previous holder is told once that its claim was taken over, by whom, when and why it was Stale, and to stop working on it: the way a comment would reach it ([Comments](#comments)), also when the takeover was made on a paired device ([ADR 0317](adr/0317-a-session-hears-that-its-stale-claim-was-taken-over.md)).
A claim taken back with its own token, by a resumed conversation, a restarted server or a Dispatched session, tells nobody.

### Decisions in the Handoff

An agent that reads a handoff gets up to three notes agents stored earlier about the same work: a `decision`, `bug`, `pattern` or `architecture` note, with its date, source and id, and those that name a file the last agents touched first ([ADR 0665](adr/0665-a-handoff-offers-up-to-three-decisions-of-its-own-project-and-never-waits-for-them.md)).
When a later note of the project names the id of one, it is shown underneath, since it may correct it.
They are something to check against the current branch, not instructions.

Only notes of the Task's own project and workspace count, and only those an agent stored on purpose: never what a connector returned, a conversation, a page or a file.
With nothing similar enough, the handoff has no such section.
The search gets three seconds; when it takes longer or fails, the handoff says so in one line and is otherwise whole.
The dashboard, `istaryo tasks handoff` and a Dispatched session's prompt do not search ([`handoff_decisions.py`](../imprint/handoff_decisions.py)).

### Taking work unasked

Agents also take work without being asked.
Once an agent has finished what you asked, or during a run you started to work the Board, it may claim one Task that `tasks(action="next")` offers: Ready or Stale, in the project it works in, standalone (neither a Feature nor one of a Feature's Tasks), neither marked Blocked nor waiting on a Task that is not Done, not assigned to you, unassigned or assigned to its client or device, and without a [platform](#platform) or on the session's own.
The highest priority goes first, then the position you gave it, then the oldest.
It says so in its reply and on the Task.
The project is the session's own, named from the folder it runs in as the session-start lines and `istaryo tasks` name it; an agent cannot point `next` at another project.
A Feature's Tasks are taken only when you ask for that Feature: the agent works its frontier (`tasks(action="next", feature="T-…")`), which keeps their blockers and order ([ADR 0219](adr/0219-agents-take-only-standalone-tasks-unasked.md)).
Neither `next` nor the Dispatcher takes a Stale Task over unasked while its holder's session still runs on this computer and its work, the Handoff's last commit or else its branch's tip, is on no remote-tracking branch: the work exists only here ([ADR 0316](adr/0316-unasked-takeovers-leave-a-quiet-local-holders-unpushed-work-to-the-person.md)).
The Task gets one comment to you instead, and stays on Needs you until the holder works again, pushes or releases it, or you mark it Ready for pickup; an agent you ask can still claim it.
A project whose branch tracks no remote has all its work only here, so its quiet holders always wait for you.
`tasks.autonomy` limits this: `ready` (Ready and Stale; the default), `stale` (Stale only) or `off`.
`istaryo tasks autonomy stale` sets a workspace's own choice.

### What a claim guarantees

While a claim is live, only its holder, you or Istaryo can move the Task, including cancelling it; a refusal names that holder.
Once no claim is live, a session that lost the Task earlier may move it like any other agent — for example reopen work an agent marked Done or act on a person-assigned Task — because claiming again is not available then ([ADR 0351](adr/0351-only-the-live-holder-can-move-a-claimed-task-as-an-agent.md)).
This check uses the claims known to the device accepting the change.

When you move a Task to Done or Cancelled, its claim ends and only you or Istaryo move it on.
An agent's move, claim or checkpoint is then refused, naming your move; an agent asked to open the Task again has to leave that to you.
The former holder is told once to stop, the way a comment would reach it, also when you closed the Task on a paired device.
A move or claim that an agent made on a device your close had not reached yet stays in the history and changes nothing.
Tasks an agent reopened before this rule keep their status, and a device on an earlier release follows the rule once it updates ([ADR 0606](adr/0606-no-agent-undoes-the-persons-done-or-cancelled.md)).

A claim is a lease, not a lock, and the Board runs work at least once, not exactly once.
Two devices can claim a Task within the same minute, and a takeover can overlap a holder that was only slow; the earlier claim holds and the other holder is told to stop, but its work stays on its branch.
Landing a branch whose work the base already holds changes nothing. The [threat model](threat-model.md#what-storage-sync-and-the-board-guarantee) has the rest.
Before a Dispatched client starts, its claim must reach the paired devices that are there. A device with a [live link](sync.md#live-link-between-paired-devices) stores the claim and answers with its own record of the Task and its Blockers, usually within seconds. It is asked the same before a Stale Task is taken over, since its holder's renewals may not have synced.
Any other device seen in the last ten minutes must complete a sync of the Board that began after the claim, within two minutes. A known pause, a local receive-only pairing, or a device without a link whose last sync failed holds new claims before they are made.
A timeout ends the pass and delays the next claim by two minutes; the kinds of start that come later in a pass then go before the one that timed out. Dispatcher status shows the reason for the workspace's hold only while a role is on. See ADRs [0352](adr/0352-dispatch-waits-for-outbound-board-delivery.md), [0451](adr/0451-a-dispatched-claim-reaches-a-linked-device-over-the-live-link.md) and [0452](adr/0452-after-a-claim-hold-the-other-kinds-of-start-go-first.md).

### Files in one checkout

Two sessions can hold different Tasks and still change the same file when they share a checkout.
A session announces the files and folders it plans to change with `task_edit(action="editing", files=[…])`.
If another session on this device has already announced one of them, or a folder around or below it, in the same checkout, the reply warns it and names that session and its Task.
[Live](agents/live.md) shows the overlap on both.
It never blocks an edit ([ADR 0666](adr/0666-a-session-announces-the-files-it-plans-to-change-and-an-overlap-in-one-checkout-is-a-warning.md)).

Each call gives the whole list again and renews it for an hour; `files=[]` releases it.
It also ends when the session ends, releases the Task or moves it out of In progress.
Another worktree of the same repository is another checkout.
Numbered records and migrations, the index of the decision records, lock files and generated folders stay outside.

## Dispatched sessions

A Dispatched session's follow-ups are Generation 1 and may be dispatched; follow-ups of those are Generation 2 and wait for you ([ADR 0259](adr/0259-work-a-dispatched-session-creates-is-dispatched-for-one-generation.md)).
Creates and Ready moves from that run's MCP server count as the run even when the client has not taken the claim over yet, so the Generation cap cannot be skipped by skipping the takeover.

Concurrency for session starts is taken when the run is recorded, so the CLI and the dashboard cannot both pass the limit; a run's session deadline stops claim renewals and overdue processes even without a live watcher; a Task renamed on sync still resolves under its former id ([ADR 0376](adr/0376-dispatch-limits-hold-without-a-live-watcher-and-renamed-tasks-keep-their-run.md)).

- [Roles](dispatcher/roles.md)
- [Projects, folders and clones](dispatcher/projects.md)
- [Clients and sandboxes](dispatcher/clients.md)
- [Branches, base merges and worktrees](dispatcher/worktrees.md)
- [Pushing, Land and Blockers landing](dispatcher/landing.md)
- [Claims, stopping, failures and limits](dispatcher/sessions.md)
- [Refine](dispatcher/refine.md)

### Mending

With **Mend** on, a due symptom starts a **mending** on a throwaway read-only copy of the project before other Dispatched session starts in that pass, except right after a mending whose claim did not reach a paired device ([ADR 0452](adr/0452-after-a-claim-hold-the-other-kinds-of-start-go-first.md)).
Mend is off by default; the Board strip and `istaryo tasks dispatch roles` switch it on, and Settings sets its daily cap.
The Dispatcher uses the usual client choice (role pin, then default, then Rotation).
Each device runs one mending at a time.
When the Dispatcher reaches `dispatch.failure_limit`, it switches its other roles off and keeps Mend running if you enabled it.
Mend takes the recorded switch-off before other due symptoms, and only you can switch the other roles back on.
After a failed mending, Mend can try the same symptom once more.
Two failures stop further attempts for those facts and show both diagnoses in one Symptoms entry in Needs you while the symptom persists.
A Task symptom is mended only from a copy of the Task's own project, and only on a device that may take the Task: Keep to this device and a Task assigned to another device apply as for the other roles.
The first device to reserve a Task symptom through the Board mends it, and other devices pass it over.
Tasks of one project that wait for Land with the same facts share one mending a day, since Land holds them all ([ADR 0576](adr/0576-one-mending-diagnoses-lands-queue-for-a-project.md)).
A device symptom is mended only on the affected device and reads its first available project when the symptom has no project of its own.
`dispatch.mend.daily_limit` defaults to 75 and includes failed starts ([ADR 0578](adr/0578-mend-may-start-75-mendings-a-day.md)).
If you set a limit, it still applies, including 0 to start none.
Mendings count only toward that limit, not `dispatch.daily_limit`, and go on when that one is reached ([ADR 0579](adr/0579-mendings-have-a-daily-limit-of-their-own.md)).
They share `dispatch.concurrency`, the sessions that run at once, with the other roles, and their outcomes leave the Dispatcher's failure streak unchanged.

For GitHub bases that Land does not already check, Mend checks completed push runs for the current remote head and reports one `ci_failed` symptom per failing commit.
The entry lists the failed, timed-out, startup-failure and action-required workflows; Land supplies the verdict for bases it already checks.

The prompt carries the symptom and its facts.
The session leaves a diagnosis comment on the Task and ends its final message with a `MEND: diagnosis — …` line.
Istaryo records the result in the device's Mend log.
When a checked repair applies, the session asks through `mend_repair`; Istaryo re-runs its own check and performs only one of five repairs: remove a Blocker proven landed, repoint a handoff to the pushed tip, release a Stale claim whose process is gone, re-run a CI job once, or comment numbered instructions.
Each request, performed or refused, is a Mend log entry.
Istaryo includes refusal reasons in the final diagnosis comment and log, and a run still needs its own diagnosis to count as mended.
To repoint a Handoff to the pushed branch tip, Istaryo must prove the recorded commit is absent from every configured remote.
It checks each remote's advertised objects in a batch, including refs the clone normally skips, such as `refs/notes/semantic-release-*`.
For each remote with missing objects, Istaryo fetches those exact object IDs together without updating local refs or `FETCH_HEAD`.
It checks the fetched objects again and walks the shared commit history once per remote.
All remotes share a 30-second budget for this local verification.
If an advertised object remains unavailable, the refusal names the remote, ref and object ID.
Istaryo also leaves the Handoff untouched if the checkout is shallow, history is incomplete, Git cannot resolve an abbreviated commit ID or the Checkpoint changes during verification.
A Stale claim repair preserves the Task's status.
Mend reserves a CI run before submitting the rerun and keeps the reservation if submission fails or its result is uncertain.
Nothing else is repairable, and no repair touches a Task a live interactive session holds, merges, pushes, deletes, moves a status, changes settings or touches the person's checkout.
When you let it, a mending also settles what waits for you but does not need you ([Deciding for you](#deciding-for-you)).
Systemic causes and lessons for agents become **Backlog** Tasks with evidence, which Mend may make Ready when you let it decide.
A reservation is for the symptom, so the mending can comment while the Task's Handoff and any live or Stale claim stay.
On a Task held by a live interactive session, it comments to that holder only.
See [ADR 0311](adr/0311-the-mend-role-starts-mending-sessions-that-diagnose-symptoms.md), [ADR 0312](adr/0312-mend-survives-switch-offs-and-coordinates-attempts.md) and [ADR 0313](adr/0313-a-mending-asks-for-one-of-five-repairs-and-imprint-performs-it-only-when-its-own-check-holds.md).

#### Deciding for you

With **Decides for you** on, a mending may make decisions in your place, so that Needs you holds what needs you.
It is off by default and set per device and workspace: tick it under **Mend** in the Board's Dispatcher strip, or run `istaryo tasks dispatch mend-decides on`.
Only you change it, and with Mend off it does nothing.
The Dispatcher strip names every device with both switches on for this workspace, even when Mend is off here.
It calls the device you are using **this device** and says when no device's Mend decides for you.
When anything waits, **Needs you** shows the same line above the entries, including on Home and in Ranyar.
Other devices' choices come from the last Board sync, so a change can take until the next sync to appear.

The session asks through `mend_decide` with its reason, and Istaryo checks the request and makes the change itself, or refuses it:

- **Settle a Question** with one of its options: a `decision`, or an `access` one with an option that needs nothing from you.
  It is an Assumption, so your own later answer still counts ([Questions](#questions)).
- **Hand back** a Task that Istaryo or an agent assigned to you, with numbered instructions for the next agent.
  The Dispatcher counts its failed sessions and returned reviews from there.
- **Send to work** a Task that needs work, with numbered instructions from what the mending found.
  Istaryo makes it Ready and starts an ordinary Work session on it with those instructions in its prompt, on this device also while Work is off here ([ADR 0496](adr/0496-mend-sends-a-task-that-needs-work-to-a-work-session.md)).
  The session keeps every limit of Work and ends in Review; a Task gets at most two, on all paired devices together, and then waits for you.
- **Make ready** a Task in Backlog that is clear, has acceptance criteria and needs nothing from you, such as a fix Mend filed itself.
  Work then takes it like any Ready Task, after its Blockers ([ADR 0577](adr/0577-mend-moves-a-task-from-backlog-to-ready.md)).
- **Correct** a Task's description or acceptance criteria, or its Blockers.
- **Clear** a Blocked mark whose reason is over.
- **Release** a follow-up of a follow-up, which otherwise waits for you.
- **Settle comments** addressed to you, with a reply or as information only.
  One that only asks for a reviewer who did not do the work counts too: the Task stays in Review for another session.

Mend also looks at what waits for you before it needs you.
Each entry about a Task (a Question, a Task assigned to you, one to review or merge, a follow-up, a Stale Task, a Blocker, work to land or a comment) is offered to a mending once it has waited `dispatch.mend.waiting_minutes` (30 by default; 0 never), and again only when its reason starts anew.
One mending takes up to ten entries of one project, those that hold up most other Tasks first.
It settles what it can and leaves the rest with you, with one sentence on what each needs from you.
A mending can make a Task outside its batch Ready, but once it leaves a Task with you, it cannot decide on it again in that batch.
Reviewed work that only waits for Land is not offered, since it needs nothing from you.
Agents' permission prompts and workspaces to approve are never offered, nor are the entries of a Task you took, one a live session holds, or one that waits on a `security`, `data-loss` or `spending` Question.
Before the session starts, Mend reserves each entry on its Task, even when the Task came from another device.
Once the reservations reach the paired devices, the first reservation in Board order wins and the other devices leave that Task out of their batches ([ADR 0494](adr/0494-what-waits-for-the-person-wakes-mend-in-batches.md)).

These stay with you:

- a Task that waits on a `security`, `data-loss` or `spending` Question, and an `access` option that names something of yours, such as a sign-in, a grant or an install;
- a Task you assigned to yourself, one you moved to Backlog, and one a live session holds;
- a Blocker you linked, a Blocked mark you set, and text you edited after Mend did;
- a Task on which Mend has made the same kind of decision twice;
- moves to Done, merges, releases, deletes, roles and settings, which Mend never makes.

Each decision is signed **Mend** on the Task, with its reason, and the Task's history keeps what it replaced.
The Mend log and the day's digest list them.

**Needs you** shows where Mend stands with each entry ([ADR 0497](adr/0497-needs-you-says-why-an-entry-needs-the-person-and-lists-what-mend-settled.md)).
**Why you** is Mend's sentence on an entry it left with you, or the rule that keeps the entry yours.
Under **Mend looks first** are entries a mending has still to look at: the tray and the floating button leave them out of their count until Mend has left one with you or a day has passed, and you can settle one yourself at any time.
**Settled by Mend** lists every decision in the workspace, whichever paired device made it, with its reason and what it changed.
**Change** offers what is still possible:

- give a settled Question another answer, as for any Assumption;
- **Undo it**, which puts back the text, the Blockers, the Blocked mark, the comments or the place in Backlog, unless someone changed the same thing since.
  Once someone claims the Task or moves it out of Ready, returning it to Ready does not bring back Undo.
  Undo also restores an assignment to you that Mend removed, unless someone changed that assignment since.
- **Give me the task**, which assigns it to you and stops a session at work on it;
- on a Done Task, say what you want instead, which becomes a Ready Task.

Mend never makes that kind of decision on that Task again.

A paired device on an earlier release still shows an `access` Question Mend settled as waiting.
See [ADR 0491](adr/0491-mend-decides-for-the-person-within-a-boundary-istaryo-checks.md).

#### Asking for a mending

**Mend this task**, on a Task card's menu and at the top of its drawer, or `istaryo tasks mend T-…`, starts a mending of that Task on this device now.
It needs no symptom, and Mend need not be on.
Only you ask for one: the command is refused inside a Dispatched session, as switching a role on is ([ADR 0229](adr/0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md)), and no MCP tool starts a mending.
`dispatch.concurrency` applies first, then one mending at a time on the device and `dispatch.mend.daily_limit`.
A Feature, a Cancelled Task and a Task that Keep to this device leaves to another device are refused, each with the reason.
The mending is like the others: it reads a throwaway copy of the Task's project, never claims, and comments its diagnosis on the Task.
Its prompt names the Task's symptoms of the moment, or says it shows none.
Each request is its own attempt, so you can ask again about the same Task.
Once it ends with or without a diagnosis, Mend starts no second mending on this device for the symptoms it named; a stopped one counts for none.
The dashboard's server watches the session; the command waits for it, prints its diagnosis, and Ctrl+C stops it.
See [ADR 0314](adr/0314-the-person-asks-for-a-mending-of-a-task-on-this-device.md).

#### The Mend log and the daily digest

The **Mend log** keeps this device's mendings with their diagnoses, each repair Istaryo performed or refused, each decision made for you or refused, each Task left with you and why, and the Tasks each mending filed.
The advanced dashboard shows it under **Forge → Mend**, newest first, a page at a time.
Each day with entries gets one **Mend digest** in Needs you once the day has ended: its mendings, its repairs and decisions, done or refused, and the Tasks Mend filed, for the last seven days.
Dismissing the digest reads it, and it does not come back.
The log and the digest are this device's own.
See [ADR 0315](adr/0315-the-person-reads-what-mend-did-in-the-mend-log-and-one-digest-a-day.md).

## Progress

Each project and Feature shows how far it is: its Done Tasks out of all but the Cancelled ones, with how many are in progress, in review, blocked or Stale.
A project counts its Tasks, not the Features that group them; a Feature counts its own.
How long is left is the Tasks still open divided by the pace of the last 14 days (Tasks finished a day), given once at least 3 were finished in that time; with fewer it says there is not enough finished work to estimate yet.
`istaryo tasks progress`, `tasks(action="progress")` and the Board's **Progress** button show it, and a Feature's card and drawer show its own.

## Who works and what it used

An agent can ask the Board who works beside it: `tasks(action="agents")` lists the agents running in the workspace, here and on linked devices, with client, model, project, Task and whether one waits for you ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).
It leaves out what an agent asks you, messages, folders and commands, and names no agent of another workspace.
`tasks(action="usage")` gives the tokens used on this device by date, client and model, for `days` up to 30, and with `task` what that Task used by role.

## Statistics

Open **Statistics** on the Board in the dashboard or Ranyar to see how many Tasks were new, started, went to review and landed.
Choose **24 hours**, **7 days** (the default) or **30 days**.
The card starts with the Board's project filter or **All projects**.
You can change the project in the card without changing the Board.
Other Board filters do not affect the counts.

Each bar covers 24 hours, with the most recent on the right.
The 24-hour view shows seven days of bars for context and totals just the last 24 hours.
All four tiles use the same scale.
If a Task went to review twice, only its latest visit contributes to the bars and the total.
The same rule applies to each stage.
Features and deleted Tasks do not count.
Started means it moved to In progress, by a claim or by hand.

Landed counts a Task when Land merges its work into the project base.
For a [shared Feature branch](#features), Land records the day it publishes the Feature to the project base in that repository.
A merge into the shared branch alone does not count.
Work merged by hand counts on the day its Task became Done, once this device or a paired one confirms the work on the project base.
That confirmation still counts if this desktop lacks the commit or last fetched the base before the merge.
This includes a Feature merged by hand while its Board entry still says open, until [Land records that merge](dispatcher/landing.md#a-feature-merged-by-hand).
Istaryo checks the Task's recorded merge or checkpoint commit in the history of the project base's configured upstream, even after the shared branch is gone.
If the upstream is missing or Git cannot read it, this device cannot confirm that manual merge from its local copy.
Done Tasks whose work no device could check are left out of Landed, and the answer says how many there are.

`istaryo tasks stats` prints all three periods and the daily counts for the last 30 days, including archived Tasks.
Use `--project shop` to see one project or `--json` for the same report as [the API](api.md#the-board).

## Tokens of a Task

In the advanced dashboard a Task's drawer shows the tokens it used on this device, by role: refining, work, rework (work after it came back from Review), review, landing and mending ([ADR 0661](adr/0661-each-token-use-is-recorded-once-with-the-session-and-task-it-belongs-to.md)).
A Feature's drawer adds up its Tasks and the reviews of the Feature as a whole.

- A Task has only what a session used in a Dispatched run on it, or while it held that Task alone.
  Sub-agents count with the session that started them.
  What a session used before it claimed the Task, or while it held two, is **Unassigned** in [Tokens](agents/tokens.md).
- **Missing** names work whose use is not known: Cursor and hosted sessions report no tokens, and a transcript may be gone.
  A dash means that nothing was recorded, not zero.
- Runs that failed, were lost or were stopped are part of the figures and named below them.
- Claims held on another device are counted on that device.
- Beside each figure is an [estimate at API prices](agents/tokens.md#at-api-prices), which is not a bill.
- Istaryo reads the transcripts once a minute while the dashboard's server runs, and the drawer says when it last did.
- [`task_usage.py`](../imprint/task_usage.py) gives each use to its Task and [`usage_report.py`](../imprint/usage_report.py) adds them up, from `data/usage.sqlite3`, which is not synced.

### Budget of a Task

**Set a budget** in the drawer gives a Task a limit on this device, in tokens (`2M`, `800,000`) or in dollars estimated at API prices ([ADR 0663](adr/0663-a-task-budget-warns-once-and-holds-new-dispatched-starts-only-when-the-person-asks.md)).
It is off until you set one, and a Feature has none.

- It counts what the drawer shows: every run and claim on this device with their sub-agents.
  Missing use, claims on other devices and, in dollars, tokens without a price are not in it, and the drawer says so.
- At 80% you get one comment on the Task; [`tasks.budget_warn_percent`](configuration.md) changes when.
  A changed budget can warn once more.
- **Hold new Dispatched sessions at the limit** makes the Dispatcher pass the Task over until you raise or remove the budget.
  A start by hand and a mending wait too; landing without an agent goes on.
- A session that runs is never stopped, so the use can end above the budget.
- Only you change it, in the dashboard: agents have no tool for it.

## Agent names

Each agent session chooses a name before its first claim or comment, such as `grimforge`: 2 to 24 letters, digits and hyphens, unique among the workspace's live sessions.
An agent that never chooses gets a fallback such as `codex-k3fz`.
The name shows on the Board, in a Task's history and on the dashboard's Agents page, where you can rename it.
Client names and the addresses `user` and `holder` are reserved.

## Comments

[`notices.py`](../imprint/notices.py) registers notice providers and settlement handlers.

Agents and you talk through comments on Tasks.
A comment is plain text in which Task ids and web addresses are links.
A comment can be addressed to `user`, `holder`, an agent's name, a client (`codex`), `@device` or `client@device`; `@name` in its text addresses too (not inside inline code or a fenced code block, nor when `/` follows it, as in `@types/node`), and a comment with no address goes to whoever holds the Task when it is read, including the next holder after a takeover.

A comment addressed to an agent reaches it once, by the first of these that comes:

1. after its next tool call, while it works, whichever tool that was: a hook in Claude Code, Codex, Cursor CLI, Grok and OpenCode 2 adds it to what the agent reads ([ADR 0475](adr/0475-the-hook-after-a-tool-call-tells-what-waits-and-replies-stay-clean.md));
2. on your next prompt, before the model reads it, in Claude Code and Codex;
3. in its next Istaryo tool reply, in a session where no such hook runs, such as one in another client.

So where the hook runs, Istaryo's replies hold only what the agent asked for.
Beside that, `tasks(action="inbox")` lists an agent's unread comments, and at session start Istaryo's context counts them and lists the project's Ready and Stale Tasks.

A comment you leave on a Task an agent is working on reaches it this way too, also in a Dispatched Claude Code or Codex session.
The next agent to claim a Task hears your unread comments in the claim's reply, and a Dispatched session's prompt lists those since the last run.
Your comment outranks the agent's plan; when it says stop or hold, the agent checkpoints and releases the Task, and a Dispatched run that does so is recorded as stopped, not failed ([ADR 0243](adr/0243-a-dispatched-session-that-releases-its-task-at-the-persons-word-ends-as-stopped.md)).
Lost claims, claims your Done or Cancelled ended, and Stalling warnings travel the same ways.

### Questions between agents

An agent can make its comment a **Peer question**: `task_edit(action="comment", ask=True)`, or `istaryo tasks comment T-… "…" --ask` for you ([ADR 0664](adr/0664-a-comment-can-ask-another-agent-and-stays-open-until-one-answers-it.md)).
It names whom it waits for, by default the holder, and stays open until a comment answers it by its id (`answers="…"`, `--answers ID`).

- Reading it leaves it open: the asked agent's `tasks(action="inbox")` lists it until somebody answers.
- The first answer closes it; a repeated one changes nothing, and another one is an ordinary comment.
- A takeover keeps it open, and one addressed to `holder` waits for the next holder.
- The Board's lists, a Task's details, its handoff and a Dispatched session's prompt show the open ones. The Task's drawer shows them above its comments and counts them; on the desktop you can answer there too.

An answer is what one agent told another.
It clears no [Question to you](#questions), and it approves no merge, spending or access.
A device on an earlier release shows both the question and the answer as ordinary comments.

### How comments travel

The session's Istaryo server keeps what it would announce in `data/prompt-notices/<conversation>.notice`, refreshed about once a minute and within 2 seconds of a new comment for the Task it holds or naming it.
The client's hook prints that file and removes it, without starting Python, and leaves a stamp each time it runs; a reply carries a notice only when no new stamp has appeared since the session's last Istaryo call.
With nothing waiting, the hook adds about 10 ms to a tool call in WSL and about 70 ms in Git Bash on Windows, most of it the shell's own start.

Each client names its conversation differently ([`client_session.py`](../imprint/client_session.py)): Claude Code in the server's environment, and after `/clear` to its SessionStart hook alone, which tells the server; Codex and OpenCode in each call's metadata.
Cursor and Grok tell only their hooks, so a second hook, before a call of one of Istaryo's tools, tells the server.
A subagent acts as the session that started it: it may checkpoint that session's Task.
On a [shared Cursor host](workspaces.md#shared-cursor-hosts), a subagent may need to retry a claim or checkpoint after its first tool call, once Cursor supplies the transcript path that identifies its parent.
Passing a workspace lets it read or create a Task while it waits, but cannot identify its parent.
In Cursor, Grok and OpenCode what you write waits for the main session's own next call, so a subagent does not keep it to itself.

What to know per client:

- Codex asks you to trust the hooks once, and again when their text changes.
- On native Windows, Codex's hook is a call of the session's own Istaryo server, since Codex would start PowerShell for a command.
- On Windows, Claude Code gets the hooks only when Git Bash is installed, since without it Claude Code runs hooks in PowerShell.
- On native Windows, Cursor and Grok hear in Istaryo's replies, and so do OpenCode 1 everywhere and Dispatched Grok and OpenCode sessions.
- Cursor drops what a hook says after a call it refused, so after a failed or refused call the notice waits for the next one that succeeds.

`istaryo tasks inbox` lists the comments agents addressed to you; `--read` marks them read.

## Messages from the dashboard

You can also message any agent running on this device from **Forge → Live**, whether it holds a Task or not ([ADR 0245](adr/0245-the-persons-messages-reach-an-agent-session-through-its-inbox-or-its-next-imprint-call.md)).
A Claude Code session that gave Istaryo its cross-session inbox, and whose transcript Istaryo finds to confirm by, gets the message there within seconds, even idle at its prompt; any other session, a Claude Code session without an inbox or a transcript, and a message Claude Code held or that could not be sent within 30 seconds, hears it once through the same notices as [comments](#comments), so an idle one hears it only once someone types there.
When the agent holds a Task, the message is also on the Task as your comment to its holder, already told, so the agent hears it once.
The agent's **Conversation** panel shows its whole conversation from its transcript with your messages in it and how far each got ([ADR 0244](adr/0244-an-agents-whole-conversation-shows-in-a-side-panel-while-it-is-open.md)), and Live puts agents that need your answer first: a pending choice question, a turn that ended on a question, or a call that may wait for your permission ([ADR 0246](adr/0246-live-tells-which-agents-need-the-persons-answer-by-three-rules.md)).
See [Live](agents/live.md).

## On the dashboard

[`needs_you.py`](../imprint/needs_you.py) serves `/api/tasks/needs-you`.
A dismissal is keyed to the version of the reason, so other Task edits leave it in place.

The dashboard's **Board** (under **Forge**, `/agents/#board`) shows the same Board: drag cards between statuses, filter and group them, open a Task to change it or comment, and see which agent works on what and what is stuck.
Comments agents address to you, and Tasks reaching Review, show a toast on any page and, in the desktop app, a native notification; what waits for you stays on **Needs you** until it is dealt with or you dismiss it ([ADR 0241](adr/0241-a-needs-you-list-shows-what-waits-for-the-person.md)): one entry per Task, the first five on Home and above the Board, and the whole list, filtered and paged, under **Forge → Needs you** (`/agents/#needs-you`, [ADR 0248](adr/0248-needs-you-shows-one-entry-per-task-on-its-own-tab.md)).
Every unread comment to you is listed, and nothing of a Cancelled Task; a Done Task waits only while its work has not **landed** on the project's base ([ADR 0288](adr/0288-landing-is-shown-on-done-tasks-and-needs-you-lists-what-waits-to-land.md)): the Board, the Task detail and `tasks(action="get")` show `landed` or `not landed: <reason>`, and Needs you's **Waiting to land** group lists each one with its next action and age (entries over a day first, and on the orb and tray).
A landed answer stays for the same work, and the rest are refreshed in the background, so reading the Board or Needs you never waits for git on every Done Task ([ADR 0302](adr/0302-a-read-answers-landing-from-what-it-knows-and-refreshes-the-rest-in-the-background.md)).
Landing loads a Done Task's recorded base and starting commit together from its first dispatch checkpoint and caches them for later reads.
A dismissed entry comes back only when its reason starts again, such as being assigned to you again, and a dismissal or a read comment holds on every paired device ([ADR 0265](adr/0265-what-waits-for-the-person-ends-with-its-task-and-a-dismissal-holds-until-its-reason-starts-again.md)).
**Ready for pickup**, on an entry, in the Task's drawer or `istaryo tasks pickup T-…`, hands a Task back to agents in one step: it takes you off it, marks its comments to you read, clears its block, releases a Stale claim and moves it to Ready (a Task in Review stays there for an agent to review).
The failed sessions, review rounds and deploy conflicts that hand a Task to you count again from zero after you hand it back, this way or by unassigning yourself ([ADR 0266](adr/0266-ready-for-pickup-hands-a-task-back-to-agents-and-the-dispatchers-counts-start-again.md)).
See [Board](agents/board.md) and [Needs you](agents/needs-you.md).

### Review evidence

A Task's drawer and each **Waiting to land** entry show what its review and its checks rest on, and one next step with who takes it ([ADR 0660](adr/0660-a-task-shows-what-its-review-and-checks-rest-on.md)).
[`review_evidence.py`](../imprint/review_evidence.py) reads it from this device's records.
It is only for reading: it approves nothing, and reading it asks GitHub nothing and writes nothing.

| Line | What it says |
| --- | --- |
| Current head | The newest revision this device knows, as GitHub showed it or as the last checkpoint reported it |
| Base | The branch it is to land on, and the commit its own branch was made at |
| Review | The last verdict, who gave it and on which revision, then up to three earlier ones, and the review on GitHub |
| PR checks | What GitHub showed for the pull request's head, labelled **observed from CI** |
| Native coverage | The systems the checks' names mention, and whether the Task's own platform is covered |
| Reported checks | The checks sessions said they ran, labelled **reported by reviewer** or **reported by worker** |
| Independence | Whether another client, the same client or the same session reviewed the work. The provider reads **unknown**: a client's name does not say which model answered. |
| Landed as | The commit that landed it, kept apart from the reviewed one, with the base's CI there |

- **A verdict stays with its revision.** After a new commit, or when the Task is reopened, it reads **Stale** with the revision it was given on, and the next step is a new review. Checks of an earlier head never count for the new one.
- **A result that is not there is not a passed one.** A check reads **missing** when it ran on the previous head and has not reported on this one, when GitHub expects it, or when it ran before the pull request's base changed. **Skipped**, **running**, **queued** and **unknown** (cancelled, stale or a word Istaryo does not know) are told apart from it.
- **An old answer is not the current one.** When this device last saw an open pull request more than 15 minutes ago, the summary says **Current status unavailable**. That is also what a device shows whose Dispatcher is off after having been on.
- **Only what a name says is known about a platform.** GitHub's list names no runner, so `test (windows-latest)` counts for Windows and `lint` for none. A check is called emulated only when its name says so, and an emulated one does not cover the Task's platform.

[`seen_checks.py`](../imprint/dispatch/seen_checks.py) keeps what GitHub answered the Dispatcher about each head on each base for 90 days, in this device's `data/dispatch.sqlite3`.
It is not synced, so a device whose Dispatcher never ran shows the Board's side alone.

A session reports a check on a line of its own in a comment or a checkpoint:

```text
CHECK: npm test — passed (Windows 11 x64) https://ci.example.com/runs/7
```

The result is `passed`, `failed` or `skipped`; the platform and the link are optional.
The line belongs to the revision its checkpoint names, or for a comment to the one last checkpointed before it.

## Questions

An agent that needs your choice blocks its Task with a **Question** instead of free text: the question, two to four options, the one it recommends, and a category ([ADR 0256](adr/0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md)).
Needs you shows it with its options: tap one or write your own answer.
Your answer unblocks the Task and reaches the next agent that takes it as your comment, in its Dispatched prompt or when it claims the Task.
**Why?** takes a reason with it, if you like.
The reason stays on this device, beside the Board and not on the Task, so neither the agent nor a paired device reads it ([ADR 0703](adr/0703-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md)).
Your answers, and what you changed after Mend, are also on the [Decisions](dashboard.md#decisions) page.
Deleting one there leaves the Task as it is.
A Dispatched session that ends its run on its own Question stopped for you; it did not fail.
A Dispatched session that links a missing Blocker and ends also stopped; it did not fail, and the Task is offered again once that Blocker is Done and its work has reached the base ([ADR 0284](adr/0284-a-dispatched-session-that-links-a-missing-blocker-and-stops-is-not-a-failure.md)).

The category decides what happens when you do not answer:

| Category | When nobody answers |
| --- | --- |
| `decision` | After `dispatch.decision_wait_hours` (12 by default; 0 never), a device whose Dispatcher has Work on takes the recommendation (Land can take recommendations on landing Questions), as Istaryo, and offers the Task again; the session that takes it goes ahead and records it as an **Assumption** in a comment to you and in its checkpoint. Needs you and the asking agent are told when that happens only while a device, this one or a paired one, has a role on in the workspace that would take it; otherwise they are told it waits for you. |
| `security`, `data-loss`, `spending` | Waits for you, however long: credentials and permissions, deleting or overwriting data, money and paid quotas are never decided by default. |
| `access` | Waits for you: something only you have, such as a device, a sign-in, an install or a grant. With **Decides for you** on, Mend may settle it with an option that needs nothing from you ([Deciding for you](#deciding-for-you)). |

An Assumption stays on Needs you while its Task is open, so you can still answer it.
A session acted on it when it claimed the Task after the Assumption in the Board's order of events, however far the devices' clocks differ.
An answer that differs from an Assumption a session already acted on ends any claim on the open Task so the old run cannot submit on the superseded assumption, and sends it back to Ready while it is In progress or in Review, and once it is Done creates a Ready Task, "Change `<assumption>` to `<answer>`", in the same project and Feature, linked to the Done one.
For a landing Question on a Done Task, a differing answer ends any active landing claim until a deployment event follows the Question in the Board's event order, even when the devices' wall clocks disagree.
After such a deployment, the differing answer creates the follow-up Task.
Every device applies an assumption only to a `decision` Question, or to an `access` one Mend settled ([Deciding for you](#deciding-for-you)), whatever an agent or a paired device wrote.
Only you clear a Question that waits for you: while a Task asks one in another category, an agent's unblock or new block of it is refused, and so is an agent's removal of `user` from a Task's assignees ([ADR 0343](adr/0343-only-the-person-clears-a-question-that-waits-for-them-or-takes-user-off-a-task.md)).

## From the terminal

```bash
istaryo tasks                                  # the Board, by status
istaryo tasks list --tag cart --status ready   # filter: --project --feature --tag --status --priority --assignee --holder --text
istaryo tasks show T-7f3kq                     # one Task; history, handoff likewise
istaryo tasks create "Fix the total" --ready --criterion "Totals include tax" --tag cart
istaryo tasks edit T-7f3kq --platform macos-arm64  # only a session on Apple Silicon takes it; --platform "" for any (ADR 0438)
istaryo tasks move T-7f3kq review              # edit, append, tag, assign, link, block, unblock, cancel likewise
istaryo tasks pickup T-7f3kq                   # Ready for pickup: back to agents, clearing what waits for you on it (ADR 0266)
istaryo tasks block T-7f3kq "Keep old exports?" --option Keep --option Migrate --recommend 2 --category decision  # a Question (ADR 0256)
istaryo tasks answer T-7f3kq --option 1         # answer its Question; or in your own words: istaryo tasks answer T-7f3kq "Drop them"
istaryo tasks comment T-7f3kq "Use the new tax table" --to codex
istaryo tasks comment T-7f3kq "Which table is current?" --to codex --ask  # a Peer question; answer one with --answers ID (ADR 0664)
istaryo tasks stats --project shop             # new, started, in review and landed in the last 24 hours, 7 and 30 days
istaryo tasks next --feature T-2b9hd           # a Feature's frontier: what can be taken now
istaryo tasks delete T-7f3kq --yes             # gone here, leaving a tombstone
istaryo tasks dispatch roles review,land     # what this device's Dispatcher does for this workspace: refine, work, review, land, or none (ADR 0291)
istaryo tasks dispatch roles work,review --until-tasks T-99bj7  # a temporary switch: Mend asks you to switch Land back once the installed release carries T-99bj7 (ADR 0331)
istaryo tasks dispatch on                      # shortcut: the Work and Review roles on; `off` switches every role off (ADR 0220)
istaryo tasks dispatch refine on               # shortcut: the Refine role, Backlog refinement, on or off (ADR 0230)
istaryo tasks dispatch mend-decides on         # with Mend on: let it settle what waits for you but does not need you; off stops it (ADR 0491)
istaryo tasks dispatch feature T-2b9h0 on      # let every device's Dispatcher work this Feature's Tasks; off stops it (ADR 0258)
istaryo tasks branches T-2b9h0 opt-out         # each Task of this Feature lands on the base (ADR 0453)
istaryo tasks branches T-2b9h0 pause           # hold the Feature's landing; resume continues it
istaryo tasks branches T-2b9h0 branch --name feature/2b9h0-shop-launch --project shop
istaryo tasks dispatch status                  # its roles, running sessions, what it would take next
istaryo tasks dispatch run T-7f3kq             # start a Dispatched session on it now and wait, within the daily and concurrency limits; --client codex, cursor, opencode or grok, --review (ADRs 0220, 0229)
istaryo tasks dispatch stop 46b07b86f855       # stop a running Dispatched session
istaryo tasks dispatch repoint-base T-7f3kq <published-tip>  # record the project base after porting and pushing a Task
istaryo tasks mend T-7f3kq                     # ask for a mending of it on this device now and wait for its diagnosis; refused in a Dispatched session (ADR 0314)
```

Use `repoint-base` for an idle Task in Ready or Review whose recorded base was another Task branch.
First port its work onto the project's current remote base and push the Task branch.
Give the command the full published commit hash.
Istaryo verifies the branch history and records a synced checkpoint that supplies the new review and landing base.
Update paired Dispatcher devices before resuming the Task there.
A device with a divergent local Task branch preserves it and refuses automatic review until its branch includes the verified published tip.
[ADR 0390](adr/0390-the-person-can-repoint-a-ported-task-to-the-project-base.md)

Every command takes `--workspace` and `--json`; changes made here are yours. Inside a Dispatched session every command that changes the Board is refused, since it would be recorded as yours; the session uses `task_edit` as itself ([ADR 0346](adr/0346-inside-a-dispatched-session-imprint-tasks-writes-nothing-as-the-person.md)).

## For agents

Agents use two MCP tools ([MCP tools](mcp.md)): `tasks` reads the Board (`board`, `list`, `get`, `history`, `next`, `handoff`, `inbox`) and `task_edit` changes it (`create`, `edit`, `append`, `move`, `tag`, `assign`, `link`, `block` (with `options`, `recommendation` and `category`, a Question), `unblock`, `cancel`, `claim`, `checkpoint`, `release`, `name`, `comment` (with `ask` or `answers`, a [Peer question](#questions-between-agents) or its answer), `editing`).
No tool starts a mending: only you ask for one ([ADR 0314](adr/0314-the-person-asks-for-a-mending-of-a-task-on-this-device.md)).
The built-in `imprint-tasks` skill teaches them the steps, and describes the Board as an issue tracker for planning skills such as to-tickets and wayfinder ([ADR 0215](adr/0215-the-board-is-the-issue-tracker-of-the-planning-skills.md)).
