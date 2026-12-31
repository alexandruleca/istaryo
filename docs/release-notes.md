---
title: Release notes
description: Changes to expect when upgrading Istaryo.
---

## v1.17.0

### Ranyar

- **Share an Artifact from your phone or tablet.** **Share**, at the top of an Artifact, makes a Public link to the Version you read, for 1 hour to 7 days. One of your laptops makes the link and answers its visitors, so it must be online. Ranyar takes your default device when it can, and names the one it uses. If none can make a link, it says why for each and what to do ([Artifacts in Ranyar](android.md#page-by-page)).
- **Ranyar asks for your PIN first,** unless it still counts, and shows which Version you are about to make public, for how long and from which laptop.
- **See, copy, send on or revoke your links there too.** The number beside **Share** counts the live ones. Revoking takes no PIN and works offline; a laptop stops serving the link within about a minute while both are online.

Update Istaryo on your laptops as well as Ranyar: an earlier version cannot make links for the phone, and Ranyar says so. Links made from the phone show chats a generic Istaryo card and carry no link name. This was tested on an emulator with a relay of our own, not yet on a real phone or through the public relay.

### Security

- Updated three packages with published flaws: node-tar, js-yaml and minimatch. Istaryo uses them only to build and check itself, on its own files ([security scanning](security-scanning.md)).

## v1.16.0

### Public links

- **A new look for the page your visitors open.** What you share now stands in a frame of Istaryo's own, so visitors can tell Istaryo's words from yours. A quiet line above the page replaces the orange strip. It still says that an Istaryo user shared the page, asks visitors not to enter passwords or personal details, and shows until when the link works. **Comment** is beside it ([what visitors see](artifacts.md#what-visitors-see)).
- **One dock for everything during a Presentation.** Under the page, visitors find who presents and the Chapter, a deck's slide controls, **Follow**, **Exact view**, **Ping**, **People** and **Comment**. It replaces the strips above the page, and leaves the page more room on a phone.
- **People** opens as a list over the page, and Escape closes it.
- While a visitor looks around on their own, the dock says where you are, and their page no longer moves when that line changes.
- The errors a visitor can meet, a canvas's toolbar and the panel for writing a Comment have the same new look, in light and dark.

Visitors get this by themselves on links that use the official viewer. If you run your own relay, update it. The new page was tested in Chromium at desktop, tablet and phone sizes, not yet in Safari or Firefox or on a real phone.

## v1.15.1

### Cursor and Grok

- **Fixed: your guidelines reach Cursor and Grok sessions as instructions.** Cursor showed them only as a note about Istaryo's tools, so its agents didn't follow them, and a project's own guidelines never arrived. A new conversation now starts with both ([integrations](integrations.md)).
- **Fixed: a Cursor app conversation has its name on the Agents page** and takes messages from your other devices. Before, its card could stay unnamed and refuse them.
- **Fixed: Istaryo's tools no longer wait 10 seconds in Cursor 3.36** when you have already allowed or refused them. That version sometimes calls Istaryo's server by another name, which Istaryo didn't match to your rule.

### Sessions Istaryo starts

- **Fixed: Claude Code and Codex sessions start when several versions of Node are installed.** Istaryo took the oldest one that nvm holds and then said Node 22 or later was needed. It now uses the first that is new enough, nvm's default before the others, also inside WSL ([hosted sessions](agents/hosted-cursor.md)).

### Ranyar

- The app is 0.8 MB smaller. It leaves out parts of Istaryo that only a computer uses ([the APK's size](building.md)).

The Cursor and Grok fixes were tested against what those apps send, not yet in a live conversation or with Cursor on native Windows. The smaller Ranyar was tested on an emulator, not yet on a phone or tablet.

## v1.15.0

### Agents and your answers

- **A new page, Decisions, shows what you allowed, refused and answered,** day by day, with what Istaryo learned from it. Say why when you answer or at any time later, or delete one. The page stays on this device; what Istaryo learns from it reaches your paired devices ([decisions](dashboard.md#decisions)).
- **Fixed: a subagent in the background could wait an hour for a permission nobody saw.** Claude Code shows its dialog only once Istaryo stops waiting, so Istaryo now stops after 15 seconds and the terminal asks you. To keep answering from Istaryo or your phone for up to an hour, turn on Remote control for the session ([requests](agents/live.md)).
- **Fixed: `/clear` in Claude Code no longer loses the session.** After `/clear` or `/branch` it stays on the Agents page under its new conversation, with its messages, claims and Remote control. When Istaryo cannot be sure which conversation a window is in, Remote control goes off and the terminal says so. Restart Claude Code once after the update ([live](agents/live.md)).
- **What you answer in Claude Code's own terminal is now kept too,** on this device like your answers from Istaryo, when it is certain what you chose.
- **Organize learns from what you decide.** A choice against the recommendation, an answer in your own words and a choice you repeat become recorded core memories that show the decisions behind them. Only a guideline you approve reaches your agents, and nothing learned ever allows a request ([core memories](dashboard.md#core-memories)).
- A request no longer stays in **Needs you** for up to an hour after Claude Code was killed (Linux and macOS).
- **Needs you shows an agent's request within about two seconds,** so Codex's and Cursor's short ones, which wait 15 and 10 seconds, can still be answered there.
- **Start a session on another of your computers from Live.** **New session** beside its name offers that computer's projects and agents, once it lets this one start sessions there ([live](agents/live.md)).
- **`istaryo rc take` opens a Claude Code or Codex conversation that ended in your terminal** on the dashboard. Write the next message there and it goes on as a hosted session.
- Live says when a background subagent waits for you in the terminal.
- **Needs you** says "1 answer" and "1 comment" when there is only one, and so do the Board's counts.
- In Grok, a notice is no longer lost after a failed call with a long error.

### Ranyar

- **Choose how long the PIN counts,** from every time to four hours, in **Settings → PIN**. It stays 30 minutes unless you change it ([unlock](android.md#unlock)).
- **Control each laptop's Dispatcher from Ranyar's Agents page:** its roles, clients and limits. Turning something on or raising a limit takes your PIN, and switching off does not. The laptop must let this phone control its Dispatcher, under **Devices** ([what the phone does](android.md#what-the-phone-does)).
- **Ranyar tells you when a visitor comments on an Artifact** you shared through a Public link, and opens the Artifact from there. The notification never holds the visitor's words or name ([a visitor's Comment](android.md#a-visitors-comment)).
- **Notifications show no text of yours on a locked screen,** whatever Android's own setting says ([what the lock screen shows](android.md#what-the-lock-screen-shows)).
- **Android's Back goes back inside Ranyar first,** and leaves the app only from a page that has no Back.
- Fixed: a tapped notification could open Devices instead of what it was about, when Android had stopped Ranyar under its lock screen.

### Connectors

- **Let agents ask to change something in a connector**, such as writing a draft or moving an event. It is off until you turn on the switch under that connector in **Settings → Connectors**. You then see each change in full, in Needs you or in Ranyar, and approve it once. Automode and "always allow" never answer for you, and agents still cannot send mail or delete events ([how it works](connectors.md#let-agents-ask-to-change-things)).
- **Use a connector from your other computers.** Sign in to Gmail, Google Calendar or an MCP server on one computer and turn on **Let `<device>` use my connectors** there, under **Devices**. Agents on that paired computer can then read through it, while your sign-in stays where you made it ([how it works](connectors.md#use-a-connector-from-another-device)).

### Dispatcher

- **Change a paired device's Dispatcher from here.** Choose the device in the Board's Dispatcher strip to switch its roles, pin its clients and set its limits, once that device lets this one control its Dispatcher. Changes apply in the order you made them, and whole or not at all.
- **A review that cannot run a change's tests goes to another client or device,** instead of sending finished work back. It comes to you with the reason when none can run them. This also holds for the review of a whole Feature, and later work on such a Task goes first to a client that can run them.
- **Codex in a WSL distribution** that needs `istaryo wsl setup` again is now named, instead of starting sessions that do not know their run.
- **Fixed: two decision records with one number** when a review had merged the base in before the work landed.
- A checkpoint no longer says that a Task is stacked on another one that was branched from it.
- The base of a Task that the Dispatcher skips is fetched at most once a minute.
- **Fixed: a change to the Dispatcher that failed halfway** could leave some settings changed and others not. It now applies whole or not at all.

### Dashboard

- **Only your own dashboard can change, snooze or cancel your reminders.** A page opened without the desktop app or `istaryo ui open` shows them and says how to open it again.
- Dictating into a Note you just opened goes on at the end of its text, unless you place the cursor somewhere else.
- **Echo's steps say when a call did not work,** such as "Saved no memory", instead of claiming that it did.
- Steps folded into one line in Chat say how many of them failed.
- Notices can be read in the dark theme, and the answer field in **Needs you** fits a phone.
- The simple dashboard says what Echo did when it wrote a Note, read a skill or prepared a copy, instead of "Looked something up".
- **Fixed: when you add a controller,** the name it suggests no longer comes back after you cleared it to type your own.
- A Public link whose owner is offline says that it opens again once a computer that serves it is back.

### Privacy and security

- **A hosted Cursor session can no longer change your Cursor settings**, even after another program saves them. What you **Always allow** there is added to Cursor's allowlist by Istaryo, exactly as you saw it ([Cursor's sandbox](agents/hosted-cursor.md#cursor)).
- **Fixed: Wipe workspace in the dashboard wiped the active workspace, not the one you chose.** This affected v1.14.0 and earlier; until you update, use `istaryo wipe --workspace NAME` ([wiping](workspaces.md#wiping)).
- `istaryo wipe --all` also removes your answers to agents, Organize's proposals and unfinished sync downloads, ends the sync of the workspaces it removes, and says what stays.
- Agents are told when a Task comes from another project's work, so that they keep that project's names out of the repository. The branch, pull request and merge Istaryo makes for it no longer show its title or review.
- Where a workspace is required, Istaryo's hooks for Cursor, Grok and OpenCode leave no trace of a session in a folder without one.
- Confined sessions in WSL no longer see Windows network shares, or drives mounted under a tag, wherever they are mounted.

### Workspaces

- **Deleting a workspace now deletes its chats too**, with their files and its agent sessions, after telling you how many. Wiping a workspace keeps them. In a script, `istaryo workspace delete NAME` now needs `--force` ([deleting a workspace](workspaces.md#deleting-a-workspace)).
- **Fixed: on Windows, switching or adding a workspace could fail with "Access is denied"** while an agent's session read the list of workspaces. Rarely, the list could also be read as empty and saved without your other workspaces, or a setting saved without the others. Istaryo now waits for the file, and never overwrites a list it cannot read.

### For whoever looks after a server

- The server's log says when a live link with a paired device stays down, why, and when it is back.

## v1.14.0

### Agents

- **Ask an agent to write a Note or to remind you.** "Put that in a Note" and "remind me at six to call the bank" now work in Claude Code, Codex and every other connected agent. The Note and the alert say which agent it was. Agents cannot change or delete a Note, and can only take back reminders that agents set ([what they can do](mcp.md#notes-and-reminders)).
- **Agents see who works beside them.** An agent can list the agents in its workspace, here and on your linked devices, and read what tokens were used there ([on the Board](tasks.md#who-works-and-what-it-used)).
- **Fixed: a reminder could ring up to a minute late** when something other than the dashboard had set it.

## v1.13.0

### Workspaces

- **Ask for a workspace about one subject.** Tell an agent or Chat "make a new workspace with everything about the payment gateway". It finds what belongs there and shows you the list in **Needs you**, in Chat or in Ranyar. Untick what does not belong and approve the rest. Nothing is created or copied before that, and the originals stay ([how it works](workspaces.md#ask-an-agent-for-a-workspace-about-a-subject)).

### Security

- **More kinds of secrets are hidden before anything is stored.** Istaryo now also recognises a password in a command, a sentence, XML or a cookie, password hashes, tokens of Atlassian, Grafana, Vault and New Relic, payment card numbers and IBANs ([what the rules find](redaction.md#what-the-rules-find)). To clean what was stored before, look at `istaryo scrub` first, then run `istaryo scrub --apply`. What it hides cannot be brought back.
- **An Artifact's page can no longer send what it holds over WebRTC** in Chrome, Edge and the desktop app. Firefox and Safari do not know the setting yet ([the sandbox](artifacts.md#the-sandbox)).

### Network

- **Fixed: with a proxy set, Istaryo's own database could look down.** Requests to the database, the dashboard and a model on this computer now go there directly, so a proxy no longer sees them either. Other addresses still use it.
- **Offline now covers folders on other computers, on Windows.** With `network.offline` on, Istaryo no longer opens a path such as `\\server\share`, unless its installation, its data or your project is there ([offline](installation.md#keep-istaryo-offline)).
- On Windows, an agent can publish a file from another computer only if its project is on that share.

## v1.12.0

### Ranyar

- **One Settings page.** Who answers, Echo, Google Home, notifications, appearance, the PIN and updates are in one list that says how each stands now, with a search and switches for Listen Echo and the floating button. **Devices** keeps your laptops. Open it with the gear, or under **More** on a phone ([Settings](android.md#page-by-page)).
- **Fixed: choosing Echo's voice left a blank screen.** So did choosing where Echo shows, the theme, the size and the default device. The page had moved off the screen.
- **Write to an agent while its laptop is away.** The message box stays open when the connection drops. What you send waits above it, where you can change or remove it, and goes by itself, once and in order, when the laptop is back. The laptop needs this release too for a message to count as your own words after it waited ([Agents](android.md)).
- **Your own model server can answer Chat and Echo first,** while a laptop only searches your memory for it. The laptop answers when the server is away, and does whatever has to be done, such as reminders. This is on by itself for a server on your own network; turn it off in **Settings → Who answers** ([a server of your own](android.md#a-server-of-your-own)).
- **Echo over other apps goes on where you left off,** instead of starting over each time its window closes. Say "start over" for a new conversation ([over other apps](android.md#echo-over-other-apps)).
- **Ask how warm a room is in your own words:** "how warm is it in the bedroom", "bedroom temperature" or "is it cold in the kitchen". Temperature sensors answer too, once you share them with **Settings → Google Home → Change what Ranyar may use** ([heating](android.md#heating)).
- **More of your Google Home:** plugs, fans, air conditioners, televisions, blinds and robot vacuums do what you say, and Echo tells you how washing machines, ovens and sensors are. It needs the unlocked app, and **Change what Ranyar may use** once ([other devices](android.md#other-devices)).
- **Fixed: "turn off the bedroom lights" left out a lamp on a smart plug,** and naming that lamp switched another light in the room. A plug with "lamp" or "light" in its name now counts as a light, and a lamp that Ranyar does not know changes nothing ([lights](android.md#lights)).
- **Play music on a speaker group** whose name ends in "speakers": "play some jazz on the home speakers" ([music](android.md#music)).
- **Ask whether the front door is locked, the garage closed or the alarm on,** and have Echo lock, close or arm them. It never unlocks or opens anything and never turns an alarm off, and it says so when a device does not confirm. It needs the unlocked app, and **Change what Ranyar may use** once. Ranyar still never sees your cameras ([locks, doors and alarm systems](android.md#locks-doors-and-alarm-systems)).
- **Fixed: Ranyar closed, and a recording ended, when Android took the memory of its page.** Now only the page opens again.

### Artifacts

- **Agents make an Artifact only when you ask for one.** Until now they published every page, report, diagram or mockup as an Artifact by themselves. To have that back, run `istaryo config set artifacts.first_pick true`. New agent sessions follow the setting at once; the rules in a client's instructions file follow the next time setup or `istaryo connect` runs ([settings](artifacts.md#settings)).

### Learning from Codex

- **Fixed: some Codex conversations were never learned.** `istaryo learn` failed on a whole conversation when Codex had written its reasoning as null.
- **Fixed: a Codex thread that you took back to an earlier point lost everything before that point.** It is now learned whole, without the part you took back ([what is learned](workspaces.md#learning-needs-no-root)).
- After the update each device reads all its conversations again, once. What did not change keeps its embeddings and tags.

### Dashboard

- **Fixed: slow Board and Features pages, and "Local service is unavailable" now and then.** On a large Board every open window read and sent all of it every five seconds, and a background check read it again for each finished Task. Now the Board is read again only when something on it changed, and the two pages get about a seventh of the data ([how pages stay quick](architecture.md#pages-that-answer-while-the-server-is-busy)). The first Needs you after a start still takes a while on a large Board.
- The Board's search still finds finished Tasks by their description and acceptance criteria. They appear a moment after the open ones.

### Security

- **Updated the packages with a fix among those that the project's own security scan listed.** Three findings have no fix yet ([which ones, and why Istaryo does not reach them](security-scanning.md)).

### For scripts

- `GET /api/tasks/board` and `GET /api/tasks/features` no longer carry comments, Questions and checkpoint notes, nor the description and criteria of a finished Task. `GET /api/tasks/{id}` has all of it ([API](api.md#the-board)).

## v1.11.0

### Ranyar

- **One PIN lets Echo answer over other apps for half an hour,** also when its window closed in between. Locking the device ends it. Opening Ranyar and acting on agents ask as before ([over other apps](android.md#echo-over-other-apps)).
- **Fixed: Echo over other apps never reached your laptops** and said that none is reachable. Now one that is online answers there, as it does in Ranyar.

### What a review rests on

- **A Task shows what its review and checks rest on,** and so does each "Waiting to land" entry: which commit was reviewed, what CI showed for it, what the reviewer reported and who takes the next step. After a new commit the old verdict is marked stale, and earlier green results no longer count ([review evidence](tasks.md#review-evidence)).

### What work costs

- **A Task shows the tokens it used** on this device for work, rework, review and landing. It says what is missing and estimates the cost at API prices; it is not a bill ([tokens of a Task](tasks.md#tokens-of-a-task)).
- **Live and History show which session started which sub-agents** ([who started a session](agents/live.md#who-started-a-session)). **Tokens** shows what the last 7 days were for, including what belongs to no Task.
- **A Task can have a budget** in tokens or estimated dollars. You get one comment at 80%, and new Dispatched sessions can wait at the limit if you choose ([budget of a Task](tasks.md#budget-of-a-task)).

### Agents that work together

- **Agents can ask each other questions on a Task.** A question stays open, even through a takeover, until someone answers it. An answer never approves anything ([questions between agents](tasks.md#questions-between-agents)).
- **A handoff brings earlier decisions.** The agent that takes a Task over sees up to three from the same project, to check against the current code ([decisions in the Handoff](tasks.md#decisions-in-the-handoff)).
- **Agents that announce changes to the same files in one checkout are warned about each other** ([files in one checkout](tasks.md#files-in-one-checkout)).
- **One issue, one Task.** Creating a Task for a GitHub or GitLab issue that already has one shows you that Task instead of making a second ([the issue a Task is for](tasks.md#the-issue-a-task-is-for)).
- **Stop run says what it will end** and asks first, also on the Board and in Ranyar. It names the sub-agents in use, and what came of it is recorded. Other sessions in the folder keep running.

## v1.10.0

### Ranyar: talk with Echo

- **Talk is a conversation now.** Echo listens, answers aloud and listens again until you say goodbye. It waits when you pause in the middle of a sentence, and speaking over it stops it ([talk with Echo](android.md#talk-with-echo)).
- **Echo has its face in Ranyar,** beside the conversation on a tablet and above it on a phone. Choose Echo, Iris or Kai in **Devices → Echo's voice**.
- **Echo comes over the app you use.** Make Ranyar Android's default assistant, and the assistant's gesture brings Echo as a card, on the whole screen or in the corner beside the app. Pick one in **Devices → Echo over other apps** ([over other apps](android.md#echo-over-other-apps)).
- **"Listen Echo" calls it from across the room** while the device charges. It is off until you turn it on ([Listen Echo](android.md#listen-echo)).
- **Its own voices** speak English and Romanian on the device, once you download them: 399 MB, over Wi-Fi ([Echo's voices](android.md#echos-voices)). Until then it speaks in Android's voice.
- **Ask what is going on:** what your agents do, what needs you, what is due and what you decided. Echo can also take a note, set a reminder and add a Task ([ask Echo](android.md#ask-echo)).
- **When it cannot do something, it says so** instead of claiming that it did.

### Your Google Home

- **Lights by voice.** Connect Google Home in **Devices**, then say "turn off the kitchen lights" or "dim the bedroom to 40 percent" ([lights](android.md#lights)).
- **Heating by voice.** "Set the heating to 21 degrees" sets a thermostat, from 5 to 30 °C, and "what is the temperature in the bedroom?" reads one ([heating](android.md#heating)).
- **Music on your speakers.** "Play Christmas songs on the kitchen speaker" is passed on to that speaker's Google assistant. Echo cannot see whether it plays, and says so ([music](android.md#music)).
- Until Google has approved Ranyar, only the accounts on its test list can connect.
- Your words are matched to a device by fixed rules on the phone or tablet, never by a model.

### Chat without a laptop

- **A model on the phone or tablet itself** can answer Chat while no laptop is reachable, also without a network. It is a download of 1.3 GB ([on this device](android.md#chat-without-a-laptop)).
- **Long chats stay whole.** The model reads the newer part word for word, notes on the older one, and the older messages that fit your question.

### "Listen Echo" instead of "Hey Echo" on the computer too

- The phrase changed everywhere, so that Echo no longer answers to words meant for another assistant. If you had it on, it stays on with the new phrase.

### Talking to Echo on the computer

- **Noise no longer holds a question open.** In hands-free, Echo now tells speech from a fan, a keyboard or music, so it answers sooner in a noisy room and starts fewer questions by itself ([hands-free](live-voice.md#talk-wait-and-stop)).
- **Echo can wait while you think.** Turn on **Let me finish** in **Settings** (**Wait when you are not done** in the advanced dashboard), a download of 31 MB, and a pause in the middle of a sentence ends far fewer questions. Some finished ones then wait up to two seconds.

### Artifacts

- **The library opens faster:** it loads in pages, on the desktop and in Ranyar.
- **Artifacts nothing changed for 30 days move to an Archive.** Nothing is deleted. Pinned ones, those with an open Comment and those with a live Public link stay where they are ([the Artifacts page](artifacts.md#the-artifacts-page)).

### Privacy and separate setups

- **Romanian personal numbers (CNP) are hidden** before anything is stored or sent to a model. For what was stored before, run `istaryo scrub --apply` ([what the rules find](redaction.md#what-the-rules-find)).
- **Keep Istaryo off the network** with `istaryo config set network.offline true` ([offline](installation.md#keep-istaryo-offline)).
- **Two installations on one computer** stay apart, each with its own client profile, command and ports ([two installations](installation.md#two-installations-on-one-computer)).
- **Use Istaryo only where you say:** in folders with a workspace, or learn only the folders you choose ([workspaces](workspaces.md#use-istaryo-only-where-you-say)). A session can also be locked to its workspace.
- The database no longer sends usage statistics.

### Smaller changes

- Conversations are learned a minute after the agent's last reply, with much less work for the computer.
- On Windows, conversations with a path beyond 260 characters are learned too.
- A purged conversation leaves nothing behind.
- Setup follows `CLAUDE_CONFIG_DIR`, and creates no PowerShell profile where scripts may not run.
- [EmbeddingGemma 2](embeddings.md#embeddinggemma-2) can replace Qwen for search on Linux, and on Windows with a GPU. Qwen stays the default.
- Setup updates llama.cpp, except on Windows without a GPU, so the first start after the update takes longer.

Only the lights were tried in a real home. Echo's voices, the conversation, Echo over other apps, the heating, the music and the new phrase were tested with automated tests and in a browser, not yet on a phone or tablet.

## v1.9.1

### Ranyar: a floating button over other apps

- **A small Istaryo button can stay at the edge of the screen** while you use other apps, like the desktop app's floating orb. Tap it to open Ranyar, talk to Echo, start a recording or see your agents ([floating button](android.md#floating-button)).
- **It is off until you turn it on.** Open **Devices → Floating button** in Ranyar, turn on **Show it over other apps**, then allow Ranyar in Android's **Display over other apps** list.
- **It counts what needs you.** The number shows the notifications that came since you last had Ranyar open, and the button then leads to **Needs you**.
- **While a meeting is recorded** it has a red rim, and **Stop recording** ends the recording without opening Ranyar.
- **Ranyar still asks for its PIN** whenever the button opens it. The button shows no names or messages, and it is not on the lock screen.
- Drag it to move it. It slides to the nearer edge and keeps its place after a restart.
- While it is on, Android shows a silent notification with **Turn off**.

It was tested on an emulator with Android 16, not yet on a phone or tablet.

## v1.9.0

### Connectors: your mail and calendar for your agents

- **Sign in once, and every agent on that computer can read from it.** Open **Settings → Connectors** and add Gmail, Google Calendar or an MCP server by its address. Claude Code, Codex, Cursor and the other connected apps then read from it through Istaryo, Claude Desktop and ChatGPT desktop included ([connectors](connectors.md)).
- **Each workspace has its own connectors**, so an agent that works in one client's workspace does not reach another client's mail. Turn on **Shared with all workspaces** for one that every agent may use ([one workspace or all](connectors.md#one-workspace-or-all-of-them)).
- **Several accounts of one service** work side by side, each under a name of its own, such as "Gmail" and "Work mail".
- **Agents can only read.** They cannot send, change or delete anything through a connector, and sessions the Dispatcher starts cannot use one.
- **For Google you make a client of your own first**, one for each account and for both services together. The dialog has the steps, and it takes a few minutes ([Gmail and Google Calendar](connectors.md#gmail-and-google-calendar)).
- **Istaryo does not learn what a connector returns.** Your agents' own replies are learned as usual, including what they tell you from your mail. The sign-in stays on that computer, in its keychain on Windows and macOS.
- A mail can hold instructions meant for an agent. Keep your client's approvals on in a session that reads mail ([what to watch for](threat-model.md#connectors)).
- This is the first version. Signing in to Google was tested against a stand-in, not yet with a real Google account.

Restart your agents' sessions after the update, so that they see the new `connectors` tool.

### What your devices may do, in one place

- **Devices** now shows each paired device once, with its workspaces together. Open **What `<device>` may do here** below its name to see what you allow it, each switch with its own explanation ([paired devices](dashboard.md#devices-and-sync)).
- The long list of switches on **Live** is gone. Live names the devices you let act on this one, with a link to Devices. The automode notice and its **Turn off** stay there.
- Nothing you allowed has changed.

### Smaller changes

- Text from some PDFs, tables above all, keeps spaces between words that were lost before.
- The PDF reader no longer has a flaw that let a crafted file keep it busy (CVE-2026-150312).

## v1.8.0

### Ranyar: links, text and dictation

- **Links open.** A link to an Artifact, a Task or a Note opens on Ranyar's own page, also when an agent gave the laptop's own address, such as `http://127.0.0.1:8420/…`. Any other web link opens in your browser. An address that only your laptop can open says so and offers to copy it ([links](android.md#links)).
- **Select and copy text** in Ask and in agent sessions. The page no longer drops what you selected while a reply is still being written. Hold a link to open, copy or share it, and tap the copy icon under a message to take all of it.
- **Dictation goes on until you stop it**, through pauses of any length, like a voice recorder. Each phrase is written at the cursor while you keep talking. The microphone is now in Ask and in the box that writes to an agent too, and nothing is sent until you tap **Send** ([dictate](android.md#dictate)).
- **Talk** in Ask, where you ask aloud and hear the answer, has a new icon: sound waves.

### Say yes to an agent from Ranyar

- **What you send from Ranyar can count as your own words**, an approval such as "yes, merge it" included. Until now Claude Code told the agent that another session had written it, and the agent refused.
- Turn it on on the laptop, under **Devices**: **Take what I confirm on `<device>` as my own words**, beside **Let `<device>` answer my agents**. It is off until you do, and only a phone or tablet with Ranyar can have it. Then restart the Claude Code sessions that were open.
- It holds for each message you send within half an hour of entering Ranyar's PIN, while Ranyar stays on screen. The agent reads which device sent it and when you entered the PIN ([what counts as approval](threat-model.md#a-message-that-counts-as-approval)).
- It works in Claude Code in a terminal and in sessions Istaryo hosts. Update Ranyar and the laptop first.

### Your name in Public links

- **Link name** at the top of the Artifacts page puts a name of your own in your Public links, such as `quentistaryo.com/ada-4k7m2x/…`, and shows how they will look. Six random characters tell your links from those of someone who picked the same name ([your name in links](artifacts.md#your-name-in-links)).
- A switch for each paired computer uses the name there too, and **Share** can leave it out of one link.
- Everyone who gets a link can read the name. New links carry it once the official relay supports names; until then the dialog says that they leave it out.

### Name your paired devices

- **Rename…** beside a paired device, on the desktop and in Ranyar, gives it a name that only this device shows ([names of paired devices](sync.md#names-of-paired-devices)).
- A device whose own name changed in its settings now shows the new one on your other devices, without pairing again.

### For relay operators

- `--public-links-named-paths` announces that the official viewer reads names in links. Add it only after a viewer release that does is deployed ([names in links](public-link-viewer.md#names-in-links)).

## v1.7.0

### Ranyar asks for its own PIN

- **Ranyar has a PIN of its own**, of 4 to 12 digits, with a keypad on its lock screen. It takes the place of the fingerprint, the face and the device's PIN, pattern or password, and **Use your face** is gone.
- **It asks each time you come to it**: when you open it, come back from another app, or unlock the device with Ranyar on it. Something you share from another app asks too, after you tap **Send**.
- **While Ranyar stays on screen**, what you do on an agent asks at most once every half hour, and says on the lock screen what it is about to send. Before, each action asked.
- **After this update** Ranyar asks once for your device's screen lock, and then you choose the PIN. **Forgot PIN?** does the same later, and **Devices → Unlocking → Change PIN** changes it.
- After four wrong PINs in a row the next one has to wait, from 30 seconds up to half an hour.
- **Scan QR code** brings you straight back into Ranyar, without unlocking again.

[Unlock](android.md#unlock) has the details.

### Dispatcher and Board

- **Land asks again when it cannot tell your remote's default branch.** It could take another branch for the default one and tell you to merge the Task yourself, even once the remote answered again. It now says that it could not confirm the default, and tries again by itself within minutes ([landing](dispatcher/landing.md)).
- **A chain of squash merges** can be recorded as landed also when a branch changed its name between two pull requests, as long as each one contains the merge before it ([reconcile a landing](dispatcher/reconciliation.md)).

## v1.6.0

### Ranyar fits your screen and your devices

- **Pages follow the screen's real pixels per inch.** Many phones and tablets draw apps larger than their screen calls for, and Ranyar came out zoomed in there. It now draws smaller on those, so a small tablet can get the tablet's layout. **Devices → Appearance → Size** offers **Automatic**, **Compact** and **Large**, which is the size you had ([Ranyar's pages](android.md#page-by-page)).
- **Pick the default device.** With two or more laptops paired, **Devices → Default device** says which one Ranyar uses for Chat, Search, what you share, new sessions and new recordings. **Automatic** uses the laptop seen last, as before.
- **Your face opens Ranyar too**, sends a share and confirms what you do on an agent, where Android lets apps use the device's face reader. **Devices → Unlocking → Use your face** turns that off. Some phones and tablets keep their face reader to themselves: there the switch says so, and Ranyar asks for your PIN, pattern or password ([unlock](android.md#unlock)).
- **A new lock screen** shows Istaryo's mark, the state and one button that names what opens Ranyar on your device. It follows Android's Dark theme and stands still when animations are off.
- Ranyar no longer closes by itself when you leave it or change its theme right after unlocking.

### Connected agents tells you what went wrong

- **A row says why a connection failed**, from the whole log of the run. It could show the last line of progress instead, or a next step that had nothing to do with it.
- **A WSL profile whose setup did not finish** no longer counts as connected, and **Add to memory** leaves its conversations alone until it is.
- A message about a request that was refused goes away once the list shows the state you asked for.
- **Disconnect** waits for an up-to-date list, so its confirmation names everything that goes with it.

### Chat says what it did with your reminders

A reply that sets, lists or cancels reminders, timers, jobs or scheduled questions now says so in plain words, and says when nothing was set or cancelled.

### Dispatcher and Board

- **Tasks of one Feature land one after the other.** On a Feature branch where your CI does not start, Land waited up to an hour for each Task. It no longer waits there. The whole Feature still passes CI before it reaches your project's base branch, and every other branch keeps its check ([base CI](dispatcher/landing.md#base-ci-before-landing)).
- **A lost connection** while a Task lands shows as waiting for Land, which tries again by itself. It no longer asks you to merge the Task.
- **Work that shipped through a chain of squash merges** can be recorded as landed: `task_edit(action="reconcile_landing")` checks each pull request on GitHub and in Git, and merges nothing ([reconcile a landing](dispatcher/reconciliation.md)).

### Guides and website

The guides, the download page and the feature pages were read against the app and corrected: what a Public link needs to work, what Ranyar does without a laptop, what is hidden before it is stored, and which download runs on Linux on Arm.

### For relay operators

- A relay on Windows keeps trying for two seconds when Windows aborts a client's read. It gave up after five tries, which a busy machine could use up at once.

## v1.5.0

### Connect your agents without a terminal

**Settings → Connected agents** lists every AI agent Istaryo can connect to, says which ones use it on this computer and in WSL, and connects or disconnects each on its own row ([Settings](dashboard.md#settings)).
- A row shows that it is working, then the agent's new state, or why it did not work. The other rows stay as they are.
- Before a disconnect it names what goes with it: another agent that shares the same settings, such as Codex beside ChatGPT Desktop, and each WSL profile, with how to bring it back.
- When WSL does not answer for one of its profiles, the row keeps **Disconnect in WSL**, so you can try again.
- The macOS installer and the installation page point here first, before the terminal.

`istaryo clients --json` now also names each client's WSL profiles (`wsl_places`) and the clients that share its settings (`shared_with`).

### Guides for the app

The docs open with twelve short [guides](guides/connect-your-agents.md) that need no terminal once Istaryo is installed: connect your agents, add to your memory and search it, hand off a Task, answer your agents at your desk or from your phone, pair a device, present and share a page, talk to Echo, set a reminder, and record and transcribe a call.
Everything that was in the docs is under **Reference**, at the same addresses.

### A new istaryo.com

- The front page shows the app: one memory, one Board, and four things to do with them. Memory, Agents, Share and Echo each have a page with its own questions, and old addresses lead to the right place.
- Every picture comes from one demo workspace that a script sets up and takes away again, so each release can show the app you download ([website screenshots](website-screenshots.md)).
- The search figures are those of the model Istaryo ships today: 79% of what a question needs in the first five results, in about 0.3 seconds on the processor alone. The page still showed the earlier model's.

### Shorter Public links

After you update, new Public links through the official viewer and relay use `https://quentistaryo.com/<id>#<key>`.
The [address](public-link-viewer.md#addresses-and-previews) leaves out the preview text.
Every link you already shared keeps working.
The relay can read the title and description you choose to publish for chat previews.
The page stays encrypted.

Relay operators can follow the [rollout steps](public-link-viewer.md#enable-short-links) to keep existing links working.

### Public links leave less behind

- **What a shared page saves** in a visitor's browser lasts for that visit only, where the browser supports temporary frames. A page that remembered something between visits starts afresh each time.
- Opening a link also clears the cookies an earlier visit left on that link's own address. Cookies of other sites stay.
- The viewer hides cookies from a shared page's scripts. A browser without temporary frames cannot guarantee that separation ([origin isolation](public-link-viewer.md#origin-isolation)).

### Fixes

- **Live output of a job** ends when the job does, also when you open it late, when the job was cancelled while it waited or when it could not start. Output past 20,000 lines keeps coming ([a job's stream](queue.md#a-jobs-stream)).
- **A relay on Windows** reads again when Windows aborts a client's read, which could drop the client just after it connected.

## v1.4.1

### Updating on a Mac

- **An update started from the dashboard finishes its setup.** Updating to v1.4.0 that way could stop at "MLX does not load after installing" and leave the packages and your AI clients' entries on the earlier release. This update repairs that ([updating](installation.md#updating-an-existing-install)).
- **Claude Code** starts Istaryo's server again on a Mac that installed the package. The server had no data folder it could write to and ended at every start. Setup now names the folder and renews the entry it wrote, keeping what you added to it. Restart Claude Code after the update.
- Setup started by the app also finds clients that Homebrew or their own installers put on the Mac.
- The Dispatcher finds a `gh` installed with Homebrew, so on a Mac too Land waits for CI and can open pull requests.

### Dispatcher and Board

- **Your Done or Cancelled stands.** An agent can no longer move, claim or checkpoint a Task you closed, also when you closed it on another device ([claims](tasks.md#what-a-claim-guarantees)).
- **A Feature you merge by hand** is recorded as landed, with its Tasks ([landing](dispatcher/landing.md#a-feature-merged-by-hand)).
- **Work that already landed** is judged as it is: a review no longer returns a Task over a conflict with its own landing, and Work starts no session to do it again. A Task you move back to Ready yourself does start ([roles](dispatcher/roles.md#work-that-already-landed)).
- An OpenCode session that cannot reach its model is stopped after five minutes instead of holding its Task for an hour, and the Task does not count it as a failure ([clients](dispatcher/clients.md)).
- The Dispatcher pushes a Task's work only to that Task's own branch, and refuses any other before anything is sent ([landing](dispatcher/landing.md)).

### Groundwork for what comes next

- **Let `<device>` control this Dispatcher** is a new switch for each paired device, off by default and set only on the device itself. It lets the other device read and change this one's roles, pinned clients and limits ([paired devices](agents/live.md)). The dashboard and Ranyar do not offer those controls yet.
- **What you answer when an agent asks**, from Istaryo, is now kept on that device with what was asked, redacted. It never allows anything by itself, and automode's answers are left out. The dashboard does not show it yet.

### Fixes

- **Agents:** a message to a Cursor window that has not named its conversation yet is refused with the reason, instead of never arriving. Messages a Codex or Cursor CLI session was already told stay in its history once its conversation is known.
- **Search on Apple silicon:** converting a workspace's embeddings no longer trusts labels that an interrupted reindex left on replaced vectors, and a conversion stopped at its last step finishes at the next start ([embeddings](embeddings.md)).

### For relay operators

- A burst of visitors no longer makes a relay instance drop a healthy peer and send visitors elsewhere: connections from listed peers wait up to a second for a handshake ([several instances](docker.md#several-relay-instances)).

### Known issue

- **macOS:** opening a new `.pkg` over an existing install yourself does not run setup. Run `istaryo setup` afterwards ([updating](installation.md#updating-an-existing-install)).

## v1.4.0

### Send files and pictures to your coding agents

The message box of an agent session takes files and pictures, as Chat does: the paperclip, a paste or a drop, up to six, under 16 MB together ([Agents](agents/live.md)).
This works for a hosted session, a session started in a terminal and a paired device's agent, on the desktop and in Ranyar.
- **A hosted session** gets pictures as pictures, in the conversation it already has; **Stop and send now** sends the draft's files too ([hosted sessions](agents/hosted-cursor.md#images-and-files)).
- **A session started in a terminal** gets each file at a path it can open, in a private folder of the message's own in the home where it runs, never in its project. Text files and documents are redacted first; pictures go as you sent them.
- The conversation shows what you sent; paired devices and what Istaryo learns show the files' names, never where they were written.
- A message is refused, with the reason, when the agent could not open them, for example in Istaryo's sandbox or in a container.
- A failed send keeps your text and files in the box, and a session or device that takes no files says why before anything is sent.
- **In Ranyar**, an agent's conversation attaches with Android's picker. The confirmation says how many files go, and a message near 16 MB has time to upload ([Ranyar](android.md#page-by-page)).

### Task statistics

**Statistics** on the Board, in the dashboard and in Ranyar, counts the Tasks that were new, started, went to review and landed over **24 hours**, **7 days** or **30 days**, by project ([Statistics](tasks.md#statistics)).

### Ranyar

- **Core memories** on a tablet: approve or reject proposals, retire or restore memories, settle conflicts and accept or decline rewrites ([Ranyar's pages](android.md#page-by-page)).
- **The Board's strip** on a tablet lists the agents waiting on a Task and answers them.
- **Transcribe again** asks a laptop for a new transcript of a recording that was transcribed or failed.
- **Notes** keep their project between the phone and your laptops, and the last words of a note are saved before Android stops the app.
- **Reminders** follow the phone to a new time zone.
- An unlocked phone asks its laptop to exchange at once instead of waiting up to a minute.
- An agent action no longer freezes the page while it waits for the laptop.
- Leftover worktrees are no longer offered as projects to start a session in.
- The kept memory summary of a laptop goes when its pairing is paused or forgotten.

### Presentations follow on a phone

A phone that follows a desktop Presentation now lands on the same content: spots anchor to the section they point at, and a table scrolled sideways keeps the pointer in view.
On a phone, the Public link viewer's header is compact, so the presented page keeps at least 60% of the screen, in landscape too ([Public links](artifacts.md)).

### Needs you and Reminders

- **Needs you** answers every agent waiting on one Task, and stays readable on a phone and a tablet.
- **Reminders** say how and where each was set, such as "from dashboard on Kitchen phone".
- The rest of the pickers that open lists of data, the Artifact stage's version choice among them, now open with a search box.
- A recording's length shows seconds when it is under a minute.

### Dispatcher and Mend

- **Mend** has a daily limit of its own (`dispatch.mend.daily_limit`, 75 by default), apart from the Dispatcher's.
- A terminal's dispatch run starts even while a sync with a paired device takes longer than two minutes.
- The Dispatcher finds clients that Homebrew installed on macOS.
- Dispatched OpenCode sessions see Istaryo's tools again with OpenCode 2.5.1, and a Grok launch lists them once.
- A sandboxed session retires its spare Istaryo server after a minute unused.
- A Dispatched run keeps the time limit it was given, also in Cursor's reduced environment.
- A Cursor host's server keeps each conversation's memories and Board actions in that conversation's workspace.
- When a fetch fails, a new Task no longer starts from an old checkout of its base.
- A Dispatched review no longer passes a Task whose tests it could not run.
- OpenCode's check for Istaryo's tools stops at two seconds, as it should.

### Fixes

- **Privacy:** Istaryo turns off ONNX Runtime's built-in telemetry, which tried to contact Microsoft whenever the library loaded.
- **Chat:** an attachment's name and a document's text are redacted before they are shortened, so no part of a secret reaches the model. Files show and download under their redacted name.
- **Sync:** a sync cut off before the other device joined is reported as a failure, not as a successful sync.
- **Dashboard:** a quick action opened while the dashboard loads stays open.
- **Artifacts:** a refused file says which folders work.
- **Sync:** `istaryo sync join <code>` works again, and the Windows CLI no longer crashes when its output is piped.
- **Desktop app:** words typed in a Note are kept when the service stops.
- **Uninstall** removes the model connections' keys from the system keychain, unless you keep your data.
- **Embeddings on Apple Silicon:** MLX keeps a small buffer cache (`model.mlx_cache_mb`, 256 MiB), so a 16 GB Mac stops swapping.
- **Landing** names the right repository for a Task whose work is in another project's, and tells a missing remote from a failed read.
- **Remote control:** the prompt and cancel actions need the dashboard's secret, as answer, message and stop do.

### Known issue

- **macOS:** opening a new `.pkg` over an existing install does not run setup. Run `istaryo setup` afterwards ([updating](installation.md#updating-an-existing-install)).

## v1.3.0

### Attach files and pictures in Chat

**Chat** on the desktop and **Ask** in Istaryo Ranyar take files and pictures with a message: the paperclip, a paste or a drop ([Chat](dashboard.md#chat)).
Pictures go to the model as pictures. Text files and documents go as named blocks, redacted, and your typed words go as written.
A message holds up to 16 MB, and the chat keeps what was attached.
Ranyar opens Android's picker, with the camera for pictures. Without a laptop, the phone sends them with its own key and keeps the pictures of the three latest turns that had any ([Chat without a laptop](android.md#chat-without-a-laptop)).

### Token use across your devices

The Agents page has a **Tokens** tab ([Token use](agents/live.md#token-use)), with:
- today and the last seven days;
- the output tokens per second across every agent on every paired device;
- a 30-day chart by client;
- tables by device, client and model.

Home has a **Tokens** card, and Ranyar has a **Tokens** page.
A device on an older release says it sends no numbers yet, rather than showing zeros.

### Needs you on every device

**Needs you** lists what waits on every paired device while it is linked: its agents' prompts, its folder requests, its Dispatcher Symptoms and its Mend digests, each with the device's name ([Needs you](agents/needs-you.md)).
You can answer an agent's prompt from another device where its device allows it. Otherwise the entry says where to answer.
Every device says which device's Mend decides for you.

### Searchable pickers

Every dropdown of projects, workspaces, devices, clients and the like opens with a search box, the match in bold.
On a touch screen and in Ranyar it opens as a sheet at the top, so the keyboard leaves the list in view.

### Automode for a day

Automode also runs for **24 h**, and **Extend** adds an hour, eight or a day from the phone without turning it off ([how](android.md#page-by-page)).
It now heads Ranyar's Agents page in one compact row per device.

### Ranyar

- **Light, Dark or System:** Ranyar was always light. **Appearance** on **Devices** now chooses Light, Dark, or Android's own Dark theme setting, and the status and navigation bars follow ([Devices](android.md#page-by-page)).
- **Typing** in Ask and in an agent's conversation no longer lags.
- **Talk** clears a question you had typed, so a later Send does not post it again.
- **Canvases:** a finger that drifts still picks a screen, and a double tap opens it.
- **Recordings** shared from the phone can be played from any point.
- The website has a page of its own for Ranyar, [istaryo.com/ranyar](https://istaryo.com/ranyar/), and an iOS app is planned.

### Fixes

- **Pickers:** Escape in a picker inside a sheet closes only the picker.
- **Remote control:** a pairing token is withdrawn once taken, so a second scan cannot replace the paired browser.
- **Embeddings on Windows:** the speech model's library loads once, so reloads stop growing PATH.
- **Dispatcher:** a Grok session starts only once Grok lists Istaryo's tools, and each connection to Istaryo's server gets its own.

## v1.2.0

### Ranyar feels like the desktop on a tablet

From 768 px wide, every page of [Istaryo Ranyar](android.md#what-the-phone-does) is the desktop dashboard's own page, framed as on the desktop, with its header, width and cards:

- **Home** in two columns in landscape: what needs you beside your laptop's memory summary, kept with its time when the laptop is away.
- **Search** shows the desktop's result cards and preview, and opens a whole memory.
- **The Board** is the desktop's columns and Task drawer, and **Needs you** answers a Question in place.
- **Devices** shows the desktop's device cards: sync now, pause, end or forget a pairing from the phone.
- **Recordings** has the desktop's list and transcript, with **Listen** and **Download**, which saves the audio in Downloads.
- **Reminders** shows the desktop's day groups, badges and editor for the phone's reminders and timers.
- **Artifacts**, **Core memories** and **Skills and personas** are the desktop's pages, with thumbnails, the viewer and a list beside the open item.

On a phone the pages keep their compact layout, and every control, in dialogs and menus too, is at least 44 px.

### Automode from your phone

A laptop can let a paired phone turn on **automode** for an hour or eight, in which it allows its agents' permission requests by itself ([how](android.md#page-by-page)).
Questions, plans and Cursor CLI calls still wait for you, and each answer reads "Answered from *phone* (automode)".
The switch, **Let … turn on automode**, is off by default, beside **Let … answer my agents** ([Live](agents/live.md)).

### Tool calls in one row

In **Chat**, on Live and in Ranyar's **Ask**, three or more tool calls in a row fold into one row with their count, which opens to each of them ([Chat](dashboard.md#chat)).
Ranyar now sees what each step of a laptop's reply did, without its results.

### Live and Cursor

- Each conversation of Cursor's agent host and editor shows on Live with its own folder's workspace, and a message sent from its card reaches that conversation.
- A host's conversation in a folder no workspace takes stays on this device: paired devices no longer see it.

### Redaction

Redaction now catches a credential glued to a word, such as `notes-ghp_…`, and keeps ordinary names with acronyms and versions whole.
Run `istaryo scrub` once to see how many stored memories hold such a token, then `istaryo scrub --apply` to redact them ([how](redaction.md#data-stored-before-istaryo-scrub)).

### Fixes

- **Timers:** renaming a running timer no longer starts it again at 10 minutes; the editor shows its own length.
- **Pairing QR:** the code on **Devices and sync** is twice as large.
- **Sync:** an unreachable relay, or one that closes the connection, is named in plain words, and `istaryo sync join` works again.
- **Desktop app:** quitting asks first while a Note could not be saved.
- **Dashboard restart** tells a stuck server apart from none.
- **Dispatcher:** Codex and Cursor CLI take work only when Istaryo's entry in their settings forwards the session's run; when the client check says it does not, run `istaryo connect codex` or `istaryo connect cursor`. A Grok session gets the time its sign-in leaves.

## v1.1.0

### The public relay carries push and remote control

The public relay at `sync.quentistaryo.com` now runs the push gateway and remote control that 1.0 brought: phones are woken through `push.quentistaryo.com`, and a paired browser can drive a session over it ([remote control](agents/live.md)).
Its three instances check each other over mutual TLS and renew their certificates by themselves.

### Fixes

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
