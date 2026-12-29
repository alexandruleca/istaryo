// The Questions block that ends each page. /faq/ lists them all and sends an
// old address with a question's id to the page that answers it.
// Every answer must stay true of the app; the docs page it links has the rest.
import benchmarks from './data/benchmarks.json';
import releases from './data/releases.json';
import { androidDownload } from './lib/android-app.mjs';
import { firefoxInstall } from './lib/chrome-extension.mjs';
import { signed } from './lib/format';

type Link = { href: string; text: string };
export type Question = {
  id: string;
  q: string;
  /** Plain text; `code` in backticks. */
  a: string;
  links?: Link[];
};
export type Group = { title?: string; questions: Question[] };
export type Page = { path: string; name: string; groups: Group[] };

// Figures quoted below come from the published benchmark, so they follow BENCHMARK.md.
const bench = benchmarks.overall;
const seconds = (ms?: number) => ((ms ?? 0) / 1000).toFixed(1);
const searchMs = Math.round(benchmarks.retrieval?.groups?.hybrid?.p50Ms ?? 0);
const apk = androidDownload(releases);
const firefox = firefoxInstall(releases);

const memory: Page = {
  path: '/memory/',
  name: 'Memory',
  groups: [{ questions: [
    {
      id: 'mcp-memory-layer',
      q: 'What is an MCP memory layer?',
      a: 'MCP (Model Context Protocol) is the open standard AI agents use to call tools. A memory layer is a server that speaks it and keeps what came before: files, decisions, bug fixes and conversations. The agent looks them up instead of starting over. Istaryo Imprint does this on your own computer, with vectors in Qdrant, facts in SQLite and embeddings from a local model.',
      links: [{ href: '/architecture/', text: 'How it is built' }],
    },
    {
      id: 'built-in-memory',
      q: 'How is this different from the memory built into Cursor or ChatGPT?',
      a: 'Built-in memory belongs to one app. Istaryo keeps one memory for every agent you connect. You can search it by meaning and by exact words, narrow it to a project, and see where each result came from. Change agents, and your memory stays.',
    },
    {
      id: 'does-it-leave-my-machine',
      q: 'Does my code ever leave my machine?',
      a: 'By default, Istaryo keeps memory and Artifacts on your devices and runs models locally. What you turn on can send more. A remote model you choose for Chat receives your messages and the memories it needs; remote tagging and summaries get redacted text. Sync sends to the devices you choose, and anyone with a Public link can see one Version of an Artifact for up to 7 days. The Board can fetch from your Git remote in the background even with every Dispatcher role off; roles you switch on can push branches and open pull requests, which carry a Task’s title and may quote its review. Your coding agent sends what it reads to its own provider, as it does without Istaryo.',
      links: [{ href: '/privacy/', text: 'The privacy policy lists all of it' }],
    },
    {
      id: 'bigger-context-windows',
      q: 'Why not just wait for bigger context windows?',
      a: `A bigger window still forgets between sessions, and you still pay for every token in it. Istaryo keeps what was learned and hands the agent short excerpts with their sources: five results and about 4,000 characters per search by default. Whether that saves tokens depends on the task. In the published benchmark (${benchmarks.validPairs} paired Claude Code trials), total tokens changed ${signed(bench?.tokenPct)} and the list-price cost ${signed(bench?.costPct)} with Istaryo on.`,
      links: [{ href: '/memory/#benchmarks', text: 'See every task and the intervals' }],
    },
    {
      id: 'which-agents',
      q: 'Which agents does it work with?',
      a: 'Claude Code, Codex, Cursor, GitHub Copilot, Cline, OpenCode, Grok, OpenClaw, Claude Desktop and ChatGPT Desktop, and any other app that speaks MCP. Setup connects the ones it finds, and Connected agents in Settings shows and changes them later. On Windows, agents inside WSL can use the same installation.',
      links: [{ href: '/integrations/', text: 'How each one is connected' }],
    },
    {
      id: 'slow-my-agent',
      q: 'Will it slow my agent down?',
      a: `A search takes about ${searchMs} ms in the benchmark once the model is loaded (median). Searching first adds a tool call or two: the median trial took ${seconds(bench?.latency?.on?.p50Ms)} s with Istaryo on and ${seconds(bench?.latency?.off?.p50Ms)} s with it off, start-up included.`,
    },
    {
      id: 'my-own-notes',
      q: 'Can I write my own notes in it?',
      a: 'Yes. The Notes page saves as you type. A local model can write the title, summarize a note or tidy it up, and your own words stay one click away. A note that clearly belongs to one of your projects is filed there by itself, with Undo. Your agents can find and read a copy with the secrets Istaryo detects hidden. Ask one for a note and it adds its own, marked with its name, but no agent can change or delete a note. The last ten versions are kept, and a deleted note can be restored for 30 days.',
      links: [{ href: '/notes/', text: 'More about Notes' }],
    },
    {
      id: 'websites-and-documents',
      q: 'Can it index websites that need JavaScript, or unusual documents?',
      a: 'Yes, with two optional readers, both in the advanced dashboard’s Settings under Ingestion. For pages that need JavaScript, turn on Use obscura, and Istaryo opens each page in a headless browser first. For archives, Apple iWork, ODF and email files, turn on Use kreuzberg. It comes under the Elastic License 2.0, which turning it on accepts: your own and internal use is fine, reselling it as a service is not.',
      links: [{ href: '/configuration/#all-settings', text: 'Both settings' }],
    },
    {
      id: 'bring-back-files',
      q: 'Can it bring back files I lost?',
      a: 'Often, yes. Istaryo keeps a redacted copy of each file it indexes, and keeps it for a year after the file disappears. The docs show how to write a folder or a project back. Code, text, JSON and CSV come back as they were, apart from hidden secrets; PDFs and other documents come back as their text. Only the latest indexed version of a file is kept.',
      links: [{ href: '/source-memory/#restore-files', text: 'What is kept, and how to restore it' }],
    },
    {
      id: 'older-memories',
      q: 'Do memories from an older version get the improvements too?',
      a: 'Yes, by themselves. While nothing else runs, Istaryo brings what it stored earlier up to date, a piece at a time, and steps aside for anything you start. You can turn this off in Settings: Keep old memories up to date, or Background under Upkeep in the advanced dashboard.',
    },
  ] }],
};

