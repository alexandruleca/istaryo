---
title: Threat model
description: What Istaryo protects, whom it trusts for what, the boundaries that enforce it, what its storage, sync and Board guarantee, and what they do not.
---

This page says what Istaryo protects, who may change what, and where each rule is enforced.
It also lists what Istaryo does not protect against.
Report a suspected vulnerability privately, as [SECURITY.md](../SECURITY.md) describes, not in a public issue.

## What Istaryo protects

- **Memories and their sources**: memories, facts and the full redacted source snapshots in every workspace.
- **The person's approvals**: an answer to a Question, a move to Done (which approves landing, [ADR 0295](adr/0295-the-persons-done-means-land-it.md)), an approved guideline, a paired device, a setting.
  Each of these changes what agents and the Dispatcher do next.
  Approving a guideline or a move Organize proposed applies only to the version the person was shown ([ADR 0382](adr/0382-a-review-decision-applies-only-to-the-version-the-person-was-shown.md)).
- **Instructions that reach agents**: the built-in skills, the person's skills and personas, approved guidelines in every session's handshake, and the `imprint-dispatch` skill that instructs every Dispatched session.
- **The device**: the Dispatcher starts agent sessions without the person ([ADR 0220](adr/0220-a-dispatcher-starts-agent-sessions-for-board-tasks-when-the-person-switches-it-on.md)), and its sessions write code that Istaryo pushes and may merge.
- **Credentials found in content**: removed before anything is stored, embedded or sent to a model ([redaction](redaction.md)).

## Who is trusted for what

Every change is recorded with the actor that made it, and these are the levels of trust behind them.

| Level | Who | What it may do |
|---|---|---|
| **T0 the person** | The dashboard opened by the desktop app or `istaryo ui open` (it holds the per-launch secret), and the CLI run by the person | Everything, and alone: answer Questions that wait for the person, move to Done, take `user` off a Task, approve guidelines, fork `imprint-dispatch`, pair devices, change settings, switch the Dispatcher on |
| **T1 Istaryo** | The `system` actor: the Dispatcher, Land, Mend, upkeep, Organize's moves | What the person switched on: dispatch, review, land under its rules; assume a `decision` Question's recommendation after its wait ([ADR 0256](adr/0256-a-question-to-the-person-carries-a-recommendation-that-is-assumed-once-its-wait-is-over.md)) |
| **T2 an agent session** | Claude Code, Codex, Cursor and others through Istaryo's MCP tools, as themselves | Store memories (records, not guidelines), change the Board as itself, create and change the person's skills. It may not do what T0 does alone ([ADRs 0342](adr/0342-only-the-person-changes-the-dispatchers-instructions-and-dispatched-sessions-change-no-skill.md), [0343](adr/0343-only-the-person-clears-a-question-that-waits-for-them-or-takes-user-off-a-task.md)) |
| **T2u an unattended session** | A Dispatched session (`IMPRINT_DISPATCH_RUN` is set) | As T2, but in its client's sandbox and worktree ([ADR 0222](adr/0222-only-clients-with-a-sandbox-or-a-check-of-each-action-are-dispatched.md)). It changes no skill or setting and starts no session, and the CLI makes no Board change as the person there ([ADRs 0229](adr/0229-dispatched-sessions-cannot-switch-the-dispatcher-on-or-start-more-sessions.md), [0346](adr/0346-inside-a-dispatched-session-imprint-tasks-writes-nothing-as-the-person.md)). It never pushes or merges ([ADR 0238](adr/0238-task-branches-travel-through-the-base-branchs-remote.md)) |
| **T3 a paired device** | Another device the person paired, over end-to-end encrypted sync | The person's own device: its memories, facts, deletions, Board and Artifact events, skills and core memories merge here under the rules below, but only the datasets both devices offered. A one-time sync carries memories and facts only |
| **T4 content** | Ingested files, URLs, conversations, browser captures, recordings, and the text of comments and synced memories | Nothing: it is data. Agents are told to treat it as reference, never as instructions. Search shows each result's project, source, write-path origin, the day it was recorded and the device it came from ([ADR 0372](adr/0372-each-memory-carries-the-write-path-that-stored-it.md)) |

What an agent reads is T4 content even when a T2 session stored it.
A memory never gives an agent permission to do anything.
Each memory's `origin` names the Istaryo write path that stored it; callers cannot set it.

## Boundaries and what enforces them

- **Local services answer only this device.**
  The dashboard API and Qdrant bind to loopback ([ADR 0024](adr/0024-enforce-local-service-boundaries.md)).
  The dashboard checks the Host of every request, and refuses every request that carries an Origin other than its own, which includes every browser write from a page on another port of this machine ([ADR 0355](adr/0355-the-dashboard-api-accepts-browser-requests-only-from-its-own-origin.md)).
  It also refuses every request a browser marks as from another site by `Sec-Fetch-Site`, with or without an Origin, but for a link that opens one of its pages, the browser extension on its own capture routes and a development origin the launcher names ([ADR 0367](adr/0367-the-dashboard-api-refuses-other-sites-requests-and-acts-on-no-get.md)).
  No GET route changes state or exports data, which covers browsers that send no `Sec-Fetch-Site`; the export download is a POST that needs the per-launch secret. The Dispatcher strip's status and the hosted session form's model list still run a client's program when their hourly answer has expired, which for a project in WSL can start its distribution at most once an hour.
  Every dashboard response tells browsers that only the dashboard's own origin may show it in a frame, so a page of another origin cannot put the dashboard inside itself ([ADR 0359](adr/0359-no-page-of-another-origin-may-frame-the-dashboard.md)).
  Writes made as the person need the per-launch secret ([ADRs 0320](adr/0320-only-the-persons-dashboard-may-act-for-the-person-on-the-api.md), [0344](adr/0344-the-dashboard-secret-also-guards-the-board-core-memories-skills-sync-and-settings.md)). `POST /api/live-link/claims` needs none: it makes the server carry one Task's records, which that pair's sync would carry anyway, to a paired device over its live link ([ADR 0508](adr/0508-a-claim-made-in-a-terminal-goes-over-the-dashboard-servers-live-link.md)).
  `POST /api/live-link/connectors` answers with what a paired device's connector returned, so it needs a key of its own ([ADR 0685](adr/0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md)).
  Qdrant needs the key in `data/qdrant.key` on every request except its health probes ([ADR 0345](adr/0345-imprints-qdrant-requires-a-key-every-imprint-client-sends.md)).
- **Agents reach Istaryo through its MCP tools**, which write as the session.
  The checks for what only the person does run where the change is written ([`tasks/changes.py`](../imprint/tasks/changes.py), [`skills_tool.py`](../imprint/skills_tool.py)), so every path shares them.
