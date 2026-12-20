"use client";

// Layout C, "Android rail": Material 3's navigation rail with a New button
// on top, list and detail beside it, and a supporting pane on the right that
// keeps Needs you (or the open session's details) in view. A phone gets the
// bottom navigation bar and a floating New button instead of the rail.
import {
  ArrowLeft, Bot, ChevronRight, CircleDot, Ellipsis, FolderGit2, GitBranch, Home, Inbox, Menu, MessageSquare, NotebookPen,
  Plus, Search, ShieldCheck, SquareKanban, SquarePen, Square, Tablet,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/logo-mark";
import { cn } from "@/lib/utils";
import { CHATS, DEVICES, NEEDS, NOTES, SESSIONS, STATE_TEXT } from "./_data";
import {
  AgentConversation, ChatColumn, ChatComposer, Count, deviceIcon, NoteEditorPane, NotesListPane, PermissionCard, StateDot,
} from "./_parts";
import type { Screen } from "./page";

type Dest = { name: string; icon: LucideIcon; screen?: Screen; badge?: number };
const DESTS: Dest[] = [
  { name: "Home", icon: Home, screen: "home" },
  { name: "Ask", icon: MessageSquare, screen: "chat" },
  { name: "Agents", icon: Bot, screen: "agent", badge: 2 },
  { name: "Board", icon: SquareKanban },
  { name: "Notes", icon: NotebookPen, screen: "notes" },
  { name: "More", icon: Ellipsis },
];

function Rail({ screen, className }: { screen: Screen; className?: string }) {
  return (
    <aside className={cn("flex w-[88px] shrink-0 flex-col items-center gap-3 border-r border-border bg-card py-4", className)}>
      <Button variant="ghost" className="size-12 rounded-full" aria-label="Menu"><Menu className="size-5" /></Button>
      <span className="mb-3 flex size-14 items-center justify-center rounded-2xl bg-foreground text-background shadow-md"><SquarePen className="size-6" /></span>
      {DESTS.map((d) => {
        const active = d.screen === screen;
        return (
          <span key={d.name} className="flex flex-col items-center gap-1">
            <span className={cn("relative flex h-8 w-14 items-center justify-center rounded-full", active && "bg-accent ring-1 ring-border")}>
              <d.icon className={cn("size-5", active ? "text-foreground" : "text-muted-foreground")} />
              {d.badge && <span className="absolute -top-1 right-2 flex h-4 min-w-4 items-center justify-center rounded-full bg-warning px-1 text-[10px] font-semibold text-white">{d.badge}</span>}
            </span>
            <span className={cn("text-xs", active ? "font-semibold" : "text-muted-foreground")}>{d.name}</span>
          </span>
        );
      })}
      <span className="flex-1" />
      <span className="flex flex-col items-center gap-1 text-xs text-muted-foreground"><span className="relative flex size-10 items-center justify-center rounded-full bg-muted"><Tablet className="size-5 text-foreground" /><span className="absolute right-0 bottom-0 size-2.5 rounded-full border-2 border-card bg-success" /></span>Devices</span>
    </aside>
  );
}

function BottomBar({ screen }: { screen: Screen }) {
  const shown = DESTS.filter((d) => d.name !== "Board");
  return (
    <nav className="grid h-20 shrink-0 grid-cols-5 border-t border-border bg-card md:hidden">
      {shown.map((d) => {
        const active = d.screen === screen;
        return (
          <span key={d.name} className="flex flex-col items-center justify-center gap-1">
            <span className={cn("relative flex h-8 w-16 items-center justify-center rounded-full", active && "bg-accent ring-1 ring-border")}>
              <d.icon className={cn("size-5", active ? "text-foreground" : "text-muted-foreground")} />
              {d.badge && <span className="absolute -top-1 right-3 flex h-4 min-w-4 items-center justify-center rounded-full bg-warning px-1 text-[10px] font-semibold text-white">{d.badge}</span>}
            </span>
            <span className={cn("text-xs", active ? "font-semibold" : "text-muted-foreground")}>{d.name}</span>
          </span>
        );
      })}
    </nav>
  );
}

function AppBar({ title, back, actions }: { title: string; back?: boolean; actions?: React.ReactNode }) {
  return (
    <header className="flex h-16 shrink-0 items-center gap-1 px-2 md:px-4">
      {back ? <Button variant="ghost" className="size-12 rounded-full lg:hidden" aria-label="Back"><ArrowLeft className="size-5" /></Button>
        : <span className="flex size-12 items-center justify-center md:hidden"><LogoMark className="size-6" /></span>}
      <h1 className="min-w-0 flex-1 truncate text-[22px] font-normal tracking-tight">{title}</h1>
      {actions}
    </header>
  );
}

function SearchBar({ text }: { text: string }) {
  return <div className="flex h-14 items-center gap-3 rounded-full bg-muted px-5 text-[15px] text-muted-foreground"><Search className="size-5 text-foreground" />{text}</div>;
}

function NeedsPane({ className }: { className?: string }) {
  return (
    <aside className={cn("w-[360px] shrink-0 space-y-3 overflow-hidden border-l border-border bg-card/60 p-4", className)}>
      <h2 className="flex items-center gap-2 px-1 pt-1 text-base font-medium"><Inbox className="size-5" />Needs you <Count n={2} tone="warning" /></h2>
      <PermissionCard compact className="bg-card" />
      <section className="rounded-2xl border border-border bg-card p-4">
        <p className="text-xs text-muted-foreground">Codex on MacBook · lumen-web · 4 min</p>
        <p className="mt-1 text-sm font-medium">{NEEDS[1].title}</p>
        <p className="mt-1 text-sm text-muted-foreground">{NEEDS[1].detail}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="outline" className="h-11 rounded-full px-4">Keep both for 2.3</Button>
          <Button variant="outline" className="h-11 rounded-full px-4">Switch the test</Button>
        </div>
      </section>
      <h2 className="px-1 pt-3 text-sm font-medium text-muted-foreground">Today</h2>
      <div className="rounded-2xl border border-border bg-card p-4 text-sm">
        <p className="font-medium">Call the accountant</p><p className="text-xs text-muted-foreground">Reminder · 16:00</p>
      </div>
      <div className="rounded-2xl border border-border bg-card p-4 text-sm">
        <p className="font-medium">Design review recording</p><p className="text-xs text-muted-foreground">42 min · transcribed · 3 action items</p>
      </div>
    </aside>
  );
}

function HomeMain() {
  return (
    <div className="min-h-0 flex-1 overflow-hidden">
      <div className="space-y-6 px-4 pb-6 md:px-6">
        <SearchBar text="Ask Istaryo or search your memory" />
        <section className="space-y-3 lg:hidden">
          <h2 className="flex items-center gap-2 text-base font-medium"><Inbox className="size-5" />Needs you <Count n={2} tone="warning" /></h2>
          <div className="grid gap-3 md:grid-cols-2">
            <PermissionCard compact className="bg-card" />
            <section className="rounded-2xl border border-border bg-card p-4">
              <p className="text-xs text-muted-foreground">Codex on MacBook · lumen-web · 4 min</p>
              <p className="mt-1 text-sm font-medium">{NEEDS[1].title}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button variant="outline" className="h-11 rounded-full px-4">Keep both for 2.3</Button>
                <Button variant="outline" className="h-11 rounded-full px-4">Switch the test</Button>
              </div>
            </section>
          </div>
        </section>
        <section>
          <h2 className="mb-3 text-base font-medium">Your devices</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            {DEVICES.map((d) => {
              const Icon = deviceIcon(d.name);
              const running = SESSIONS.filter((s) => s.device === d.name && s.state !== "done");
              return (
                <div key={d.id} className="rounded-3xl bg-muted/70 p-4">
                  <div className="flex items-center gap-2"><Icon className="size-5" /><span className="font-medium">{d.name}</span><span className="ml-auto size-2 rounded-full bg-success" /></div>
                  <p className="mt-1 text-xs text-muted-foreground">{running.length ? `${running.length} running` : "Nothing running"}{d.home ? " · answers chat" : ""}</p>
                  <div className="mt-3 space-y-1.5">
                    {running.map((s) => <p key={s.id} className="flex items-center gap-2 truncate text-sm"><StateDot state={s.state} /><span className="truncate">{s.title}</span></p>)}
                  </div>
                  <Button variant="outline" className="mt-3 h-11 w-full rounded-full bg-card" disabled={!d.starts}><Plus />{d.starts ? "New session" : "Starts not allowed"}</Button>
                </div>
              );
            })}
          </div>
        </section>
        <section>
          <h2 className="mb-3 text-base font-medium">Pick up where you left off</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {[CHATS[0], CHATS[1]].map((c) => <div key={c.id} className="flex items-center gap-3 rounded-2xl border border-border bg-card p-4"><MessageSquare className="size-5 text-muted-foreground" /><span className="min-w-0 flex-1 truncate text-sm">{c.title}</span><ChevronRight className="size-4 text-muted-foreground" /></div>)}
            {[NOTES[0], NOTES[1]].map((n) => <div key={n.id} className="flex items-center gap-3 rounded-2xl border border-border bg-card p-4"><NotebookPen className="size-5 text-muted-foreground" /><span className="min-w-0 flex-1 truncate text-sm">{n.title}</span><ChevronRight className="size-4 text-muted-foreground" /></div>)}
          </div>
        </section>
      </div>
    </div>
  );
}

function ChatListPane() {
  return (
    <div className="flex h-full flex-col">
      <div className="px-4 pt-4 pb-3"><SearchBar text="Search chats" /></div>
      <nav className="min-h-0 flex-1 overflow-hidden px-2">
        {CHATS.slice(0, 8).map((c) => (
          <div key={c.id} className={cn("flex h-16 items-center gap-3 rounded-full px-4", c.id === "c1" && "bg-accent")}>
            <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-muted"><MessageSquare className="size-4.5" /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{c.title}</span><span className="block text-xs text-muted-foreground">{c.group}</span></span>
          </div>
        ))}
      </nav>
      <div className="flex justify-end p-4"><span className="flex h-14 items-center gap-3 rounded-2xl bg-foreground px-5 text-sm font-medium text-background shadow-md"><SquarePen className="size-5" />New chat</span></div>
    </div>
  );
}

function SessionListPane() {
  return (
    <div className="flex h-full flex-col">
      <div className="flex gap-2 overflow-hidden px-4 pt-4 pb-3">
        {["All devices", "Workstation", "MacBook", "build-box"].map((f, i) => <span key={f} className={cn("flex h-9 shrink-0 items-center rounded-lg border px-3 text-sm", i === 0 ? "border-transparent bg-accent font-medium" : "border-border text-muted-foreground")}>{f}</span>)}
      </div>
      <nav className="min-h-0 flex-1 space-y-2 overflow-hidden px-3">
        {SESSIONS.map((s) => {
          const Icon = deviceIcon(s.device);
          return (
            <div key={s.id} className={cn("rounded-2xl border p-3.5", s.id === "s1" ? "border-foreground/20 bg-accent" : "border-border bg-card")}>
              <div className="flex items-center gap-2 text-xs text-muted-foreground"><Icon className="size-3.5" />{s.device}<span className="ml-auto">{s.ago}</span></div>
              <p className="mt-1 truncate text-sm font-medium">{s.title}</p>
              <p className="mt-1 flex items-center gap-1.5 text-xs"><StateDot state={s.state} /><span className={s.state === "waiting" ? "text-warning" : "text-muted-foreground"}>{STATE_TEXT[s.state]}</span><span className="text-muted-foreground">· {s.client} · {s.project}</span></p>
            </div>
          );
        })}
      </nav>
      <div className="flex justify-end p-4"><span className="flex h-14 items-center gap-3 rounded-2xl bg-foreground px-5 text-sm font-medium text-background shadow-md"><Plus className="size-5" />New session</span></div>
    </div>
  );
}

function SessionPane() {
  const facts: [LucideIcon, string, string][] = [
    [Tablet, "Device", "Workstation · online"], [FolderGit2, "Project", "harbor-api"], [GitBranch, "Branch", "task/rate-limit-uploads"],
    [ShieldCheck, "Mode", "Asks before edits and commands"], [CircleDot, "Started", "14:02 from this tablet"],
  ];
  return (
    <aside className="w-[320px] shrink-0 space-y-4 overflow-hidden border-l border-border bg-card/60 p-4">
      <h2 className="px-1 pt-1 text-base font-medium">Session</h2>
      <dl className="space-y-3 rounded-2xl border border-border bg-card p-4">
        {facts.map(([Icon, k, v]) => <div key={k} className="flex items-start gap-3"><Icon className="mt-0.5 size-4 text-muted-foreground" /><div><dt className="text-xs text-muted-foreground">{k}</dt><dd className="text-sm">{v}</dd></div></div>)}
      </dl>
      <div className="rounded-2xl border border-border bg-card p-4">
        <p className="mb-2 text-xs text-muted-foreground">Files changed</p>
        {[["src/middleware/rate-limit.ts", "+48"], ["src/routes/uploads.ts", "+3 −1"], ["test/uploads.test.ts", "+36"]].map(([f, d]) => <p key={f} className="flex justify-between gap-2 py-1 font-mono text-xs"><span className="truncate">{f}</span><span className="text-success">{d}</span></p>)}
      </div>
      <Button variant="outline" className="h-12 w-full rounded-full"><Plus />New session on Workstation</Button>
      <Button variant="outline" className="h-12 w-full rounded-full text-destructive"><Square className="size-3.5 fill-current" />Stop this session</Button>
    </aside>
  );
}

export function LayoutC({ screen }: { screen: Screen; drawer: boolean }) {
  return (
    <div className="relative flex h-full bg-background">
      <Rail screen={screen} className="hidden md:flex" />
      {screen === "home" && (
        <>
          <main className="flex min-w-0 flex-1 flex-col">
            <AppBar title="Good afternoon" actions={<span className="flex size-12 items-center justify-center md:hidden"><Tablet className="size-5" /></span>} />
            <HomeMain />
            <BottomBar screen={screen} />
          </main>
          <NeedsPane className="hidden lg:block" />
        </>
      )}
      {screen === "chat" && (
        <>
          <div className="hidden w-[340px] shrink-0 border-r border-border lg:block"><ChatListPane /></div>
          <main className="flex min-w-0 flex-1 flex-col">
            <AppBar back title="Retry backoff for the upload queue" actions={<span className="hidden items-center gap-1.5 rounded-full bg-muted px-3 py-1.5 text-xs sm:flex"><Inbox className="size-3.5 text-warning" />2 need you</span>} />
            <ChatColumn composer="material" footnote={false} />
            <BottomBar screen={screen} />
          </main>
        </>
      )}
      {screen === "agent" && (
        <>
          <div className="hidden w-[320px] shrink-0 border-r border-border lg:block"><SessionListPane /></div>
          <main className="flex min-w-0 flex-1 flex-col">
            <AppBar back title="Add rate limiting to the upload endpoint" />
            <div className="min-h-0 flex-1 overflow-hidden">
              <AgentConversation />
              <div className="mx-auto w-full max-w-3xl px-4"><PermissionCard /></div>
            </div>
            <div className="mx-auto w-full max-w-3xl px-4 pt-3 pb-4"><ChatComposer kind="material" placeholder="Message Claude Code" streaming /></div>
          </main>
          <SessionPane />
        </>
      )}
      {screen === "notes" && (
        <>
          <div className="hidden w-80 shrink-0 border-r border-border lg:block"><NotesListPane /></div>
          <main className="flex min-w-0 flex-1 flex-col"><NoteEditorPane /></main>
        </>
      )}
    </div>
  );
}
