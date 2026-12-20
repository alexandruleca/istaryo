"use client";

// Layout B, "ChatGPT": one sidebar as in ChatGPT, with New chat and New
// session on top, the other pages as a short list, then everything recent
// (chats and agent sessions on every paired device) in one history. The page
// beside it is a single centred column. Below a landscape tablet the sidebar
// slides over the page from a menu button.
import {
  AlarmClock, Bot, ChevronDown, Disc3, Inbox, Menu, MoreHorizontal, NotebookPen, PanelLeft, Search, Settings, Shapes,
  Share, SquareKanban, SquarePen, SquareTerminal, Tablet,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/logo-mark";
import { cn } from "@/lib/utils";
import { CHATS, NEEDS, SESSIONS } from "./_data";
import {
  AgentColumn, ChatColumn, ChatComposer, Count, deviceIcon, NewSessionButton, NoteEditorPane, NotesListPane, StateDot,
} from "./_parts";
import type { Screen } from "./page";

type Item = { name: string; icon: LucideIcon; screen?: Screen; count?: number; warn?: boolean };
const PAGES: Item[] = [
  { name: "Agents", icon: Bot, screen: "agent", count: 3 },
  { name: "Needs you", icon: Inbox, count: 2, warn: true },
  { name: "Board", icon: SquareKanban },
  { name: "Notes", icon: NotebookPen, screen: "notes" },
  { name: "Recordings", icon: Disc3 },
  { name: "Reminders", icon: AlarmClock },
  { name: "Artifacts", icon: Shapes },
];

function Row({ icon: Icon, children, active, className }: { icon?: LucideIcon; children: React.ReactNode; active?: boolean; className?: string }) {
  return (
    <span className={cn("flex h-10 items-center gap-2.5 rounded-lg px-2.5 text-sm", active && "bg-black/[0.06] font-medium dark:bg-white/10", className)}>
      {Icon && <Icon className="size-4.5 shrink-0" />}{children}
    </span>
  );
}

function Sidebar({ screen, className }: { screen: Screen; className?: string }) {
  const groups = ["Today", "Yesterday", "Previous 7 days"];
  return (
    <aside className={cn("flex w-[280px] shrink-0 flex-col bg-[oklch(0.975_0_0)] dark:bg-[oklch(0.17_0_0)]", className)}>
      <div className="flex h-14 items-center gap-2 px-3">
        <span className="flex size-10 items-center justify-center"><LogoMark className="size-6" /></span>
        <span className="flex-1" />
        <Button variant="ghost" className="size-10" aria-label="Close sidebar"><PanelLeft className="size-5" /></Button>
      </div>
      <div className="space-y-0.5 px-2">
        <Row icon={SquarePen}>New chat</Row>
        <Row icon={SquareTerminal}>New session on a device</Row>
        <Row icon={Search}>Search</Row>
      </div>
      <div className="mt-3 space-y-0.5 px-2">
        {PAGES.map((p) => (
          <Row key={p.name} icon={p.icon} active={p.screen === screen && screen !== "chat"}>
            {p.name}{p.count && <span className="ml-auto"><Count n={p.count} tone={p.warn ? "warning" : "secondary"} /></span>}
          </Row>
        ))}
      </div>
      <div className="mt-4 min-h-0 flex-1 space-y-4 overflow-hidden px-2">
        <section>
          <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">Running</h3>
          {SESSIONS.filter((s) => s.state !== "done").map((s) => {
            const Icon = deviceIcon(s.device);
            return (
              <Row key={s.id} active={screen === "agent" && s.id === "s1"}>
                <StateDot state={s.state} />
                <span className="min-w-0 flex-1 truncate">{s.title}</span>
                <Icon className="size-3.5 shrink-0 text-muted-foreground" aria-label={s.device} />
              </Row>
            );
          })}
        </section>
        {groups.map((g) => (
          <section key={g}>
            <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">{g}</h3>
            {CHATS.filter((c) => c.group === g).map((c) => (
              <Row key={c.id} active={screen === "chat" && c.id === "c1"}><span className="truncate">{c.title}</span></Row>
            ))}
          </section>
        ))}
      </div>
      <div className="border-t border-border/70 p-2">
        <span className="flex h-14 items-center gap-3 rounded-lg px-2.5">
          <span className="flex size-9 items-center justify-center rounded-full bg-foreground text-background"><Tablet className="size-4.5" /></span>
          <span className="min-w-0 flex-1 text-sm"><span className="block leading-tight font-medium"><span className="md:hidden">This phone</span><span className="max-md:hidden">This tablet</span></span><span className="block text-xs text-muted-foreground">Synced 1 min ago</span></span>
          <Settings className="size-4.5 text-muted-foreground" />
        </span>
      </div>
    </aside>
  );
}

/** ChatGPT's top bar: the menu button below landscape, where answers come from as a picker, actions on the right. */
function TopBar({ picker = "Workstation", title, actions }: { picker?: string; title?: string; actions?: React.ReactNode }) {
  return (
    <header className="flex h-14 shrink-0 items-center gap-1 px-2">
      <Button variant="ghost" className="size-11 lg:hidden" aria-label="Open sidebar"><Menu className="size-5" /></Button>
      {title ? (
        <div className="min-w-0 flex-1 px-1"><h1 className="truncate text-[15px] font-medium">{title}</h1></div>
      ) : (
        <Button variant="ghost" className="h-11 gap-1 px-3 text-[17px] font-medium">Istaryo <span className="font-normal text-muted-foreground">· {picker}</span><ChevronDown className="size-4 text-muted-foreground" /></Button>
      )}
      {!title && <span className="flex-1" />}
      {actions}
    </header>
  );
}

function Home() {
  return (
    <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-6 px-4 pb-20">
      <h1 className="text-center text-[28px] font-semibold tracking-tight">What&apos;s on your mind today?</h1>
      <ChatComposer kind="pill" placeholder="Ask anything" streaming={false} className="max-w-3xl" />
      <div className="flex max-w-3xl flex-wrap justify-center gap-2">
        {["Catch me up on today", "Start a session on Workstation", "New note", "What did I decide about…"].map((s) => (
          <Button key={s} variant="outline" className="h-10 rounded-full px-4 font-normal">{s}</Button>
        ))}
      </div>
      <div className="grid w-full max-w-3xl gap-3 md:grid-cols-2">
        {NEEDS.map((n) => (
          <div key={n.id} className="rounded-2xl border border-border bg-card p-4">
            <p className="flex items-center gap-2 text-xs text-muted-foreground"><StateDot state="waiting" />{n.client} on {n.device} · {n.project}</p>
            <p className="mt-1.5 text-sm font-medium">{n.kind === "permission" ? <>Run <code className="rounded bg-muted px-1 font-mono text-[12.5px]">{n.detail}</code>?</> : n.title}</p>
            <div className="mt-3 flex justify-end gap-2">
              {n.kind === "permission" ? <><Button variant="ghost" className="h-10 rounded-full px-4">Deny</Button><Button className="h-10 rounded-full px-5">Allow</Button></>
                : <><Button variant="outline" className="h-10 rounded-full px-4">Keep both</Button><Button variant="outline" className="h-10 rounded-full px-4">Switch</Button></>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function LayoutB({ screen, drawer }: { screen: Screen; drawer: boolean }) {
  const newChat = <Button variant="ghost" className="size-11 lg:hidden" aria-label="New chat"><SquarePen className="size-5" /></Button>;
  return (
    <div className="relative flex h-full bg-background">
      <Sidebar screen={screen} className="hidden lg:flex" />
      <main className="flex min-w-0 flex-1 flex-col">
        {screen === "home" && <><TopBar actions={newChat} /><Home /></>}
        {screen === "chat" && (
          <>
            <TopBar actions={<><Button variant="ghost" className="hidden h-11 gap-2 rounded-full px-4 md:flex"><Share className="size-4" />Share</Button><Button variant="ghost" className="size-11"><MoreHorizontal className="size-5" /></Button>{newChat}</>} />
            <ChatColumn composer="pill" />
          </>
        )}
        {screen === "agent" && (
          <>
            <TopBar title="Add rate limiting to the upload endpoint"
              actions={<><span className="hidden items-center gap-1.5 rounded-full bg-muted px-3 py-1.5 text-xs md:flex"><StateDot state="waiting" />Claude Code · harbor-api · Workstation</span><NewSessionButton className="ml-1 hidden h-11 md:flex" /><Button variant="ghost" className="size-11"><MoreHorizontal className="size-5" /></Button></>} />
            <AgentColumn composer="pill" />
          </>
        )}
        {screen === "notes" && (
          <>
            <TopBar title="Notes" actions={<Button className="h-10 rounded-full px-4"><SquarePen />New note</Button>} />
            <div className="flex min-h-0 flex-1 border-t border-border">
              <div className="flex w-80 shrink-0 flex-col border-r border-border"><div className="p-3"><div className="flex h-11 items-center gap-2 rounded-full bg-muted px-4 text-sm text-muted-foreground"><Search className="size-4" />Find a note</div></div><NotesListPane header={false} className="min-h-0 flex-1" /></div>
              <NoteEditorPane />
            </div>
          </>
        )}
      </main>
      {drawer && (
        <div className="absolute inset-0 z-20 flex lg:hidden">
          <Sidebar screen={screen} className="flex w-[300px] shadow-2xl" />
          <div className="flex-1 bg-black/40" />
        </div>
      )}
    </div>
  );
}