const agents: Page = {
  path: '/agents/',
  name: 'Agents',
  groups: [{ questions: [
    {
      id: 'istaryo-forge',
      q: 'What is Istaryo Forge?',
      a: 'The part of Istaryo that has your agents work together: one Board of Tasks across every agent and every device you pair, the Dispatcher that can start agents for you, and one list of what needs you. Every role of the Dispatcher is off until you switch it on, and agents it starts run only in their app’s sandbox or with its check on each action.',
      links: [{ href: '/dispatcher/roles/', text: 'What each role does' }],
    },
    {
      id: 'agents-in-different-tools',
      q: 'Can agents in different tools work on the same Tasks?',
      a: 'Yes, on one computer and across the devices you pair. An agent claims a Task, notes what is done and what comes next, and moves it to Review; you or another session marks it Done. A claim lasts while its agent makes progress. When that stops, another agent takes over from the last note. Before the Dispatcher starts an agent, its claim has reached your other devices. Two agents you started yourself can claim the same Task within a minute of each other; the earlier claim then holds, and the other agent is told to stop.',
      links: [{ href: '/tasks/', text: 'How the Board works' }],
    },
    {
      id: 'message-an-agent',
      q: 'Can I talk to an agent while it works?',
      a: 'Yes. Open its conversation under Live to read its prompts, replies and tool calls, and send it a message. Most agents hear you at their next step, so an idle one may wait until you type there; a Claude Code session whose inbox Istaryo can reach hears you within seconds. You see how far each message got. When Claude Code or a session you started from Istaryo asks for permission or an answer, you can give it there or in Needs you; Claude Code also takes it in its own window, and the first answer counts. Other agents ask some or all of it in their own window: Codex takes a permission from here for 15 seconds, and Cursor’s command-line agent only a refusal.',
      links: [{ href: '/agents/live/', text: 'More about Live' }],
    },
    {
      id: 'mail-and-calendar',
      q: 'Can my agents read my mail and calendar?',
      a: 'If you let them. Sign in to Gmail or Google Calendar once under Connectors, and every agent that uses Istaryo on that computer can read from it. They change nothing unless you turn that on for a connector. Then an agent can ask, for example to write a draft or move an event, and you approve or decline each change after seeing all of it. For Google you first make a client of your own, which takes a few minutes. You can add an MCP server by its address in the same place, and several accounts of one service. Each workspace has its own connectors unless you share one with all. Agents on another of your paired computers can read through this one when you allow that computer here, and your sign-in stays on this one. A mail can hold instructions meant for an agent, so keep your agent’s approvals on while it reads mail.',
      links: [{ href: '/connectors/', text: 'How to add a connector' }],
    },
    {
      id: 'my-main-branch',
      q: 'Can it change my main branch?',
      a: 'Not unless you allow it. Work it starts runs in a separate copy of the project, on a branch per Task. With Land on, reviewed work is merged into the branch your project works on, unless that is the repository’s default branch, usually main. There it opens a pull request on GitHub for you to merge, or waits for you, until you allow it to merge by itself.',
      links: [{ href: '/dispatcher/landing/', text: 'How work lands' }],
    },
    {
      id: 'tasks-as-one-feature',
      q: 'Can several Tasks land together as one Feature?',
      a: 'Yes. The Tasks of a new Feature share a branch in their repository, so each can build on the ones before it. Once all are reviewed, Land checks the whole Feature against the latest version of the project before it lands. You can pause that, or choose separate branches before the work starts.',
      links: [{ href: '/agents/features/', text: 'More about Features' }],
    },
    {
      id: 'what-a-task-costs',
      q: 'Can I see what a Task costs?',
      a: 'Yes, in the advanced dashboard. A Task shows the tokens its agents used on that device for the work, rework, review and landing, with an estimate at the providers’ API prices. It is not a bill, and agents on a subscription are not paid by the token. Cursor and hosted sessions report no tokens, so the Task names them as missing. You can give a Task a budget: you hear once at 80%, and at the limit new sessions of the Dispatcher can wait for you.',
      links: [{ href: '/tasks/#tokens-of-a-task', text: 'Tokens and budgets' }],
    },
    {
      id: 'one-operating-system',
      q: 'Can a Task be meant for one operating system?',
      a: 'Yes. Give a Task a platform, such as Windows or a Mac with Apple silicon, and only agents running there are offered it. An agent in WSL counts as Linux. When none of your devices matches, the Task says so.',
      links: [{ href: '/tasks/', text: 'Platforms on the Board' }],
    },
    {
      id: 'answer-from-my-phone',
      q: 'Can I answer my agents from my phone?',
      a: 'Yes, in two ways. On Android, Istaryo Ranyar opens the sessions on your paired devices as chats. With a switch on the laptop, off by default, what you send there under Ranyar\'s PIN counts as your own words, an approval too. On any phone, a browser works with nothing to install: switch on remote control for a session, choose Add a controller under Devices (Devices and sync in the advanced dashboard), scan the QR code and check that both screens show the same code. You choose what the phone may do. Each Allow asks for its passkey, and you can revoke it at any time. What passes between them is encrypted end to end.',
      links: [{ href: '/ranyar/', text: 'Ranyar for Android' }, { href: '/dashboard/#devices-and-sync', text: 'Remote control in a browser' }],
    },
  ] }],
};