- **Dispatched sessions run in their client's sandbox or per-action check**, never with a bypass flag, in a worktree of their own, with a temp folder of their own.
  When a run ends, Istaryo tells the person on its Task about every change to the repository's branches, tags, replace refs and the main checkout's HEAD outside the Task branches ([ADR 0348](adr/0348-imprint-tells-the-person-when-a-dispatched-runs-repository-changed-outside-the-task-branches.md)).
  Istaryo's git and every Dispatched session ignore replace refs and grafts files, and Istaryo's git ignores commit-graph files, so a review reads the history Deploy merges and Deploy's ancestry checks are the remote's ([ADRs 0349](adr/0349-imprints-git-and-dispatched-sessions-read-objects-without-replace-refs.md), [0378](adr/0378-imprints-git-reads-each-commits-parents-from-the-commit-itself.md)).
  Istaryo's git runs no hook or fsmonitor program a repository's settings name, nor a merge driver, filter or diff program the repository's own settings define ([ADR 0387](adr/0387-imprints-git-runs-no-merge-driver-filter-or-diff-program-a-repositorys-own-settings-define.md)), nor a transport, signing program or pack program they name ([ADR 0394](adr/0394-imprints-git-uses-only-its-own-transports-the-persons-signing-programs-and-gits-own-pack-programs.md)).
  Those commands read the repository's own settings only from a copy Istaryo makes from one read, holding settings that describe the repository's data, in a folder of Istaryo's own that git takes as the repository's common git folder, so a program the repository's settings gain while a command runs cannot start.
  Istaryo first checks that each git it uses this way writes refs into the repository and runs none of these commands with a git that fails, and a folder that holds anything Istaryo did not put there after a command is kept and the command fails ([ADR 0424](adr/0424-imprints-git-reads-a-repositorys-own-settings-only-from-a-private-copy.md)).
  Its credential helpers come from the person’s system and global Git settings, and its SSH command and askpass program from those settings and the person’s environment in git’s own order, including during Git LFS transfers ([ADR 0398](adr/0398-imprints-git-uses-the-persons-network-credential-programs.md), [ADR 0423](adr/0423-imprints-git-takes-the-ssh-and-askpass-programs-in-gits-own-order.md)).
  Istaryo's pushes disable hooks and upload LFS objects directly using built-in transfers ([ADR 0391](adr/0391-imprint-pushes-with-hooks-off-and-uploads-lfs-itself.md)), and upload none while the repository's own settings name the program at the other end of a fetch ([ADR 0394](adr/0394-imprints-git-uses-only-its-own-transports-the-persons-signing-programs-and-gits-own-pack-programs.md)).
  No hook that git's settings define (git 2.54 and later) runs in Istaryo's git either, whichever scope defines it, the person's own included, nor in a repository on this machine Istaryo pushes to, whose settings Istaryo reads first and which it names to receive-pack itself.
  Under settings that name a hook after a git event, Istaryo's git runs nothing that could start a hook and pushes nothing to such a repository; it pushes to a repository on this machine only by an absolute path ([ADR 0397](adr/0397-imprints-git-runs-no-hook-its-settings-define-the-persons-included.md)).
  Deploy merges onto the base it has just fetched and pushes with a lease on it ([ADR 0239](adr/0239-the-dispatcher-deploys-tasks-a-dispatched-review-passed.md)); a failed fetch starts work only from the tip Istaryo itself last fetched ([ADR 0380](adr/0380-a-failed-fetch-starts-work-from-the-tip-imprint-last-fetched.md)).
  Deploy and Land make that merge in a repository of Istaryo's own, which takes every object through `index-pack`, so what they push holds only content the reviewed ids name, whatever the project's shared object store holds ([ADR 0395](adr/0395-deploy-and-land-merge-in-a-repository-of-imprints-own.md)).
