---
title: Dispatcher clients and sandboxes
---

A dispatched session receives its claim token in a prompt carrying the built-in `imprint-dispatch` skill.
The launchers in [`runners.py`](../../imprint/dispatch/runners.py) use `claude -p --permission-mode auto`, `codex exec --approve-for-me`, `cursor-agent -p --sandbox enabled --trust` and, inside Istaryo's own sandbox, `opencode run --standalone` and `grok -p --permission-mode auto` (on a Mac, in Grok's own sandbox alone) for their respective clients.
The Cursor settings copy is selected with `CURSOR_CONFIG_DIR`.

Unless you set a client's command, the Dispatcher looks for it on PATH first.
On macOS it then checks Homebrew's `/opt/homebrew/bin` and `/usr/local/bin` for every client before trying the client's installer folders or a binary bundled with a VS Code extension.
This lets the dashboard find Homebrew clients when Istaryo.app starts it with a shorter PATH than your terminal uses.

For Cursor CLI, the Dispatcher looks for `cursor-agent`, then `agent`.
It skips other programs with those names, such as Grok, and accepts a program in Cursor's install folder or one whose `--version` reads like `2026.12.14-b001b4d`.
If neither name leads to Cursor CLI, the Dispatcher tries the newest version in `~/.local/share/cursor-agent/versions`.
If that also fails, the client list names any program it found in Cursor's place ([ADR 0440](../adr/0440-cursor-cli-is-told-from-other-programs-that-take-its-name.md)).
`dispatch.cursor.command`, when set, is used as it is.

It hands Tasks assigned to no client to the clients you allow in turn, one after another, and each review to the next client that did not do the work; set `dispatch.default_client` to send every unassigned Task to one client instead ([ADR 0261](../adr/0261-the-dispatcher-hands-new-work-to-its-clients-in-turn.md)).
Each session-starting role (Work, Review, Refine, and Land's landing sessions, and Mend once it exists) may pin its own client on the Board's strip or with `istaryo tasks dispatch client <role> <client|any>`; the default is any client, by the rotation below.
A Task assigned to a client still goes there; otherwise the role's pin, then `dispatch.default_client`, then the clients in turn.
When Review is pinned to the client that did the work, the next allowed client reviews that Task, and the strip says so.
When a role's pinned client cannot run here, that role falls back to the clients in turn and the strip says so ([ADR 0261](../adr/0261-the-dispatcher-hands-new-work-to-its-clients-in-turn.md), [ADR 0298](../adr/0298-each-dispatcher-role-may-pin-its-own-client.md)).
It starts Claude Code, Codex, Cursor CLI, OpenCode and Grok, each only through a one-shot mode with an OS sandbox or a check of each action and never with a bypass flag ([ADR 0222](../adr/0222-only-clients-with-a-sandbox-or-a-check-of-each-action-are-dispatched.md)).
Dispatched OpenCode and Grok use bubblewrap on Linux and in WSL.
Istaryo hides every Windows drive and network share a WSL distribution mounts, wherever it is mounted and whether WSL uses 9p, virtio 9p or virtiofs.
Only the files WSL mounts for itself, such as the graphics drivers at `/usr/lib/wsl/drivers`, stay visible ([ADR 0690](../adr/0690-the-sandbox-hides-every-windows-share-but-those-wsl-keeps-for-itself.md)).
On Apple Silicon Macs OpenCode runs in Istaryo's Seatbelt profile ([ADR 0499](../adr/0499-seatbelt-confines-dispatched-clients-on-apple-silicon.md)), and Grok in its own sandbox under a profile Istaryo writes for the run ([ADR 0510](../adr/0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md)).
They remain unavailable on native Windows.
Clients still without a safe mode, such as Cline and OpenClaw, are listed where they are installed and never started.
Each can write in its run's temp folder, its `$TMPDIR`: Claude Code and Cursor CLI get it with `--add-dir` as a working folder of their own (Cursor CLI's sandbox otherwise refuses it), and Codex as its only entry in `writable_roots` ([ADR 0324](../adr/0324-each-dispatched-run-gets-a-temp-folder-of-its-own-on-disk.md); checked on Linux in WSL with Claude Code 2.1.332, Codex 0.171 and Cursor CLI 2026.12.02).
Codex gets no write access to the repository's git folder, which holds the settings and hooks git runs outside any sandbox; its commits go through the escalation its note asks for, which Codex's automatic review approves ([ADR 0347](../adr/0347-dispatched-codex-runs-get-no-write-access-to-the-repositorys-git-folder.md)).
Cursor CLI runs only where its sandbox can (on Linux, a kernel with Landlock; on macOS, Seatbelt, [ADR 0269](../adr/0269-the-dispatcher-starts-cursor-cli-on-macos-where-its-sandbox-runs.md); never on native Windows), with a copy of your Cursor settings that keeps its allow-list, allows Istaryo's tools and attributes no commit to Cursor; your own settings file is never written ([ADR 0247](../adr/0247-the-dispatcher-starts-cursor-cli-with-its-own-settings-in-its-sandbox.md)).
On Linux and in WSL, Cursor CLI is available only where a command in its sandbox runs and can write: once its sandbox helper's own check passes, the Dispatcher runs a command through the helper in a fresh temporary folder, which writes to `/dev/null` and to a file in that folder.
Where that command does not run, as with Cursor CLI 2026.12.15 in WSL, or cannot write, the client list shows Cursor CLI unavailable with the helper's message, and work goes to your other clients ([ADR 0547](../adr/0547-cursor-cli-is-available-only-where-a-command-in-its-sandbox-runs-and-writes.md)).