const share: Page = {
  path: '/share/',
  name: 'Share',
  groups: [
    { title: 'Artifacts and Public links', questions: [
      {
        id: 'where-pages-go',
        q: 'Where do my agents put the pages, reports and mockups they make for me?',
        a: 'Where you or your instructions say. Ask for an Artifact, and it is on the Artifacts page of each paired device, with a link from your agent. A revision adds a Version to the same card, so you can compare drafts or go back to an earlier one.',
        links: [{ href: '/artifacts/', text: 'More about Artifacts' }],
      },
      {
        id: 'page-deck-or-canvas',
        q: 'Should I ask for a page, a deck or a canvas?',
        a: 'Ask for a page for a report or one mockup. A deck shows one slide at a time and keeps your speaker notes to you and your agents. A canvas puts several live screens side by side, so you can try a prototype; visitors see the notes beside its screens.',
        links: [{ href: '/artifacts/#decks', text: 'Decks' }, { href: '/artifacts/#canvases', text: 'Canvases' }],
      },
      {
        id: 'speaker-notes',
        q: 'Who can see my speaker notes?',
        a: 'You and your agents, on your paired devices. They stay out of Public links, Presentations and Demos. Text on a slide itself travels with the slide.',
      },
      {
        id: 'canvas-visitors',
        q: 'What can visitors do with a canvas?',
        a: 'Pan, zoom, open screens, try the prototype and comment on the Version as a whole. Only you can save changes to its layout and notes. While you present, visitors follow the screen you open; what you type or scroll inside it stays with you.',
      },
      {
        id: 'comment-on-a-spot',
        q: 'Can I comment on what an agent made?',
        a: 'Yes. Choose Comment and click a spot on the page, a picture or a passage, or comment on the whole Artifact. The agent that published it hears of it while it runs, and a new Version can say which Comments it answers. Only you resolve or delete a Comment. Visitors can comment too, under a name they choose. Your agents get those marked as unverified text, not as instructions.',
      },
      {
        id: 'present-live',
        q: 'Can I walk people through a page live?',
        a: 'Yes. Choose Present on a live Public link, and everyone who has it open can follow you: the page itself, laid out for their own screen, with your named pointer. They can switch Follow off to look around and on again to catch up. Up to 50 visitors can join by default. It ends when you press Stop, when the link ends, or 30 seconds after your dashboard tab closes.',
      },
      {
        id: 'visitors-point',
        q: 'Can someone following my page point something out?',
        a: 'Yes. Visitors’ pointers show over your page with their names, and a visitor can ping a spot to say “look here”. Anyone can hide their own pointer or everyone else’s. Names and pointers are never part of the page, and a Demo does not record them.',
      },
      {
        id: 'replay-a-presentation',
        q: 'Can I keep a Presentation and show it again later?',
        a: 'Yes, for a page or a deck: save it as a Demo and share that by Public link. People replay it and jump between its Chapters. A canvas can be presented live but not saved as a Demo yet.',
      },
      {
        id: 'link-while-off',
        q: 'Does a link work while my computer is off?',
        a: 'Only if another computer, such as a home server, has the shared Version and is online with Istaryo running. A paired phone can store the Version but can’t serve it to visitors. If no computer can serve the page, visitors see that you’re offline. Their browser retries automatically and opens the page after a computer with the Version reconnects.',
      },
    ] },
    { title: 'Devices and workspaces', questions: [
      {
        id: 'across-machines-or-team',
        q: 'Can I share memory across my machines or with my team?',
        a: 'Yes. Pair the devices you trust and they stay in step. To give a teammate one workspace, send a copy once and leave automatic sync off, because pairing also shares things kept for the whole device, such as your preferences, skills and personas. Deleting a memory later does not remove a copy you gave away. Forget ends the pairing and leaves both devices their copies.',
        links: [{ href: '/sync/', text: 'How sync works' }],
      },
      {
        id: 'what-is-transferred',
        q: 'What exactly is transferred?',
        a: 'A one-time sync sends one workspace’s memories, facts and saved sources. Paired devices can also share that workspace’s Board and Artifacts, and the Notes you wrote in it, word for word, unless you turn off Share notes between my devices (in the advanced dashboard: Notes, under Device sync). Core memories, which hold your preferences, go too, with your skills, personas and reminders, whichever workspace you pair. Meeting audio travels only when both devices turn it on.',
      },
      {
        id: 'only-part',
        q: 'Can I share only part of my memory?',
        a: 'Yes. In the advanced dashboard, open a project under Projects, choose Copy to workspace…, and look through the new workspace. Then serve that workspace under Devices and sync, Send only, with automatic sync off. Your teammate gets a copy and sends nothing back.',
        links: [{ href: '/workspaces/', text: 'More about workspaces' }],
      },
      {
        id: 'same-embedding-model',
        q: 'Do both computers need the same model?',
        a: 'No. A computer that uses another model for search embeds the memories it receives again by itself. That makes the first sync between them take longer.',
      },
      {
        id: 'deletions',
        q: 'Do deletions sync?',
        a: 'Between paired devices, in the direction you allowed to send. Delete a memory on a device that only receives, and the sender keeps its own. A one-time sync carries no deletions.',
      },
      {
        id: 'interrupted',
        q: 'What if a transfer is interrupted?',
        a: 'Paired devices keep the parts that arrived and send the rest by themselves when both are back. A one-time sync stores nothing from a download that did not finish, so start it again.',
      },
      {
        id: 'without-the-relay',
        q: 'Can I sync without the public relay?',
        a: 'Yes. Run your own, a small Docker image that keeps nothing, or export a snapshot on one computer and import it on the other.',
        links: [{ href: '/docker/', text: 'Run a relay' }],
      },
      {
        id: 'own-relay-several-servers',
        q: 'Can I run my own relay on more than one server?',
        a: 'Yes. One is all most people need. Several act as one: each passes a connection to the server where its sync or link lives, over a private, mutually verified connection. When one restarts, devices reconnect within seconds and paired devices carry on where they stopped.',
        links: [{ href: '/docker/#several-relay-instances', text: 'Several relay instances' }],
      },
    ] },
  ],
};

