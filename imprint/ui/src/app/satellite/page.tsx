"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Toaster } from "@/components/ui/sonner";
import { linkedTask, linkTask } from "@/components/agents/board/task-sheet";
import { cn } from "@/lib/utils";
import { Board } from "./work";
import { linkReason, Needs, needsOpener, NeedsSource, type NeedsKind } from "./needs";
import { AgentList, AgentSession, agentTitle, SessionActions, SessionChip, useOpenSession, type SessionTarget } from "./agents";
import { Chat, ChatHistory, Find, Shares, useChats, type ChatRef } from "./ask";
import type { KeptSearch } from "@/components/memory-search";
import { Artifacts, Core, Skills } from "./library";
import { Notes } from "./notes";
import { useLinks, type LinkTarget } from "./links";
import { Tokens } from "./tokens";
import { Recordings, Reminders } from "./meetings";
import { LinkMenu } from "./link-menu";
import { change, LastExchange, PhoneSource, Save, useLocal } from "./local";
import { PageCard, SatellitePage, ShellNotices } from "./frame";
import { Devices, useAddress, type Opened, type QuickAction } from "./device";
import { Settings, SETTINGS, type SettingsPart } from "./settings";
import type { Look } from "./settings-cards";
import type { Laptop } from "./who-answers";
import { usePhoneTheme } from "./theme";
import { useAndroidBack } from "./back";
import { usePageScale, type SizeChoice } from "./size";
import type { ThemeChoice } from "@/lib/theme";
import { StartSheet, type StartTarget } from "./start";
import { Home, inSyncAt, syncedAt, useActivity, type OpenSessionAt, type Pair, type StartSession } from "./home";
import {
  APP_NAME, BottomBar, CollapsedSidebar, Drawer, IMMERSIVE, MoreList, Rail, Sidebar, TopBar, useKeyboard, useTyping, useWidth, type Page, type SyncState,
} from "./shell";

type Pairing = { stage?: string; session?: string; name?: string; fingerprint?: string; error?: string };
// `sidebar`, `theme` and `size`: the phone's ui.satellite_* settings, which the page's own origin could not keep (a new
// port each unlock). `scales`: what each size draws the page at on this screen (ADR 0617).
type Status = { pairs: Pair[]; pairing: Pairing; push?: string | null; channel?: string; sidebar?: "expanded" | "collapsed";
  theme?: ThemeChoice; size?: SizeChoice; scales?: Record<SizeChoice, number>; laptops?: Laptop[]; home_device?: string };

function PairProgress({ pairing, refresh }: { pairing: Pairing; refresh: () => void }) {
  if (pairing.error) return <p role="alert" className="text-sm text-destructive">{pairing.error}</p>;
  if (!pairing.stage || pairing.stage === "paired" || pairing.stage === "cancelled") return null;
  return <PageCard>
    {pairing.stage === "confirm" ? <>
      <h2 className="font-semibold">Pair with {pairing.name}?</h2>
      <code className="text-xs">{pairing.fingerprint}</code>
      <p>Check that this is your laptop. Both devices will share this phone’s Board, Notes, Artifacts, core memories, skills and personas.</p>
      <Save label="Pair and sync both ways" submit={() => change("confirm", { session: pairing.session })} done={refresh} />
    </> : <p role="status">{pairing.stage === "waiting" ? "Approve this phone on your laptop." : "Connecting…"}</p>}
    <Save label="Cancel pairing" submit={() => change("cancel")} done={refresh} />
  </PageCard>;
}

function syncText(pairs: Pair[]) {
  if (!pairs.length) return "Pair a device";
  if (pairs.some(p => p.active)) return "Syncing…";
  if (pairs.some(p => p.error)) return "Check sync";
  return syncedAt(Math.max(...pairs.map(p => inSyncAt(p) ?? 0)));
}

