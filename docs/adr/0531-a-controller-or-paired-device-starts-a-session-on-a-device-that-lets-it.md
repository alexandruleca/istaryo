---
title: ADR 0531 — A controller or paired device starts a session on a device that lets it
description: From a controller or a paired device the person starts a new remote-ready session on any connected device of theirs, in a known project or in a fresh git repository under `remote.ideas_dir`, choosing the client and the first prompt; another device must first grant "Let <device> start sessions here", off by default and set only on that device, and a controller confirms each start with a passkey.
---

- Status: Amended
- Date: 2026-12-19
- Scope: built for browser controllers, directly and through a linked device, and for a paired device's own start, which the Android app sends (Task T-z9w5j, [ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md)) and a device's own dashboard too (Task T-ztesj, [ADR 0689](0689-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md))
- Amends:
  - [ADR 0252](0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md) — a second switch per paired device, "Let `<device>` start sessions here", off by default and set only on the device that would run the session, beside the switch for answering
- Amended by:
  - [ADR 0542](0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md) — a paired device's own start travels as live-link ops of its own, `start_options` and `start`, checked against the same grant, and the phone confirms each start natively
  - [ADR 0689](0689-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md) — a device's own dashboard starts sessions on another one too
- Related: [ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md) (hosted sessions and `agents.hosted_max`), [ADR 0229](0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md) (agents start no session), [ADR 0251](0251-paired-devices-show-each-others-agents-over-a-live-link.md) (the live link), [ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md), [ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md), [ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md), [ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md), [hosted sessions](../agents/hosted-cursor.md), [threat model](../threat-model.md#remote-control), Feature T-cm4yh, Artifact A-h26zc

## Context

A hosted session starts from the dashboard of the device that runs it ([ADR 0278](0278-imprint-hosts-cursor-sessions-over-acp-that-only-the-person-starts.md)), or from the **New session** that `istaryo rc start` in its terminal fills in there ([ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
Its form offers the projects that device knows a folder for.
When nothing runs and the person has an idea away from the computer, there is no session to control and often no folder for the idea yet.

A-h26zc lists new sessions from the phone among what Istaryo copies from Claude Code's remote control.
The person decided on 2026-12-19 (decision 8) that from a controller they can also start a new remote session on any connected device of theirs, in a known project or in a new idea folder.
Decision 4 has a controller confirm each start with a passkey.

Starting a session puts a new agent to work on a device.
ADR 0252's switch lets a paired device answer, message and stop the agents of the device that grants it; it covers no start.
Its invalidation conditions foresee splitting that switch when the person wants different trust for different actions.

## Decision

**Who can start, and where.**
- A controller with the `start` permission ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)), or a paired device, the Android app included, can start a new session on any of the person's connected devices.
- On the device a controller is paired with, the controller's `start` permission and its passkey are what is checked.
- Any other device must first grant **Let `<device>` start sessions here** to the device the request comes from: the paired device itself, or the device that forwards a controller's request ([ADR 0528](0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
  - It is off by default.
  - The person sets it only on the device that would run the session, as ADR 0252's switch.
  - It is not synced, and nothing a peer sends can turn it on.
  - It is separate from "Let `<device>` answer my agents": either can be on without the other.
- Two new operations, `start_options` and `start`, carry it on `/_remote` ([ADR 0529](0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md)); the live link carries them inside ADR 0535's `forward`.

**What the person chooses.**
1. The device.
2. Where the agent works: a project that device knows, or a **new idea**.
   A new idea is a new folder under `remote.ideas_dir`, by default `~/istaryo-ideas`, made a fresh git repository and named by the date and a slug of the idea's text.
3. The client, among those installed there (Cursor, Grok, OpenCode, Claude Code and Codex), its mode and model, and the first prompt.
4. From a controller, a passkey confirms the start, every time.

**What starts.**
- A hosted, remote-ready session ([ADR 0530](0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)) with its remote-control switch on ([ADR 0527](0527-remote-control-is-a-switch-on-each-agent-session.md)), which opens on the controller or device that asked.
  On another device it opens there only when that device also lets the asking device answer its agents, since the start grant does not; otherwise the page says the session started and names that switch.
- The device that runs it checks the request itself: the grant or the controller's permission and passkey, the project, the client, and `agents.hosted_max`.
- The session names who started it, as every remote action names its source.
- No agent can use `start`: no MCP tool starts a session, and a Dispatched session starts none ([ADR 0229](0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md)).

**Settled while building it** (Remote control 11, Task T-2vxtz):
- **An idea folder's name** is `YYYY-MM-DD-<slug>`: the date on the device that runs it, and up to 40 characters of the idea's text folded to lower-case ASCII letters, digits and single hyphens, cut at a word, `idea` when nothing is left.
  When that folder exists already, the next free of `-2` to `-999` is taken; a new folder is never reused.
  The folder is checked to sit right inside `remote.ideas_dir`, and a start that fails after making it removes it.
- **Idea folders on Windows** are made inside WSL, where hosted sessions run, since no hosted client runs in a folder of Windows itself.
  `~` in `remote.ideas_dir` is the home of the default WSL distribution, read from the registry so that listing what a start may choose starts no distribution, else the home of the only distribution registered; a `\\wsl.localhost\<distribution>\…` folder names its own; any other folder is refused, and the controller page says why and still offers projects.
  The repository is made by git inside that distribution, as Istaryo runs git on every WSL folder.
- **The grant is read again** for the request's own workspace right before the device makes anything: withdrawn while the request was checked, nothing starts and no folder is made, even while the grant stays on for another workspace.
- **How long a start may take.** The controller's device waits up to 90 seconds for a linked device's answer to a forwarded `start_options` or `start`, where a live-link request waits 10, and the page waits two minutes for either, on any device, since a WSL distribution may have to start first: a start given up on sooner would go through there, read as failed, and be made again.
- **Its workspace and project.** The person chooses the workspace among those of the controller's scope (on another device, those its grant brings into that scope), and the idea's session belongs to it.
  Its project is the folder's name; the folder is not mapped to the project, so it is offered later as the folder of a recent session, as any folder an agent worked in is.
- **The projects offered** are those the hosted start form offers on that device (`hosted.clients.projects`) in each workspace the request may reach, those that cannot run there now listed with why, with the clients found where each would run; in a WSL distribution that is not running, the clients Istaryo hosts are listed unchecked rather than started to look, and the start says when one is missing.
- **Who signs what.** `start_options` gives a nonce good for one start within 5 minutes; the passkey signs it with the device the controller paired with, the device that runs the session and every field of the request.
  For another device, the device the controller paired with checks the controller, the nonce and the passkey, and the other device checks its grant, as ADR 0535 splits the checks for Allow.
- **The live link** carries the start as a controller's forwarded `start_options` and `start` (ADR 0535's `forward`), checked against the new grant instead of the one to answer.
  A paired device starting a session on another from its own dashboard, without a controller, is not built yet.

