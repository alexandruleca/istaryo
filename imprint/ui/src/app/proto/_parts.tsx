"use client";

// Pieces the three tablet prototypes share (T-f64vm). The chat column is the
// dashboard's own Conversation and Composer; the agent session, its
// permission card and Notes are faithful copies of Live's and the Notes
// page's markup on invented data.
import {
  AlignLeft, ArrowUp, Bot, Check, CheckCheck, ChevronDown, FilePen, FileText, FolderClosed, History, Laptop, Mic, Monitor,
  MoreHorizontal, Plus, Search, Server, ShieldQuestion, Square, SquarePen, SquareTerminal, Tablet, Trash2, WandSparkles, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Markdown } from "@/components/markdown";
import { cn } from "@/lib/utils";
import { Composer } from "../chat/_components/composer";
import { Conversation } from "../chat/_components/conversation";
import { AGENT_ROWS, CHAT_TURNS, DEVICES, NOTE_BODY, NOTES, type Device, type SessionState } from "./_data";

export const DEVICE_ICON: Record<Device["kind"], LucideIcon> = { windows: Monitor, macos: Laptop, linux: Server, android: Tablet };
export const deviceIcon = (name: string) => DEVICE_ICON[DEVICES.find((d) => d.name === name)?.kind ?? "android"];

export function StateDot({ state, className }: { state: SessionState; className?: string }) {
  return (
    <span aria-hidden className={cn("relative inline-flex size-2 shrink-0 rounded-full", {
      waiting: "bg-warning", working: "bg-success", idle: "bg-muted-foreground/50", done: "bg-muted-foreground/25",
    }[state], className)}>
      {state === "working" && <span className="absolute inset-0 animate-ping rounded-full bg-success/60" />}
    </span>
  );
}

export type ComposerKind = "dashboard" | "pill" | "material";

/** ChatGPT's composer: a tall pill, + on the left, the microphone and a round send or stop on the right. */
function PillComposer({ placeholder, streaming, className }: { placeholder: string; streaming: boolean; className?: string }) {
  return (
    <div className={cn("w-full rounded-[28px] border border-input bg-card px-2.5 py-2 shadow-sm", className)}>
      <div className="px-2.5 pt-1.5 pb-2 text-[15px] text-muted-foreground">{placeholder}</div>
      <div className="flex items-center gap-1">
        <Button variant="ghost" className="size-10 rounded-full" aria-label="Add"><Plus className="size-5" /></Button>
        <Button variant="ghost" className="h-10 rounded-full px-3 text-muted-foreground"><Search className="size-4" />Memory</Button>
        <span className="flex-1" />
        <Button variant="ghost" className="size-10 rounded-full" aria-label="Dictate"><Mic className="size-5" /></Button>
        <Button className="size-10 rounded-full" aria-label={streaming ? "Stop" : "Send"}>
          {streaming ? <Square className="size-3.5 fill-current" /> : <ArrowUp className="size-5" />}
        </Button>
      </div>
    </div>
  );
}

/** Material 3's text field in a rounded surface, with big touch targets. */
function MaterialComposer({ placeholder, streaming, className }: { placeholder: string; streaming: boolean; className?: string }) {
  return (
    <div className={cn("flex w-full items-end gap-2", className)}>
      <div className="flex min-h-14 flex-1 items-center gap-1 rounded-[28px] bg-muted px-2">
        <Button variant="ghost" className="size-11 rounded-full" aria-label="Add"><Plus className="size-5" /></Button>
        <span className="flex-1 text-[15px] text-muted-foreground">{placeholder}</span>
        <Button variant="ghost" className="size-11 rounded-full" aria-label="Dictate"><Mic className="size-5" /></Button>
      </div>
      <Button className={cn("size-14 rounded-2xl", streaming && "bg-destructive text-white")} aria-label={streaming ? "Stop" : "Send"}>
        {streaming ? <Square className="size-4 fill-current" /> : <ArrowUp className="size-6" />}
      </Button>
    </div>
  );
}

/** The dashboard's Composer markup, for a box whose words differ from Ask's. */
function DashboardLook({ placeholder, model, streaming, className }: { placeholder: string; model: string; streaming: boolean; className?: string }) {
  return (
    <div className={cn("w-full rounded-2xl border border-input bg-card shadow-sm", className)}>
      <div className="min-h-12 px-4 pt-3.5 pb-1 text-sm text-muted-foreground">{placeholder}</div>
      <div className="flex items-center justify-between gap-3 px-3 pb-2.5">
        <span className="mr-auto truncate text-xs text-muted-foreground">{model}</span>
        <Button variant="ghost" size="icon-sm" aria-label="Dictate"><Mic /></Button>
        <Button size="icon-sm" className="rounded-full" aria-label={streaming ? "Stop" : "Send"}>{streaming ? <Square className="size-3 fill-current" /> : <ArrowUp />}</Button>
      </div>
    </div>
  );
}