The Dispatcher checks that Cursor CLI and Codex forward `IMPRINT_WORKSPACE` and `IMPRINT_DISPATCH_RUN` to the server so it knows which run it serves ([ADR 0546](../adr/0546-the-dispatcher-starts-cursor-cli-only-when-istaryos-entry-forwards-the-sessions-run.md)).
Cursor CLI must also forward `IMPRINT_DISPATCH_DEADLINE` so the server stops renewing the claim and requests a stop at the first renewal after expiry, even without the dashboard or watcher ([ADR 0591](../adr/0591-cursor-cli-forwards-the-session-deadline-to-istaryos-server.md)).

- **Cursor CLI** forwards all three as references in `~/.cursor/mcp.json`.
  If the client list says a reference is missing, run `istaryo connect cursor` once.
  The Dispatcher skips Cursor CLI until the next check finds all three.
- **Codex** lists variables in `env_vars` in its `config.toml` (in `CODEX_HOME` when set).
  Setup includes the deadline, but the check still requires only the workspace and run.
  Run `istaryo connect codex` if either is missing ([ADR 0550](../adr/0550-the-dispatcher-checks-codexs-istaryo-entry-for-the-sessions-run-and-not-groks.md)).
- **WSL profiles registered from Windows** get the same check for Codex, in the distribution's `~/.codex/config.toml`.
  If it fails, run `istaryo wsl setup --distribution <name> --target codex` from Windows, which writes the entry and its launcher together ([ADR 0689](../adr/0689-the-dispatcher-checks-codexs-entry-in-a-wsl-distribution-too.md)).
  For Cursor CLI there, the Dispatcher checks only that an Istaryo entry exists.
  Run the same command with `--target cursor` to update that entry and its launcher.
- **Grok** uses a server Istaryo starts with the run's environment, so the Dispatcher skips the forwarding check.

On Linux and inside WSL, a Linux build of Codex runs with its network proxy and a permission profile that lets commands bind and connect on a loopback of their own, so tests that start their own local servers (Playwright, API tests) run, while the services running on your computer and every outside address stay out of reach; on Windows Codex's sandbox already allows loopback, so its command line is unchanged there, as it is for a Windows Codex that WSL would start, a Codex started through a wrapper script,
or one whose node comes from an empty or relative PATH entry ([ADR 0260](../adr/0260-dispatched-codex-sessions-may-reach-loopback-addresses.md)).