## Rejected alternatives

- **New sessions only in folders the person made available beforehand.** The third version of A-h26zc proposed it. The fourth replaced it with a known project or a new idea folder, so a session can start when nothing runs and no folder exists for the idea yet.
- **Letting ADR 0252's switch for answering cover starts too.** The Feature's plan splits it instead, as ADR 0252's invalidation conditions foresee: letting a device answer an agent here does not let it start new ones.

## Consequences

- The person can start work from the phone on any of their devices that allows it, in a project or from an idea.
- A device that grants start accepts new agents from that peer, working under the client's own permission checks and answered as any hosted session is.
- Idea folders gather under `remote.ideas_dir`; the design does not say when they are removed.
- The device that runs the session must have its dashboard server running, as for every hosted session.
- An idea folder is a project of its own name with no mapping; the person maps it with `istaryo workspace map` to make it a project with a manifest name later.

## Invalidation conditions

- If the person wants agents to start sessions on other devices, this record and [ADR 0229](0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md) reopen.
- If pairs gain roles of their own (a phone, a server), the start grant follows the role, as ADR 0252's switch would.
- If idea folders must live inside existing projects or workspaces rather than in one folder per device, `remote.ideas_dir` is revisited.

## Validation

Task T-2vxtz built it for controllers:
- `imprint/remote_start.py`, and `start_options` and `start` in `imprint/remote_host.py`;
- the forwarded start in `imprint/remote_forward.py`, and the grant `lets_peer_start` in `imprint/sync_pairs.py` and `imprint/live_link.py`;
- the grant's switch on the dashboard's Live and Devices pages;
- **New session** in `viewer/remote/remote.mjs` and `viewer/remote/remote-start.mjs`.

A paired device starting a session from its own dashboard, the Android app included, is not built, so nothing tests it.

**Idea folders and requests, `tests/test_remote_start.py`:**
- `SlugTests` and `IdeaFolderTests`: hostile text (`../../etc/passwd`, absolute and Windows paths, `.git`, shell syntax, emoji, 5,000 characters) gives a slug of letters, digits and single hyphens, and a git repository right inside the ideas folder.
  A taken name gets `-2`, and a folder git cannot make a repository of is removed.
