"use client";

import { Fragment, useState } from "react";
import {
  Bot, BookOpen, ChevronRight, CircleAlert, Database, FilePen, FileText, Globe, History, Layers, Library, ListTodo, MessageSquareText,
  Search, Sparkles, SquareTerminal, Wrench,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Spinner } from "@/components/ui/spinner";
import { Timestamp } from "@/components/timestamp";
import { useUiMode } from "@/lib/ui-mode";
import { cn } from "@/lib/utils";
import { agentToolKind, callCount, type Indexed, type Run, type RunStep } from "./tool-runs";
import type { ActionStep, ToolStep } from "./types";

type Describe = (args: Record<string, unknown>) => [running: string, done: string];

const quoted = (value: unknown) => (typeof value === "string" && value ? ` “${value}”` : "");
const named = (value: unknown) => (typeof value === "string" && value ? ` ${value}` : "");
const quotedFor = (value: unknown) => (typeof value === "string" && value ? ` for${quoted(value)}` : "");

/** Istaryo's own memory tools, as Chat's replies call them. */
const MEMORY_TOOLS: Record<string, { icon: LucideIcon; describe: Describe }> = {
  search: { icon: Search, describe: (a) => [`Searching memory${quotedFor(a.query)}`, `Searched memory${quotedFor(a.query)}`] },
  get_memory: { icon: BookOpen, describe: (a) => [`Reading memory${named(a.memory_id ?? a.id)}`, `Read memory${named(a.memory_id ?? a.id)}`] },
  neighbors: { icon: Search, describe: () => ["Finding related memories", "Found related memories"] },
  graph_scope: { icon: Library, describe: (a) => [`Browsing${named(a.scope) || " memory"}`, `Browsed${named(a.scope) || " memory"}`] },
  read_source: { icon: FileText, describe: (a) => [`Reading${named(a.source)}`, `Read${named(a.source)}`] },
  kg_query: { icon: Database, describe: () => ["Querying the knowledge graph", "Queried the knowledge graph"] },
  status: { icon: Library, describe: () => ["Checking memory status", "Checked memory status"] },
  wake_up: { icon: Sparkles, describe: () => ["Loading context", "Loaded context"] },
  list_sources: { icon: Library, describe: () => ["Listing sources", "Listed sources"] },
  file_summary: { icon: FileText, describe: (a) => [`Summarizing${named(a.source)}`, `Summarized${named(a.source)}`] },
  file_chunks: { icon: BookOpen, describe: (a) => [`Reading${named(a.source)}`, `Read${named(a.source)}`] },
  store: { icon: Database, describe: () => ["Saving a memory", "Saved a memory"] },
  kg_add: { icon: Database, describe: () => ["Recording a fact", "Recorded a fact"] },
  kg_invalidate: { icon: Database, describe: () => ["Ending a fact", "Ended a fact"] },
  ingest_url: { icon: Globe, describe: (a) => [`Fetching${named(a.url)}`, `Fetched${named(a.url)}`] },
  // Desktop Chat shows this one as the question it asked; a stored chat opened on the phone lists it as a call.
  ask_user: { icon: MessageSquareText, describe: () => ["Asking you", "Asked you"] },
  // Looking back in this chat, including what its summary stands in for (ADR 0141).
  conversation_history: { icon: History, describe: (a) =>
    typeof a.message === "number"
      ? [`Reading message ${a.message} of this conversation`, `Read message ${a.message} of this conversation`]
      : typeof a.query === "string" && a.query
        ? [`Searching earlier in this conversation for${quoted(a.query)}`, `Searched earlier in this conversation for${quoted(a.query)}`]
        : ["Looking over this conversation", "Looked over this conversation"] },
};

/** Each kind of an agent client's tools (agentToolKind) to its icon. */
const AGENT_ICONS: Record<string, LucideIcon> = {
  Todo: ListTodo, Read: FileText, Edit: FilePen, Shell: SquareTerminal, Search: Search, Web: Globe, Agent: Bot,
};