// What the pages page.tsx frames are for, in their headers from 768 px.
const HOME = "Ask Istaryo, answer what waits for you, start sessions and see what your laptop remembers.";
const AGENTS = "The sessions running on your paired devices, those waiting for you first, and the ones this app saw end.";
const ASK = "Chat with Istaryo: a paired laptop answers from your memory. Talk is a spoken conversation with Echo.";
const NOTES = "Your notes, kept on this device and synced with your laptops. They save as you type, also offline.";
const MORE_TEXT = "Every page the bottom bar leaves out, by the desktop's areas.";

type Focus = "composer";

// On a phone an open Artifact (artifacts/viewer.tsx) fills the screen: its bar stands in for the shell's top bar, and
// the bottom bar steps aside as in a chat. Tailwind finds classes as written, so each is spelled out whole.
const VIEWER_FILLS_PHONE = "max-md:has-[[data-artifact-viewer]]:[&>header]:hidden max-md:has-[[data-artifact-viewer]]:[&>nav]:hidden";

/** The page that shows each kind of item. */
const PAGE_OF: Record<Opened["kind"], Page> = { agent: "Agents", artifact: "Artifacts", note: "Notes", task: "Board" };

// What a card, a running session or a notification opens, told apart by when.
const stamped = <T extends object>(target: T) => ({ ...target, at: Date.now() });

/** Where a toast's top sits: 8 px under the 56 px header. */
const TOAST_TOP = 64;

export default function Satellite() {
  const status = useLocal<Status>("status", {}, 2000);
  // This session's choice from Settings, else the phone's setting; Android's own until the status answers.
  const [chosen, chooseTheme] = useState<ThemeChoice>();
  const theme = chosen ?? status.data?.theme ?? "system";
  usePhoneTheme(theme);
  useAndroidBack();
  const [picked, chooseSize] = useState<SizeChoice>();
  const size = picked ?? status.data?.size ?? "auto";
  usePageScale(status.data?.scales?.[size]);
  // Dialogs, popovers, menus and select lists open in a portal on the body,
  // outside the page frame's 44 px rule; globals.css gives them the same
  // sizes while Ranyar is open (ADR 0559).
  useEffect(() => {
    document.documentElement.dataset.satellite = "";
    return () => { delete document.documentElement.dataset.satellite; };
  }, []);
  // The shell waits for the phone's first answer, a local read, so a sidebar the
  // person folded does not open wide first on every unlock (T-6yd9w).
  if (status.loading) return <div className="h-full bg-background" aria-busy="true" />;
  // A finished exchange refreshes the lists that wait for one, the shell's Needs-you count among them.
  // Desktop components anywhere in Ranyar read only the phone's views (ADR 0556).
  return <LastExchange.Provider value={(status.data?.pairs || []).map(pair => pair.last).join(",")}>
    <PhoneSource><App {...status} look={{ theme, chooseTheme, size, chooseSize }} /></PhoneSource>
  </LastExchange.Provider>;
}