export function ChatComposer({ kind, placeholder, streaming, className, model }: { kind: ComposerKind; placeholder: string; streaming: boolean; className?: string; model?: string }) {
  if (model && kind === "dashboard") return <DashboardLook placeholder={placeholder} model={model} streaming={streaming} className={className} />;
  if (kind === "pill") return <PillComposer placeholder={placeholder} streaming={streaming} className={className} />;
  if (kind === "material") return <MaterialComposer placeholder={placeholder} streaming={streaming} className={className} />;
  return <Composer onSend={() => {}} onStop={() => {}} streaming={streaming} model="From Workstation · claude-opus-5-5" className={className} />;
}

/** The Ask chat: the dashboard's Conversation on invented turns, the reply still streaming. */
export function ChatColumn({ composer, footnote = true }: { composer: ComposerKind; footnote?: boolean }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col" data-streaming>
      <div className="min-h-0 flex-1 overflow-hidden">
        <Conversation turns={CHAT_TURNS} onRetry={() => {}} />
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pb-4">
        <ChatComposer kind={composer} placeholder="Ask anything" streaming />
        {footnote && <p className="mt-2 text-center text-xs text-muted-foreground">Answers come from Workstation, with your memory.</p>}
      </div>
    </div>
  );
}

const VERB_ICON: Record<string, LucideIcon> = { Read: FileText, Searched: Search, Edited: FilePen, Ran: SquareTerminal };

/** Live's conversation in the chat's look: the person's prompts as bubbles, the agent's words as plain text, tool calls as quiet rows. */
export function AgentConversation() {
  return (
    <div className="mx-auto w-full max-w-3xl space-y-4 px-4 py-6 text-sm">
      {AGENT_ROWS.map((row, i) => {
        if (row.kind === "user") {
          return (
            <div key={i} className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl bg-muted px-4 py-2.5 whitespace-pre-wrap">{row.text}</div>
            </div>
          );
        }
        if (row.kind === "text") return <Markdown key={i} text={row.text} className="leading-relaxed" />;
        const Icon = VERB_ICON[row.verb] ?? SquareTerminal;
        return (
          <div key={i} className="flex items-center gap-2 text-xs text-muted-foreground">
            <Icon className="size-3.5 shrink-0" aria-hidden />
            <span>{row.verb}</span>
            <code className="truncate font-mono text-[11.5px] text-foreground/80">{row.target}</code>
            {row.extra && <span className={cn("tabular-nums", row.extra.startsWith("+") && "text-success")}>{row.extra}</span>}
          </div>
        );
      })}
    </div>
  );
}

/** Live's permission request (PromptAnswer), as a card at the end of the conversation. */
export function PermissionCard({ compact = false, className, device = "Workstation" }: { compact?: boolean; className?: string; device?: string }) {
  return (
    <section aria-label="Permission request" className={cn("rounded-2xl border border-warning/40 bg-warning/5 p-4 shadow-sm", className)}>
      <div className="flex items-start gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-warning/15 text-warning"><ShieldQuestion className="size-5" /></span>
        <div className="min-w-0 flex-1 space-y-2">
          <p className="text-sm font-medium">Claude Code asks to run a command on {device}</p>
          <pre className="overflow-x-auto rounded-lg bg-muted px-3 py-2 font-mono text-[13px]">npm test -- uploads</pre>
          {!compact && <p className="text-xs text-muted-foreground">In harbor-api · the terminal asks too; the first answer counts.</p>}
        </div>
      </div>
      {compact ? (
        <div className="mt-3 grid grid-cols-[auto_1fr_1fr] gap-2">
          <Button variant="ghost" className="h-11 px-3 text-muted-foreground">Deny</Button>
          <Button variant="outline" className="h-11 px-2">Always</Button>
          <Button className="h-11 px-2"><Check />Allow</Button>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
          <Button variant="ghost" className="h-11 px-4 text-muted-foreground"><X />Deny</Button>
          <Button variant="outline" className="h-11 px-4"><CheckCheck />Allow always</Button>
          <Button className="h-11 px-5"><Check />Allow</Button>
        </div>
      )}
    </section>
  );
}

/** An agent session on a paired device: conversation, permission card, and a composer whose button is Stop while it works. */
export function AgentColumn({ composer, card = true }: { composer: ComposerKind; card?: boolean }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-hidden">
        <AgentConversation />
        {card && <div className="mx-auto w-full max-w-3xl px-4"><PermissionCard /></div>}
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pt-3 pb-4">
        <ChatComposer kind={composer} placeholder="Message Claude Code…" model="Claude Code · Workstation · harbor-api" streaming />
        <p className="mt-2 text-center text-xs text-muted-foreground">Claude Code on Workstation · harbor-api · asks before it edits</p>
      </div>
    </div>
  );
}