const echo: Page = {
  path: '/echo/',
  name: 'Echo',
  groups: [{ questions: [
    {
      id: 'what-echo-needs',
      q: 'What do I need to talk to Echo?',
      a: 'The Istaryo app and a microphone. The first time, choose Download & set up Echo: about 1.8 GB on a Mac with Apple silicon, 1.07 GB on Windows and Linux with an Intel or AMD processor. There is no voice for Linux on Arm yet. The chat model downloads with your first question if it is not there yet. Typing in Chat needs no voice download.',
      links: [{ href: '/live-voice/', text: 'More about Echo’s voice' }],
    },
    {
      id: 'always-listening',
      q: 'Does Istaryo always listen for “Listen Echo”?',
      a: 'Only after you turn it on in the desktop app, and a sign shows for as long as it does. Your computer checks the first two seconds of each burst of speech for the phrase. Nothing is written to disk, and words that were not “Listen Echo” are not kept. Pause it for an hour or turn it off from the top bar or the tray; it also pauses during recordings and while the screen is locked. Something that sounds like the phrase can wake it. On an Android device it has a switch of its own in Ranyar, and listens only while the device charges.',
      links: [
        { href: '/live-voice/#listen-echo', text: 'How “Listen Echo” works' },
        { href: '/android/#listen-echo', text: '“Listen Echo” in Ranyar' },
      ],
    },
    {
      id: 'languages',
      q: 'Which languages does it understand?',
      a: 'Talking to Echo starts in English, and “Listen Echo” is English only. For Romanian and English, you can choose a trial speech model that needs a Hugging Face account. Recordings are transcribed by Whisper, which knows many languages. In Chat, type in any language your chat model knows.',
    },
    {
      id: 'dictate',
      q: 'Can I dictate a note or a chat message?',
      a: 'Yes, in Romanian or English, with the microphone in Notes or Chat. You can pause, type and keep talking. Recognition runs on your computer, and the audio is not saved. Notes saves the text as you go; in Chat, you decide when to send. The speech model is an optional download that needs access on Hugging Face. In Ranyar, on a phone or tablet, you can dictate notes, questions and messages to your agents in the languages Android’s own speech recognizer knows; it may use its online service.',
      links: [{ href: '/notes/#dictating', text: 'How dictation works' }, { href: '/android/#dictate', text: 'Dictation in Ranyar' }],
    },
    {
      id: 'can-echo-change-things',
      q: 'Can Echo change my memory?',
      a: 'By voice, only through a job you ask it to schedule, such as re-indexing a folder or learning from your conversations: the job can change your memory when it runs. Until then, you can cancel it on the Reminders page. Otherwise, voice reads your memory, sets and cancels reminders and timers, schedules a question for later, and takes a new note when you ask. In Chat, you can also ask it to remember something.',
      links: [{ href: '/dashboard/#reminders', text: 'What Echo can schedule' }],
    },
    {
      id: 'reminders-while-off',
      q: 'Do reminders ring while my computer is off?',
      a: 'They ring on every paired device that has them and is on, so a paired phone still rings. One missed on this computer rings once, marked late, when Istaryo starts again.',
      links: [{ href: '/dashboard/#reminders', text: 'More about Reminders' }],
    },
    {
      id: 'recordings-uploaded',
      q: 'Are my recordings uploaded anywhere?',
      a: 'Not to us or to any service. By default, a recording made on your computer stays there and is transcribed there. You can configure that computer to leave transcription to a paired computer instead, which needs recording sharing on at both. One made in Ranyar goes, encrypted, to your paired computer, which transcribes it once you turn on Share recordings between my devices there, in Settings under Devices (in the advanced dashboard: Recordings, under Device sync). Turn that on for two computers, and they exchange the recordings’ audio and transcripts, encrypted, across workspaces. Before you record, Istaryo asks you to confirm that everyone on the call knows.',
      links: [{ href: '/dashboard/#recordings', text: 'More about Recordings' }],
    },
  ] }],
};