OpenCode has no sandbox, so it runs inside Istaryo's ([ADR 0448](../adr/0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md), [ADR 0455](../adr/0455-dispatched-opencode-works-on-copies-with-a-model-the-person-set.md)): on Linux and in WSL with bubblewrap (`bwrap`) installed, or on Apple Silicon with Seatbelt ([ADR 0449](../adr/0449-istaryo-starts-grok-and-opencode-only-where-its-sandbox-holds.md)).
It uses the `model` your `opencode.json` sets, and is unavailable, with the reason, while none is set or that model cannot be used.
Each session gets copies of your settings and sign-in that end with it; your own files are not changed.
An action your settings or the project's ask about for everything, such as any edit, is allowed inside the sandbox; one they single out, such as `git push *`, is refused, and what they refuse stays refused.
Your other MCP servers, and OpenCode's tools that publish pages or make pictures and videos, are off.
Istaryo's server runs outside the sandbox and reaches the session through pipes in its temp folder.
OpenCode waits about two seconds for a server's tools and then starts its first turn without them.
So before a session starts, Istaryo's server has to list `tasks`, `task_edit` and `search` inside the sandbox within that time.
When it does not, the run ends with "could not start: Istaryo's tools do not reach it: …", and its claim is released for another client.
The hourly check and the check before each claim do the same, and OpenCode leaves the client list, with that reason, until the tools come in time ([ADR 0592](../adr/0592-a-dispatched-opencode-session-starts-only-once-istaryos-server-lists-its-tools-in-time.md)).
When OpenCode cannot reach the provider of its model, it tries again by itself, so a short outage costs nothing.
After five minutes in which it only reported such failures, before the model's first answer, the Dispatcher stops the session with "could not reach the provider of its model for 5 minutes and was stopped: …".
The Task's claim is released, and the failure does not count toward handing the Task to you ([ADR 0607](../adr/0607-an-opencode-session-whose-model-cannot-be-reached-is-stopped-after-five-minutes.md)).
A model that is slow to answer is not stopped.
The Dispatcher also checks OpenCode's installer folders, such as `~/.opencode/bin`.
Use `dispatch.opencode.command` to name another location.
Once Istaryo is connected to it, OpenCode takes its turn among your clients: untick it on the Board's strip when its model is too small for your Tasks.

Grok has a sandbox and a check of each action, in which its model reviews what reaches beyond the project, but its sandbox leaves your keys, Docker and Windows programs in reach, so it runs inside Istaryo's too, in the same places as OpenCode ([ADR 0463](../adr/0463-dispatched-grok-has-a-home-of-its-own-and-borrows-the-sign-in.md)).
On a Mac, where one Seatbelt profile cannot go inside another, Grok's own sandbox holds it alone ([ADR 0510](../adr/0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md)).
Each session gets a Grok folder of its own that ends with it; your `~/.grok` is not changed.
From your settings it takes the model, the sign-in, what leaves your computer, which tools there are, and what you refuse or want to be asked about, in Claude Code's settings too.
Everything else stays behind: what you always approve, hooks, plugins, your other MCP servers, and pictures and videos.
Istaryo's server is the only one, named `imprint` in the `requirements.toml` of the session's Grok folder, where Grok starts it and no project's entry of that name replaces it.
The server runs outside the sandbox and reaches the session through pipes in its temp folder.
Grok connects twice as a session starts, once to list its tools and once to work.
Each connection gets its own pipes and the sandbox starts a spare server for a quick reconnect ([ADR 0567](../adr/0567-each-connection-to-istaryos-server-in-the-sandbox-gets-a-server-of-its-own-started-ahead.md)).
On Linux, in WSL and on macOS, the spare ends if no connection takes it within 60 seconds of its startup ping.
The sandbox then waits for the current server to end before starting a replacement ([ADR 0599](../adr/0599-a-sandbox-retires-its-unused-spare-server-after-60-seconds.md)).
On Linux and in WSL, the connector waits for the broker to confirm the pipes are its own and gives up after about 30 seconds without a fresh server.