/** "New session on <device>": the controller's start form, as a button that opens it. */
export function NewSessionButton({ device = "Workstation", className, short = false }: { device?: string; className?: string; short?: boolean }) {
  return (
    <Button variant="outline" className={cn("h-10 rounded-full px-4", className)}>
      <Plus />{short ? "New session" : `New session on ${device}`}
    </Button>
  );
}

// ——— Notes, after the desktop Notes page (components/notes) ———

const NOTE_GROUPS = ["Today", "Yesterday", "Previous 7 days"];

export function NotesListPane({ className, header = true }: { className?: string; header?: boolean }) {
  return (
    <div className={cn("flex h-full min-h-0 flex-col", className)}>
      {header && (
        <div className="space-y-2 p-3">
          <div className="flex items-center justify-between gap-2 pl-1">
            <h1 className="flex items-baseline gap-2 text-lg font-semibold tracking-tight">Notes <span className="text-sm font-normal text-muted-foreground tabular-nums">42</span></h1>
            <Button className="h-10 px-3"><SquarePen /> New note</Button>
          </div>
          <div className="flex h-11 items-center gap-2 rounded-lg border border-input bg-card px-3 text-sm text-muted-foreground"><Search className="size-4" />Find a note</div>
          <div className="flex h-11 items-center justify-between rounded-lg border border-input bg-card px-3 text-sm">All projects<ChevronDown className="size-4 text-muted-foreground" /></div>
        </div>
      )}
      <nav aria-label="Notes" className="min-h-0 flex-1 space-y-4 overflow-hidden px-2 pb-8">
        {NOTE_GROUPS.map((group) => (
          <section key={group} className="space-y-0.5">
            <h2 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">{group}</h2>
            {NOTES.filter((n) => n.group === group).map((n) => (
              <div key={n.id} className={cn("block w-full rounded-lg px-2.5 py-2.5 text-left", n.id === "o1" ? "bg-accent" : "")}>
                <span className="line-clamp-2 text-sm leading-snug">{n.title}</span>
                <span className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="shrink-0 tabular-nums">{n.time}</span><span className="min-w-0 truncate">{n.project}</span>
                </span>
              </div>
            ))}
          </section>
        ))}
      </nav>
      <div className="border-t border-border p-2">
        <Button variant="ghost" className="h-11 w-full justify-start text-muted-foreground"><Trash2 /> Trash <span className="ml-auto tabular-nums">3</span></Button>
      </div>
    </div>
  );
}

export function NoteEditorPane({ className }: { className?: string }) {
  const size = "h-11 px-4";
  return (
    <section aria-label="Note" className={cn("flex min-w-0 flex-1 flex-col", className)}>
      <header className="flex min-h-12 shrink-0 items-center gap-x-2 border-b border-border px-3 py-1.5">
        <span className="flex h-10 items-center gap-1.5 rounded-lg border border-input px-3 text-sm"><FolderClosed className="size-3.5 text-muted-foreground" />harbor-api<ChevronDown className="size-4 text-muted-foreground" /></span>
        <span className="ml-auto" />
        <Button variant="ghost" className="size-11" aria-label="Versions"><History /></Button>
        <Button variant="ghost" className="size-11" aria-label="More"><MoreHorizontal /></Button>
      </header>
      <div className="min-h-0 flex-1 overflow-hidden">
        <div className="mx-auto w-full max-w-[44rem] px-5 pt-8 pb-12 sm:px-8">
          <h2 className="text-2xl font-semibold tracking-tight">Upload limits: numbers to check</h2>
          <p className="mt-5 text-base/7 whitespace-pre-wrap">{NOTE_BODY}</p>
        </div>
      </div>
      <footer className="shrink-0 border-t border-border px-3 py-3">
        <div className="mb-2.5 flex flex-wrap items-center justify-center gap-2">
          <Button variant="outline" className={size}><AlignLeft /> Summarize</Button>
          <Button variant="outline" className={size}><Mic /> Dictate</Button>
          <Button variant="outline" className={size}><WandSparkles /> Tidy up</Button>
        </div>
        <p className="text-center text-xs text-muted-foreground">Saved at 14:05 · syncs to Workstation and MacBook</p>
      </footer>
    </section>
  );
}

export function Count({ n, tone = "secondary" }: { n: number; tone?: "secondary" | "warning" }) {
  return (
    <Badge variant="secondary" className={cn("h-5 min-w-5 px-1.5 text-[11px] tabular-nums", tone === "warning" && "bg-warning/15 text-warning")}>{n}</Badge>
  );
}

export { Bot };