- `RequestTests`: a request names a project or an idea, a client and a first prompt; the passkey's challenge covers every field, the nonce and both devices; a nonce starts one session of its controller, within 5 minutes.
- `OptionsTests`: known projects are offered, and a stopped WSL distribution's clients are listed unchecked, without starting it.
- `StartTests`: an idea starts in its new folder with remote control on, and a project in the folder the device knows.
  A start outside the request's workspaces, for an unknown client or mode, at `agents.hosted_max`, or after the grant was withdrawn runs nothing and makes no folder.
  A start that fails removes its idea folder.
- `WindowsIdeasTests`, `DefaultDistributionTests` and `test_on_windows_an_idea_outside_wsl_starts_nothing_and_makes_no_folder`: with `sys.platform` set to `win32` and a stand-in registry, `~` is the home of the registry's default distribution, else of the only one registered, ideas are offered where they are made, and a folder of Windows itself is refused before anything is made.

**The grant read again.** `tests/test_remote_forwarding.py`, `test_a_start_whose_workspace_lost_its_grant_meanwhile_makes_nothing_while_another_keeps_it`, withdraws the grant for the request's workspace while the request is checked, with the grant still on for another workspace.
Nothing starts and no folder is made; the same request in the other workspace starts.

**How long a forwarded start waits.** `tests/test_remote_host.py`, `test_a_start_forwarded_to_a_linked_device_waits_as_long_as_a_start_may_take`: a forwarded `start_options` and `start` wait `START_WAIT`, longer than a live-link request.
No test checks the page's two minutes.

**Over the relay built from the checkout:**
- `tests/test_remote_host.py`, `test_a_controller_with_start_and_its_passkey_starts_a_session_in_a_project_or_a_new_idea`: with the stand-in for Cursor's ACP agent, a controller with `start` and its passkey starts a session in a new idea and one in a known project, and the first prompt reaches the agent.
  Without the permission, without a passkey, with a signature over another request, with a used nonce or outside its workspaces, nothing runs and no folder is made.
- `tests/test_remote_forwarding.py`, `test_a_controller_starts_a_session_on_the_second_device_only_while_it_lets_the_first_start_there`: two devices, each a process of its own.
  With only the grant to answer, a start on the second device is refused there and nothing is made.
  With **Let device-a start sessions here**, a new idea and a project start there with remote control on, named "Sam phone (remote control) via device-a".
  Withdrawing it refuses the next start.

**The page and the dashboard:**
- `viewer/remote/start.test.mjs`: which devices the page offers and why not the others; **New session** first only while no session has remote control on; the request the form sends; a started session opens only where the page may answer it.
- `viewer/remote/channel.test.mjs`: the page's start challenge matches Python's.
- `viewer/remote/browser.test.mjs`, "with no session open to remote control it offers New session first, at 390 px, and opens what it starts": in Chromium at 390 px with a virtual authenticator, the page gives the reason on a device that lacks the permission or the grant.
  The device's real remote host checks the passkey, the nonce and the request; the session's start and the linked devices are stand-ins in `viewer/remote/testdata/device.py`.
  The started session opens; a start on a linked device that lets this one start but not answer is not opened, and the page says why.
- `imprint/ui/tests/live.spec.ts`, "Devices and Agents edit the same local grant", turns the start switch on and off from Live and Devices against a mocked API.

**Platforms.**
- The Python and viewer tests ran on Linux (WSL, Ubuntu 26.04) in the Task session that built them.
- Branch tests ran the Python suite on Linux. That workflow installs no Go, so the tests that build the relay run there only when the runner has it.
- CI runs the Python suite on Linux, macOS and Windows, and the controller page's and the dashboard's browser tests on Linux, only once the Feature reaches dev. That run is still to come.
- The tests that use the stand-in for Cursor's ACP agent run on Linux only.
- The Windows idea folders are covered only with a faked platform and registry; nothing ran on Windows.
- The repository records no manual check of starting sessions in `docs/evidence/`.

**Not verified:**
- A start from the person's tablet through a local relay behind TLS, including an idea session on a second device reached through the first: checked on 2026-12-20 in Task T-3f98w ([the tablet run](../evidence/2026-12-20-remote-control-tablet.md)).
- The public relay after release: Task T-7te98.
- An idea folder made in a real WSL distribution from a Windows device.
- That nothing a peer sends can turn the start grant on: no test sends such a message. Only `sync_pairs.set_lets_peer_start` sets it.
