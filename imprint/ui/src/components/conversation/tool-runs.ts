// A run of tool calls folded into one row (T-macxn): an agent that reads,
// searches and edits 40 times in a row shows one summary that opens to the 40
// rows, not 40 lines before its answer. viewer/remote/remote-conversation.mjs
// folds the controller page's rows by the same rules.

import type { ActionStep, Step, ToolStep } from "./types";

/** The fewest tool steps in a row that fold into one summary; fewer stay plain rows. */
export const RUN_FOLDS_AT = 3;

/** A tool step: one of Istaryo's memory tools in Chat, or an agent's call or added context. */
export type RunStep = ToolStep | ActionStep;
export type Indexed<S extends Step = Step> = { step: S; index: number };

/** What a folded run says: its calls, how many of each kind (most first), the
 * lines they changed and how many failed. */
export type RunSummary = { count: number; kinds: { kind: string; count: number }[]; added: number; removed: number; failed: number };

export type Run = {
  kind: "run";
  /** Stays the same while the run grows, so an opened run stays open. */
  key: string;
  steps: Indexed<RunStep>[];
  summary: RunSummary;
  /** Shown under the summary while the run is folded: every failed step, and
   * the newest step while the run still grows. */
  shown: Indexed<RunStep>[];
};
export type StepPart = ({ kind: "step" } & Indexed) | Run;

/** An agent client's tools, by the name its transcript gives them, to a kind.
 * The first match wins; tool-row.tsx picks each kind's icon. */
const AGENT_KINDS: [RegExp, string][] = [
  [/todo/i, "Todo"],
  [/^(read|view|cat|read_file|readfile)$/i, "Read"],
  [/edit|write|patch|str_replace|create_file|delete_file/i, "Edit"],
  [/^(bash|shell|exec|exec_command|run_terminal_cmd|terminal|local_shell|powershell)$/i, "Shell"],
  [/grep|glob|search|^find|^ls$|^list/i, "Search"],
  [/fetch|web|url|browse/i, "Web"],
  [/^(task|agent|subagent)$/i, "Agent"],
];

/** The kind an agent's tool belongs to, or undefined for one outside them. */
export function agentToolKind(tool: string): string | undefined {
  return AGENT_KINDS.find(([pattern]) => pattern.test(tool))?.[1];
}

/** Istaryo's memory tools, as Chat's replies call them, to a kind. */
const MEMORY_KINDS: Record<string, string> = {
  search: "Search", conversation_history: "History", kg_query: "Facts", kg_add: "Facts", kg_invalidate: "Facts",
  file_summary: "Read", file_chunks: "Read", read_source: "Read", read_chat_section: "Read", get_memory: "Read", neighbors: "Search", graph_scope: "Sources",
  list_sources: "Sources", status: "Status", wake_up: "Context", store: "Save", ingest_url: "Web", ask_user: "Question",
  set_reminder: "Schedule", set_timer: "Schedule", schedule_job: "Schedule", schedule_prompt: "Schedule",
  list_reminders: "Schedule", cancel_reminder: "Schedule", take_note: "Notes", skills: "Skills", workspace_copy: "Copy",
};

/** The kind a summary counts a step under: Read, Edit, Shell, Search…, or the
 * tool's own name (an MCP tool's last part) for one outside them. */
export function stepKind(step: RunStep): string {
  if (step.kind === "tool") return MEMORY_KINDS[step.name] ?? step.name;
  if (!step.tool) return "Context";
  return agentToolKind(step.tool) ?? step.tool.split("__").pop() ?? step.tool;
}

const isTool = (step: Step): step is RunStep => step.kind === "tool" || step.kind === "action";
/** Whether a memory tool's call did not do what it is named for, on this device or on the one that ran it. */
export const toolFailed = (step: ToolStep) => (step.remote ? step.remote.state === "error" : !!step.failed);
const failed = (step: RunStep) => (step.kind === "action" ? step.state === "error" : toolFailed(step));

/** Whether a memory tool's call still runs: until its result comes, or for
 * one another device ran (ToolStep.remote), until that device says it ended. */
export const toolRunning = (step: ToolStep) => (step.remote ? step.remote.state === "running" : step.result === undefined);

export function summarize(steps: RunStep[]): RunSummary {
  const kinds = new Map<string, number>();
  let added = 0;
  let removed = 0;
  for (const step of steps) {
    const kind = stepKind(step);
    kinds.set(kind, (kinds.get(kind) ?? 0) + 1);
    const lines = step.kind === "action" ? step : step.remote;
    added += lines?.added ?? 0;
    removed += lines?.removed ?? 0;
  }
  return {
    count: steps.length,
    // Most first; a tie keeps the order they first came in (a Map's, and sort is stable).
    kinds: [...kinds].map(([kind, count]) => ({ kind, count })).sort((a, b) => b.count - a.count),
    added, removed, failed: steps.filter(failed).length,
  };
}

/** A reply's steps as it shows them: text, questions and short runs of tool
 * steps as they are, and each run of RUN_FOLDS_AT or more tool steps with
 * nothing between them as one Run. A question or text ends a run, so a
 * question waiting on the person is never inside one. `live` says the reply
 * may still grow (it streams, or it is the conversation's last turn): a run
 * that ends its steps then keeps its newest step in view. */
export function groupSteps(steps: Step[], { live = false }: { live?: boolean } = {}): StepPart[] {
  const parts: StepPart[] = [];
  let i = 0;
  while (i < steps.length) {
    const step = steps[i];
    if (!isTool(step)) {
      parts.push({ kind: "step", step, index: i });
      i += 1;
      continue;
    }
    const start = i;
    while (i < steps.length && isTool(steps[i])) i += 1;
    const run = steps.slice(start, i).map((s, k) => ({ step: s as RunStep, index: start + k }));
    if (run.length < RUN_FOLDS_AT) {
      for (const item of run) parts.push({ kind: "step", ...item });
      continue;
    }
    const growing = live && i === steps.length;
    parts.push({
      kind: "run", key: `run-${start}`, steps: run, summary: summarize(run.map((item) => item.step)),
      shown: run.filter((item, k) => failed(item.step) || (growing && k === run.length - 1)),
    });
  }
  return parts;
}

/** "40 tool calls", "1 tool call". */
export const callCount = (count: number) => `${count} tool call${count === 1 ? "" : "s"}`;
