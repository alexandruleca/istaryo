"use client";

// Layout A, "Dashboard": the desktop dashboard's areas as a grouped sidebar,
// then a list column and the open item: three panes on a landscape tablet.
// Portrait folds the sidebar to an icon rail; a phone has it as a drawer.
import {
  AlarmClock, Bot, ChevronDown, Disc3, Home, Inbox, Menu, MessageSquare, MoreHorizontal, NotebookPen, Plus, RefreshCw, Search,
  Settings, Shapes, Sparkles, SquareKanban, SquarePen, Tablet,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/logo-mark";
import { cn } from "@/lib/utils";
import { CHATS, DEVICES, NEEDS, NOTES, SESSIONS, STATE_TEXT } from "./_data";
import {
  AgentColumn, ChatColumn, ChatComposer, Count, deviceIcon, NewSessionButton, NoteEditorPane, NotesListPane, StateDot,
} from "./_parts";
import type { Screen } from "./page";

type Item = { name: string; icon: LucideIcon; screen?: Screen; count?: number; warn?: boolean };
const SECTIONS: { title?: string; items: Item[] }[] = [
  { items: [{ name: "Home", icon: Home, screen: "home" }] },
  { title: "Echo", items: [{ name: "Chat", icon: MessageSquare, screen: "chat" }, { name: "Recordings", icon: Disc3 }, { name: "Reminders", icon: AlarmClock, count: 1 }] },
  { title: "Forge", items: [{ name: "Agents", icon: Bot, screen: "agent", count: 3 }, { name: "Needs you", icon: Inbox, count: 2, warn: true }, { name: "Board", icon: SquareKanban }] },
  { title: "Imprint", items: [{ name: "Notes", icon: NotebookPen, screen: "notes" }, { name: "Search", icon: Search }, { name: "About you", icon: Sparkles }] },
  { title: "Artifacts", items: [{ name: "Artifacts", icon: Shapes }] },
];

function Sidebar({ screen, rail = false, className }: { screen: Screen; rail?: boolean; className?: string }) {
  if (rail) {
    return (
      <aside className={cn("flex w-[72px] shrink-0 flex-col items-center gap-1 border-r border-border bg-card py-3", className)}>
        <LogoMark className="mb-3 size-7" />
        {SECTIONS.flatMap((s, i) => [
          i > 0 ? <span key={`d${i}`} className="my-1 h-px w-8 bg-border" /> : null,
          ...s.items.map((item) => (
            <span key={item.name} className={cn("relative flex size-12 items-center justify-center rounded-xl text-muted-foreground", item.screen === screen && "bg-accent text-foreground")}>
              <item.icon className="size-5" />
              {item.count && <span className={cn("absolute top-2 right-2 size-2 rounded-full", item.warn ? "bg-warning" : "bg-foreground/60")} />}
            </span>
          )),
        ])}
        <span className="flex-1" />
        <span className="flex size-12 items-center justify-center rounded-xl text-muted-foreground"><Tablet className="size-5" /></span>
        <span className="flex size-12 items-center justify-center rounded-xl text-muted-foreground"><Settings className="size-5" /></span>
      </aside>
    );
  }
  return (
    <aside className={cn("flex w-64 shrink-0 flex-col border-r border-border bg-card", className)}>
      <div className="flex h-14 items-center gap-2 px-4">
        <LogoMark className="size-6" />
        <span className="text-[15px] font-bold tracking-tight">Istaryo</span>
        <span className="flex-1" />
        <Button variant="ghost" className="size-10" aria-label="Sync now"><RefreshCw className="size-4" /></Button>
      </div>
      <div className="px-3 pb-2">
        <div className="flex h-11 items-center gap-2 rounded-lg border border-input bg-background px-3 text-sm text-muted-foreground"><Search className="size-4" />Search your memory</div>
      </div>
      <nav className="min-h-0 flex-1 space-y-3 overflow-hidden px-2 py-1">
        {SECTIONS.map((section, i) => (
          <div key={i} className="space-y-0.5">
            {section.title && <h3 className="px-3 pb-1 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{section.title}</h3>}
            {section.items.map((item) => (
              <span key={item.name} className={cn("flex h-11 items-center gap-3 rounded-lg px-3 text-sm text-muted-foreground", item.screen === screen && "bg-accent font-medium text-foreground")}>
                <item.icon className="size-4.5" />{item.name}
                {item.count && <span className="ml-auto"><Count n={item.count} tone={item.warn ? "warning" : "secondary"} /></span>}
              </span>
            ))}
          </div>
        ))}
      </nav>
      <div className="space-y-0.5 border-t border-border p-2">
        <span className="flex h-12 items-center gap-3 rounded-lg px-3 text-sm">
          <Tablet className="size-4.5 text-muted-foreground" />
          <span className="min-w-0 flex-1"><span className="block leading-tight"><span className="md:hidden">This phone</span><span className="max-md:hidden">This tablet</span></span><span className="block text-xs text-muted-foreground">3 paired · synced 1 min ago</span></span>
        </span>
        <span className="flex h-11 items-center gap-3 rounded-lg px-3 text-sm text-muted-foreground"><Settings className="size-4.5" />Settings</span>
      </div>
    </aside>
  );
}

function PhoneBar({ title, action }: { title: string; action?: React.ReactNode }) {
  return (
    <header className="flex h-14 shrink-0 items-center gap-1 border-b border-border bg-card px-1 md:hidden">
      <Button variant="ghost" className="size-12" aria-label="Menu"><Menu className="size-5" /></Button>
      <h1 className="min-w-0 flex-1 truncate text-base font-semibold">{title}</h1>
      {action}
    </header>
  );
}

function ListHeader({ title, action }: { title: string; action: React.ReactNode }) {
  return (
    <div className="flex h-14 items-center justify-between gap-2 px-4">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>{action}
    </div>
  );
}

function ChatList() {
  const groups = [...new Set(CHATS.map((c) => c.group))];
  return (
    <div className="flex h-full flex-col">
      <ListHeader title="Chats" action={<Button className="h-10 px-3"><SquarePen />New chat</Button>} />
      <nav className="min-h-0 flex-1 space-y-4 overflow-hidden px-2">
        {groups.map((g) => (
          <section key={g} className="space-y-0.5">
            <h3 className="px-3 pb-1 text-xs font-medium text-muted-foreground">{g}</h3>
            {CHATS.filter((c) => c.group === g).map((c) => (
              <span key={c.id} className={cn("flex h-11 items-center truncate rounded-lg px-3 text-sm", c.id === "c1" ? "bg-accent font-medium" : "text-foreground/90")}>{c.title}</span>
            ))}
          </section>
        ))}
      </nav>
    </div>
  );
}

function SessionList() {
  return (
    <div className="flex h-full flex-col">
      <ListHeader title="Sessions" action={<Button className="h-10 px-3"><Plus />New</Button>} />
      <div className="px-3 pb-3">
        <div className="flex h-10 gap-1 rounded-lg bg-muted p-1 text-sm">
          <span className="flex flex-1 items-center justify-center rounded-md bg-card font-medium shadow-xs">Running</span>
          <span className="flex flex-1 items-center justify-center text-muted-foreground">History</span>
        </div>
      </div>
      <nav className="min-h-0 flex-1 space-y-4 overflow-hidden px-2">
        {DEVICES.map((d) => {
          const Icon = deviceIcon(d.name);
          return (
            <section key={d.id} className="space-y-0.5">
              <h3 className="flex items-center gap-2 px-3 pb-1 text-xs font-medium text-muted-foreground">
                <Icon className="size-3.5" />{d.name}<span className="size-1.5 rounded-full bg-success" />
                {d.starts && <span className="ml-auto flex items-center gap-0.5 text-foreground"><Plus className="size-3.5" />New</span>}
              </h3>
              {SESSIONS.filter((s) => s.device === d.name).map((s) => (
                <div key={s.id} className={cn("rounded-lg px-3 py-2.5", s.id === "s1" && "bg-accent")}>
                  <div className="flex items-center gap-2"><StateDot state={s.state} /><span className="truncate text-sm">{s.title}</span></div>
                  <div className="mt-0.5 pl-4 text-xs text-muted-foreground">{s.client} · {s.project} · {s.state === "waiting" ? <span className="text-warning">{STATE_TEXT[s.state]}</span> : `${STATE_TEXT[s.state]} ${s.ago}`}</div>
                </div>
              ))}
            </section>
          );
        })}
      </nav>
    </div>
  );
}

function Card({ title, action, children, className }: { title: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-xl border border-border bg-card p-4", className)}>
      <div className="mb-3 flex items-center justify-between gap-2"><h2 className="flex items-center gap-2 text-sm font-semibold">{title}</h2>{action}</div>
      {children}
    </section>
  );
}

function HomePane() {
  return (
    <div className="min-h-0 flex-1 overflow-hidden">
      <div className="mx-auto max-w-5xl space-y-5 p-5 lg:p-8">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Good afternoon</h1>
          <p className="text-sm text-muted-foreground">Two sessions need you · 3 running on 3 devices</p>
        </div>
        <ChatComposer kind="dashboard" placeholder="Ask Istaryo anything…" streaming={false} />
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title={<><Inbox className="size-4" />Needs you <Count n={2} tone="warning" /></>}>
            <div className="space-y-2">
              {NEEDS.map((n) => (
                <div key={n.id} className="rounded-lg border border-border p-3">
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">{n.client} · {n.project} · {n.device}<span className="ml-auto">{n.ago}</span></div>
                  <p className="mt-1 text-sm font-medium">{n.kind === "permission" ? <>Run <code className="rounded bg-muted px-1 font-mono text-[12.5px]">{n.detail}</code></> : n.title}</p>
                  <div className="mt-2 flex justify-end gap-2">
                    {n.kind === "permission" ? <><Button variant="ghost" className="h-10 px-3">Deny</Button><Button className="h-10 px-4">Allow</Button></> : <Button variant="outline" className="h-10 px-4">Answer</Button>}
                  </div>
                </div>
              ))}
            </div>
          </Card>
          <Card title={<><Bot className="size-4" />Running on your devices</>} action={<NewSessionButton short className="h-9" />}>
            <div className="divide-y divide-border">
              {SESSIONS.slice(0, 4).map((s) => {
                const Icon = deviceIcon(s.device);
                return (
                  <div key={s.id} className="flex items-center gap-3 py-2.5">
                    <StateDot state={s.state} />
                    <div className="min-w-0 flex-1"><p className="truncate text-sm">{s.title}</p><p className="flex items-center gap-1 text-xs text-muted-foreground"><Icon className="size-3" />{s.device} · {s.client}</p></div>
                    <span className={cn("text-xs", s.state === "waiting" ? "text-warning" : "text-muted-foreground")}>{STATE_TEXT[s.state]}</span>
                  </div>
                );
              })}
            </div>
          </Card>
          <Card title={<><NotebookPen className="size-4" />Recent notes</>} action={<Button variant="ghost" className="h-9 px-2"><SquarePen />New</Button>}>
            <div className="space-y-1">
              {NOTES.slice(0, 3).map((n) => <div key={n.id} className="flex items-baseline gap-3 py-1.5"><span className="min-w-0 flex-1 truncate text-sm">{n.title}</span><span className="text-xs text-muted-foreground">{n.time}</span></div>)}
            </div>
          </Card>
          <Card title={<><SquareKanban className="size-4" />Board</>}>
            <div className="grid grid-cols-3 gap-2 text-center">
              {[["In progress", 3], ["Review", 2], ["Ready", 5]].map(([k, v]) => <div key={k} className="rounded-lg bg-muted py-3"><div className="text-xl font-semibold tabular-nums">{v}</div><div className="text-xs text-muted-foreground">{k}</div></div>)}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function PaneHeader({ title, sub, actions }: { title: string; sub?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="hidden h-14 shrink-0 items-center gap-3 border-b border-border px-4 md:flex">
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-sm font-semibold">{title}</h1>
        {sub && <p className="truncate text-xs text-muted-foreground">{sub}</p>}
      </div>
      {actions}
    </header>
  );
}

export function LayoutA({ screen, drawer }: { screen: Screen; drawer: boolean }) {
  return (
    <div className="relative flex h-full bg-background">
      <Sidebar screen={screen} className="hidden lg:flex" />
      <Sidebar screen={screen} rail className="hidden md:flex lg:hidden" />
      {screen === "home" && (
        <main className="flex min-w-0 flex-1 flex-col">
          <PhoneBar title="Istaryo" action={<Button variant="ghost" className="size-12" aria-label="Sync"><RefreshCw className="size-5" /></Button>} />
          <HomePane />
        </main>
      )}
      {screen === "chat" && (
        <>
          <div className="hidden w-72 shrink-0 border-r border-border bg-card/50 md:block md:w-64 lg:w-72"><ChatList /></div>
          <main className="flex min-w-0 flex-1 flex-col">
            <PhoneBar title="Retry backoff for the upload queue" action={<Button variant="ghost" className="size-12" aria-label="New chat"><SquarePen className="size-5" /></Button>} />
            <PaneHeader title="Retry backoff for the upload queue" sub="Answers from Workstation, with your memory"
              actions={<><Button variant="ghost" className="h-10 px-3 text-muted-foreground">Workstation<ChevronDown /></Button><Button variant="ghost" className="size-10"><MoreHorizontal /></Button></>} />
            <ChatColumn composer="dashboard" footnote={false} />
          </main>
        </>
      )}
      {screen === "agent" && (
        <>
          <div className="hidden w-80 shrink-0 border-r border-border bg-card/50 md:block md:w-64 lg:w-80"><SessionList /></div>
          <main className="flex min-w-0 flex-1 flex-col">
            <PhoneBar title="Add rate limiting" />
            <PaneHeader title="Add rate limiting to the upload endpoint"
              sub={<span className="flex items-center gap-1.5"><StateDot state="waiting" />Needs you · Claude Code · harbor-api · Workstation</span>}
              actions={<><NewSessionButton className="h-10" /><Button variant="ghost" className="size-10"><MoreHorizontal /></Button></>} />
            <AgentColumn composer="dashboard" />
          </main>
        </>
      )}
      {screen === "notes" && (
        <>
          <div className="hidden w-80 shrink-0 border-r border-border md:block md:w-64 lg:w-80"><NotesListPane /></div>
          <main className="flex min-w-0 flex-1 flex-col"><PhoneBar title="Notes" /><NoteEditorPane /></main>
        </>
      )}
      {drawer && (
        <div className="absolute inset-0 z-20 flex lg:hidden">
          <Sidebar screen={screen} className="flex w-[300px] shadow-2xl" />
          <div className="flex-1 bg-black/40" />
        </div>
      )}
    </div>
  );
}
