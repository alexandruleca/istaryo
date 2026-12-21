---
title: Release notes
description: Changes to expect when upgrading Istaryo.
---

## v1.1.0

### The public relay carries push and remote control

The public relay at `sync.quentistaryo.com` now runs the push gateway and remote control that 1.0 brought: phones are woken through `push.quentistaryo.com`, and a paired browser can drive a session over it ([remote control](agents/live.md)).
Its three instances check each other over mutual TLS and renew their certificates by themselves.

### Fixes

- **The dashboard server's log** (`imprint_ui.log`) no longer grows without limit: when the desktop app or `istaryo ui start` starts a server and the log is past 10 MB, only its last megabyte stays.
- **Update dialog:** a long line in the updater's log, such as a Windows path, no longer pushes the log, the status and the buttons past the dialog's right edge.
- **`istaryo sync` on Windows** no longer stops with a `charmap` error when its output goes to a pipe or a file: it writes UTF-8, as the Board, Artifacts and skills commands already did.

### For relay operators

- A relay cluster on one Swarm node can renew its own peer certificates with `docker/relay-host/relay-renew.py` ([how](relay-peer-tls.md#renew-automatically-on-one-swarm-node)).

## v1.0.1

### Istaryo Ranyar opens again

Ranyar 1.0.0 closed as soon as it opened, on every device: the release build removed two pieces WorkManager creates when the app starts.
Install `istaryo-ranyar-arm64.apk` from this release over it ([how](android.md#install)): 1.0.0 cannot update itself, because it closes before it looks, and installing over it keeps what the app holds.

### Fixes

- **Pairing a remote controller** no longer drops the browser now and then just after it scans the QR code, when the device looked at the pairing while recording that the browser had arrived.

## v1.0.0

### Istaryo Ranyar, on your phone and tablet

**Istaryo Ranyar** is the Android app ([install it](android.md#install)): download `istaryo-ranyar-arm64.apk` from the release and open it, on an arm64 device with Android 11 or newer.
It pairs with a laptop as any device does, by the QR or share code on **Devices and sync**, and opens only after your fingerprint or screen lock.

- **Kept on the phone, offline too:** the Board, Notes, Artifacts, core memories, skills and personas, reminders and meeting recordings, synced with your laptops.
  A Task, comment or Note saved without a connection syncs when the devices meet again.
- **Asked of a laptop:** search, Chat and Echo, and transcribing what the phone records.
  Your chats are kept on the laptop that answers them, so its **Chat** page lists them too.
- **Your agents:** the sessions running on your paired devices open as chats.
  Answer their permission requests, write to them and stop them, each confirmed with your fingerprint, once the laptop lets the phone answer its agents.
- **Start a session on a paired device:** **New session on a device** asks the device what it can start, in a project or on a new idea, and starts it there once you confirm.
  The device must allow it first, with **Let … start sessions here** in **Devices and sync**.
- **Fits the screen:** a ChatGPT-style sidebar on a tablet in landscape, which folds to icons; a rail in portrait; a bottom bar on a phone ([how](android.md#what-the-phone-does)).
  Turning the tablet keeps it open on the same page, and leaving the app locks it.

The phone keeps no memories, vectors or models and runs no coding agents.
It is not in the Play Store; every release carries the APK, signed with the release key.

### Drive your agents from a browser

A session's **Remote control** switch, on Live and in its conversation panel, lets the browsers you pair see and drive it from a phone or another computer ([Live](agents/live.md)).

1. On **Devices**, **Add a controller** shows a QR code.
2. Scan it with the phone, check that both screens show the same 6-character code, then choose the controller's permissions and workspaces ([how](dashboard.md#devices-and-sync)).
3. The controller page sets up a passkey that confirms what it does.

From there it answers permission requests, writes to a session, stops a turn and, with the **start** permission, starts a new session.
It reaches the sessions of devices linked with this one too, when they let this device answer their agents.
The relay joins the device and the browser on `/_remote` and keeps nothing of what passes ([sync](sync.md#remote-control-channel)).
Update a relay you host yourself, or turn the channel off with `istaryo relay --no-remote`.

### A Mac and your other devices share their vectors

On Apple Silicon, MLX now reads each vector where llama.cpp does, so a Mac's vectors match a Windows or Linux device's and sync keeps them ([embeddings](embeddings.md#apple-silicon-upgrades)).
After upgrading a Mac, open the dashboard: it schedules **Reindex workspace embeddings** for each workspace the earlier MLX vectors fill.
The job takes minutes and embeds nothing itself: the next sync brings a paired device's vector for each memory it holds, and upkeep re-embeds the rest.
Search uses the earlier vectors until each is replaced.
The upgrade needs macOS 14 or newer.

### Relay clusters require mutual TLS 1.3

Before upgrading a relay with `--peers`, [issue one certificate per instance and plan a cluster cutover](relay-peer-tls.md).
The previous HMAC-only peer protocol cannot join a TLS cluster.
Standalone relays and device encryption are unchanged.

### Dispatched Grok on a Mac runs in its own sandbox

On an Apple Silicon Mac, Grok could not start inside Istaryo's Seatbelt profile, because one Seatbelt profile cannot go inside another.
A Dispatched Grok session there now runs in [Grok's own sandbox, under a profile Istaryo writes](dispatcher/clients.md) for the session; OpenCode keeps Istaryo's.
Full sessions of both clients have now committed on their Task branches on a Mac.
A session's commits there are unsigned when you sign yours, and Deploy signs the merge.

### Fixes

- **A Task started by hand from a terminal** with `istaryo tasks dispatch run` reaches the other device at once, through the dashboard server's live link, where it used to wait for a sync and could time out.
- **Land** no longer spends minutes re-checking hundreds of Done Tasks it has already settled, so the Dispatcher starts the sessions it is allowed while Ready work waits.

## v0.80.0

### Use any model in Chat, Echo and recaps

**Settings → Model connections** adds a model that runs somewhere else: your own server (vLLM, Ollama, LM Studio, llama.cpp), OpenRouter, Anthropic, OpenAI or Google Gemini.
Enter its address and key, press **Test** and pick a model ([how](configuration.md#model-connections)).
No environment variables are needed.

- **Echo** can now use it too, through **Same model as Chat**. Hearing and speech stay on your computer.
- **Session recaps** can use it, chosen separately.
- **When it is away,** asleep or out of reach, the model already on your computer answers instead and the reply says so. It [never goes to another service](configuration.md#when-a-connection-is-away), and you can turn it off.
- **A server that sleeps** when idle, and says so, starts loading its model when you open Echo or ask a question.
- **Keys** are kept in your system's keychain on Windows and macOS, and in a file only you can read on Linux.

If Chat already used a company's model, Echo's **Same model as Chat** now uses it as well, where it used to refuse to start.
**What leaves this computer**, in the simple Settings under Privacy, says what goes where.

### Dictation works in the desktop app

Dictation in Notes and Chat was refused in the desktop app, with a message that blamed the Windows or macOS microphone settings even when they allowed it.
It now [opens the microphone](notes.md#dictating) there.
When the system does refuse it, **Open microphone settings** beside the message takes you to the right page, in Notes, Chat and Recordings as in Echo.

### Two designs for the Graph

**Graph settings → Design** offers [Atlas and Iris](dashboard.md#graph) in both Graph view and Star view, and this browser remembers which one you chose.

- **Atlas**, the default, groups the overview around up to seven projects that cover the most topics. **Groups** shows one of them on its own.
- **Iris** centres the graph on the item you opened, or on a well-connected node in the overview. An eye marks it, and in Star view Echo's iris follows the pointer.

**Pause motion** stops Star view's animation until you resume it or leave the page.

## v0.79.0

### Grok and OpenCode

Grok CLI is a new client, and OpenCode is now [a full one](integrations.md): both use the shared memory, their conversations are learned when a turn ends, and their sessions show on **Live** and in **History**.
Connect them with `istaryo enable grok` and `istaryo enable opencode`, in the Windows installer, or for WSL with `istaryo wsl setup --distribution Ubuntu --target grok` (or `opencode`).

- **From the dashboard:** **New session** on Live and **Work on this** on a Task start [a hosted session](agents/hosted-cursor.md) in Cursor, Grok or OpenCode, on Linux and in WSL.
  A Grok or OpenCode session runs inside Istaryo's own sandbox.
- **From the Dispatcher:** once connected, both [take Tasks in turn](dispatcher/clients.md) with your other clients, on Linux and in WSL.
  Untick them in the Board's Dispatcher strip if they should not.

### Needs you says why, and Mend can settle the rest

**Needs you** now says [why each entry needs you](tasks.md#deciding-for-you).
When you let it, Mend looks at what waits for you first and settles what does not need you, such as a Question with a safe recommendation, a notice that only informs or a Task that just needs more work.
Security, data loss, spending, matters of taste, releases and anything you assigned to yourself always stay with you.
**Settled by Mend** lists each decision with its reason, and **Change** offers what you can still do about it.

This is off until you switch it on: tick **Decides for you** under **Mend** in the Board's Dispatcher strip on each device that should do it.

### Decks and canvases in Artifacts

Agents can publish a [deck](artifacts.md#decks), shown one slide at a time with your private notes, and a [canvas](artifacts.md#canvases), a board of live screens you can pan, zoom and open at real size.
Both can be shared with a Public link and presented to people who follow along.

An older relay shows a canvas as a simpler list of its screens, so update a relay you host yourself.

### Dictation

A round microphone under a Note and beside the Chat box [writes what you say at the cursor](notes.md#dictating), in Romanian or English.
Recognition runs on your device, and in Chat nothing is sent until you press **Send**.
It uses Eek Whisper Turbo, which needs access on Hugging Face, a read token and a download of about 787 MiB.
Echo can [use the same model for your questions](live-voice.md#try-romanian-and-english-speech-recognition); that is a trial, with no promise about accuracy yet.

### New Features land together

Each new Feature now gets [one shared branch per repository](dispatcher/worktrees.md#feature-branches) by default.
Reviewed Tasks join that branch and the combined change goes through review and CI before landing on the project base.
Features already in progress keep their existing workflow, even if you moved a started Task back to Ready.
Standalone Tasks and explicit settings stay as they were.

To keep landing individual Tasks, turn off **Settings → Agents → Land each Feature as a whole** on the devices that start work, or opt out on a single Feature before its first Task starts.
The Dispatcher still needs your permission to work a Feature.

### Dispatched Grok and OpenCode on Apple Silicon

The Dispatcher can now try [Grok and OpenCode inside Seatbelt](dispatcher/clients.md) on an Apple Silicon Mac.
If the sandbox or client cannot start, the client list explains why.
Its sandbox is tested on a Mac, but full sessions of the two clients there are not yet.
Hosted sessions are unchanged.

### Land reads CI with older GitHub CLIs

With the GitHub CLI that Ubuntu 24.04 ships, Istaryo could not read the CI of a branch, so Land waited and then went ahead without it.
It now reads CI with any version.

### Stop syncing one workspace

**Stop syncing this workspace…** in a paired device's menu, or `istaryo sync end <pair-id>`, [ends the pairing of one workspace](sync.md#automatic-sync-between-paired-devices) on both devices.
Forgetting or removing a device still ends all of them.
Deleting a workspace now ends its pairings too, and on Windows the files that had to wait are emptied at once and deleted when the dashboard next starts.

Update both devices: until then, the older one shows the pairing as paused.

### Agent sessions leave nothing running

On Linux and in WSL, a session that the Dispatcher or the Agents page started now [ends with everything it started](dispatcher/sessions.md).
Recent versions of Cursor CLI left sandbox processes behind, which added up until a restart.
Those left by earlier sessions go when you restart the device.

### A mistyped workspace command changes nothing

`istaryo workspace <name>` switches only to a [workspace that exists](workspaces.md#workspaces).
It used to create one from any word and switch to it.
To create a workspace, use `istaryo workspace switch <name>`.

### Board work can be off on one device

**Settings → Forge → Board work on this device** [switches the Board and the Dispatcher off](tasks.md#board-work-on-this-device) on one device.
Its Tasks keep syncing, and your other devices keep working on them.

### Before you upgrade

- Istaryo now needs Claude Code 2.0.56 or newer: an older one would ignore its whole settings file over a hook it does not know.
- Istaryo no longer loads [code from the folder it starts in](adr/0450-istaryos-python-loads-no-code-from-the-folder-it-starts-in.md).
  A project could otherwise have run its own code as Istaryo, so upgrade if you open projects you did not write.
- A process frees the embedding model after two minutes without use, so the first search after a pause takes one to three seconds longer.
  `istaryo config set model.idle_seconds 0` keeps it loaded.
