"use client";

import { Fragment, useState } from "react";
import {
  Bell, BellOff, Bot, BookOpen, CalendarClock, ChevronRight, CircleAlert, Clock, Copy, Database, FilePen, FileText, Globe, History, Layers,
  Library, ListTodo, MessageSquare, MessageSquareText, NotebookPen, Puzzle, Search, Sparkles, SquareTerminal, Terminal, Wrench,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Spinner } from "@/components/ui/spinner";
import { Timestamp } from "@/components/timestamp";
import { useUiMode } from "@/lib/ui-mode";
import { cn } from "@/lib/utils";
import { agentToolKind, callCount, type Indexed, type Run, type RunStep } from "./tool-runs";
import type { ActionStep, ToolStep } from "./types";

/** What a row says while the call runs, once it is done, and when it did not do that: it failed, or nothing came of it. */
type Describe = (args: Record<string, unknown>) => [running: string, done: string, failed: string];

const quoted = (value: unknown) => (typeof value === "string" && value ? ` “${value}”` : "");
const named = (value: unknown) => (typeof value === "string" && value ? ` ${value}` : "");
const quotedFor = (value: unknown) => (typeof value === "string" && value ? ` for${quoted(value)}` : "");

type NamedTool = { icon: LucideIcon; describe: Describe };

/** A tool that reads: "Reading x", "Read x", "Could not read x". */
const reads = (running: string, done: string, verb: string, what = ""): ReturnType<Describe> =>
  [`${running}${what}`, `${done}${what}`, `Could not ${verb}${what}`];

/** Istaryo's own tools, as Chat's replies call them: every one it offers, which tests/test_chat_tool_coverage.py checks. */
const MEMORY_TOOLS: Record<string, NamedTool> = {
  search: { icon: Search, describe: (a) => reads("Searching memory", "Searched memory", "search memory", quotedFor(a.query)) },
  get_memory: { icon: BookOpen, describe: (a) => reads("Reading memory", "Read memory", "read memory", named(a.memory_id ?? a.id)) },
  // Looked, not found: there may be none.
  neighbors: { icon: Search, describe: () => reads("Looking", "Looked", "look", " for related memories") },
  graph_scope: { icon: Library, describe: (a) => reads("Browsing", "Browsed", "browse", named(a.scope) || " memory") },
  read_source: { icon: FileText, describe: (a) => reads("Reading", "Read", "read", named(a.source)) },
  // A passage of a long message or result this reply took in by sections.
  read_chat_section: { icon: BookOpen, describe: () => reads("Reading", "Read", "read", " a long passage again") },
  // Skills and personas, which the Skills page holds together.
  skills: { icon: Puzzle, describe: (a) =>
    a.action === "get" ? reads("Reading", "Read", "read", `${quoted(a.name)} from your skills`)
      : reads("Looking", "Looked", "look", " at your skills") },
  kg_query: { icon: Database, describe: () => reads("Querying", "Queried", "query", " the knowledge graph") },
  status: { icon: Library, describe: () => reads("Checking", "Checked", "check", " memory status") },
  wake_up: { icon: Sparkles, describe: () => reads("Loading", "Loaded", "load", " context") },
  list_sources: { icon: Library, describe: () => reads("Listing", "Listed", "list", " sources") },
  file_summary: { icon: FileText, describe: (a) => reads("Summarizing", "Summarized", "summarize", named(a.source)) },
  file_chunks: { icon: BookOpen, describe: (a) => reads("Reading", "Read", "read", named(a.source)) },
  store: { icon: Database, describe: () => ["Saving a memory", "Saved a memory", "Saved no memory"] },
  kg_add: { icon: Database, describe: () => ["Recording a fact", "Recorded a fact", "Recorded no fact"] },
  kg_invalidate: { icon: Database, describe: () => ["Ending a fact", "Ended a fact", "Ended no fact"] },
  ingest_url: { icon: Globe, describe: (a) => reads("Fetching", "Fetched", "fetch", named(a.url)) },
  // Desktop Chat shows this one as the question it asked; a stored chat opened on the phone lists it as a call.
  ask_user: { icon: MessageSquareText, describe: () => ["Asking you", "Asked you", "Did not ask you"] },
  take_note: { icon: NotebookPen, describe: () => ["Writing a note", "Wrote a note", "Wrote no new note"] },
  // It copies nothing: it looks for what fits, and asks the person to approve the list (ADR 0678).
  workspace_copy: { icon: Copy, describe: (a) =>
    a.action === "find" ? reads("Looking", "Looked", "look", " for what to copy")
      : a.action === "ask" ? ["Asking you to approve a copy", "Asked you to approve a copy", "Did not ask you to approve a copy"]
        : a.action === "status" ? reads("Checking", "Checked", "check", " on a copy")
          : reads("Working", "Worked", "work", " on a copy for you to approve") },
  // Looking back in this chat, including what its summary stands in for (ADR 0141).
  conversation_history: { icon: History, describe: (a) =>
    typeof a.message === "number" ? reads("Reading", "Read", "read", ` message ${a.message} of this conversation`)
      : typeof a.query === "string" && a.query
        ? reads("Searching", "Searched", "search", ` earlier in this conversation${quotedFor(a.query)}`)
        : reads("Looking", "Looked", "look", " over this conversation") },
  // Reminders and the rest of the schedule (ADR 0158), with the Reminders page's icons.
  set_reminder: { icon: Bell, describe: () => ["Setting a reminder", "Set a reminder", "Set no new reminder"] },
  set_timer: { icon: Clock, describe: () => ["Starting a timer", "Started a timer", "Started no new timer"] },
  schedule_job: { icon: Terminal, describe: () => ["Scheduling a job", "Scheduled a job", "Scheduled no new job"] },
  schedule_prompt: { icon: MessageSquare, describe: () => ["Scheduling a question", "Scheduled a question", "Scheduled no new question"] },
  list_reminders: { icon: CalendarClock, describe: () => reads("Checking", "Checked", "check", " what is scheduled") },
  // It cancels a reminder, a timer, a job or a question, and says so of the one it cancelled.
  cancel_reminder: { icon: BellOff, describe: () => ["Cancelling something scheduled", "Cancelled something scheduled", "Cancelled nothing"] },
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

/** One of Istaryo's tools in a Chat reply: a spinner while it runs, then a
 * row that opens to the result the model received. A call another
 * device ran (`remote`) says what it looked at and how it ended, and does not
 * open: that device keeps the result. */
export function ToolStepRow({ step }: { step: ToolStep }) {
  const { simple } = useUiMode();
  // The simple dashboard (ADR 0182) says what was looked up, without the raw result or a name it does not know.
  const tool: NamedTool = MEMORY_TOOLS[step.name] ?? { icon: Wrench, describe: () => simple && !step.remote
    ? reads("Looking", "Looked", "look", " something up") : reads("Running", "Ran", "run", ` ${step.name}`) };
  const [running, did, failed] = tool.describe(step.args);
  const done = (step.remote ? step.remote.state === "error" : step.failed) ? failed : did;

  if (step.remote) {
    const { summary, state, added, removed } = step.remote;
    return <ToolRow icon={tool.icon} label={state === "running" ? `${running}…` : done} detail={summary || undefined}
      added={added} removed={removed} state={state} />;
  }

  if (step.result === undefined) return <ToolRow icon={tool.icon} label={`${running}…`} state="running" />;
  if (simple) return <ToolRow icon={tool.icon} label={done} />;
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
