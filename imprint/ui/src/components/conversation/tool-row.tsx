"use client";

import {
  Bot, BookOpen, ChevronRight, CircleAlert, Database, FilePen, FileText, Globe, History, Library, ListTodo, MessageSquareText, Search,
  Sparkles, SquareTerminal, Wrench,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Spinner } from "@/components/ui/spinner";
import { Timestamp } from "@/components/timestamp";
import { useUiMode } from "@/lib/ui-mode";
import { cn } from "@/lib/utils";
import type { ActionStep, ToolStep } from "./types";

type Describe = (args: Record<string, unknown>) => [running: string, done: string];

const quoted = (value: unknown) => (typeof value === "string" && value ? ` “${value}”` : "");
const named = (value: unknown) => (typeof value === "string" && value ? ` ${value}` : "");

/** Istaryo's own memory tools, as Chat's replies call them. */
const MEMORY_TOOLS: Record<string, { icon: LucideIcon; describe: Describe }> = {
  search: { icon: Search, describe: (a) => [`Searching memory for${quoted(a.query)}`, `Searched memory for${quoted(a.query)}`] },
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
  // Looking back in this chat, including what its summary stands in for (ADR 0141).
  conversation_history: { icon: History, describe: (a) =>
    typeof a.message === "number"
      ? [`Reading message ${a.message} of this conversation`, `Read message ${a.message} of this conversation`]
      : typeof a.query === "string" && a.query
        ? [`Searching earlier in this conversation for${quoted(a.query)}`, `Searched earlier in this conversation for${quoted(a.query)}`]
        : ["Looking over this conversation", "Looked over this conversation"] },
};

/** An agent client's tools, by the name its transcript gives them, to an icon. */
const AGENT_ICONS: [RegExp, LucideIcon][] = [
  [/todo/i, ListTodo],
  [/^(read|view|cat|read_file|readfile)$/i, FileText],
  [/edit|write|patch|str_replace|create_file|delete_file/i, FilePen],
  [/^(bash|shell|exec|exec_command|run_terminal_cmd|terminal|local_shell|powershell)$/i, SquareTerminal],
  [/grep|glob|search|^find|^ls$|^list/i, Search],
  [/fetch|web|url|browse/i, Globe],
  [/^(task|agent|subagent)$/i, Bot],
];

export function agentToolIcon(tool?: string): LucideIcon {
  if (!tool) return MessageSquareText;
  return AGENT_ICONS.find(([pattern]) => pattern.test(tool))?.[1] ?? Wrench;
}

/** The touch-sized hit area every row trigger gets on a touch screen, without spreading rows apart on a desktop. */
const TOUCH = "pointer-coarse:min-h-11";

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
      {(!!added || !!removed) && (
        <span className="shrink-0 font-mono text-[11.5px] tabular-nums">
          {!!added && <span className="text-success">+{added}</span>}
          {!!added && !!removed && " "}
          {!!removed && <span className="text-destructive">−{removed}</span>}
        </span>
      )}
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
  const row = "flex w-full min-w-0 max-w-full items-center gap-2 rounded-md text-left text-xs text-muted-foreground";
  if (children === undefined) {
    return <div className={cn(row, TOUCH, className)} role={state === "running" ? "status" : undefined}>{line}</div>;
  }
  return (
    <Collapsible className={className}>
      <CollapsibleTrigger className={cn(row, TOUCH, "group/tool outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50")}>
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
 * then a row that opens to the result the model received. */
export function ToolStepRow({ step }: { step: ToolStep }) {
  const tool = MEMORY_TOOLS[step.name] ?? { icon: Wrench, describe: () => [`Running ${step.name}`, `Ran ${step.name}`] };
  const [running, done] = tool.describe(step.args);
  const { simple } = useUiMode();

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