/** An agent client's tool, by the name its transcript gives it, to an icon. */
export function agentToolIcon(tool?: string): LucideIcon {
  if (!tool) return MessageSquareText;
  return AGENT_ICONS[agentToolKind(tool) ?? ""] ?? Wrench;
}

/** The touch-sized hit area every row trigger gets on a touch screen, without spreading rows apart on a desktop. */
const TOUCH = "pointer-coarse:min-h-11";
const ROW = "flex w-full min-w-0 max-w-full items-center gap-2 rounded-md text-left text-xs text-muted-foreground";
const TRIGGER = "outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50";

/** The lines a call, or a run of calls, added and removed. */
function DiffCounts({ added, removed }: { added?: number; removed?: number }) {
  if (!added && !removed) return null;
  return (
    <span className="shrink-0 font-mono text-[11.5px] tabular-nums">
      {!!added && <span className="text-success">+{added}</span>}
      {!!added && !!removed && " "}
      {!!removed && <span className="text-destructive">−{removed}</span>}
    </span>
  );
}

/** One tool call inside a reply: a quiet line with its icon, what it did and to
 * what, the lines it changed; it opens to what went in and what came back. */
export function ToolRow({ icon: Icon, label, detail, added, removed, state, tagged = false, at, now, children, className }: {
  icon: LucideIcon;
  label: string;
  detail?: string;
  added?: number;
  removed?: number;
  state?: "running" | "done" | "error";
  /** Say "running" at the row's end, for an agent's call that may take minutes. */
  tagged?: boolean;
  at?: number | null;
  now?: Date;
  /** What opens; a row without it does not open. */
  children?: React.ReactNode;
  className?: string;
}) {
  const line = (
    <>
      {state === "running" ? <Spinner className="size-3.5 shrink-0" aria-hidden /> : <Icon className="size-3.5 shrink-0" aria-hidden />}
      <span className={cn("shrink-0", state === "running" && "animate-pulse")}>{label}</span>
      {detail && <code className="min-w-0 truncate font-mono text-[11.5px] text-foreground/80">{detail}</code>}
      <DiffCounts added={added} removed={removed} />
      {children !== undefined && (
        <ChevronRight className="size-3.5 shrink-0 transition-transform group-data-[panel-open]/tool:rotate-90" aria-hidden />
      )}
      {((tagged && state === "running") || state === "error" || (at && now)) && (
        <span className="ml-auto flex shrink-0 items-center gap-1.5 pl-2">
          {state === "error" && <CircleAlert className="size-3.5 text-destructive" aria-label="Failed" />}
          {tagged && state === "running" && <span className="text-[11px] text-amber-700 dark:text-amber-300">running</span>}
          {at && now && <Timestamp seconds={at} now={now} className="text-[11px] text-muted-foreground" />}
        </span>
      )}
    </>
  );
  if (children === undefined) {
    return <div className={cn(ROW, TOUCH, className)} role={state === "running" ? "status" : undefined}>{line}</div>;
  }
  return (
    <Collapsible className={className}>
      <CollapsibleTrigger className={cn(ROW, TOUCH, TRIGGER, "group/tool")}>
        {line}
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="mt-1.5 mb-1 max-h-80 overflow-auto rounded-xl border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
          {children}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

/** One of Istaryo's memory tools in a Chat reply: a spinner while it runs,
 * then a row that opens to the result the model received. A call another
 * device ran (`remote`) says what it looked at and how it ended, and does not
 * open: that device keeps the result. */
export function ToolStepRow({ step }: { step: ToolStep }) {
  const tool = MEMORY_TOOLS[step.name] ?? { icon: Wrench, describe: () => [`Running ${step.name}`, `Ran ${step.name}`] };
  const [running, done] = tool.describe(step.args);
  const { simple } = useUiMode();

  if (step.remote) {
    const { summary, state, added, removed } = step.remote;
    return <ToolRow icon={tool.icon} label={state === "running" ? `${running}…` : done} detail={summary || undefined}
      added={added} removed={removed} state={state} />;
  }

  if (step.result === undefined) return <ToolRow icon={tool.icon} label={`${running}…`} state="running" />;
  // The simple dashboard (ADR 0182) says what was looked up, without the raw result.
  if (simple) return <ToolRow icon={tool.icon} label={MEMORY_TOOLS[step.name] ? done : "Looked something up"} />;
  return (
    <ToolRow icon={tool.icon} label={done}>
      <pre className="break-words whitespace-pre-wrap">{step.result || "(no output)"}</pre>
    </ToolRow>
  );
}

/** An agent's tool call or added context, as Live reads it from its transcript. */
export function ActionRow({ step, now }: { step: ActionStep; now?: Date }) {
  const opens = step.input || step.result || step.note;
  return (
    <ToolRow icon={agentToolIcon(step.tool)} label={step.label} detail={step.detail} added={step.added} removed={step.removed}
      state={step.state} tagged at={step.at} now={now}>
      {opens ? (
        <div className="grid gap-1 font-sans">
          {step.input && <>
            {step.tool && <p className="text-[11px] font-medium text-muted-foreground">{step.tool}</p>}
            <pre className="font-mono break-words whitespace-pre-wrap">{step.input}</pre>
          </>}
          {step.result && <>
            <p className="mt-1 text-[11px] font-medium text-muted-foreground">Result</p>
            <pre className={cn("font-mono break-words whitespace-pre-wrap", step.state === "error" && "text-destructive")}>{step.result}</pre>
          </>}
          {step.note && <p className="mt-1 text-[11px] text-muted-foreground">{step.note}</p>}
        </div>
      ) : undefined}
    </ToolRow>
  );
}

function StepRow({ item, now }: { item: Indexed<RunStep>; now?: Date }) {
  return item.step.kind === "action" ? <ActionRow step={item.step} now={now} /> : <ToolStepRow step={item.step} />;
}

const stepKey = (item: Indexed<RunStep>) => (item.step.kind === "action" && item.step.id) || item.index;

/** A run of tool calls folded into one row (T-macxn): how many, of which
 * kinds, the lines they changed and how many failed. It opens to every row,
 * and stays open while the reply streams. Folded, the failed rows and the
 * newest row of a run still growing show under it. */
export function ToolRun({ run, now }: { run: Run; now?: Date }) {
  const [open, setOpen] = useState(false);
  const { count, kinds, added, removed, failed } = run.summary;
  const label = [
    `${callCount(count)}: ${kinds.map((k) => `${k.kind} ${k.count}`).join(", ")}`,
    added || removed ? `${added} ${added === 1 ? "line" : "lines"} added, ${removed} removed` : "",
    failed ? `${failed} failed` : "",
  ].filter(Boolean).join("; ");
  return (
    <Collapsible open={open} onOpenChange={setOpen} data-testid="tool-run">
      <CollapsibleTrigger aria-label={label} className={cn(ROW, TOUCH, TRIGGER, "group/run")}>
        <Layers className="size-3.5 shrink-0" aria-hidden />
        <span className="shrink-0 font-medium text-foreground/80">{callCount(count)}</span>
        <span className="min-w-0 truncate">
          {kinds.map((k) => <Fragment key={k.kind}><span aria-hidden> · </span>{k.kind} {k.count}</Fragment>)}
        </span>
        <DiffCounts added={added} removed={removed} />
        <ChevronRight className="size-3.5 shrink-0 transition-transform group-data-[panel-open]/run:rotate-90" aria-hidden />
        {failed > 0 && (
          <span className="ml-auto flex shrink-0 items-center gap-1 pl-2 text-[11px] text-destructive">
            <CircleAlert className="size-3.5" aria-hidden />{failed} failed
          </span>
        )}
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="mt-1 ml-[7px] grid gap-1 border-l border-border pl-3">
          {run.steps.map((item) => <StepRow key={stepKey(item)} item={item} now={now} />)}
        </div>
      </CollapsibleContent>
      {!open && run.shown.length > 0 && (
        <div className="mt-1 grid gap-1">
          {run.shown.map((item) => <StepRow key={stepKey(item)} item={item} now={now} />)}
        </div>
      )}
    </Collapsible>
  );
}