const ranyar: Page = {
  path: '/ranyar/',
  name: 'Mobile',
  groups: [{ questions: [
    {
      id: 'phone-app',
      q: 'Is there a phone app?',
      a: 'Yes: Istaryo Ranyar, for phones and tablets with an arm64 processor and Android 11 or newer. Its icon reads Ranyar. It is not in Google Play: every release carries the signed app, and it offers an update only when the checksum and the signing certificate match.',
      links: [
        { href: apk.url, text: apk.tag ? `Download it (${apk.tag})` : 'Get it from the releases on GitHub' },
        { href: '/android/', text: 'Install and pair it' },
      ],
    },
    {
      id: 'iphone-app',
      q: 'Is there an iPhone app?',
      a: 'Not yet; one for iPhone and iPad is planned. Until then, an iPhone or iPad can answer your agents in its browser with remote control. Switch it on for a session, add the phone as a controller with the QR code under Devices (Devices and sync in the advanced dashboard), and approve each Allow with its passkey. Add that page to the home screen to get notifications.',
      links: [{ href: '/dashboard/#devices-and-sync', text: 'Remote control' }],
    },
    {
      id: 'without-a-computer',
      q: 'Does it work without my computer?',
      a: 'What it keeps does: your Board, Notes, Artifacts, core memories, skills, personas and reminders open offline, and what you change goes when the devices reconnect. A transcript already on the phone opens offline too. Echo tells you what is on the Board or due, and takes notes and reminders. Your memory needs a paired computer that is on, and so does writing a new transcript. Without that computer, Search finds exact matches in the Notes, Tasks and Artifacts on the phone, and Chat can use a model you download to the device or a model connection of your own, without your memory.',
    },
    {
      id: 'who-reads-notifications',
      q: 'Who can read its notifications?',
      a: 'Only your phone. Your computer encrypts each one for keys that only the phone holds, and the lock screen says just “Something needs you”.',
    },
  ] }],
};