The hourly check lists Istaryo's tools and takes Grok off the client list if either connection fails ([ADR 0568](../adr/0568-a-dispatched-grok-session-starts-only-once-grok-lists-istaryos-tools.md)).
Before a claim the Dispatcher checks Grok's sandbox, sign-in and models.
Each launch checks tools once from the session's own Grok folder, connecting twice as a session does.
Without `tasks`, `task_edit` and `search` in both lists, the run ends with "could not start: Istaryo's tools do not reach it: …" and releases its claim.
The Dispatcher then checks availability again before the next claim ([ADR 0600](../adr/0600-a-grok-launch-checks-istaryos-tools-once-in-the-session-home.md)).
An answer you gave in one of Grok's prompts stays behind too, so put a command no session may run under `[permission] deny` in `~/.grok/config.toml`.
When an action needs an approval, Grok is told that nobody can give one and goes another way.
Your sign-in is shown to the session and never copied (on a Mac, Grok's folder for the session holds a copy that goes with it), and a session never renews it, so no session runs past the sign-in's end ([ADR 0555](../adr/0555-a-dispatched-grok-session-gets-the-time-its-sign-in-leaves.md)).
When the sign-in cannot cover the [session's time limit](sessions.md#session-time-limit) plus ten minutes, Grok gets what the sign-in leaves less ten minutes.
The first line of the session's log and the Dispatcher's log give the shorter limit and the reason.
The shortest session worth starting is half an hour, or `dispatch.session_minutes` when that is shorter: the client list offers Grok while one would still fit an hour and a half from now, since a session may start any time before the next hourly check, and otherwise says when the sign-in ends.
It says to run `grok login`, or to open Grok once, only when the sign-in has ended or has less than half an hour left, because only then does a new one help.
The Dispatcher also checks `~/.grok/bin` for Grok, and you can set `dispatch.grok.command` to name another location.
Once Istaryo is connected to it, Grok takes its turn among your clients; untick it on the Board's strip to leave it out.

Before claiming work, the Dispatcher checks that the selected client command still matches the detected command and runs the client's sandbox check again where it has one.
If that check fails, the executable cannot start, or the client exits with an error on its own, the next selection and status read recheck clients at that location. This also applies to Mend.

On Linux and WSL, [Istaryo's own sandbox check](../adr/0448-a-client-without-a-full-sandbox-runs-inside-istaryos.md) uses a fresh random filename to test writes in the worktree and the run's temp folder.
If the name is already in use, the check stops and leaves the existing file alone.
At shutdown, the sandbox wakes waiting servers through temporary hard links to their pipes so it cannot recreate files in a folder a connection is removing.
Before and after a session, the sandbox removes the symbolic links that session left in its worktree's folder and beside its branch in the repository, because git run outside would write through them ([ADR 0476](../adr/0476-istaryos-sandbox-trusts-nothing-a-client-left-behind.md)).

On native Windows, Istaryo has a sandbox of its own as well, built on Windows 11's process security environments (24H2 or 25H2 with the update of August 2026 or later; [ADR 0492](../adr/0492-native-windows-has-a-sandbox-of-istaryos-own.md)).
No client runs in it yet: OpenCode and Grok on native Windows wait for runners of their own.
It writes and reads what the Linux sandbox does, reaches the internet and nothing that listens on your computer, and gets Istaryo's tools over a named pipe only that run can open.
It cannot hide the registry, so a token you keep in a Windows user variable is readable inside, though it is removed from the run's own variables: keep tokens out of user variables on a computer that runs it.
Shell hooks and Git Bash need Git for Windows 2.98 or later inside it; native `git.exe` works.
A session that moves its worktree to a branch in another folder than its own cannot write that branch, and the next start there stops with the reason until you switch the worktree back.

On macOS, the client checks use [process groups](../adr/0488-bound-macos-client-checks-with-process-groups.md) so they can end a timed-out command and its children without installing GNU `timeout`.
The [Seatbelt launcher](../../imprint/sandbox_macos.py) needs Apple Silicon, `/usr/bin/sandbox-exec` and a linked worktree with file-based Git refs.
Before a run, the Dispatcher tries the sandbox and refuses to start the client if the check fails.
OpenCode runs in Istaryo's Seatbelt profile, with a private home and private XDG folders, the worktree, its scratch folder and the parts of Git that a Task commit writes.
It cannot open applications or send Apple events, since macOS would run those outside the sandbox.
Grok runs in its own sandbox alone ([ADR 0510](../adr/0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md)): the launcher writes the run's Grok profile with the same folders, denies by path what that profile cannot leave out, and runs the check inside Grok's sandbox.
Its git works in a copy of the worktree's git folder, which goes back when the session ends, and the links and stray refs a session left where git writes are removed then.
Unlike Istaryo's profile, Grok's lets a command reach a Unix socket it does not deny by path; ADR 0510 lists that and the other gaps.
Istaryo's server stays outside and connects through named pipes, with a pair for each connection ([ADR 0592](../adr/0592-a-dispatched-opencode-session-starts-only-once-istaryos-server-lists-its-tools-in-time.md)) and the same 60-second limit on the idle spare as on Linux ([ADR 0599](../adr/0599-a-sandbox-retires-its-unused-spare-server-after-60-seconds.md)).
Hosted Grok and OpenCode sessions remain unavailable on macOS.

On 2026-12-19, on an Apple Silicon Mac with macOS 26.7.3, a real Dispatched session of OpenCode 2.5.1 in Istaryo's profile and one of Grok 1.0.116 in its own each committed on its Task branch, used Istaryo's tools and moved its Task to Review, and writes outside the worktree were refused ([ADR 0510](../adr/0510-on-a-mac-groks-own-sandbox-holds-a-dispatched-session-alone.md)).
When you sign your commits, a session's commits there are unsigned: the key is out of reach, and Deploy signs the merge.
CI runs the launcher on a Mac with a disposable repository.
The probe in `tests/test_seatbelt.py` compares a Task commit, protected paths, private files and a listener named `docker.sock` without using the real Docker daemon or client profiles.

On Windows, `istaryo tasks dispatch status` waits up to two seconds for client checks, including checks in the WSL distributions where projects live ([ADR 0307](../adr/0307-the-dispatchers-status-answers-from-what-the-device-knows.md)).
If a location's checks are incomplete, the command names it under `Client checks incomplete` (`client_checks_pending` in JSON).
The client list and predicted session starts use the locations whose checks finished, and role pin notices wait for a complete client list.

## Git-backed tests

Some tests make Git repositories in a temporary folder, push between them, rename branches or move worktrees.
Each of these moves files from one folder to another, or writes inside a new `.git` folder, and a client's sandbox can refuse that while it allows ordinary writes.
A review there cannot run those tests, so [the next review goes to another client](roles.md), and so does later work on that Task while another client is left ([ADR 0688](../adr/0688-a-review-whose-tests-could-not-run-goes-to-another-client.md)).

This is what sessions and checks have shown so far.
A client's next version can change it, so Istaryo goes by what each review reports, not by this table:

| Client | Where | Git-backed tests |
|--------|-------|------------------|
| Grok | Linux and WSL | Refused in a session in WSL on 2026-12-25: `git push`, `git branch -m` and `git worktree move` failed with "Invalid cross-device link" |
| Cursor CLI | macOS | Refused in sessions on 2026-12-25: `git init` failed with `.git/info/: Operation not permitted` |
| Cursor CLI | Linux and WSL | Ran in a session and in its sandbox alone with version 2026.12.14; some later versions start no command in WSL, and the Dispatcher then leaves Cursor CLI out |
| Codex | macOS | Ran in sessions on 2026-12-25 |
| OpenCode | Linux and WSL | Ran in a session in Istaryo's sandbox |

Nothing is recorded yet for the other clients and systems.
"Invalid cross-device link" there does not mean a second disk.
Landlock, the Linux kernel's sandbox, gives that answer to every move between folders when a program's rules do not grant such moves.
Istaryo's own sandbox on Linux allows them inside the worktree and the run's temp folder.

To keep a client away from such reviews from the start, pin Review to another client or untick it on the Board's strip.