function App({ data, notice, reload, look }: ReturnType<typeof useLocal<Status>> & { look: Look }) {
  const [selected, setSelected] = useState<Page>();
  // A notification opens its item until another page is chosen: a Task on the
  // Board, or an agent's prompt in its session (ADR 0539).
  const [opened, setOpened] = useState<Opened>();
  // The agent session open in Agents, and its details sheet.
  const [session, setSession] = useState<SessionTarget>();
  const [details, setDetails] = useState(false);
  // The part of Settings that is open; none is the list, beside which a tablet shows the first.
  const [setting, setSetting] = useState<SettingsPart>();
  const [menu, setMenu] = useState(false);
  // The sidebar folded to icons from 1024 px: this session's choice, else the phone's setting.
  const [folded, setFolded] = useState<boolean>();
  const collapsed = folded ?? data?.sidebar === "collapsed";
  const [folds, setFolds] = useState(0);
  const [back, setBack] = useState<Page>("Home");
  // Where to put the focus once the chosen page shows: Ask's message box.
  const focus = useRef<Focus>(undefined);
  const [moves, setMoves] = useState(0);
  const chats = useChats();
  const [asking, setAsking] = useState<{ chat: ChatRef | null; open: boolean }>({ chat: null, open: false });
  // The floating button's Talk to Echo: Ask listens as soon as it shows, once.
  const [talking, setTalking] = useState(false);
  // A spoken conversation shows in Ask.
  const [conversing, setConversing] = useState(false);
  // The start sheet, on the device it was opened for, if any (ADR 0542).
  const [starting, setStarting] = useState<StartTarget>();
  // What Search shows, as it last told; and what it shows again on the Back from an Artifact opened from its
  // matches. Choosing Search from the menu opens it empty, as the desktop's /search does.
  const searched = useRef<KeptSearch>(undefined);
  const [searchKept, setSearchKept] = useState<KeptSearch>();
  const keepSearch = useCallback((search: KeptSearch) => { searched.current = search; }, []);
  const pairs = data?.pairs || [];
  const page: Page = opened ? PAGE_OF[opened.kind]
    : selected || (data && !pairs.length ? "Devices" : "Home");
  const target: SessionTarget | undefined = page !== "Agents" ? undefined
    : opened?.kind === "agent" ? { prompt: opened.id, at: opened.at } : session;
  // Agents reads the live reports more often, as Live's page did.
  const activity = useActivity(page === "Agents" ? 2500 : 5000);
  const { counts } = activity;
  const shown = useOpenSession(target, activity.peers);
  const open = shown && "peer" in shown ? shown : undefined;
  // An open session or an open chat is immersive: on a phone the bottom bar steps aside and Back returns.
  const immersive = IMMERSIVE.includes(page) || !!target || (page === "Ask" && asking.open);
  // An open session or chat is a conversation, named in the top bar; every other page has its own header from 768 px.
  const conversation = !!open || (page === "Ask" && asking.open);
  // Pages that fill the page's height and scroll their own panes.
  const fills = page === "Notes" || page === "Artifacts" || (page === "Ask" && conversing);
  const go = (name: Page, then?: Focus) => {
    if (IMMERSIVE.includes(name) && !immersive) setBack(page);
    if (name === "Ask") { setAsking({ chat: null, open: false }); chats.reload(); }
    setOpened(undefined);
    setSession(undefined);
    setDetails(false);
    setSelected(name);
    setMenu(false);
    setSearchKept(undefined);
    setSetting(undefined);
    focus.current = then;
    setMoves(n => n + 1);
  };
  const openSettings = (part: SettingsPart) => { go("Settings"); setSetting(part); };
  // Back from an Artifact to the page it was opened from: Search with its query, filters and results.
  const returnTo = (name: Page) => {
    go(name);
    if (name === "Search") setSearchKept(searched.current);
  };
  const openSession: OpenSessionAt = at => {
    if (!immersive) setBack(page);
    setOpened(undefined);
    setDetails(false);
    setSession(stamped(at));
    setSelected("Agents");
    setMenu(false);
  };
  // A Task, or a search result's Artifact, opens as a notification would. Opened
  // `from` a page, its Back returns to that page rather than to its own page's list.
  const openItem = (kind: "task" | "artifact", id: string, from?: Page) => {
    setMenu(false);
    setSession(undefined);
    setDetails(false);
    setOpened(stamped({ kind, id, from }));
  };
  const openTask = (id: string) => openItem("task", id);
  // An Artifact whose Back returns to the page shown now (Home's Newest Artifacts, Search's matches).
  const openArtifactHere = (id: string) => openItem("artifact", id, page);
  // A link's item opens over the chat, session or Task it stands in, which stays as it was for the Back.
  const openLink = (link: LinkTarget) => {
    if (link.kind === "page") return go(link.page);
    setMenu(false);
    setDetails(false);
    // On the Board that is the Task shown now, however it was opened.
    const task = linkedTask();
    const behind = page !== "Board" ? opened ?? null : task ? stamped({ kind: "task" as const, id: task }) : null;
    setOpened(stamped({ ...link, from: page, behind }));
  };
  useLinks(openLink);
  const openedFrom = opened?.from;
  const goBack = (name: Page) => {
    if (opened?.behind === undefined) return returnTo(name);
    if (!opened.behind) setSelected(name);
    setOpened(opened.behind ?? undefined);
  };
  // Needs you, on the reason Home's or the Board's list was tapped on, as the desktop's address names it.
  const seeNeeds = (kind?: NeedsKind) => { go("Needs you"); linkReason(kind); };
  const startSession: StartSession = peer => { setMenu(false); setStarting(stamped({ fingerprint: peer.fingerprint })); };
  const newSession = () => { setMenu(false); setStarting(stamped({})); };
  const openChat = (chat: ChatRef | null) => { go("Ask", chat ? undefined : "composer"); setAsking({ chat, open: true }); };
  const openQuick = (action: QuickAction) => {
    if (action === "record") return go("Recordings");
    if (action === "agents") return go("Agents");
    if (action === "needs") return seeNeeds();
    if (action === "artifacts") return go("Artifacts");
    if (action === "google-home") return openSettings("home");
    if (action === "echo") return openSettings("echo");
    go("Ask", action === "ask" ? "composer" : undefined);
    setAsking({ chat: null, open: true });
    setTalking(action === "talk");
  };
  useAddress(setOpened, openQuick);
  const closeMenu = useCallback(() => setMenu(false), []);
  const fold = async (next: boolean) => {
    setFolded(next);
    setFolds(n => n + 1);
    try { await change("sidebar", { sidebar: next ? "collapsed" : "expanded" }); reload(); }
    catch (e) { toast.error("This device could not keep the sidebar's choice: " + String(e)); }
  };
  const pickTheme = async (next: ThemeChoice) => {
    look.chooseTheme(next);
    try { await change("theme", { theme: next }); reload(); }
    catch (e) { toast.error("This device could not keep the theme: " + String(e)); }
  };
  const pickSize = async (next: SizeChoice) => {
    look.chooseSize(next);
    try { await change("size", { size: next }); reload(); }
    catch (e) { toast.error("This device could not keep the size: " + String(e)); }
  };
  const sync: SyncState = {
    text: syncText(pairs), spinning: pairs.some(p => p.active),
    sync: async () => {
      try { await change("sync"); reload(); toast.success("Sync requested"); }
      catch (e) { toast.error(String(e)); }
    },
  };
  const main = useRef<HTMLDivElement>(null);
  const menuButton = useRef<HTMLButtonElement>(null);
  const typing = useTyping(main);
  const keyboard = useKeyboard();
  const tablet = useWidth(768), wide = useWidth(1024);
  // On a phone an open part of Settings takes the list's place: the top bar names it, and its Back shows the list.
  const part = page === "Settings" && tablet === false ? setting : undefined;
  useEffect(() => {
    const then = focus.current;
    focus.current = undefined;
    if (then === "composer") document.querySelector<HTMLTextAreaElement>("#satellite-page textarea")?.focus();
  }, [moves]);
  // The focus follows a fold to the control that undoes it.
  useEffect(() => {
    if (folds) document.querySelector<HTMLElement>("[data-sidebar-toggle]")?.focus();
  }, [folds]);

  // Sessions that wait for an answer first; a tap opens the session, at its prompt.
  const running = activity.running.map(({ peer, agent }) => {
    const prompt = agent.prompts?.find(p => !p.answered);
    return { key: peer.fingerprint + agent.id, title: agentTitle(agent), device: peer.name,
      waiting: agent.state === "needs_answer", active: open?.peer === peer && open.agent === agent,
      open: () => openSession({ fingerprint: peer.fingerprint, agent: agent.id, prompt: prompt?.id }) };
  }).sort((a, b) => Number(b.waiting) - Number(a.waiting));
  const sidebar = (className: string, onClose?: () => void, onCollapse?: () => void) => <Sidebar page={page} go={go} counts={counts}
    running={running} history={<ChatHistory list={chats.list} current={asking.chat} open={openChat} />} chatOpen={!!asking.chat}
    sync={sync} newSession={newSession} onClose={onClose} onCollapse={onCollapse} className={className} />;

  return <div style={keyboard.style} className="flex h-full min-w-0 bg-background wrap-anywhere">
    {wide !== false && (collapsed
      ? <CollapsedSidebar page={page} go={go} counts={counts} newSession={newSession} expand={() => fold(false)}
        className="hidden lg:flex" />
      : sidebar("hidden lg:flex", undefined, () => fold(true)))}
    {tablet !== false && wide !== true && <Rail page={page} go={go} counts={counts} openMenu={() => setMenu(true)}
      menuRef={menuButton} inert={menu} className="hidden md:flex lg:hidden" />}
    {/* While the menu is open only it takes the focus and the taps. An open Artifact (data-artifact-viewer)
        has its own bar with Back, so on a phone it takes the shell's bars' room too. */}
    <div ref={main} inert={menu} className={cn("flex min-w-0 flex-1 flex-col", VIEWER_FILLS_PHONE)}>
      <TopBar headed={!conversation} title={page === "Home" ? APP_NAME : open ? agentTitle(open.agent)
        : page === "Ask" && asking.open && asking.chat?.title ? asking.chat.title : part ? SETTINGS[part] : page}
        back={part ? () => setSetting(undefined) : immersive ? () => page === "Ask" ? setAsking({ chat: null, open: false }) : go(opened?.kind === "agent" ? "Agents" : back) : undefined}
        sync={sync} go={go} wideSync={collapsed} chip={open && <SessionChip peer={open.peer} agent={open.agent} />}
        actions={open && <SessionActions peer={open.peer} openDetails={() => setDetails(true)} newSession={() => startSession(open.peer)} />} />
      {/* Relative: a radio or a text that is not drawn belongs to this box and scrolls with it. Placed by a box further
          out, it takes the whole app off the screen as soon as a tap gives it the focus. */}
      <div id="satellite-page" key={target ? "session" : page} className={cn("relative min-h-0 flex-1", fills ? "overflow-hidden" : "overflow-y-auto")}>
        {/* Each page renders through the frame (frame.tsx), which shows these under its header. */}
        <ShellNotices.Provider value={<>{notice}{data && <PairProgress pairing={data.pairing} refresh={reload} />}</>}>
          {page === "Home" && <SatellitePage title="Home" description={HOME} width="full" layout="split">
            <Home pairs={pairs} activity={activity} openTask={openTask} openSession={openSession}
              ask={() => go("Ask", "composer")} pair={() => go("Devices")} start={startSession}
              openArtifact={openArtifactHere} artifacts={() => go("Artifacts")} seeNeeds={seeNeeds} />
          </SatellitePage>}
          {page === "Devices" && <Devices pairs={data?.pairs} refresh={reload} />}
          {page === "Settings" && data && <Settings status={data} open={setting} setOpen={setSetting} go={go} refresh={reload}
            homeChanged={() => { reload(); chats.reload(); }} look={{ ...look, chooseTheme: pickTheme, chooseSize: pickSize }} />}
          {page === "Board" && <NeedsSource activity={activity}>
            <Board key={opened?.at} task={opened?.kind === "task" ? opened.id : undefined}
              onOpenEntry={needsOpener(linkTask, openSession)} seeAll={seeNeeds} />
          </NeedsSource>}
          {/* An answer, a stop, a message or a dismissal there brings the shell's counts up to date at once. */}
          {page === "Needs you" && <Needs activity={activity} openTask={openTask} openSession={openSession} />}
          {/* A conversation fills the page as a column, so its message box sits at the bottom however short it is. */}
          {page === "Agents" && (open
            ? <SatellitePage layout="conversation" width="reading">
              <AgentSession key={open.peer.fingerprint + open.agent.id} peer={open.peer} agent={open.agent} ended={open.ended}
                focus={target?.prompt} changed={activity.reload} details={details} setDetails={setDetails} openTask={openTask} />
            </SatellitePage>
            : <SatellitePage title="Agents" description={AGENTS} width="wide">
              {shown && <p role="status" className="text-sm text-muted-foreground">
                {target?.prompt ? "Looking for the agent that asked. It shows here while your laptop is reachable and its question still waits."
                  : `Looking for the session. It shows here once ${activity.peers.find(p => p.fingerprint === target?.fingerprint)?.name
                    ?? "its device"} reports it, in a few seconds.`}
              </p>}
              <AgentList activity={activity} open={openSession} />
            </SatellitePage>)}
          {/* An open chat keeps its frame, so the conversation is not drawn again; only the header leaves. */}
          {page === "Ask" && <SatellitePage title={asking.open ? undefined : "Ask"} description={ASK}
            layout={conversing ? "editor" : "conversation"} width={conversing ? "wide" : "reading"}>
            <Chat chat={asking.chat} open={asking.open} onOpen={chat => setAsking({ chat, open: true })}
              onKept={chat => setAsking(a => ({ ...a, chat }))} onChanged={chats.reload} go={go} whoAnswers={() => openSettings("answers")}
              talking={talking} onTalking={() => setTalking(false)}
              conversing={conversing} setConversing={setConversing}
              history={<ChatHistory list={chats.list} current={asking.chat} open={openChat} />} />
          </SatellitePage>}
          {page === "Search" && <Find openArtifact={openArtifactHere} kept={searchKept} keep={keepSearch} />}
          {page === "Shared" && <Shares />}
          {page === "Notes" && <SatellitePage title="Notes" description={NOTES} width="full" layout="editor">
            <div className="min-h-0 flex-1"><Notes key={opened?.at} open={opened?.kind === "note" ? opened.id : undefined} /></div>
          </SatellitePage>}
          {page === "More" && <SatellitePage title="More" description={MORE_TEXT} width="narrow">
            <MoreList go={go} counts={counts} />
          </SatellitePage>}
          {page === "Recordings" && <Recordings />}
          {page === "Reminders" && <Reminders />}
          {page === "Artifacts" && <Artifacts key={opened?.at} open={opened?.kind === "artifact" ? opened.id : undefined}
            version={opened?.version} from={opened?.kind === "artifact" && openedFrom ? { page: openedFrom, go: () => goBack(openedFrom) } : undefined} />}
          {page === "Tokens" && <Tokens />}
          {page === "Core memories" && <Core />}
          {page === "Skills and personas" && <Skills />}
        </ShellNotices.Provider>
      </div>
      {/* Inside an open chat, and while typing with the keyboard open, a phone gives the bar's room to the page. */}
      {tablet !== true && !immersive && !(typing && keyboard.open) && <BottomBar page={page} go={go} counts={counts} className="md:hidden" />}
    </div>
    {menu && wide !== true && <Drawer close={closeMenu} opener={menuButton}>{sidebar("flex w-[300px] shadow-2xl", closeMenu)}</Drawer>}
    {/* A started session opens in the session view, which looks for it until a Live report names it. */}
    <StartSheet target={starting} setTarget={setStarting} peers={activity.peers} preferred={data?.home_device}
      started={(peer, agent) => openSession({ fingerprint: peer.fingerprint, agent })} />
    <LinkMenu />
    {/* Toasts show just under the header (h-14, 56 px), over what is only read: the bottom holds the message and
        comment boxes and a phone's bottom bar, where a toast sat over Send, and the header holds Back and Menu
        (T-0t41h). A toast's action, such as Notes' Undo, is a touch target too. */}
    <Toaster position="top-center" offset={{ top: TOAST_TOP }} mobileOffset={{ top: TOAST_TOP }}
      toastOptions={{ actionButtonStyle: { minHeight: 44, minWidth: 44 } }} />
  </div>;
}
