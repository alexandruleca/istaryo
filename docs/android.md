---
title: Istaryo Ranyar
description: Install Istaryo Ranyar, the Android app, pair it with a laptop, and what the phone keeps, asks a laptop for, notifies you about and updates.
---

**Istaryo Ranyar** is the Android app.
It puts the Board, Notes, Artifacts, core memories, skills and personas, reminders and meeting recordings on your phone or tablet, for use offline too, and shows your chats and the agent sessions running on your other devices.
Its icon on the phone reads **Ranyar**, and it names itself in full in its own text ([ADR 0536](adr/0536-the-android-app-is-named-ranyar-and-each-release-carries-its-apk-as-istaryo-ranyar-arm64-apk.md)).
It is a **satellite**: a paired device that keeps only these small datasets and asks a paired laptop for everything that needs memories or models ([ADR 0511](adr/0511-a-satellite-device-pairs-without-memories-and-the-dispatcher-does-not-wait-for-it.md)).
It pairs as any device does, with a share code, the device approval and the relay, and it runs Istaryo's own Python sync code, so the phone and the laptop speak the same protocol.
An iOS version for iPhone and iPad is planned; until then, an iPhone can answer your agents from its browser with [remote control](dashboard.md#devices-and-sync), as a controller with a passkey and nothing to install.

[Building and checking the app](../android/README.md) is described beside its source, and the [Android spike](evidence/2026-12-19-android-spike.md) records its measurements.

## Install

You need an **arm64** (arm64-v8a) Android device with **Android 11 or newer** and a screen lock.
The screen lock proves that it is you before you choose Ranyar's PIN, and Android 11 is the first version whose prompt an app can ask for it alone.
Releases carry no build for other processors.

1. On the phone, download [`istaryo-ranyar-arm64.apk`](https://github.com/alexandruleca/istaryo/releases/latest/download/istaryo-ranyar-arm64.apk) from the latest release.
   Dev builds carry it too, on the [releases page](https://github.com/alexandruleca/istaryo/releases).
2. Open the file and install it.
   Android asks once for permission to install apps from the app you opened it with.

Every GitHub release, stable or dev, carries the APK with the desktop's version, and its `SHA256SUMS` lists the APK's checksum ([ADR 0516](adr/0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)).
Only a publishing run signs it, with the release key, whose certificate's SHA-256 is in [`android/release-signing-cert.sha256`](../android/release-signing-cert.sha256) ([ADR 0517](adr/0517-only-a-publishing-run-signs-the-apk-with-the-release-key-outside-gradle.md)).
The app is not in the Google Play Store.
The releases are public, so tools such as Obtainium can follow them too.

The app updates only to an APK signed with the same certificate as the installed copy, so a build of your own never updates to a release: use a fresh install of the release.

## Unlock

Ranyar opens with a PIN of its own, of 4 to 12 digits, which you enter on its lock screen ([ADR 0622](adr/0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md)).
The first time, Android asks for your device's screen lock, and then you choose the PIN and enter it twice.
It asks each time you come to it: when you open it, come back from another app or the home screen, or unlock the device with Ranyar on it ([ADR 0623](adr/0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md)).
While Ranyar stays on screen, one PIN covers what you do on agents for half an hour.
**How long one PIN counts**, under **Settings → PIN**, changes that to 5 or 15 minutes, 1, 2 or 4 hours, or **Ask every time** ([ADR 0693](adr/0693-the-person-chooses-how-long-ranyars-pin-counts.md)).
A longer time takes your PIN before it counts; a shorter one counts at once, also for the PIN you entered last.
Ranyar keeps the choice on the device: no page, agent or paired device can change it, and it does not sync.
Whatever you choose, opening Ranyar, coming back to it and each share ask as before.
A message that is to count as [your own words](threat-model.md#a-message-that-counts-as-approval) takes a PIN from the last 30 minutes, since your laptop takes no older one: with a longer time, Ranyar asks for the PIN again before it sends such a message.
Every other message goes without asking for as long as your PIN counts.
An action that asks says on the lock screen what it is about to send, with **Cancel** beside it, and the page stays open behind it.
The scanner for a share code is part of Ranyar, so coming back from it does not ask.
After four wrong PINs in a row the next one has to wait, 30 seconds at first and up to half an hour; closing the app or restarting the device does not shorten the wait.
**Forgot PIN?** asks for your device's screen lock and lets you choose a new one.
**Change PIN**, under **Settings → PIN**, asks for the old one first.
A PIN you enter also lets [Echo answer over other apps](#echo-over-other-apps), for as long as it counts.
With **Ask every time**, Echo asks for each question, and coming back from the scanner asks too.
Fingerprints and faces do not open Ranyar.
While it is locked, Ranyar shows Istaryo's mark with its arches running outward, and the keypad.
In a low, wide window the keypad stands beside the mark; an attached keyboard works too.
The arches light up outward while it opens, and stand still when Android's animations are off.
If Ranyar could not start, the screen says so and the button becomes **Try again**.
It follows Android's Dark theme and shows nothing of yours.
When the app leaves the screen it closes the dashboard, and the next opening starts it again after the PIN.
If Android stops Ranyar while you pick a file or take a picture, you return to the same draft ([ADR 0571](adr/0571-ranyar-keeps-a-file-input-until-the-person-unlocks-again.md)).
Leaving Ranyar closes it at once; behind the lock screen, the page gets up to a second to save the last words of a Note ([ADR 0593](adr/0593-ranyar-locks-at-once-and-removes-the-page-once-a-notes-last-words-are-saved.md)).
Turning the device or attaching a keyboard keeps it open, on the same page.
Its window is secure, so screenshots show it blank.

The dashboard runs on the phone itself, on a loopback address only that unlocked session can use.
Pair secrets are sealed with a key in the Android Keystore that opens once the phone has been unlocked after starting, so sync can run in the background from then on.
Android backups and transfers to a new phone leave out the app's data.

## Pair with a laptop

The laptop needs a release that serves satellites.
With an older one, the phone stops before anything is sent and says which device needs an update.

1. On the laptop, open **Devices and sync** and choose the workspace to serve.
   Choose **Two-way**, tick **Enable automatic sync with this device** and start serving.
   The dashboard shows the share code and the same code as a QR, including the address of a custom relay.
   Keep the code private.
2. Unlock Ranyar on the phone.
   With no laptop paired, it opens on **Devices**.
   Tap **Scan QR code** and allow the camera, or choose **Enter a code instead**.
   Ranyar opens again by itself after the scan.
3. Check each device before approving the other one.
   The phone shows the laptop's name and fingerprint and asks before it shares its own data, and the laptop asks you to accept the phone.
   The laptop shows the phone's device name in the approval prompt and on **Devices and sync**.
   On most phones, you can find it under **Settings → About → Device name**, and change it there: the laptop shows the new name after Ranyar next starts a sync ([names of paired devices](sync.md#names-of-paired-devices)).
   If the name is blank, Ranyar uses the manufacturer and model.
4. Keep both apps open through the first exchange.
   **Devices** shows when each laptop last synced, and **Sync now** asks for another exchange.

To pair another laptop later, tap **Pair another device** on **Devices**: once anything is paired, the scanner and the code field wait behind it.

If the laptop already lists the phone as `localhost`, update both apps and open them together.
The laptop replaces `localhost` when the live link connects.

The phone keeps **one** local workspace and shares it with every laptop you pair, including what you made on the phone before pairing.
Pair only workspaces you mean to combine.
The pairing sends no whole workspace: the paired exchange brings the small datasets, and a laptop sends the phone no memories, facts or source snapshots ([sync](sync.md#automatic-sync-between-paired-devices)).

A Task, comment or Note you save without a connection stays on the phone and syncs when both devices reconnect.
When you unlock Ranyar, it opens a [live link](sync.md#live-link-between-paired-devices) to each online paired laptop.
As soon as the laptop receives the phone's greeting, it starts the first exchange on its next two-second check, even if its next regular attempt is a minute away.
If the link reconnects, the laptop keeps any exchange already queued or running and waits at least 10 seconds between requests for the same pair.
While the app is open, it exchanges with your laptops; while it is closed, Android runs a periodic sync no more often than every 15 minutes, when a network is there.

## What the phone does

**Board**, **Notes**, **Artifacts**, **core memories**, **skills and personas** and **reminders** are kept on the phone and sync with your laptops, so they work offline too.
Skills and personas are kept as registry entries and never installed into a client's folders on the phone.
The phone asks a paired laptop for everything that needs memories or a model ([below](#ask-a-laptop-search-chat-and-echo)), and shows the agent sessions running on your paired devices.

### How it fits the screen

The app fits the screen it is on ([ADR 0537](adr/0537-the-phone-and-tablet-app-navigates-by-a-sidebar-from-1024-px-a-rail-from-768-px-and-a-bottom-bar-below.md)).
On a tablet in landscape, a sidebar holds **New chat**, **New session on a device**, **Search**, the pages with their counts, the sessions running on your devices, your chats by day, and the device row with the sync state, the gear that opens **Settings**, and **Sync now**.
On any screen 1024 px or wider, the control at the top of the sidebar collapses it to icons and gives the page the room, and the top bar then shows the sync state and **Sync now**; the app keeps that choice ([`ui.satellite_sidebar`](configuration.md#all-settings)) until you expand it again.
From 768 px, as on a tablet in portrait, a rail holds **Home**, **Ask**, **Agents**, **Needs you**, **Board** and **Notes** with their counts, and **Settings** and **Devices** at its foot; its **Menu** opens the sidebar over the page, with the other pages, the running sessions and your chats.
On a phone, a bar at the bottom holds **Home**, **Ask**, **Agents**, **Notes** and **More**; it steps aside inside an open chat, inside an open agent session and while you type, and **Back** at the top returns.
**More** holds the other pages under the desktop's areas: **Imprint** (Search, core memories), **Forge** (Needs you, the Board, Tokens, skills and personas), **Artifacts**, **Echo** (Reminders, Recordings) and **Settings** (Settings, Devices).

From 768 px every page has the desktop's page frame ([ADR 0559](adr/0559-the-phone-and-tablet-app-frames-every-page-with-the-desktops-page-header-width-and-cards-from-768-px.md)).
It opens with the desktop's page header: the page's title, a count where the desktop's page has one, a sentence on what the page is for and its actions, such as the Board's **New Task**.
The page takes the width of its desktop counterpart and draws its sections as the desktop's cards.
The title is then in the page header and not in the top bar, and beside the expanded sidebar the top bar leaves the screen.
An open chat or agent session has no page header: the top bar names it at every width.
Where a name would not fit in the top bar, the sync state and then an open session's device give way, and **Devices** still shows the sync state and **Session details** the device.

Inside the frame, most pages on a tablet are the desktop dashboard's own, built from its page components: the same lists, cards, drawers, editors and dialogs as on your laptop.
These components read only what the phone answers, its own store or what it asked a paired laptop for over the live link, and never ask a laptop's dashboard API themselves ([ADR 0556](adr/0556-the-desktops-page-components-read-a-data-source-that-on-the-phone-answers-from-its-own-views.md)).
What only a laptop does stays on the laptop: a page leaves it out, or shows its buttons disabled and says so.
Agents and Ask keep the app's own lists around the desktop's conversation view.
On a phone every page has its title in the top bar and its actions at the top of the page.
Pickers of projects, workspaces, devices, clients and Versions open in a searchable sheet at the top of the screen, even with a mouse connected.
That keeps the list in view above the on-screen keyboard.
Home, Devices, the Board, core memories, and skills and personas keep their compact phone pages; Needs you, Tokens, Search, Shared, Notes, Recordings, Reminders and Artifacts are the desktop's at every width.

**Android's Back,** the gesture or the button, goes back inside Ranyar first ([ADR 0695](adr/0695-androids-back-runs-the-pages-own-back-before-it-leaves-ranyar.md)).
It closes the menu, sheet or dialog on top, then does what the **Back** you see does: out of a chat, an agent's session, a part of **Settings**, a note, a Task or an Artifact.
A page that shows no **Back**, such as Home, **More** or the list of settings, leaves Ranyar, and only there does a newer Android preview the home screen while you swipe.
Over a PIN that Ranyar asks for in between, such as for an action on an agent, Back is **Cancel**; at the PIN that opens Ranyar, it leaves.

### Page by page

- **Home.**
  Once a laptop is paired, the app opens on **Home**: the ask box, a card for each paired device with what runs on it, and the desktop Home's **Needs you** list, with Questions and agents' prompts to answer there.
  Home counts what needs you as the laptop's Needs you does: one entry per Task, else one per agent or request ([ADR 0539](adr/0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md)).
  It shows the first five, with titles and reasons wrapping in narrow columns, and **See all** or a reason's count opens **Needs you** on them.
  Each card's **New session** starts a session on that device, or says why it cannot: the device is not reachable, or it does not let this device start sessions (its **Let … start sessions here** switch, [ADR 0531](adr/0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)); see [Start a session on a device](#start-a-session-on-a-device).
  From 768 px the paired laptop's memory follows them: **Your memory**, with the desktop's Memories chart, its Projects, Sources, Topics and Languages tiles, **Newest Artifacts** and **Recently added**, the laptop's newest sources, which open nothing on the phone.
  From 1024 px, as on a tablet in landscape, Home has two columns that scroll on their own: the ask box, your devices and what needs you on the left, the laptop's memory on the right.
  **Your memory** names the laptop and says when that laptop built the summary; it asks again every minute while Home is open and after each sync.
  While no laptop answers it shows the last summary the phone kept, **as of** when it came and **not refreshed** when asking again failed; until a laptop has sent one, or once the phone has dropped it, it says so and shows no counts ([ADR 0557](adr/0557-a-satellite-reads-its-laptops-memory-summary-and-keeps-the-last-answer-with-its-time.md)).
  **Newest Artifacts** are the desktop's cards of the four Artifacts on the phone that changed last, with their thumbnails, and they show whether or not a laptop has sent its memory.
  Tap one to open it in **Artifacts**, where its **Back** returns to Home until you open another Artifact there; **All** opens the library.
  A phone keeps the short Home, without the memory.
- **Devices** opens on pairing while nothing is paired, then keeps it behind **Pair another device** ([ADR 0560](adr/0560-the-phone-and-tablet-app-shows-and-changes-its-own-pairings-on-the-desktops-paired-device-cards.md)).
  From 768 px each pairing shows on the desktop's device card: the laptop's name, fingerprint and platform, its state, the workspaces, the relay, and its last sync with what moved.
  Its actions menu has **Sync now**, **Rename…** (a name for the laptop on this tablet alone), **Pause automatic sync**, **Stop syncing this workspace**, **Forget on both devices** and **Remove from this device**, each acting on the phone's own pairing as the laptop's would; use the last for a laptop that was reset or sold.
  The phone runs no agents, so the switches that let a device answer or start its agents are left out.
  On a phone the page keeps its short list of laptops and when each last synced.
- **Settings** has everything you can set in Ranyar, in one list that says how each part stands now ([ADR 0672](adr/0672-ranyars-settings-are-one-page-whose-list-says-how-each-stands.md)).
  From 768 px the part you tap opens beside the list, on a phone in its place, with **Back** at the top.
  **Search settings** finds a part by its name, by how it stands or by what it is about, such as "font" or "key".
  **Listen Echo** and **Floating button** have their switches in the list itself.
  When Android still has to allow one, turning it on asks Android and opens **Echo**, which says what is still missing.
  What only a laptop does is set on that laptop.
  **Who answers** shows who answers [Chat and Echo](#ask-a-laptop-search-chat-and-echo), the first one first, and whether a laptop is online.
  With two or more laptops, its **Default device** picks the one Ranyar uses: for [Ask, Search and what you share](#ask-a-laptop-search-chat-and-echo), the memory on Home, new sessions and new recordings ([ADR 0614](adr/0614-the-person-picks-ranyars-default-device-and-recordings-and-new-sessions-follow-it.md)).
  **Automatic** uses the laptop seen last.
  **Appearance** chooses **Light**, **Dark** or **System**, which follows Android's Dark theme setting; the phone keeps the choice ([`ui.satellite_theme`](configuration.md#all-settings)), and Android's status and navigation bars take the page's colours ([ADR 0573](adr/0573-ranyar-keeps-its-theme-on-the-phone-and-androids-bars-follow-the-page.md)).
  Its **Size** is **Automatic**, which goes by the screen's real pixels per inch, **Compact**, a tenth smaller, or **Large**, Android's own size ([`ui.satellite_size`](configuration.md#all-settings), [ADR 0617](adr/0617-ranyar-draws-its-pages-by-the-screens-real-dpi-unless-the-person-picks-another-size.md)).
  Many phones and tablets draw apps larger than their screen's real dpi, and Automatic draws Ranyar smaller there, down to 80% of Android's size, so a small tablet can get the tablet's layout.
  Android's Display size and Font size settings apply on top of each.
  **Echo** has [its voices](#echos-voices), [where it shows](#echo-over-other-apps), [Listen Echo](#listen-echo) and the [floating button](#floating-button), and **Google Home** connects [your home](#lights).
  **PIN** changes [Ranyar's PIN](#unlock).
  [Notifications](#push-notifications) and [Updates](#updates) have a part each.
- **Board.**
  You can create Tasks, comment, move and approve them, offline too; each change syncs at the next exchange.
  From 768 px the Board has the desktop's columns, cards, search, filters, grouping and **Progress** for the Tasks on the phone ([ADR 0561](adr/0561-ranyars-tablet-board-is-the-desktops-boardview-and-taskdrawer-without-what-only-a-laptop-does.md)).
  Its **Needs you** strip shows waiting agents on reachable devices alongside Board requests and Questions, as on Home.
  Tap an agent's title to open its session or answer in the strip.
  If the device does not allow answers from this phone, the strip tells you where to turn them on.
  A card opens the desktop's Task drawer: move the Task, comment on it, to its holder or whom you name, and answer its Question.
  Editing a Task's fields, tags, assignees and links, and deleting it, stay on your laptop, so the drawer leaves them out; the laptops' Dispatchers are under **Agents**.
  Below 768 px the Board shows a list without the strip, one status at a time, and a Task opens as a page.
  On phones and tablets, **[Statistics](tasks.md#statistics)** shows the same four tiles as the dashboard, from the Board and landing answers synced to the device.
  It works offline and picks up confirmed manual merges on the next sync.
- **Needs you** is the desktop's list, at every width ([ADR 0563](adr/0563-ranyars-needs-you-is-the-desktops-list-over-the-phones-board-and-the-live-link-with-prompts-confirmed-natively.md)): one entry per Task, the agents waiting for an answer first, with each reason's count, search, pages and **Dismiss**.
  The Board's requests and Questions come from the Board on the phone, the agents from your paired devices while they are reachable.
  You can also read each device's Dispatcher Symptoms, Mend digests and requests for folder approval ([ADR 0566](adr/0566-needs-you-lists-what-waits-on-every-paired-device.md)).
  Approve or decline a folder on the device that asked.
  You can decide here on a [copy to another workspace](workspaces.md#ask-an-agent-for-a-workspace-about-a-subject) that an agent of a laptop prepared: untick what does not belong, then approve or decline, with your PIN as for an agent's request ([ADR 0678](adr/0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md)).
  The laptop must let this phone answer its agents; a copy into a workspace the phone does not share is decided on the laptop.
  You can also decide on a [change an agent asks to make in a connector](connectors.md#let-agents-ask-to-change-things) of that laptop, with your PIN: the entry shows all that would be sent, and the laptop sends it only to a phone it lets answer its agents ([ADR 0702](adr/0702-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md)).
  Answer a Question in place by tapping one of its options, the recommended one marked, or by writing your own, offline too; the answer syncs at the next exchange.
  An agent's request is answered in place, with [your PIN](#unlock) if the last one no longer counts, as in its session; a device that does not let this phone answer its agents shows the agent and says so.
  When several agents wait on one Task, you can answer each agent's first prompt in any order here, on Home or in the tablet Board's strip.
  An agent's next prompt appears once you answer its first.
  An entry's title opens the waiting agent's session at its request, otherwise its Task: on a tablet in the Board's drawer, on a phone as a page whose **Back** returns to the list.
  Dismissing an agent puts it away on this phone until it asks again or the app locks; a Board request is dismissed on the Board, which syncs.
- **Agents** lists the sessions running on your paired devices, those that need an answer first, with their state, client, project and device, whose line wraps rather than cut the device, and **History**, the sessions the app saw end ([ADR 0539](adr/0539-the-phone-and-tablet-app-opens-each-agent-session-as-a-chat-read-over-the-live-link.md)).
  From 768 px the list takes the desktop Agents page's width.
  Tap one to open it as a chat, in the desktop's conversation view: its conversation, read on its laptop while it is open, ends with the permission request or question waiting for you, and a box below sends it a message, or a prompt to a session Istaryo hosts.
  **Allow** and **Deny**, or the client's own buttons in a hosted session, answer the request, **Stop the turn** cancels a hosted session's turn, and **Stop run** ends a Dispatched run after it asks.
  Those answers count as yours.
  A message counts as yours too, an approval such as "yes, merge it" included, once you turn on **Take what I confirm on `<device>` as my own words** for this phone on the laptop, under **Devices**, in the same list as **Let `<device>` answer my agents** ([ADR 0629](adr/0629-a-message-confirmed-with-ranyars-pin-reaches-claude-code-as-the-persons-own-words.md)).
  It then holds for each message you send while your PIN counts, and the agent reads which phone sent it and when you entered the PIN.
  The line under the message box says so before you send.
  It reaches the sessions Istaryo hosts and Claude Code in a terminal; restart the Claude Code sessions that were open when you turned the switch on.
  With the switch off, and in a terminal session of another client, do not count on a message as your approval ([what counts](threat-model.md#a-message-that-counts-as-approval)): type it in the terminal, or tell the agent to ask with a question you can answer here.
  **Attach**, the paperclip in the box, opens Android's file picker or the camera, as in **Ask**: up to six pictures, text files and documents go with the message, or alone, as chips above it.
  A session Istaryo hosts takes them on a laptop whose release takes files with a message ([ADR 0596](adr/0596-a-hosted-session-takes-images-and-files-with-a-message.md)); a session started in a terminal gets them as files it can open ([ADR 0601](adr/0601-a-session-in-a-terminal-gets-a-messages-files-as-paths.md)).
  A picture is made at most 1568 px on its long side and 2 MB, a text file can be up to 256 KB and a document up to 10 MB, all under 16 MB together; documents need a reader on that laptop, and pictures a client that takes them.
  When the session or its laptop takes no files, or no pictures, **Attach** says why before anything is sent, and the box never sends its text without the files in it.
  The files wait on the phone, in the app's memory only, until the message goes; the lock screen says how many go when it asks for your PIN; they leave the phone once sent, when you cancel, when the app locks and when it restarts ([ADR 0602](adr/0602-ranyar-stages-a-messages-files-on-the-phone-and-its-confirmation-names-them-by-id-and-count.md)).
  A message close to 16 MB may take a few minutes on a slow connection; a cancelled confirmation, a refusal or an offline laptop leaves the text and the files in the box for another try.
  When the laptop goes out of reach, write on: a text you send then waits above the box and goes by itself once the laptop is back, in order and only once ([ADR 0669](adr/0669-a-message-to-an-agent-whose-laptop-is-away-waits-on-the-phone-and-says-so-when-it-comes.md)).
  Until it goes you can change or remove it there, and **Agents** lists all that waits.
  It counts as your own words for as long as your PIN does and for half an hour from it at most, and the agent reads when you wrote it. After a day it no longer goes by itself.
  Answers to permission requests, **Stop** and files need the laptop there.
  **Session details**, the **i** in its header, shows its device, project, folder, branch, how it runs, its Task, the files it changed, and **Stop**.
  To act from the phone, open **What `<phone>` may do here** under **Paired devices** in the laptop's **Devices and sync**, and turn on **Let … answer my agents** ([ADR 0252](adr/0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)).
  Each action needs a live connection, and your PIN if the last one no longer counts ([Unlock](#unlock)).
  **Automode**, at the top, has one row per online device: choose **1 h**, **8 h** or **24 h**.
  That device then allows its agents' permission requests by itself, even while the phone is locked ([ADR 0554](adr/0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md)).
  **On until** shows when it ends, with **Turn off** beside it.
  **Extend** opens **+1 h**, **+8 h** and **+24 h**, which add time, up to 24 hours from now ([ADR 0565](adr/0565-automode-also-runs-for-a-day-and-the-phone-extends-it-without-turning-it-off.md)).
  Each takes your PIN if the last one no longer counts.
  If automode ends before the device gets your extension, it starts again for the hours you chose.
  An older laptop that knows only **1 h** and **8 h** refuses **24 h** and counts an extension from now, which can shorten the time left.
  Automode needs the laptop's **Let … turn on automode** switch for this phone beside **Let … answer my agents**.
  Questions, plans and Cursor CLI calls still wait for you.
  If you turn off automode or either switch on the laptop, the phone shows the change at the next report.
  **Dispatcher**, below it, has a row for each laptop, or one for each workspace you share with it ([ADR 0701](adr/0701-ranyar-controls-a-laptops-dispatcher-and-takes-the-pin-for-what-the-laptop-says-a-change-turns-on.md)).
  Open one to switch its [roles](dispatcher/roles.md), pin their clients, tick **Decides for you**, keep it to its own Tasks and set its limits, with the dashboard's controls.
  The roles are for the workspace the laptop shares with this phone; the limits hold for the whole laptop.
  Switching something off or lowering a limit goes at once.
  Turning something on, raising a limit, choosing another client or letting it take other devices' Tasks again takes your PIN if the last one no longer counts; Ranyar asks the laptop what the change does there, and the PIN screen names it.
  The laptop must be online and have **Let … control this Dispatcher** on for this phone, in the same list as **Let … answer my agents**; an older laptop without that switch needs an update.
  Otherwise the open row says why, and shows the roles the laptop last announced, closed.
  Its running sessions, the clients it may start and temporary switches stay on the laptop.
  History keeps only what names each session, never its conversation, for 7 days ([ADR 0540](adr/0540-the-phone-keeps-the-agent-sessions-it-saw-without-their-conversations-for-history.md)).
- **Selecting and copying** work the same in **Ask** and in a session.
  Hold a word to select it, drag its handles to extend it, and tap **Copy** in Android's toolbar.
  The reply you select in stays as it is, and the page does not scroll, until you let the selection go; what was written meanwhile then shows ([ADR 0626](adr/0626-a-conversation-holds-still-what-the-person-has-selected.md)).
  **Copy** under each message and reply copies the whole of it.
  Hold a link, on any page, to open it, copy its address or share it with another app ([ADR 0627](adr/0627-a-long-press-on-a-link-in-ranyar-offers-to-open-copy-or-share-it.md)).
- **Tokens**, in the sidebar and under **More** on a phone, is the desktop's [Tokens](agents/tokens.md) tab for the agents on your paired devices.
  It shows today, the last 7 days and the output tokens per second of the agents working now, 30 days by client, and the last 7 days by device, client and model.
  The phone runs no agents, so it adds up your paired devices' live reports as a laptop does, and reads them again every 15 seconds ([ADR 0569](adr/0569-devices-keep-daily-token-use-and-share-it-over-the-live-link.md)).
  A device that is offline, or whose report is more than 30 seconds old, is listed with its last report time: the days it last sent still count, but it adds nothing to the live rate.
  A device whose release does not send token figures yet is listed as having none.
  On a phone the tables leave out the new and cached columns; tap a column of the chart for its day.
- **Ask** holds [your chats](#ask-a-laptop-search-chat-and-echo), answered by a laptop, Echo's **Talk** and a microphone to [dictate](#dictate) the question; its **+** menu opens **Search** and **Shared**.
  Ask and an open chat take the width of the desktop's Chat column, with the desktop's conversation view and message box.
- **Search**, in the sidebar, under **More** on a phone and in the message box's **+** menu, is the laptop's **Search** page: the query, the project, memory type and method filters, and up to 20 result cards with their match, project and type ([ADR 0558](adr/0558-a-satellite-gets-search-results-as-memory-nodes-and-opens-one-memory-at-a-time.md)).
  A result carries only a snippet; opening one reads that memory from the laptop that found it, up to 32 000 characters.
  On a tablet in landscape the first result opens beside the list; in portrait and on a phone a tapped result opens as its own page, with **Back to results**.
  **Open full memory** shows the whole memory in a dialog with a **Close** large enough to tap.
  **Open in graph**, **Read in context** and indexing stay on the laptop, and a laptop of an earlier release answers as text, which the page shows as it is.
  With no laptop reachable, the page says so and shows exact-term matches from the phone's own Notes, Board and Artifacts; an Artifact among them opens, and its **Back to Search** returns to the same query, filters and matches.
  Ask a question in **Chat** for facts recalled from memory: the Search page has no **Recall facts**, as on the laptop.
- **Shared**, in Ask's **+** menu, is the laptop's **Add to memory** card with the two ways the share outbox carries, **Web page** (its address) and **Text**, and lists your shares under it ([Share to Istaryo](#share-to-istaryo)).
  It offers **Send again** when a laptop refused one or did not confirm it, in which case it may be stored already.
- **[Notes](notes.md)** has the desktop's search, project filter, editor and Trash.
  At 1024 px and wider the note opens beside the list, and on narrower screens **Back** returns to the list ([ADR 0538](adr/0538-the-phone-and-tablet-app-shows-the-desktops-notes-page-over-the-phones-own-store.md)).
  Notes save as you type even offline, keep the last ten versions and tell you when another device also edited the note.
  The project filter and picker use the projects of notes on this phone.
  A project you pick here or on a paired laptop travels with the Note, and Organize respects your choice on both devices ([ADR 0586](adr/0586-a-notes-project-travels-with-the-note.md)).
  The microphone under the text [dictates](#dictate) at the cursor until you stop it.
  **Summarize** and **Tidy up** ask a laptop ([below](#ask-a-laptop-search-chat-and-echo)).
- **Recordings** is the laptop's Recordings page on the phone's own recordings: each one with its title, state, length and project, and **New recording** to [record a meeting](#record-a-meeting).
  Its **Transcript** opens the laptop's transcript dialog, by speaker; renaming speakers stays on the laptop, and so does the count of memories a recording made.
  **Listen** plays the phone's own audio and **Download** saves it in Downloads, named after the meeting; the phone's server serves it only to its page, at an address made for each recording at each unlock ([ADR 0562](adr/0562-the-phone-serves-a-recordings-audio-to-its-page-under-a-per-recording-key-and-saves-a-download-in-downloads.md)).
  A recording that waits says which laptop transcribes it and warns when that laptop does not take recordings.
  **Transcribe again** also requests a [new transcript](audio-ingestion.md#transcribing-on-a-paired-device) after a successful or failed attempt while the phone still has the audio.
  It asks the same laptop if possible, otherwise the default device when it syncs recordings, or the most recently seen laptop that does.
  Use **Transcribe on** to choose another laptop.
  **Delete audio**, for a transcribed recording, asks first and keeps the transcript; as on a laptop, the laptops that sync recordings delete their copy at the next exchange.
  A whole recording, with its memories, is deleted on the laptop.
- **Reminders** is the laptop's Reminders page on the phone's own schedule ([ADR 0564](adr/0564-ranyars-reminders-page-is-the-desktops-and-sets-reminders-and-timers-on-the-phones-own-schedule.md)).
  **Now** holds the alerts waiting, with **Done** and **Snooze** for 5, 10 or 30 minutes; **Upcoming** groups what is to come by day, and **Past** keeps what rang, was done or was cancelled, each with its kind and, for a job or question a laptop runs, that laptop's name.
  In **Upcoming** and **Past**, a reminder set with **New** on the phone reads “from dashboard” followed by the phone's name, just as one set on a laptop names that laptop.
  **New** sets a reminder or a timer, and the pencil changes one, in the laptop's editor; the phone rings it with its own alarm ([Reminders](#reminders)) and sends it to your laptops at the next exchange.
  Scheduled jobs and questions for Istaryo are set on a laptop, since only a laptop runs a job or answers a question; on the phone you can change a laptop's question and cancel its job.
- **[Core memories](dashboard.md#core-memories)** on a tablet is the laptop's page over the core memories kept on the phone: the session budget, the **Conflicts**, **Guidelines**, **Proposed**, **Recorded** and **Retired** tabs, and their search and filters.
  From 768 px you can approve or reject proposals, retire or restore core memories, settle conflicts and accept or decline rewrites, from a row, a selection or the [desktop shortcuts](dashboard.md#core-memories).
  Tap **Undo** or press `z` to take back a decision, including reopening a conflict and restoring what the decision retired.
  Write a guideline or make one from one or more recorded core memories.
  You can edit the text, kind and where it applies, choosing **Every project** or a project known from the synced Board or core memories.
  Approvals, restores and edits apply only to the version you saw ([ADR 0382](adr/0382-a-review-decision-applies-only-to-the-version-the-person-was-shown.md)).
  If another device changed it, the page shows the newer text and why the change was refused.
  **Retry** decides on that version.
  For a text edit the newer text appears above your draft, so you can **Save** again to replace it or **Cancel** to keep it.
  Changes work offline and sync at the next exchange.
  Open the original sources on your laptop.
  Below 768 px, a phone keeps its short list, where you can write a new preference for every project or tap a core memory to edit its text.
- **[Skills and personas](skills.md)** on a tablet is the laptop's Skills page over the skills and personas kept on the phone: the **Skills**, **Personas**, **Built-in skills** and **Removed** lists and each one's details, files, earlier versions and a fork's difference from its built-in.
  At 1024 px and wider the open one shows beside the list; on narrower screens it takes the page and **All skills and personas** returns to the list.
  You can write a new skill or persona and edit its instructions, its `SKILL.md` or `PERSONA.md`, as on a phone; an edit is saved only to the version you opened, and when another device changed it meanwhile your text stays until **Revert** shows the newer one.
  Its other files, enabling, disabling, removing and restoring, earlier versions, and forking or resetting a built-in happen on your laptop: the page shows those buttons disabled and says so.
  A phone keeps its short list, where tapping one opens its instructions to edit.
- **[Artifacts](artifacts.md)** shows the desktop's cards: each Artifact's latest thumbnail, or the poster of its Kind when it has none or sync has not brought it yet, with its Kind, title, description, latest Version and its note, Project, who made it, when it changed and its open Comments.
  Thumbnails load as their cards scroll into view.
  Search and the Kind chips, each with its count, narrow the library, and **List** shows compact rows instead of the **Gallery**'s cards, one column on a phone, two on a tablet in portrait and three in landscape.
  The library shows 24 at first and **Show more** adds as many; **Archive** holds those nothing changed for 30 days, as [on the desktop](artifacts.md#the-artifacts-page).
  At 1024 px and wider an opened Artifact shows beside the list, which groups the Artifacts under **Pinned**, **This week** and **Earlier**; on narrower screens it takes the page and **Back** returns to the library.
  An open Artifact plays as on the desktop.
  A deck plays one slide at a time with its slide list, speaker notes, **Previous** and **Next** and a swipe; a canvas shows its screens on the board, opens one alone and plays them; a page, drawing, picture or diagram runs in a sandboxed frame; documents and code are rendered on the phone.
  **Full screen** shows the Artifact alone.
  At 1024 px and wider, beside the list, the Artifact sits above its **Comments**, **Versions** and **About** tabs, and while you read them a bar keeps a deck's slide in reach.
  On narrower screens a bar under the Artifact shows the newest open Comment and opens the Comments, Versions and About in a sheet.
  Each Comment shows who wrote it, on which Version and when, and the box at the bottom adds one to the Version you read, offline too; it syncs at the next exchange.
  Open an older Version from **Versions** or the version menu by the title.
  **Share**, at the top, makes a [Public link](artifacts.md#public-links) to the Version you read, for 1 hour to 7 days ([ADR 0711](adr/0711-ranyar-has-a-laptop-make-a-public-link-and-takes-the-pin-for-what-the-laptop-says-it-shows.md)).
  A laptop makes the link and answers its visitors, so it must be online then, and it needs that Version and a relay that offers Public links.
  Ranyar takes your [default device](#page-by-page) if it can, otherwise another laptop, and names it; when none can, it says for each laptop why and what to do.
  Ranyar asks for its [PIN](#unlock) unless it still counts, and names the Version, how long the link lasts, the laptop and the Artifact there.
  Then copy the address or hand it to another app.
  The number beside **Share** counts the live links, and **Share** then opens their list, to copy, share or revoke one.
  Revoking takes no PIN and works offline; a laptop stops serving the link once the revocation reaches it, within about a minute while both are online.
  Links made from the phone carry no [link name](artifacts.md#your-name-in-links) and no preview text.
  Pinning a Comment to a spot and resolving it stay on the laptop, a Demo plays only there, and a diagram needs the network to draw.
  The phone's own server shows each Version's files to the viewer at an address only the page knows, in a sandbox that cannot reach the page or its data ([ADR 0553](adr/0553-the-phone-serves-an-artifacts-files-to-its-frames-under-a-per-version-key-at-an-opaque-origin.md)).

### Links

A link in a chat, an agent's session, a Task, a Note or a Comment opens where Ranyar can show it, since a laptop's dashboard address, such as `http://127.0.0.1:8420/artifacts/?id=A-r7k2m`, leads nowhere on the phone:

- **An Artifact, a Task or a Note** opens on Ranyar's own page, an Artifact at the Version the link names.
  An Artifact's **Back** returns to the chat, session or Task you came from.
  When the Artifact has not reached the phone, the page says so; when only that Version is missing, it shows the latest one here and says so.
- **A page both have**, such as the Board or **Needs you**, opens in Ranyar.
- **Another address on the laptop**, such as its settings or a program you run there, does not open: Ranyar says that it opens on your laptop and offers to copy it.
- **Any other `http` or `https` address** opens in your browser, or in the app Android opens it with, and Ranyar asks for [its PIN](#unlock) when you come back.

The links of an Artifact written in Markdown work the same way; those of an HTML page, a deck or a canvas do not leave the sandbox it is shown in.
An address in a visitor's Comment on an Artifact stays plain text.

### Start a session on a device

**New session on a device** in the sidebar, a device card's **New session** on Home and the **+** in an open session's header open one sheet ([ADR 0542](adr/0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md)):
1. Choose the device; one that does not let this device start sessions there, or is offline, says why.
2. The sheet asks that device what it can start: its workspaces, the projects it knows a folder for, the clients installed where the session would run, and how many hosted sessions run of how many it allows.
3. Choose **A project**, or **A new idea**, which that device makes a new folder and git repository for under its `remote.ideas_dir`.
4. Choose the client and its mode, write the first prompt (for a new idea, an empty prompt sends the idea), and tap **Start**.
5. Enter your PIN if Ranyar asks for it.
   The device checks its switch again, starts a hosted session with remote control on, named as started from this phone, and the app opens it as a chat.
   This can take up to 90 seconds when that device has to start WSL first.
   Close the sheet to go on meanwhile; a notice then offers **Open** once the session has started ([ADR 0594](adr/0594-ranyar-answers-each-agent-action-with-a-token-and-sends-the-page-its-reply-later.md)).

To write to the new session, answer it or stop it from the phone, the device's **Let … answer my agents** switch must be on too; the sheet says when it is not.

### What it does not do

- It keeps no memories, facts or source snapshots and no Qdrant.
  It makes vectors only of [long chats](#chat-without-a-laptop) kept on it, for the model on the device.
  Search, transcription and saving to memory happen on a paired laptop, and so does Chat unless [no laptop is reachable](#chat-without-a-laptop).
  Home keeps the last memory summary for offline use, including the counts and the ten newest sources' redacted titles ([ADR 0557](adr/0557-a-satellite-reads-its-laptops-memory-summary-and-keeps-the-last-answer-with-its-time.md)).
  Ranyar deletes it as soon as you pause, end or forget that pairing on the phone, or when the phone learns of the change from the laptop.
  Pairing the same laptop again starts without the old summary.
- It runs no coding agents and no Dispatcher of its own, so a Task is never meant for it, and Dispatchers neither wait for it nor send it claims.
  **New session** starts a session on a paired device, never on the phone.
- It schedules no jobs, since it runs no queue; a job set on a laptop runs only there.
- It listens for ["Listen Echo"](#listen-echo) only where you turned that on, and only while the device charges; otherwise the microphone opens when you tap.
- It cannot record calls held in other apps, such as the phone app, Meet, Zoom or Teams, because Android does not let apps record their audio: record those calls on the laptop.

## Ask a laptop: search, Chat and Echo

Each request goes to one **home device**: the [default device](#page-by-page) you picked in **Settings → Who answers** (`sync.home_device`) when it is online, otherwise the linked laptop seen last ([ADR 0512](adr/0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)).
A request is never sent to two laptops, and the laptop answers only from the workspace paired with the phone.

- **Search** sends its query to the home device ([the Search page](#page-by-page)).
- **Chat** streams the laptop's reply from its local model or model connection, which may look things up in memory.
  Tap **Attach** in **Ask** to open Android's file picker or take a picture with the camera.
  You can send up to six files together, with or without a question.
  Pictures, text files and documents attached in **Ask** travel with the question to that same laptop over the encrypted live link ([ADR 0570](adr/0570-chat-keeps-attachments-with-the-message.md)).
  For a chat kept there, the laptop saves the originals until you delete the chat.
  It redacts the file text and sends pictures unchanged only to the chosen remote model.
  A laptop using its local model refuses a picture before saving the question.
  **Attach** is the paperclip beside **+**, as in the laptop's **Chat**: the files wait as chips above the question, a picture is made at most 1568 px on its long side, and text files can be up to 256 KB and documents up to 10 MB.
  A laptop that refuses a file says why in the reply, and **Retry** sends the same files again.
  The pictures you just sent show in the chat; a chat opened from the laptop names its files without showing them.
  Each lookup shows as a row, as in the laptop's **Chat**: what it did and to what, such as a search's words or a file's path, and whether it failed; three or more in a row fold into one row that opens to them ([ADR 0548](adr/0548-a-satellite-sees-each-tool-call-of-a-laptops-reply-without-its-result.md)).
  What a lookup found stays on the laptop; only the answer written from it reaches the phone.
  Ask for a [workspace about one subject](workspaces.md#ask-an-agent-for-a-workspace-about-a-subject) here too: the laptop prepares the list, and you approve it in **Needs you**.
  **Stop** stops the reply on the laptop, and after an error **Retry** asks again.
- **Your chats** are listed by day, in the sidebar on a tablet (in portrait, the rail's **Menu** opens it) and on the **Ask** page on a phone: open one to continue it, or start one with **New chat**, or on a phone by asking from the list ([ADR 0541](adr/0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md)).
  A chat you start while a laptop is reachable is kept on that laptop, as one of its own chats, so its **Chat** page lists it too, and the chats you started there open on the phone, with their lookups in place.
  It continues only on that laptop: while it is away, the chat says so.
  A chat you start without a laptop, beside a laptop with an older release, or with [a server of your own](#a-server-of-your-own) is kept on the phone and listed under **On this phone**.
  A laptop answers its later turns when one is reachable, unless your own server answers first.
  The page says under the box where answers come from and where the chat is kept.
- **Talk** is a [spoken conversation with Echo](#talk-with-echo).
- In a Note, **Summarize** and **Tidy up** ask the laptop's Notes model, and show only while a laptop that can answer is reachable.
  The phone keeps the summary beside the note and saves the tidied text, keeping your words as a version for **Bring back my words**.
  A note you leave untitled is named by a laptop with the local model, a few minutes after it syncs there.

### Talk with Echo

Tap **Talk** in **Ask** and speak: Echo answers aloud and then listens again, until you end it ([ADR 0650](adr/0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md)).
Echo stands beside the conversation on a tablet and above it on a phone, and what you both say shows in the chat.
It speaks in Android's voice, or in [its own](#echos-voices) once you download it.

- **Pauses are fine.** Echo waits under a second after a whole command, a second and a half after a sentence, and four seconds after words that cannot be the end, such as "and", "the" or "set the study".
- **Interrupt it by speaking.** Two words, or just "stop" or "wait", stop Echo, and what you say next is your next question. Where the device cannot take Echo's own voice out of the microphone's sound, tap Echo instead.
- **Go on before it answers,** and both parts become one question.
- **Mute** closes the microphone while the conversation stays; **Type instead** goes back to the box with your draft.
- **Say "goodbye" or tap End** to stop. After half a minute without a word the microphone closes by itself, and a tap on Echo opens it again.

Android's speech recognizer turns your words into text, on the device when it has a speech pack for its language.
Without one, Talk may use the recognizer's online service, waits for its turn, and is stopped with a tap.
Talk needs such a service, for example the one in Google's app.
Your words are sent once you pause; to read a question before you send it, [dictate](#dictate).
Starting a dictation or a recording ends the conversation.

What you say about [your lights](#lights), [the heating](#heating), [music](#music) and [other devices](#other-devices) is done on the device, and [what Echo looks up or adds](#ask-echo) as well.
Told to do something that Istaryo cannot, such as "lock the front door" or "call my sister", Echo says that nothing has changed ([ADR 0651](adr/0651-echo-itself-refuses-an-order-that-nothing-in-istaryo-can-carry-out.md)).

### Lights

Echo can turn the lights of your Google Home on and off and dim them, without a laptop ([ADR 0645](adr/0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md)).
It is off until you connect your home.

1. In **Settings → Google Home**, tap **Connect Google Home**.
2. In Google's own screen, choose your account and the home Ranyar may use.
   Ranyar then asks for its PIN and shows your lights and other devices by room.

Until Google has approved Ranyar, only accounts on its test list can connect.
The card shows only in a build with [Google's library](https://github.com/alexandruleca/istaryo/blob/main/android/README.md#google-home), as each release has, and needs Google Play services on the device.

Then tap **Talk** and name a light or a room:

| You say | What happens |
| --- | --- |
| "Turn off the kitchen lights", "Turn off the kitchen light" | Every light in the room Kitchen goes off. |
| "Turn on the desk lamp" | That light goes on. |
| "Dim the bedroom lights to 40 percent" | Those that can be dimmed go to 40%; Echo names the others. |
| "Turn off all the lights" | All of them go off. |
| "Set the desk lamp" | Echo asks what to: say "off", "on" or "40 percent". |

A lamp on a smart plug counts when the plug's name in Google Home has "lamp" or "light" in it ([ADR 0674](adr/0674-a-plug-that-is-named-a-lamp-is-one-of-the-lights-for-echo-on-ranyar.md)).
Any other name makes it one of the [other devices](#other-devices), also when you chose the type **Light** for it, which Google does not tell Ranyar: rename it in Google Home.

Echo says what it did, and which lights did not answer.
When your words match no light and no [other device](#other-devices), it says so and changes nothing.
When they match several, or give no value, it asks and takes your next words as the answer.
It takes commands in English.
Anything that is not such a command, such as a question about your lights, goes to Chat as before.

The answer shows in Ask, and no chat keeps it.

Ranyar never asks Google for cameras or doorbells, so it never sees yours, and it never [opens a door or turns off an alarm system](#locks-doors-and-alarm-systems).
**Change what Ranyar may use** opens Google's screen again, and **Disconnect** stops Ranyar from using the home at once.
To take back Google's permission as well, remove Ranyar from your Google Account's connections.

### Heating

With your Google Home [connected](#lights), Echo also sets its thermostats ([ADR 0654](adr/0654-echo-on-ranyar-sets-the-heating-of-a-google-home.md)):

| You say | What happens |
| --- | --- |
| "Set the heating to 21 degrees" | Your only thermostat is set to 21 °C. With several, Echo asks which room, or all of them. |
| "Make the bedroom 21.5 degrees" | The thermostats in that room are set. "Set the bedroom to 21", without "degrees", dims its lights to 21%. |
| "Turn the heating up", "Turn the bedroom heating down by two degrees" | One degree up, two degrees down. |
| "Turn the heating off", "Turn the heating on" | It goes off or on, when the thermostat can. |
| "What is the temperature in the bedroom?", "How warm is it in the bedroom?", "Bedroom temperature" | Echo says what the thermostat there measures and what it is set to, or what a temperature sensor there measures. |

Echo sets 5 to 30 °C, and less when a thermostat takes less; outside that it changes nothing and says so.
It counts in °C, or in Fahrenheit when you say it or the thermostat shows it.
A thermostat that is off is turned on when you name a temperature, and Echo says so.
In a room of your home where nothing measures the temperature, Echo says that; any other place, such as a city, is a question for Chat.
If you connected your home before Ranyar read temperature sensors, tap **Change what Ranyar may use** in **Settings → Google Home** to share them.
One that is set to cooling stays as it is: Echo tells you what it is set to.

### Music

With your Google Home [connected](#lights), Echo also asks its speakers for music ([ADR 0655](adr/0655-echo-on-ranyar-asks-a-speaker-for-music-with-an-automation-that-runs-once.md)):

| You say | What happens |
| --- | --- |
| "Play Christmas songs on the kitchen speaker" | That speaker is asked to play them, from the music service you linked to it. |
| "Play some jazz" | Your only speaker is asked. With several, Echo asks which. |
| "Play some jazz on the home speakers" | A speaker group plays, if its name in Google Home ends in "speakers". One of your speakers is asked to start it ([ADR 0675](adr/0675-echo-on-ranyar-asks-one-speaker-to-play-on-a-group-of-speakers.md)). |
| "Pause the music", "Resume the music", "Next song", "Stop the music" | The speaker is asked for that. Name a room, or say "on all speakers", for more than one. |
| "Set the volume to 40 percent", "Turn the music down in the kitchen" | The speaker's volume changes, by 10% when you give no number. |

Echo says that it passed your request on and cannot see whether it plays, because Google does not tell Ranyar that.
When Google does not confirm the request, Echo says that it failed.

Google lets an app speak to a speaker only from an automation.
So Ranyar makes one called "Ranyar: ask a speaker", runs it and deletes it ten seconds later; you may see it in the Google Home app for that long.

A speaker's assistant can do more than play music, so Echo passes on one short request for music and nothing else.
It refuses a sentence that sounds like more, such as "play jazz and open the garage", and then asks the speaker nothing.
That also refuses some music with such a word in its name: ask the speaker for it yourself.

Music needs the unlocked app; after ["Listen Echo"](#listen-echo) it waits for your PIN.
Televisions and other devices that Google Home does not list as a speaker are not asked for music.

### Other devices

With your Google Home [connected](#lights), Echo also works most other devices in it ([ADR 0671](adr/0671-echo-on-ranyar-works-the-other-devices-of-a-google-home-but-nothing-that-opens-a-way-in.md)):

| You say | What happens |
| --- | --- |
| "Turn on the coffee machine", "Turn off the bedroom fan", "Turn on the TV" | A plug, a fan, an air purifier, an extractor hood, an air conditioner, a television or another device that Google can switch goes on or off. |
| "Set the bedroom fan to 50 percent" | It blows at that speed, when it takes one. |
| "Set the air conditioner to 22 degrees" | It cools to 22 °C, from 16 to 30, when it is already cooling. |
| "Close the bedroom blinds", "Open the curtains halfway", "Stop the blinds" | Blinds, curtains, shades, shutters and awnings move. A percentage is how far they are open. |
| "Start the vacuum", "Pause the vacuum", "Send the vacuum home" | The robot vacuum cleans, waits or goes back to its dock. It cannot be sent to one room from here. |
| "Pause the TV", "Resume the TV" | It pauses or plays, when it lets Google do that. |
| "How long does the washing machine need?", "Is the dishwasher done?" | Echo says what a washing machine, a dryer, a dishwasher or an oven is doing. It does not start or stop one. |
| "How humid is it in the bathroom?", "How is the air in the study?", "Is the kitchen window open?", "Is there any movement in the hall?", "Is there a water leak?" | Echo says what that sensor or smoke alarm reports. |

Name the kind of device, or use its name in Google Home; a room alone means its lights.
With several that fit, Echo asks which, or say "all the fans".

These need the unlocked app, as [music](#music) does.
If you connected your home before Ranyar knew these devices, tap **Change what Ranyar may use** in **Settings → Google Home** to share them.

Echo leaves a plug or a blind alone when it is in a garage or its name speaks of one, a door, a gate, a lock or an alarm, because it may open a way in.
That goes for closing a blind there too.
Ranyar does not ask Google for kettles, cooktops, water valves and sprinklers either.

### Locks, doors and alarm systems

With your Google Home [connected](#lights), Echo tells how your locks, doors, garage doors, gates and alarm system are, and can lock, close and turn them on ([ADR 0673](adr/0673-echo-on-ranyar-tells-how-locks-and-alarm-systems-are-and-may-secure-but-never-open-them.md)).
It never unlocks or opens one, and never turns an alarm system off: use the key, the keypad or the Google Home app.

| You say | What happens |
| --- | --- |
| "Is the front door locked?", "Is the garage open?", "Are all the doors locked?" | Echo says what each of them reports, also when a lock is jammed or not fully locked, and when one is offline. |
| "Is any door open?", "Are all the doors closed?" | Echo also names the doors that only have a contact sensor. |
| "Is the alarm on?" | Echo says whether your alarm system is on, and in which mode. |
| "Lock the front door", "Lock the house" | It is locked, and Echo says so once the lock does. A door that is open is not locked. |
| "Close the garage", "Close the gate" | It is told to close, if it reports that it is open. Ask again in a moment whether it is closed. |
| "Arm the alarm", "Turn on the alarm in night mode" | It goes on. With several modes, Echo asks which. One that is on keeps its mode. |
| "Unlock the front door", "Open the garage", "Turn off the alarm" | Echo refuses, and nothing changes. |

All of it needs the unlocked app, or the [half hour after your PIN](#echo-over-other-apps); before that, Echo says nothing about your doors.
If you connected your home earlier, tap **Change what Ranyar may use** in **Settings → Google Home**.
Google asks for each lock separately, so you can share only some.

Echo knows only the doors that you share with it, and names each one it speaks of.
Say one door at a time, or all of them, and for now: Echo does nothing with "lock the door at ten".
"Set an alarm for seven" is about a clock, not your alarm system.

What Echo can tell and do depends on what the maker gives Google.
A garage door or a gate that does not report whether it is open is left alone, because an opener with one button could open it.
A lock that asks for its own PIN has to be locked at the door or in its app.
When a device is offline or does not confirm a command, Echo says so: check it yourself.

Some garage openers show up in Google Home as a light or a switch.
Echo leaves a switch alone when its name has "garage door", "gate", "opener" or "lock" in it, unless you call it a light: "turn on the gate light".
It cannot tell an opener with another name from a lamp, and lights need no PIN, so do not share such a switch with Ranyar.

### Ask Echo

Tap **Talk** and ask what is going on, or have Echo write something down ([ADR 0649](adr/0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md)).
Echo answers these on the device, at once, from what it has synced:

| You say | What Echo does |
| --- | --- |
| "What are my agents doing?" | Says which agents wait for you, work or are idle on your reachable laptops. |
| "Does anything need me?" | Names the agents and Tasks that wait for you. |
| "What is on the Board?", "What is in review?" | Counts the Tasks and names up to three. |
| "What is due today?" | Reads the reminders that rang and those coming up. |
| "What did we decide about the relay?" | A reachable laptop searches your memories and answers. Without one, Echo looks in the Notes, Tasks and Artifacts on the device and says so. |
| "Remind me tomorrow at nine to call the bank" | Sets a reminder on all your devices. Without a time, Echo asks for one. |
| "Take a note: the meter reads 4,512" | Adds a Note. |
| "Add a task to renew the certificate" | Adds a Task to the Backlog of the project you used last. |

Echo says what it added, and you can delete it on its page.
It never answers, messages, starts or stops an agent: you do that on **Agents**.
It takes these in English; any other question goes to Chat.

Typed in Chat, the same questions are looked up only when the [model on this device](#chat-without-a-laptop) would answer, and typed words add nothing.

### Echo's voices

Echo, Iris and Kai speak on the phone or tablet with the voices they have on your computer, and no laptop or network is needed for it ([ADR 0653](adr/0653-ranyar-makes-echos-own-voices-on-the-device-and-androids-voice-reads-the-rest.md)).
They are off until you download them: 399 MB, over Wi-Fi only, checked before they are used, and the download goes on where it stopped after a break.

1. In **Settings → Echo**, under **Echo's voice**, choose Echo, Iris or Kai.
   The device keeps that choice for itself.
2. Tap **Download**.
   The voices are Supertonic 3 by Supertone, under the [OpenRAIL-M licence](https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE), which forbids some uses.
3. Once they are there, the speaker sign beside each name lets you hear it.

- **English and Romanian.**
  Ranyar picks the language of each sentence by its words, so an answer may change between the two.
  Android's voice reads sentences in any other language, and everything while the voices are not downloaded or too little memory is free.
- **Romanian sounds right with its diacritics.**
  Without them, as in "Maine dimineata", some words come out wrong.
- **The first sentence is heard while the next is made.**
  The first answer after a few minutes of silence takes a second or two longer, since the voices are loaded into memory for it, about half a gigabyte.
- **Remove** takes them off the device again.

### Listen Echo

Say "Listen Echo" from across the room instead of tapping **Talk** ([ADR 0647](adr/0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md), [ADR 0656](adr/0656-echo-wakes-on-listen-echo-instead-of-hey-echo.md)).
It is off until you turn it on, works on Android 13 and later, and listens only while the device charges.

1. In **Settings → Echo**, turn on **Listen for "Listen Echo" while this device charges** and allow the microphone.
2. Tap **Choose the assistant**, open **Default digital assistant app** and choose Ranyar.
   Android lets only its default assistant listen while you use other apps.
3. Put the device on its charger.
   A notification says that Ranyar listens, and Android shows its microphone sign.

Then say "Listen Echo" and what you want in one go, or say it alone, wait for the sound and ask:

| You say | What happens |
| --- | --- |
| "Listen Echo, turn off the kitchen lights" | [Your lights](#lights) change, and Echo says so. |
| "Listen Echo, set the heating to 21 degrees" | [Your thermostat](#heating) is set, and Echo says so. |
| "Listen Echo, set a timer for ten minutes" | The device's clock app keeps the timer. |
| "Listen Echo, what is on my Board today?" | Echo asks for your PIN, then answers. |
| "Listen Echo, never mind" | Nothing. |

Lights, heating and timers are all Echo does without your PIN, and it does them for anyone it hears.
On an unlocked screen Echo comes [over the app you use](#echo-over-other-apps), and asks for the PIN there before it answers anything else, unless you entered it in the last half hour.
With the screen locked or off it only speaks, and music or another question waits in memory for two minutes until you unlock Ranyar.

It takes English, as **Talk**'s commands do, and needs Android's English speech pack on the device; Ranyar asks Android to download it when it is missing.
Speak after a short pause and begin with the phrase: Ranyar looks for it only in the first words after a silence.

What it hears is checked on the device by Android's own on-device recognizer.
Ranyar keeps the words only while it looks for the phrase, never writes them down or logs them, and sends nothing before the phrase.
The microphone closes while Talk, dictation, a meeting's recording, a call or another app uses it, and as soon as you unplug the device.

While Ranyar is the assistant, your assistant before it, such as Google's, no longer answers its own wake word or the gesture that opens it.
That gesture brings [Echo](#echo-over-other-apps) instead.
Android warns that an assistant can read your screen; Ranyar never asks for it.
Android also lets its assistant show over other apps, which the [floating button](#floating-button) uses once you turn that on.
To go back, choose the other assistant in the same list, or turn the switch off to keep Ranyar as the assistant without listening.

### Echo over other apps

Once Ranyar is Android's default assistant, Echo comes over the app you use when you make the assistant's gesture or say its phrase ([ADR 0652](adr/0652-echo-shows-over-other-apps-in-androids-assistant-window-without-a-server-or-a-credential.md)).
You talk with it as in [Talk](#talk-with-echo), and the app under it goes on.

Choose how it shows in **Settings → Echo**, under **Echo over other apps**:

| Layout | How Echo shows |
| --- | --- |
| Beside | In the corner, with speech bubbles. You can go on using the app. Tablets start with it. |
| Card | On a card at the bottom, with the app visible above it. Phones start with it. |
| Stage | On the whole screen, with the words like subtitles. |

- **Lights, heating and timers need no PIN.** For anything else, music included, tap **Enter PIN**, and Echo answers the question you asked.
- **One PIN lasts half an hour,** or [as long as you chose](#unlock), wherever you entered it, and however often Echo comes and goes. Locking the device ends it. Opening Ranyar and acting on agents ask as before ([ADR 0659](adr/0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md)).
- **Echo goes on where you left off.** Its next window joins the same conversation and shows its last words, for as long after them as a PIN counts and while yours does. Say "start over" for a new conversation; locking the device begins one too ([ADR 0668](adr/0668-echos-window-goes-on-with-the-last-conversation-while-the-pin-counts.md)).
- **Your laptops are called as Echo comes.** The first question may take a few seconds: Echo gives an online laptop up to eight to answer before it says that none is reachable.
- **The keyboard button** opens **Ask** in Ranyar, to type instead.
- **Close it** with the X, Back, "goodbye" or, for the card and the stage, a tap beside them. It also goes after ten seconds without a word.

Gestures differ between devices: usually you hold the power button, or swipe up from a lower corner.
Echo comes over other apps on Android 13 and later, once Ranyar may use the microphone.
On a locked screen the gesture opens Ranyar at its PIN.

### Chat without a laptop

**The model on this device**, in **Settings → Who answers**, is a model that runs on the phone or tablet itself, Qwen3.5 2B ([ADR 0646](adr/0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md)).
It is off until you tap **Download**: 1.3 GB, over Wi-Fi only, checked before it is used, and it goes on where it stopped after a break.
Once it is there, it answers Chat and Talk whenever no laptop is reachable, also without a network, and the reply says so.
What you ask stays on the device.

- **Long chats stay whole** ([ADR 0648](adr/0648-a-long-chat-on-the-device-stays-whole-and-its-model-reads-what-fits-the-question.md)).
  Past about 50,000 words the model no longer rereads all of a chat for each question.
  It reads the newer messages word for word, its own notes on the older ones, and the older parts that fit your question, which a second small model finds by meaning.
  The reply says how many parts it used, and every message stays in the chat for you to scroll back to.
  Ask about something old in the words you remember; when the answer misses it, name it more closely.
- **A long file is read whole when you attach it,** up to 262,144 tokens, about 200,000 words.
  The card says how much fits in the memory that is free now, and closing other apps makes room.
  Later questions bring back its parts; attach it again to have all of it read once more.
- **Long texts take time.**
  On a tablet with a Snapdragon 8 Gen 3, 50,000 words take under a minute to read, 90,000 about four minutes and the full size about eleven; the reply shows how far it is.
  The next question in the same chat is quick again, until Ranyar closes or five minutes pass.
- **It knows less than a large model** and is sometimes wrong, it reads no pictures or documents, and it cannot search your memory.
- **Delete chat**, under a chat kept on the device, removes it with its files, notes and vectors.
- **Remove** takes the model off the device again.

The card shows only on a device whose processor can run it.

Under **A server or provider of your own** you can also add one model connection: Anthropic, OpenAI, Google Gemini, or your own server (`https://` unless it is on your own network) ([ADR 0525](adr/0525-a-phone-keeps-its-own-cloud-key-in-the-android-keystore-for-chat-while-no-laptop-is-reachable.md)).
When no laptop is reachable as a turn starts, Chat sends your conversation to that provider without your memory or Notes and labels the answer so.
A server of your own can [answer first, with your memory](#a-server-of-your-own).
Your provider receives attached pictures unchanged and text files with secrets redacted.
Documents such as PDFs and Word files need your laptop.
For chats kept on the phone, Ranyar keeps the file names and the redacted text of text files, and can send pictures from the three most recent messages with pictures to your provider again ([ADR 0572](adr/0572-ranyar-keeps-recent-pictures-for-chat-with-the-phones-key.md)).
A laptop that is reachable but fails gives its error instead of moving the question to a provider.
With the model on this device and a provider, **Who answers without a laptop** picks the first of the two; a picture goes to your provider either way.
The key is sealed by the Android Keystore in the app's private storage: it never syncs, is never sent to a laptop or logged, and the page never shows it.
Only the unlocked dashboard can use it; background sync and Share cannot.
Enter it again on a new phone, or when the app no longer shows it after a screen-lock change.

### A server of your own

Connect your own model server, such as Ollama or vLLM, in **Settings → Who answers** as **Your own server**, and it answers Chat and Echo also while a laptop is there ([ADR 0670](adr/0670-the-persons-own-server-answers-ranyars-chat-first-with-what-a-laptop-finds-in-their-memory.md)).
The laptop then only searches your memory for each question, and what it finds goes to your server with it.
The reply says where it came from: "From Your server, with your memory on Laptop".

- **Answer first, with my memory** turns this on and off.
  It is on by itself when the server's address is on your own network.
  For any other address you turn it on yourself, because your memories go there.
- **Your laptop answers when your server does not:** when it is away, still loading its model, or fails before the first word.
  A server that sleeps is woken meanwhile, so a later question finds it ready.
- **Without a laptop** your server still answers, without your memory, and the reply says so.
- **Your server only writes answers.**
  Reminders, Notes, Tasks, messages and whatever else has to be done go to your laptop, and so do PDFs and Word files.
- **These chats are kept on the phone,** under **On this phone**.
  A chat kept on your laptop goes on there.

Update the laptop too: an earlier release finds only short pieces of your memories for the server.

## Share to Istaryo

Share a link or some text from another app, choose **Save to Istaryo** and tap **Send** ([ADR 0526](adr/0526-android-asks-the-person-to-confirm-each-share-before-it-goes-to-their-memory.md)).
Any app can start a share, so each one needs that tap, and the window shows the start of what you share.
Then it asks for [your PIN](#unlock).
A single link goes to the home device, which fetches it from public addresses only, redacts it and stores it in memory; other text is stored as text.
The share waits up to 20 seconds for a laptop and says where it went; without one, it waits on the phone and goes at a later sync.
**Shared**, in Ask's **+** menu, lists your shares and takes a web page or some text to send the same way ([page by page](#page-by-page)).

## Dictate

The microphone under a [Note](notes.md), in Ask's message box and in the message box of an agent's session writes what you say at the cursor, and at the end of the text when you have not placed one.
It works like a voice recorder ([ADR 0628](adr/0628-ranyar-dictates-through-pauses-until-the-person-stops-it.md)):

1. Tap **Start dictation** and speak once the button turns red.
   Allow the microphone the first time.
2. Pause as long as you like.
   Each phrase is written after you finish it, and you can type, move the cursor and scroll meanwhile.
3. Tap **Stop dictation**.
   The last words are still written.

A message waits in its box until you tap **Send**, which is off while dictation listens.

Dictation also ends when you leave the note or the page, when Ranyar locks or asks for your PIN, and when Android's recognizer keeps failing; Ranyar says why when it ends by itself.
It does not start while a [recording](#record-a-meeting) runs, and while you dictate, Ranyar refuses a new recording and **Talk**, and does not read Echo's answers aloud.
The screen stays on while you dictate.
Ten minutes after your last words Android's own screen timeout counts again, so a dictation you forgot ends when the screen goes off.

It uses Android's speech recognizer, as Talk does: on the phone when that has a speech pack for its language, otherwise perhaps through the recognizer's online service.
Its limits are the recognizer's:

- It listens in turns, and words said in the moment between two turns are lost.
  Before Android 13, and with a recognizer that does not support longer sessions, a turn ends at each pause; otherwise after about five seconds of silence.
  Pause for a moment before you go on.
- Some recognizers play a sound at the start of each turn.
- Words of a phrase you have not finished are lost when you leave the page or lock the phone; tap **Stop dictation** first to keep them.
- Dictating for long uses more battery, and mobile data when the recognizer works online.

## Record a meeting

The phone records a meeting in the room, and a paired laptop transcribes it and tells the voices apart ([ADR 0514](adr/0514-a-paired-device-transcribes-the-recordings-a-satellite-makes.md)).
The laptop needs `sync.recordings` on (**Share recordings between my devices** in the simple dashboard's Settings, **Recordings** under **Device sync** in the advanced one's, or `istaryo config set sync.recordings true`); the phone turns it on for itself.

1. In **Recordings** (under **More** on a phone), give the meeting a title in **New recording** and confirm that everyone in the room knows it is being recorded.
2. Tap **Start recording** and allow the microphone the first time.
   A notification shows that the microphone is in use, with a **Stop** button, and the recording goes on with the screen off, the phone locked or the app closed ([ADR 0523](adr/0523-the-android-app-records-a-meeting-in-a-microphone-foreground-service.md)).
3. Stop it on the page or in the notification.
   The phone sends the audio to the laptop that transcribes it as soon as a network is there, and resumes after a dropped connection.
4. The transcript, by speaker, appears on the phone after the next exchange.

**Recordings** then shows it with its transcript, plays and downloads its audio, and offers another laptop while it waits ([page by page](#page-by-page)).
The audio is mono WebM/Opus, about 14 MB an hour, and stays on the phone.
Some Android recorders write a seek index for a track that does not exist and leave a large area of unused padding.
Before sync, the phone groups the recorded Opus packets into short clusters and writes a seek index for the actual audio track, without re-encoding the sound.
If the phone cannot rebuild the index, it keeps the original recording, which may play only from the beginning.
The phone holds no memories of the transcript, and a laptop's own meetings are not sent to it ([ADR 0522](adr/0522-a-satellite-is-sent-only-the-recordings-it-holds.md)).

## Floating button

A small Istaryo button can stay at the edge of the screen while you use other apps, like the desktop app's [floating orb](dashboard.md#desktop-app) ([ADR 0632](adr/0632-ranyars-floating-button-is-an-overlay-that-only-opens-the-locked-app.md)).
It is off until you turn it on.

1. In **Settings**, turn on **Floating button**.
   **Settings → Echo** has the same switch, **Show it over other apps**.
2. In Android's **Display over other apps** list, choose Ranyar and allow it.
   The button is there as soon as you leave the settings.

Tap it for its four actions; tap beside them or go back to close them.

- **Open Ranyar** opens the app.
- **Talk to Echo** opens Ask and [listens](#ask-a-laptop-search-chat-and-echo) at once.
  While a meeting is recorded it reads **Open Ask** and does not listen.
- **New recording** opens Recordings, where you confirm that the room knows and start it.
  While a meeting is recorded the button has a red rim, and this action is **Stop recording** with the time so far, which stops it without opening Ranyar.
- **Open Agents** opens the Agents page.
  When notifications that something needs you came since you last had Ranyar open, the button counts them and this action opens **Needs you**.

Ranyar still asks for its PIN whenever one of them opens it.
Drag the button to move it; it slides to the nearer edge and keeps its place, also when you turn the device and after a restart.
It hides while Ranyar is on screen, on the lock screen, and where Android allows no other app on top, such as its own settings.

While it is on, Android shows a silent notification, and Ranyar stays in memory.
Turn it off with **Turn off** in that notification or in **Settings**.

## Reminders

Reminders and timers set on any paired device ring on the phone at their time, offline too, once an exchange has brought them ([ADR 0515](adr/0515-reminders-sync-between-paired-devices.md), [ADR 0524](adr/0524-the-android-app-rings-synced-reminders-with-one-exact-alarm.md)).
Each alert is a notification with **Done** and **Snooze** (ten minutes), which shows only while the phone is unlocked; the lock screen reads "Reminder" ([what the lock screen shows](#what-the-lock-screen-shows)).
When an agent set it, the alert says which one ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).
An alert due while Ranyar's notifications or its Reminders channel are off keeps waiting, and is notified once you allow them: at once from the app's prompt, otherwise by the next unlock.
Done or snoozed on the phone reaches your other devices at the next exchange, and done on a laptop clears the phone's notification at the next exchange.
**Reminders** (under **More** on a phone) shows what waits and what is to come, and sets reminders and timers on the phone ([page by page](#page-by-page)).
The app uses exact alarms, which an APK installed directly may use, and sets them again after the phone restarts.
When the phone changes time zone, reminders that repeat at a time of day in the zone it left keep that time on the new clock, on your other devices too ([ADR 0589](adr/0589-a-phone-that-changes-time-zone-takes-its-daily-reminders-to-the-new-clock.md)).
One-time reminders and timers still ring at the same moment.

## Push notifications

A laptop tells the phone when an agent has waited 15 seconds for your answer, when a Task enters Review or a Question is asked for you, and when a comment is addressed to you.
It also tells the phone when a visitor of a [Public link](artifacts.md#comments-from-a-public-links-visitors) commented on an Artifact ([below](#a-visitors-comment)).
It says nothing of a request that its terminal takes over by then: Codex's, Cursor's and that of a Claude Code subagent in the background.
It does tell the phone of such a subagent's request while **Remote control** is on for the session, because it then waits for up to an hour ([Live](agents/live.md)).
The laptop where it happens sends it, so several laptops do not notify for the same event.

The message is encrypted on the laptop for keys only the phone holds, and the phone decrypts it itself ([ADR 0513](adr/0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md), [ADR 0519](adr/0519-the-phone-decrypts-push-itself-with-one-keystore-wrapped-key-set-for-fcm-and-unifiedpush.md)).
It holds only its kind, a redacted title and the item to open; an agent's names only the client and the kind of answer, never what it asks.

- **With Google Play services**, the app registers through FCM and the push gateway on the relay, `push.quentistaryo.com` by default.
  The gateway keeps no list of phones and forwards only ciphertext it cannot read, logging neither tokens nor messages.
- **Without them**, install a [UnifiedPush](https://unifiedpush.org/) distributor such as ntfy before you open Ranyar, and the laptops send the same encrypted message to it.
- **With neither**, the phone checks with your laptops every 15 minutes or more.

After the first unlock, the app asks for permission to show notifications.
On the lock screen it reads only "Something needs you".
Tapping it opens an agent's session at its request, the Board at that Task, or the Artifact, once you enter your PIN; where several wait, tapping that line on the lock screen opens **Needs you**, or **Artifacts** when all are about visitors' Comments.
**Settings → Notifications** names the push host.
For a host other than `push.quentistaryo.com`, it shows the `istaryo config set sync.push_hosts …` command to run on each laptop ([sync](sync.md#encrypted-board-notifications)).

### A visitor's Comment

When a visitor comments on an Artifact through a Public link, the laptop that took the Comment tells the phone ([ADR 0700](adr/0700-a-visitors-comment-notifies-the-phone-once-for-each-artifact.md)).
Your own Comments, what agents do with a Comment and new Versions send nothing.

- **It reads "A visitor commented"** with the Artifact's title, and never what the visitor wrote or the name they gave.
- **Tapping it opens the Artifact**, where the Comment is.
- **One stands for each Artifact.**
  While it does, more Comments on that Artifact neither add one nor sound; it goes when you tap it, swipe it away or open the Artifact in Ranyar.
- **The laptop sends at most one message for each Artifact every 10 minutes**, however many visitors comment: the first at once, the others together when that time is over, if you have not resolved or deleted them by then.
  So one more can come within 10 minutes about Comments you have just read in Ranyar.

It follows the settings of the other notifications, and it needs a laptop and a Ranyar that both have it: an earlier Ranyar shows nothing for it, and an earlier laptop does not send it.

### What the lock screen shows

While the phone or tablet is locked, Ranyar's notifications show no text of yours, whatever Android's own setting for sensitive notifications says ([ADR 0694](adr/0694-ranyars-private-notifications-are-secret-ones-under-a-short-line.md)).

- **Locked, one line for each kind:** "Something needs you" for whatever waits for you, and "Reminder" for reminders and timers.
  It says neither what waits nor how much.
- **Unlocked, one group for each kind,** under the name Ranyar: that line first, then each notification with its text and buttons.
  Open the group to reach a reminder's **Done** and **Snooze**.
- **When the device locks again,** the lock screen goes back to the short line.
  Android itself does that, so it does not depend on Ranyar still running.
- **Swiping the line away on the lock screen** leaves the full notifications for when you unlock.
  Swiping the closed group away clears all of that kind from Android's notifications; they stay in **Needs you** and **Reminders**.
- **A device without a PIN, pattern or password** is never locked in this sense, and its lock screen is no protection.

Ranyar's other notifications say only what it does, such as recording a meeting or listening for "Listen Echo", and never what it is about.

## Updates

**Settings → Updates** shows the installed version and the update channel, **Stable releases** or **Dev builds as well** (`update.channel`), and has a **Check for updates** button.
The app also checks the channel's GitHub releases every six hours, when a network is there and the battery is not low ([ADR 0521](adr/0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md)).

It downloads `istaryo-ranyar-arm64.apk` and offers it only when:

- the release's `SHA256SUMS` lists one checksum for it, which the app reads before downloading, and the file matches;
- its version code is its release's, and higher than the installed one;
- it is signed with the installed app's certificate.

Otherwise it deletes the file, and **Settings → Updates** shows "Refused *version*: *reason*".
Installing asks you in the app ("Update Istaryo Ranyar to *version*?") and then in Android's installer; the first time, Android also asks you to allow installs from Ranyar.
On a phone with the Play Store, Play Protect may show "App scan recommended" for an APK it has not seen; you choose there whether Google scans it first or it installs without scanning.

## If the page stays white

On one tablet with Android 12, Ranyar's page stayed white when it was opened again after **Force stop** in Android's settings.
Restart the device, and it opens as before.
On Android 16 it opened every time after a force stop.