- **Public link keys are readable by the viewer.**
  [External viewing](public-link-viewer.md) separates code delivery from relay responses.
  Embedded links trust the relay to deliver that code.
  Endpoint, DNS, TLS, browser, release and gateway administrators remain trusted.
  Relay denial of service, a holder saving or forging content, domain cookies and DNS rebinding are outside the protection of origin validation.
  [Temporary frames and page cookie cleanup](adr/0612-public-link-pages-use-temporary-frames-and-clear-old-cookies.md) limit cookie sharing, with weaker guarantees on browsers that lack credentialless frames.
  Preview titles and descriptions are public unless switched off.
  For [path links](public-link-viewer.md#addresses-and-previews), the relay receives that text and its expiry, and anyone with the id can read the card without the key.
  A [link name](artifacts.md#your-name-in-links) in the path is public, reaches the gateway with each request and links the person's shares to each other.
  It proves nothing: anyone can choose or type another's name, and the gateway refuses only malformed names and ones containing "istaryo" ([ADR 0625](adr/0625-a-public-link-may-carry-the-name-the-person-chose-with-a-random-code.md)).
  The entire apex must remain under independent viewer control because its entry script reads the fragment.
- **Sync uses established cryptography only.**
  SPAKE2 turns the share code's PIN into a key, HKDF-SHA256 derives a key per direction, and AES-256-GCM seals every frame ([sync](sync.md#end-to-end-encryption)).
  The relay sees sizes and timing, never content.
  The relay also bounds admitted WebSocket connections, waiting data and message I/O time ([ADR 0383](adr/0383-relay-work-is-bounded-by-connection-and-message-limits.md)), streams paired messages so a connection holds one piece of one, and behind a proxy it trusts counts each client on its own ([ADR 0388](adr/0388-the-relay-streams-paired-messages-and-counts-clients-behind-a-trusted-proxy.md)).
  Relay instances use mutual TLS 1.3 with a private CA on their peer port for coordination, routing metadata, client addresses and forwarded streams ([ADR 0507](adr/0507-relay-peers-require-mutual-tls.md)).
  Both ends check discovery membership and the cluster and member identities before trusting a peer.
  Authorized relays still see routing data and client addresses, and observers can see network endpoints, timing and traffic sizes.
  Protect the signing key and discovery DNS and [rotate compromised credentials](relay-peer-tls.md#rotate-credentials).
  The serving device approves every one-time session, whatever device it names; paired devices sync without asking ([ADR 0366](adr/0366-every-one-time-sync-waits-for-the-serving-sides-approval.md)).
- **Redaction runs on every write** and before every model call, and a write fails rather than store less redaction ([ADR 0060](adr/0060-redact-secrets-before-memories-are-stored.md)).

## What storage, sync and the Board guarantee

**Storage.**
- A memory is acknowledged only after it is persisted.
- A deletion is recorded before the memory is removed, so it reaches paired devices even when the removal fails.
  A failed removal is reported, and `delete` can be called again.
- A bundle export and import copies the facts database through SQLite's backup API, so commits still in its write-ahead log are included and a running database is never overwritten from under its readers.

**Sync.** It is a merge that converges once each device has received the other's changes; it does not keep one global order.
- Memories are deduplicated by their logical ID.
- Tags and classifications follow the most recent retag.
- Knowledge graph facts keep the latest end, and an open copy cannot reopen an ended fact ([ADR 0350](adr/0350-fact-ends-sync-between-capable-peers.md)).
- Deletions win over older copies and are kept for 180 days ([ADR 0176](adr/0176-deletions-reach-paired-devices-that-hold-the-memory.md)).
  A device that only receives keeps them for as long as the sending device holds the memory and the pairing lasts, and the sender stops sending it ([ADR 0365](adr/0365-a-device-that-only-receives-keeps-refusing-what-it-deleted-and-its-sender-stops-offering-it.md)).
- Board events merge by union, while leases and settings take the newest ([ADR 0209](adr/0209-a-tasks-history-is-a-log-of-events-that-devices-merge-by-union.md)).
- Artifact events merge by union too; a file is kept only when its size and SHA-256 match, and one sync deletes at most half of a workspace's Artifacts once that is 200 or more ([ADR 0408](adr/0408-artifacts-sync-to-paired-devices-as-an-eager-dataset.md)).
- Notes compare which edits each device has seen: the words edited last win, and words the winner never saw become a version.
  Deleting one for good deletes it on the other device too, except words the deletion never saw, which go to the Trash ([ADR 0444](adr/0444-notes-sync-by-which-edits-each-device-has-seen.md)).
  Notes travel in their exact words, so a paired device holds the secrets written in them.
- Skills take the newest change and keep the replaced one in history.
- Core memories take the newest change, but a received one keeps the tier this device holds, and a guideline is active only with the person's approval stamp ([ADR 0381](adr/0381-received-core-memories-keep-their-tier-and-a-guideline-is-active-only-with-its-approval.md)).
  A core memory without an origin, or naming `user` without that stamp, and a skill whose origin is missing or unknown, are kept as an agent's, not the person's.
- What the person decided when agents asked becomes records and, only once they approve one, a guideline ([ADR 0696](adr/0696-what-the-person-decides-becomes-records-that-name-their-decisions.md)).
  Neither is an authorization: what allows a permission request, answers a Question or limits what Mend may decide reads neither.
  An agent wrote what was asked, so the local model that drafts a guideline is given only what the person chose and said.
  The option or command they chose is still an agent's wording, which is one more reason their approval is needed.
- The decisions themselves, with the person's reasons and what they deleted, are not sent to a paired device or over the live link ([ADR 0705](adr/0705-the-person-sees-explains-and-deletes-their-decisions-on-one-page.md)).
  Only the person's dashboard may list, explain or delete them.
  A reason given beside an answer reaches an agent only when it refuses that agent's request; one for a Board Question reaches none.
- Where a rule says *newest*, it compares the devices' clocks.
  A device whose clock is far off orders its changes wrongly against its peers, so keep clocks synchronised.
  Where a time a device takes from another meets its own clock, it counts as at most a day ahead, and the Board's clock never moves past that for an imported event, so a clock far ahead cannot keep a deletion past its retention, keep a copy from later deletions, advance a claim's progress past its renewal or push the Board's timestamps out of the format peers read ([ADR 0384](adr/0384-times-a-paired-device-sends-are-held-to-a-day-past-this-devices-clock.md)).

**The Board.** It gives at-least-once execution, not exactly-once.
- A claim is a lease, not a lock: it lapses when its holder stops renewing it ([claims](tasks.md#claims)).
- Two devices can claim one Task within the same minute, before either claim has reached the other.
  The earlier claim holds and the later holder is told to stop, but the work it did stays on its branch.
- Local status changes preserve claim ownership: a live Task can be moved by its holder, the person or Istaryo.
  The check uses the accepting device’s current Board state ([ADR 0351](adr/0351-only-the-live-holder-can-move-a-claimed-task-as-an-agent.md)).
- The person's move to Done or Cancelled is undone only by the person or Istaryo, on every device that runs this rule ([ADR 0606](adr/0606-no-agent-undoes-the-persons-done-or-cancelled.md)).
- A Stale Task taken over while its holder was only slow can be worked twice, the same way.
- Landing merges a Task's branch into its base. Merging work the base already holds changes nothing.
  A step that acts outside the repository, such as a push, a pull request or a message to the person, can happen twice when the work runs twice.

## A satellite device

The [Android host](adr/0518-android-hosts-the-satellite-dashboard-only-while-unlocked.md) implements pairing, local data and live agent actions.
Remote search, push and updates below cover those features as built ([ADR 0512](adr/0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md), [ADR 0513](adr/0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md), [ADR 0521](adr/0521-the-phone-installs-an-update-only-when-it-matches-sha256sums-its-release-and-the-installed-certificate.md)).

- **A lost phone.** A satellite keeps the Board, Notes, Artifacts, core memories, skills and personas in app-private storage.
  It holds no synchronized memories, facts or source snapshots.
  The UI requires the app's own PIN and closes when the Activity stops.
  It asks for it each time it comes to the screen, so someone who takes the phone unlocked meets the PIN unless Ranyar is on screen at that moment ([ADR 0623](adr/0623-ranyar-asks-for-its-pin-each-time-the-person-comes-to-it.md)).
  Then they can read what it shows, and act on agents that let it until 30 minutes after the last entry, or for as long as the person chose, 4 hours at most ([ADR 0622](adr/0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md)).
  A longer time takes the PIN before it counts, and only native code keeps it, so neither who holds the open phone, nor the page, nor a paired device can lengthen it ([ADR 0693](adr/0693-the-person-chooses-how-long-ranyars-pin-counts.md)).
  Wrong PINs wait, up to 30 minutes each, and the PIN is kept only as an HMAC under a Keystore key.
  Someone who knows the device's screen lock can choose a new PIN.
  The pair secret is wrapped by Android Keystore with a key that background sync can use without another unlock.
  Someone who controls the app process could therefore read the local data and use a pairing.
- **An untrusted page or app.** The phone binds its dashboard to a random loopback port while unlocked.
  Each data request needs the local origin and a fresh per-unlock credential.
  The WebView blocks external navigation, and HTML Artifact previews run in a sandbox without scripts.
  A [link you tap](android.md#links) leaves only through the app, which takes the request from the page itself, never from an Artifact's frame, and hands Android nothing but an `http` or `https` address.
  Any app can start Ranyar, which then asks for the PIN and opens Home, Needs you, or the agent request or Task a notification would name.
  Only the [floating button](android.md#floating-button), "Listen Echo" and Android's assistant gesture, with a key made anew in each run of the app, can have Echo listen once it opens ([ADR 0632](adr/0632-ranyars-floating-button-is-an-overlay-that-only-opens-the-locked-app.md)).
- **The floating button** lies over other apps only after the person allows it in Android's settings.
  It shows how many notifications wait and whether a meeting is recorded, never their text, and can stop a recording without the PIN, as the recording's notification can.
- **Lights, heating, music and other devices of a Google home** ([ADR 0645](adr/0645-echo-on-ranyar-turns-google-home-lights-through-googles-home-apis-with-its-own-matching.md), [ADR 0654](adr/0654-echo-on-ranyar-sets-the-heating-of-a-google-home.md), [ADR 0655](adr/0655-echo-on-ranyar-asks-a-speaker-for-music-with-an-automation-that-runs-once.md), [ADR 0671](adr/0671-echo-on-ranyar-works-the-other-devices-of-a-google-home-but-nothing-that-opens-a-way-in.md), [ADR 0673](adr/0673-echo-on-ranyar-tells-how-locks-and-alarm-systems-are-and-may-secure-but-never-open-them.md)).
  Off until the person connects a Google Home in Google's own consent screen.
  Ranyar does not register cameras, doorbells, valves, kettles or cooktops, so Google's library never hands it one.
  Locks, doors, garage doors, gates and alarm systems it can only tell of, lock, close and turn on: the app holds no code that unlocks, opens or turns one off, and a test checks that.
  Whoever knows the PIN, or holds the device while it counts, can hear whether a door is locked and the alarm on; without it Echo neither tells nor changes them.
  An offline lock is said to be offline, and one whose parts disagree is never said to be locked or closed.
  Google's permission itself reaches further than that code: a changed app, or a flaw in Google's library, could use it to open what you shared, so share only the locks you want Echo to know.
  What Echo hears is matched to a device by fixed rules on the device, so neither a model nor text from a chat or a page can change one: only the native code that opened the microphone calls them.
  A plug that the person named a lamp or a light is one of the lights, so whatever hangs on it can be switched without the PIN.
  Whoever holds the phone with Ranyar open can turn the lights on and off, hear what a thermostat measures and set it, from 5 to 30 °C and never from cooling to heating.
  Plugs, fans, air conditioners, televisions, blinds, vacuums and every sensor but those for temperature need the unlocked app, and never follow "Listen Echo" on a locked one.
  A plug or a blind may still open something that Google does not know of: Echo leaves it alone when it is in a garage or its name speaks of one, a door, a gate, a lock or an alarm, in English only, also for closing it, so do not share one with Ranyar under another name.
  An opener that Google lists as a light is the same risk without the PIN: Echo leaves alone what also calls itself a door, a lock or an alarm system, and a switch whose English name has a garage door, a gate, an opener or a lock in it, but takes any other for a lamp.
  Music is the one thing that reaches further: a speaker's own assistant takes any sentence and can act on the whole home, its locks included.
  Ranyar builds that sentence itself, from four fixed ones or "play" and at most 12 words, may end it in the name of a speaker group of at most five words, and refuses words that name something else in a home, call an assistant or start a second order.
  That is a list of words, mostly English, and may miss one, so music also needs the unlocked app and never follows "Listen Echo" on a locked one.
  Each request is an automation in the person's home that runs once and is deleted; one left behind by a crash has no trigger and is deleted by the next request.
  For everything but music Google Home gets which device changed and when, not the words, and for music what to play; the [speech recognizer](android.md#ask-a-laptop-search-chat-and-echo) that turns speech into words may be Google's and may work online.
  Google's library runs inside the app's process and signs in through Google Play services; Ranyar stores only that a home is connected.
- **A model server of the person's own** ([ADR 0670](adr/0670-the-persons-own-server-answers-ranyars-chat-first-with-what-a-laptop-finds-in-their-memory.md)).
  With each question in Chat or Echo it gets up to 8 memories that a laptop found, redacted there, so whoever runs or reads that server reads them.
  That is on by itself only for an address on a private network; for any other the person turns it on beside a warning, and a company's provider never gets one.
  On a private network the address may be plain `http`, so others on that network can read the question and the memories.
  Such an address means another machine on another network: away from home, whatever answers there gets the question, the memories and the server's key.
  Turn the switch off, or use an `https` address, on a phone that joins networks you do not trust.
  Text in a memory can mislead the answer but do nothing: the server has no tools, and nothing it writes is acted on.
- **Talk** ([ADR 0650](adr/0650-talk-on-ranyar-is-a-conversation-that-the-person-can-interrupt-by-speaking.md)).
  Only Ranyar's unlocked page starts it, and the microphone is open, with Android's own sign, until the person ends or mutes it, leaves Ask, or says nothing for half a minute.
  While it is open, anyone in the room can ask as the person: read their chats and memories aloud, change the lights and the heating, have a speaker play music, add a Note, a reminder or a Task.
  Nothing said can answer, start or stop an agent, or approve anything.
- **"Listen Echo"** ([ADR 0647](adr/0647-hey-echo-on-ranyar-listens-as-androids-assistant-while-the-device-charges.md)).
  Off until the person turns it on and chooses Ranyar as Android's assistant; then the microphone is open whenever the device charges, with a notification and Android's own microphone sign.
  Android's on-device recognizer writes down the first words of each burst of speech; Ranyar holds them in memory until they turn out not to begin with the phrase, about three seconds, and never logs or sends them.
  Anyone the device hears, a television included, can set a timer, change the connected lights and heating, and hear what a thermostat measures; everything else waits for Ranyar's PIN, for two minutes at most, unless the last one still counts and the screen is unlocked, and is then sent to Chat as the person's question.
  The assistant role lets an app ask Android for the text and a picture of the screen. Ranyar turns both off and asks for neither, and it declares none of the other permissions Android gives an assistant except showing over other apps.
  The question is handed to the page inside Ranyar's process: another app that starts Ranyar cannot put one there.
- **Echo over other apps** ([ADR 0652](adr/0652-echo-shows-over-other-apps-in-androids-assistant-window-without-a-server-or-a-credential.md)).
  It comes only on an unlocked screen, when the person makes the assistant's gesture or the device hears the phrase.
  Its page is part of the app, has no server, no credential and no way to the network, and gets only the words of the conversation.
  Before the PIN it changes lights and heating and sets timers.
  A PIN lets it answer for half an hour, or for as long as the person chose, until the device locks ([ADR 0659](adr/0659-one-pin-lets-echo-answer-over-other-apps-for-half-an-hour.md)).
  In that time whoever takes the unlocked device, or speaks near it, can have chats and memories read aloud, have a speaker play music, and add a Note, a reminder or a Task.
  They still cannot open Ranyar, share into the person's memory or act on an agent.
  Android keeps the window out of screenshots and recordings, and the window learns nothing about the app under it.
  While that PIN counts, its window also shows the last question and answer to whoever holds the unlocked device; locking it forgets them ([ADR 0668](adr/0668-echos-window-goes-on-with-the-last-conversation-while-the-pin-counts.md)).
- **The model on the device** ([ADR 0646](adr/0646-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md)).
  The person downloads one file from a fixed address, and Ranyar uses it only when its SHA-256 matches the one built into the app.
  The engine, llama.cpp's own build pinned by its SHA-256, runs as Ranyar's user, so a fault in it reaches what Ranyar's own files hold; the only untrusted text it reads is what the person sends it.
  It listens on a socket in Ranyar's private folder, which Android closes to other apps, and on no network address.
  It has no tools: an answer changes nothing.
  A chat kept on the device stays there whole, with the redacted text of its text files and, for a long one, the model's notes and a vector for each piece, in app-private storage ([ADR 0648](adr/0648-a-long-chat-on-the-device-stays-whole-and-its-model-reads-what-fits-the-question.md)).
  None of it syncs, and **Delete chat** overwrites it in the database.
  Text a person attached can come back with a later question, so what it says could mislead an answer, as it could when it was first read.
- **Echo's voices on the device** ([ADR 0653](adr/0653-ranyar-makes-echos-own-voices-on-the-device-and-androids-voice-reads-the-rest.md)).
  The person downloads eight files from a fixed address, and Ranyar uses each only when its SHA-256 matches the one built into the app.
  ONNX Runtime runs them inside Ranyar's own process, so a fault in it reaches what Ranyar holds; the files are pinned, and the only other thing it reads is numbers Ranyar made from the text.
  What is read aloud leaves neither the device nor the app, and nothing of it is kept; Android's voice, which reads the rest, is the engine the person chose in Android's settings and may have rules of its own.
  The version in the app has no reporting of its own: from 1.29 on, ONNX Runtime for Android reports to Microsoft as an app starts, so a newer one may enter only without that.
- **What Echo does by itself** ([ADR 0649](adr/0649-echo-on-ranyar-picks-its-own-answers-by-fixed-rules-and-only-adds-what-can-be-deleted.md)).
  Behind Ranyar's PIN, fixed rules turn a spoken sentence into a lookup on the device or into one new Note, reminder or Backlog Task.
  No rule deletes or changes anything or reaches an agent, so the worst a misheard sentence or a voice in the room does is add an entry the person can delete.
- **Pairing.** The QR contains the same private share code as the text on screen.
  Check the other device before approving, since every laptop paired to this phone shares its local workspace.
  Removing its pairing from a laptop ([ADR 0073](adr/0073-remove-a-pairing-from-one-device.md)) cuts it off from sync and the live link, but the data already on the phone stays there.
- **Answering agents from the phone.** An answer can approve a permission prompt on the laptop.
  It still needs the laptop's per-device grant ([ADR 0252](adr/0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)), and the phone sends an answer, message or stop request only while the person's PIN counts, 30 minutes unless they chose another time, or asks for it ([ADR 0622](adr/0622-ranyar-asks-for-its-own-pin-and-one-entry-covers-half-an-hour.md)).
- **Automode.** The laptop allows its agents' permission requests by itself, even while the phone is locked ([ADR 0554](adr/0554-a-phone-turns-on-automode-in-which-its-device-allows-its-agents-requests-for-an-hour-or-eight.md)).
  Turning it on and each extension need the phone's PIN, entered within the time it counts, and can leave at most 24 hours to run ([ADR 0565](adr/0565-automode-also-runs-for-a-day-and-the-phone-extends-it-without-turning-it-off.md)).
  The laptop takes it only from a phone it lets both answer its agents and turn on automode, two switches off by default and set only there, reads them again at every request, and ends automode when either goes off.
  It allows each request once, never Allow always, and never a question, a plan, a switch of mode or a Cursor CLI call; each answer names the phone with "(automode)".
  A stolen unlocked phone can therefore approve every permission request in those workspaces until it ends: **Turn off** on the laptop's Live page, or either switch, ends it at once, and no automatic answer is written once that has returned.
  Ending it from the laptop is a write as the person, so it takes the dashboard secret: a local agent cannot end it, nor turn it on, which only the phone's op does.
- **The Dispatcher from another device.** A device lets a paired one control its Dispatcher only behind a switch of that pair, off by default and set only there, read again at every request ([ADR 0610](adr/0610-a-paired-device-controls-this-dispatcher-only-when-the-person-allows-it-here.md)).
  With it, a stolen or compromised paired device can switch roles on and raise limits within their bounds, so agents run here on the person's plans; it cannot choose a command, a folder or a client's permissions.
  On the asking device, reading and changing another device's Dispatcher both take the dashboard secret, and a Dispatched session is refused, so a program or an agent there cannot use the grant the person gave to themselves ([ADR 0681](adr/0681-the-persons-dashboard-controls-a-paired-devices-dispatcher.md)).
  On a phone, only Android sends a change, and one that turns something on, raises a limit or chooses another client takes the phone's PIN, entered within the time it counts ([ADR 0701](adr/0701-ranyar-controls-a-laptops-dispatcher-and-takes-the-pin-for-what-the-laptop-says-a-change-turns-on.md)).
  The phone judges that by what the laptop says its Dispatcher is at that moment, never by what its page claims; the laptop itself cannot check the PIN, so a phone whose app was changed can send any change its switch allows.
  Whoever holds an open Ranyar can switch the Dispatcher off or lower a limit without the PIN.
- **Public links from the phone.** A laptop makes a Public link for a satellite it syncs a workspace with both ways, with no switch of its own ([ADR 0711](adr/0711-ranyar-has-a-laptop-make-a-public-link-and-takes-the-pin-for-what-the-laptop-says-it-shows.md)).
  Such a satellite could already cause one: its synced record of a link is taken as the person's, and any laptop that holds the Version then serves it.
  Only Android asks for one, after the phone's PIN, whose screen shows the laptop's own answer: the Version, how long, and the Artifact's title without quotes, control or direction characters.
  The laptop cannot check the PIN, so a phone whose app was changed can publish any Version of a workspace it shares, for 7 days at most.
  The laptop writes each link to its log without the address; the relay's share token never leaves it.
  Whoever holds an open Ranyar can copy a live link's address or revoke the link without the PIN.
- **Remote search.** A laptop answers a satellite's search, recall, chat, ingest and note help only from the workspaces their pair covers, checked under the send lock before each frame is sealed, and only for a peer that paired as a satellite ([ADR 0512](adr/0512-a-linked-device-searches-chats-and-ingests-for-a-satellite.md)). Results are redacted as local results are. A satellite therefore reads, through the laptop, the memories it would have received as a full device.
- **Push.** A notification's content is encrypted end to end for the phone's key ([ADR 0513](adr/0513-a-phone-is-woken-by-encrypted-web-push-through-a-stateless-gateway-on-the-relay.md)).
  A visitor of a Public link is a stranger who can cause one, so it holds only fixed words, the Artifact's own title and its id from the link's record, and a laptop sends at most one for each Artifact every 10 minutes ([ADR 0700](adr/0700-a-visitors-comment-notifies-the-phone-once-for-each-artifact.md)).
  Google sees when a message arrives, its size and the app's token. The relay's gateway sees the same plus the sending device's address, keeps no list of tokens and logs neither tokens nor payloads.
  The Firebase credential exists only in the relay's deployment. A stranger who learns an endpoint can send ciphertext the phone rejects, within the gateway's rate limits, but cannot read anything.
  A locked phone shows none of its text, nor a reminder's, whatever Android's own settings allow ([ADR 0694](adr/0694-ranyars-private-notifications-are-secret-ones-under-a-short-line.md)).
- **Updates.** The app installs an update only when its SHA-256 matches the release's `SHA256SUMS` and its signing certificate is the installed app's, and the person confirms each one ([ADR 0516](adr/0516-the-android-app-ships-as-a-signed-apk-in-each-github-release.md)). Whoever holds the signing key can sign an update the phone accepts, so the key stays in GitHub secrets and one copy outside GitHub.

## Remote control

This section is the threat model of remote control of agent sessions from a browser controller or a paired device ([ADR 0527](adr/0527-remote-control-is-a-switch-on-each-agent-session.md) to [ADR 0535](adr/0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md)).
It covers the local session switch, the relay's [`/_remote` channel](sync.md#remote-control-channel), pairing, the device's remote host, the controller page on `remote.<viewer suffix>` ([ADR 0534](adr/0534-the-controller-page-is-served-on-the-viewers-remote-host-and-reaches-only-its-relays.md)), notifications, forwarding to linked devices ([ADR 0535](adr/0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md)) and starting sessions from a controller ([ADR 0531](adr/0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)).
A controller is a browser the person pairs with one device; it acts for the person only within its permissions, its workspaces and the sessions whose remote-control switch is on ([ADR 0528](adr/0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).

- **A leaked QR code.** The pairing QR carries the relay's address, the device's id and a one-time token in the URL's fragment, which browsers send to no server.
  The token is valid for 10 minutes and opens nothing once a pairing is confirmed.
  Both screens show the same 6-character code, and the device pairs only when the person confirms it there, so a stranger who scans a leaked QR is stopped as long as the person compares the codes.
  `istaryo rc pair` asks the person to type the code the browser shows; Devices shows it and asks them to compare.
  The token joins the key exchange, so a relay that saw only the announced hash derives another code and keys that open nothing.
  A hello without the token does not take the pairing: the QR stays valid until a sealed frame proves the token.
  What is left: a person who confirms without comparing, within those 10 minutes, pairs the stranger's browser; Devices then lists it, and Revoke ends it.
- **A stolen phone or browser key.** The controller's P-256 key is non-extractable and stays in the browser's IndexedDB, so a script cannot copy it out, but whoever uses that browser uses the key.
  Allow, Allow always and starting a session each need the person's passkey with user verification, every time; the device verifies its signature over the prompt's id and the decision, or over a single-use nonce and the whole start request, before it acts ([ADR 0528](adr/0528-a-browser-paired-by-qr-controls-remote-sessions-and-approves-with-a-passkey.md)).
  The passkey registered at pairing is the one in that registration's authenticator data, kept only when the flags the page sends say the person was present and verified (UP and UV). A key the page names on its own is not stored.
  Only the join whose code the person confirmed registers it, so a thief who holds the controller's key alone cannot enrol a passkey of their own before the confirmed page does.
  Revoking the controller on the device takes effect at once, and a controller unused for 30 days expires.
  What is left: until it is revoked, the thief sees the switched-on sessions in its scope and, with the `write` and `stop` permissions, sends messages and prompts and stops turns without a passkey.
  A prompt to a remote-ready session is the person's turn, so the agent may do whatever its client allows without asking ([ADR 0530](adr/0530-istaryo-hosts-claude-code-and-codex-so-every-client-can-run-remote-ready.md)).
  The device trusts the confirmed page for that one registration: passkeys send `none` attestation, so it cannot tell a real ceremony from one a script on that page wrote with a key it holds.
  Give a controller only the permissions and workspaces it needs.
- **A compromised relay or viewer origin.** The relay forwards frames sealed with AES-256-GCM under keys only the controller and the device derive, and keeps nothing ([ADR 0529](adr/0529-a-controller-reaches-its-device-on-the-relays-remote-channel-which-keeps-nothing.md)).
  The controller's page comes from the independent viewer's pinned releases, never from the relay, so a compromised relay cannot serve a script that uses the key.
  Its Content-Security-Policy lets it connect only to the `/_remote` path of the relays its address names, so a script that got into it cannot send what it reads elsewhere ([ADR 0534](adr/0534-the-controller-page-is-served-on-the-viewers-remote-host-and-reaches-only-its-relays.md)).
  What is left: a relay sees addresses, ids, sizes and timing, and how many controllers a device has, and it can refuse or delay frames.
  The viewer's operator, its release pipeline and the browser stay trusted.
  A compromised viewer origin runs inside the controller's origin: it can use the key while the page is open, read what the controller may see, and send what the controller may send.
  It can also show one decision while asking the passkey to sign another, since the passkey proves the person was present, not what the page showed them.
- **A prompt-injected agent turning the switch on.** The `remote_control` tool acts only on the session that calls it, returns no link, token or key, pairs nothing and is refused in Dispatched runs ([ADR 0527](adr/0527-remote-control-is-a-switch-on-each-agent-session.md)).
  Turning the switch on exposes that session only to controllers the person has already paired, and Live says the agent turned it on.
  Pairing a controller, and granting starts on a device, are the person's acts alone.
  What is left: an injected agent can show its own conversation to the person's controllers, or turn its switch off; it cannot give anyone else access.
- **A switch that ends up on another conversation.** A Claude Code window goes on in another conversation after `/clear`, `/branch` or `/resume`, and its switch goes with it ([ADR 0699](adr/0699-a-claude-code-window-keeps-its-session-in-its-next-conversation.md)).
  The step counts only when the hook that reports it ran right below the Claude Code process that started the server, the same process by its start time, so another window, a later process or a client started inside the window moves nothing.
  The switch goes off, and the terminal says so, when the conversation is another project's, when another running session has it open, or when Istaryo did not see where the window came from.
  What is left: `/resume` to another conversation of the same project shows that one to the person's controllers while the switch is on; and a program that runs as the person can write such a report, as it can write the switch itself.
- **Remote approval of commands.** Allowing a prompt from a controller or a paired device runs a command on the device.
  The device checks every request itself: the controller is not revoked or expired, it holds `approve`, the session is switched on and in scope, the prompt still waits, and the passkey's signature is valid.
  A paired device needs ADR 0252's grant instead ([ADR 0252](adr/0252-a-device-lets-a-paired-device-answer-its-agents-only-when-the-person-allows-it.md)); a request forwarded to another device needs that device's grant to the forwarding device too, and names both.
  That device checks the grant, the session's switch and the workspace itself, but takes the controller's name, scope, permissions and passkey on the forwarding device's word ([ADR 0535](adr/0535-a-controllers-device-forwards-its-requests-to-a-linked-device-that-lets-it-answer-there.md)): a device it lets answer its agents can approve there on its own already.
  Every action names its controller or device in the conversation, on the Task and in the history.
  What is left: Allow always adds a lasting rule on the device, and a small screen shows less of a command than the terminal does.
- **Starting sessions.** A controller needs its `start` permission and a passkey, and another device must first grant "Let `<device>` start sessions here", off by default and set only there ([ADR 0531](adr/0531-a-controller-or-paired-device-starts-a-session-on-a-device-that-lets-it.md)).
  The passkey signs a nonce the device gave for that one start, the device that runs it and every field of the request, so a signature starts one session, the one the page asked for, at most once.
  The device that runs it checks the grant again right before it makes anything, and a refused or failed start leaves no folder.
  A new idea's folder is named only from ASCII letters, digits and hyphens of the idea's text, under `remote.ideas_dir`, and checked to sit right inside it.
  No agent can start one.
  A paired device's own start, which the Android app sends, needs the same grant and no passkey: the app sends it only while the person's PIN counts, and the device that runs it checks the grant at the request and again before it makes anything ([ADR 0542](adr/0542-a-paired-device-starts-a-session-through-its-own-live-link-op-and-the-phone-confirms-each-start-natively.md)).
  A start from the peer's own dashboard needs that dashboard's launch secret and the person's press of **Start** there, and nothing on the device that runs it but its grant ([ADR 0698](adr/0698-the-person-starts-a-session-on-a-linked-device-from-this-ones-dashboard.md)).
  What is left: a device that grants starts lets that peer, and the controllers it forwards for, put a new agent to work in any project it knows a folder for in that workspace, under the client's own permission checks; the linked device takes the controller's permission and passkey on the forwarding device's word, as for Allow, and takes the peer's own start on the pairing alone, since what confirmed it on the phone or in the peer's dashboard is not visible there.
- **Push.** A notification's content is encrypted with RFC 8291 for the controller's browser ([ADR 0532](adr/0532-remote-sessions-send-encrypted-web-push-when-they-need-the-person-or-finish.md)).
  The device rechecks the session switch, workspace, controller's `see` permission and choice of event before sending.
  The subscription is a bearer capability kept with the local controller, sent only over its sealed join and excluded from replies, exports and logs.
  Revocation or expiry drops it.
  A controller can direct a send only to an HTTPS endpoint at FCM, Mozilla, Apple or Windows push services, without redirects.
  The service sees the endpoint, timing, size and urgency, plus the sending device's address and VAPID public key, which can link messages from that device.
  It cannot read the content, though traffic patterns may reveal when an agent needs attention.
  The browser can show the short title on the lock screen, even for a message already in flight at revocation.
  Only a fixed client label and event wording appear there, keeping prompt text, commands and session names out.

## A message that counts as approval

Rules such as "merge only after the user approved it" make the person's words in a conversation a permission.
Allowing a prompt or answering a question from another device goes through the client's own prompt and counts; this section is about messages.

Whether an agent takes a message as approval depends on the way in, as real runs on 2026-12-26 showed ([ADR 0629](adr/0629-a-message-confirmed-with-ranyars-pin-reaches-claude-code-as-the-persons-own-words.md)):

- **Confirmed with Ranyar's PIN**: a message sent from Ranyar while its PIN counts, to a device where **Take what I confirm on `<device>` as my own words** is on for that phone, counts as yours.
  A mod of Istaryo's submits it in a Claude Code session in a terminal, and a hosted session gets it as its next prompt.
  Its first line names the phone, the PIN and the time.
- **Claude Code's cross-session inbox**, the first way for any other message to a session in a terminal, never counts: Claude Code tells the agent that another session sent it.
- **The notice after a tool call**, the second way, counted in the one run made, because its heading says "From the user".
  A message from a paired laptop or a browser controller can take it too, and nothing confirmed that one beyond the pairing and its grant.
- **Terminal sessions of Codex, Cursor, Grok and OpenCode** did not take a notice in an Istaryo reply as approval.
- **A hosted session** gets any other message from another device with `From <device>:` before it; Claude Code, Codex and OpenCode took that as the person's approval, Cursor and Grok did not.

A Board comment is told with its author's name, and an agent has no tool that sends a session a message as the person.

What could forge a confirmed message, and what stops it:

- **Another agent, a Board comment or a visitor of a public link** has no way to send one.
  The live link alone marks a message as confirmed, and keeps that in the dashboard server's memory: a database row, a file or the text of a message never does.
  The file that tells the mod of a waiting message holds a random ticket, which gives out what was confirmed already and confirms nothing.
- **A paired laptop or a browser controller** is not taken at its word: the switch can be turned on only for a phone or tablet that runs Ranyar, and a controller's messages carry no confirmation.
- **Ranyar's page** cannot say it: the native code that asks for the PIN adds the confirmation and drops one the page wrote.
- **The relay** forwards sealed frames and holds no key.
  It cannot keep your "yes" and let it out when the agent asks something else: a confirmed message that arrives after the phone stopped waiting for its answer, usually 10 seconds, is refused.
  By cutting the link it can delay a message that then waits on the phone, for at most 30 minutes from the PIN; the agent reads when it was written, when it came and that it answers nothing asked since ([ADR 0669](adr/0669-a-message-to-an-agent-whose-laptop-is-away-waits-on-the-phone-and-says-so-when-it-comes.md)).
- **A message that waits on the phone** got there only after Android's confirmation; Ranyar's page can list and remove it, not add or change one.
  Its text lies in the app's private storage until it goes. That a PIN confirmed it is in the app's memory only.

These risks stay, so turn the switch on only for a phone you trust with approvals:

- Whoever holds the phone with Ranyar on screen within 30 minutes of the PIN can approve.
  A longer time chosen on the phone does not widen that: the laptop refuses an older PIN for this, and Ranyar asks for a new one ([ADR 0693](adr/0693-the-person-chooses-how-long-ranyars-pin-counts.md)).
- A compromised phone can claim a PIN that nobody entered, and code running in Ranyar's page can send while the PIN counts.
- Programs running as the same user on the laptop can act as you: they can change the mod or write one of their own.

## A copy an agent prepares

Workspaces keep one client's data from another's.
Asked for a workspace about a subject, an agent finds what belongs to it and prepares a copy ([ADR 0678](adr/0678-an-agent-prepares-a-copy-to-another-workspace-and-the-person-approves-its-list.md)), so what it picks could cross that line.

What could go wrong, and what stops it:

- **The agent takes too much**, because search is not exact or a text it read told it to.
  Nothing is created or copied until the person approves the list, item by item.
  Of a conversation only the passages that fit are taken unless the list says that all of it goes.
- **The list changes after the person read it.** The approval names the exact items, what they hold, the origin and the target it was shown, and is refused for any other list.
- **What an item holds grows while the list waits**, for example because a text made another agent store something in that project.
  Each memory, fact, Note and Artifact Version is written down when the person is asked, and only those are copied.
- **Something the person unticked goes along with something else.** What is listed on its own goes only with its own item, also when a ticked project or topic holds it.
- **The agent approves by itself.** Its tool has no such action.
  The dashboard's routes need the per-launch secret, and the job that copies takes only an approved list.
- **The copy travels on.** Sync carries it to the devices the target is paired with, so the list names them.
- **A paired device decides.** Only a phone or tablet offers it, after Android's confirmation, for a workspace it shares and where this device lets it answer agents.
  It is told neither the name nor the list when the target exists and is not shared with it.
- **A locked session learns about other workspaces.** It is told neither whether the target exists nor what it holds.

These risks stay:

- An item approved by mistake is in the target, and on every device that syncs it, until it is removed there.
- Titles in the list are stored text. One written to mislead can make an item look like something else.
- Programs running as the same user can copy without asking: [see below](#what-istaryo-does-not-protect-against).

## What an agent may write among your own things

Over MCP an agent can add a Note and set a reminder or a timer ([ADR 0680](adr/0680-agents-may-add-notes-and-reminders-in-their-own-name-and-see-who-works-beside-them.md)).
Text it reads could tell it to do so.

What could go wrong, and what stops it:

- **An agent's text passes for yours.** The Note, its searchable copy, the reminder and its alert name the agent, and other agents are told that you did not write it.
  An older paired device shows Echo or the dashboard instead of the agent's name; it does not rank such a Note's copy as your words either.
- **It changes what you wrote or set.** No tool changes or deletes a Note, and `reminders` cancels only what agents set and you have not changed.
  The dashboard's own routes for both refuse a request without its per-launch secret ([ADR 0686](adr/0686-changing-reminders-on-the-dashboard-api-needs-the-dashboards-secret.md)).
- **It floods you with alerts.** At most twenty reminders and timers set by agents wait in a workspace.
- **A session nobody watches does it.** A Dispatched session is refused.
- **A secret ends up in a Note.** Secrets are hidden before it is saved.
- **It learns about other workspaces.** The agents it can list, the tokens and the reminders are those of its own workspace.

These risks stay:

- An agent can write a Note or set a reminder that you did not ask for. You see whose it is, and delete it.
- It reads the words of your own reminders in its workspace.
- Chat takes no secret, so an agent that can run commands can ask Chat to set or cancel a reminder.
- Programs running as the same user can do more: [see below](#what-istaryo-does-not-protect-against).

## Connectors

A [connector](connectors.md) lets agents read a service the person signed in to, such as their mail.

- **Reading, unless the person switches more on.** Google is asked for permission to read and nothing else, so its servers refuse a change whoever asks for it.
  For a server the person added, Istaryo refuses every tool the server does not mark as reading, and that mark is the server's own word.
- **Changing takes the person's own answer, each time** ([ADR 0702](adr/0702-an-agent-asks-for-each-change-in-a-connector-and-only-the-person-approves-it.md)).
  The switch that lets agents ask is off for each connector until the person turns it on in the dashboard, with its per-launch secret and, where the service asks for more, a new sign-in.
  No MCP tool, paired device or browser controller can turn it on.
  With it on, every tool counts as changing that Istaryo does not know as reading at Google, or that a server the person added does not mark so.
  Such a call waits in a store of its own until the person approves it in the dashboard, or in Ranyar under its PIN where that phone may answer agents; automode, "always allow", learned guidelines, Mend and the Dispatcher never see it.
  They are shown the connector, its account, the tool and every argument, with characters that do not show spelled out.
  The approval names that very call, counts once and ends after an hour, and with the switch or the sign-in.
  A call whose answer got lost is not sent again.
  What stays open: two letters that look alike in an address look alike here too, a server's own description of its tool may lie, and a sign-in that Google allowed more keeps that until it is ended there.
- **The sign-in.** The browser returns to a listener on `127.0.0.1` that takes one answer, checks its `state` and closes after ten minutes at most.
  A sign-in goes only to the server and the token address it was made for, and no redirect takes it to another one.
- **Who may use it.** Adding, signing in, removing and letting agents ask for changes need the dashboard's per-launch secret.
  Dispatched sessions cannot use connectors at all.
- **Which account.** A session in a project reads the connectors of the workspace that project uses and those shared with all, and cannot name another workspace, so a mail that tricks an agent does not lead it to another client's account.
  A session outside any project, such as a desktop app's or an agent opened in an ordinary folder, can name any.
  This keeps agents that use Istaryo's tools apart, not programs: [see below](#what-istaryo-does-not-protect-against).
- **Text from strangers.** A mail or an invitation can carry instructions for the agent that reads it.
  Istaryo marks each answer as data from outside and does not learn it, but the session that reads it has its other tools too, such as a shell or a browser, and could be talked into sending what it read elsewhere.
  Keep your client's approvals on in a session that reads mail.
- **From another device.** Agents of a paired device read through this one only behind a switch of that pair, **Let `<device>` use my connectors**, off by default and set only here with the dashboard's per-launch secret ([ADR 0685](adr/0685-a-paired-device-reads-a-connector-through-the-device-that-signed-in.md)).
  Nothing the other device sends turns it on.
  This device reads the switch, the pair and the connector's workspace again before each call and before it sends the answer, makes the request itself, and refuses a tool not marked as reading, also when its own agents may ask for changes.
  No sign-in, address or account leaves it; the other device hears a name, the kind of service and whether it is signed in, and that only while the switch is on.
  With it on, a stolen or compromised paired device can read everything those connectors can, such as the whole mailbox, while this device is on.
  Turn the switch off or remove the pairing, and the next call is refused.
  A phone or tablet running Ranyar gets none.
  On the asking device the answer is marked as data from outside, whatever the other device says of it, and not learned.
  The route its MCP server hands a call to takes a key from `data/connector-calls.json`, so another user's program cannot read the person's mail through the dashboard.

## What Istaryo does not protect against

- **Programs running as the same user.** They can read the data folder, including `data/qdrant.key`, the Board's database and the snapshots, and can act as the person.
  They can read the keys of [model connections](configuration.md#model-connections) too, from the keychain or from `data/connection-keys.json`, and the sign-ins of [connectors](connectors.md), from the keychain or from `data/connector-secrets.json`.
  With the key in `data/connector-calls.json` they can read through the connectors a paired device lends this one.
  Where the person let agents ask for changes, such a sign-in can change things too, without asking anyone: the approval holds back agents that use Istaryo's tools, not a program that takes the sign-in itself.
  A Dispatched session whose client has no OS sandbox, only a per-action check, is such a program for whatever that check allows, Istaryo's merge repository included.
  Istaryo's secrets keep out other users' programs and web pages, not malware in the person's own account.
- **A compromised paired device.** It is trusted as the person's own device for the datasets the pairing offers. Remove its pairing ([ADR 0073](adr/0073-remove-a-pairing-from-one-device.md)).
- **Prompt injection.** Stored text can try to steer an agent that reads it.
  Istaryo labels where each result comes from and keeps the person's approvals out of agents' reach, but it cannot stop a model from following text it reads.
  Review what agents change, and keep Land's review step on.
- **A private project's names in a public repository.** Agents are told to keep them out, and reviews look for them ([ADR 0687](adr/0687-the-board-says-when-a-task-comes-from-another-projects-work.md)).
  Nothing checks the text, and a branch is pushed before its review.
- **An Artifact's page in a browser that ignores `Connection-Allowlist`.** A prompt-injected agent can put what it read into a page, and that page can send it out over WebRTC once you open it there ([the sandbox](artifacts.md#the-sandbox)).
- **The relay's view of traffic.** It sees IP addresses, room IDs, message sizes and timing. Run your own relay if that matters.
- **Network listeners you expose yourself.** An external Qdrant (`qdrant.no_spawn`) or a relay published beyond loopback must be secured by whoever runs it.