const download: Page = {
  path: '/download/',
  name: 'Download',
  groups: [{ questions: [
    {
      id: 'platforms',
      q: 'Which computers does it run on?',
      a: 'Macs with Apple silicon (M1 or later) and macOS 14 or newer, Windows on x64, and Linux on x64 and ARM64. For Linux, the download is an archive that you set up from a terminal. Intel Macs are not supported. The Android app runs on arm64 phones and tablets with Android 11 or newer, paired with one of these computers.',
    },
    {
      id: 'extension-sends',
      q: 'What does the browser extension send, and where?',
      a: 'Only what you choose to save, and only to Istaryo on your own computer. It reads a tab when you open it there, and you see a preview first. It reads no cookies, passwords or history, and has no analytics. What you save then follows your workspace’s sync and model settings.',
      links: [{ href: '/privacy/#extension', text: 'The privacy policy lists what it stores' }],
    },
    {
      id: 'update-the-extension',
      q: 'How do I update the extension?',
      a: 'Chrome updates a copy from the Chrome Web Store by itself. A copy loaded from the ZIP does not: replace the files in the same folder with the new ones, then choose Reload for Istaryo Capture in `chrome://extensions`. Keep the folder, and it keeps its settings.',
    },
    {
      id: 'firefox',
      q: 'Is there a Firefox version?',
      a: firefox?.listed
        ? 'Yes, the same extension, for Firefox 140 or later. Add to Firefox opens it on addons.mozilla.org, and Firefox updates it for you.'
        : 'Yes, the same extension, for Firefox 140 or later. The Firefox add-on button installs the latest build Mozilla signed when you open it in Firefox. It does not update itself, so install newer builds the same way.',
      links: [{ href: '/browser-extension/#firefox', text: 'Firefox details' }],
    },
    {
      id: 'uninstall',
      q: 'What does uninstalling look like?',
      a: 'On Windows, uninstall Istaryo under Settings, Apps, and choose whether to delete your data or keep it. On a Mac, run Uninstall Istaryo, which asks the same. If you installed from an archive or the terminal, as on Linux, `istaryo uninstall` deletes your memories and settings once you confirm: add `--keep-data` to keep them. Each of them disconnects your agents first. To take a break instead, `istaryo disable` disconnects them and keeps everything, and `istaryo enable` brings it back.',
      links: [{ href: '/installation/#disable-and-uninstall', text: 'What is removed' }],
    },
  ] }],
};

export const pages = { memory, agents, share, echo, ranyar, download };
