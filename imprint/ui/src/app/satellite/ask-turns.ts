import type { Attachment, OutgoingAttachment, Step, ToolStep } from "@/components/conversation";

// Ask's turns as the conversation component shows them. A laptop's reply
// carries its tool calls (ADR 0548): each one's name, what it looked at and
// the lines an edit changed, then how it ended, but never its result, which
// stays on the laptop.

/** A tool call as the phone's host passes it on, live or in an opened chat. */
export type HomeTool = { name: string; summary?: string; added?: number; removed?: number };

export type Turn = {
  role: "user" | "assistant";
  /** The person's words; a reply's are its text steps. */
  content: string;
  /** The files sent with the person's words, as their turn shows them. */
  attachments?: Attachment[];
  /** What this phone sent with them, for Retry to send again. */
  files?: OutgoingAttachment[];
  steps: Step[];
  source?: string;
  notes: string[];
  error?: string;
  stopped?: boolean;
};

/** A file of an opened chat's message: the laptop names it, and keeps it. */
export type OpenedFile = { name: string; kind?: Attachment["kind"]; mime?: string; size?: number };

/** A row of an opened chat: the person's and the reply's words and files, and the reply's tool calls in their place. */
export type OpenedRow = { role: string; content?: string; source?: string; failed?: boolean; attachments?: OpenedFile[] } & Partial<HomeTool>;

export const reply = (): Turn => ({ role: "assistant", content: "", steps: [], notes: [] });

export function toolStep(tool: HomeTool, state: "running" | "done" | "error"): ToolStep {
  return {
    kind: "tool", name: tool.name, args: {},
    remote: { summary: tool.summary || undefined, state, added: tool.added || undefined, removed: tool.removed || undefined },
  };
}

/** The reply's steps with `text` added to the words it is writing. */
export function withText(steps: Step[], text: string): Step[] {
  const last = steps[steps.length - 1];
  if (last?.kind === "text") return [...steps.slice(0, -1), { kind: "text", text: last.text + text }];
  return [...steps, { kind: "text", text }];
}

/** The steps with the latest running call of that name ended. */
export function ended(steps: Step[], name: string, failed: boolean): Step[] {
  const index = steps.findLastIndex(step => step.kind === "tool" && step.name === name && step.remote?.state === "running");
  if (index < 0) return steps;
  return steps.map((step, i) => i === index && step.kind === "tool"
    ? { ...step, remote: { ...step.remote, state: failed ? "error" : "done" } } : step);
}

/** Once the reply is over, a call still running ended without saying how,
 * as one from a laptop that sends no end does. */
export function settled(steps: Step[]): Step[] {
  return steps.map(step => step.kind === "tool" && step.remote?.state === "running"
    ? { ...step, remote: { ...step.remote, state: undefined } } : step);
}

/** An opened chat as turns: a reply's tool calls come before its words, as
 * the laptop stores them, and join the reply that follows them. */
export function openedTurns(rows: OpenedRow[]): Turn[] {
  const turns: Turn[] = [];
  for (const row of rows) {
    if (row.role === "user") {
      // The phone has no address for the laptop's files: they show by name.
      const attachments = (row.attachments ?? []).filter((file) => file?.name).map(({ name, kind, mime, size }) =>
        ({ name, kind: kind ?? (mime?.startsWith("image/") ? "image" : "document"), mime, size }) as Attachment);
      turns.push({ role: "user", content: row.content ?? "", steps: [], notes: [], ...(attachments.length ? { attachments } : {}) });
      continue;
    }
    if (row.role !== "assistant" && row.role !== "tool") continue;
    let last = turns[turns.length - 1];
    // A reply that a tool call already began takes its words; words after words are the next reply.
    if (!last || last.role !== "assistant" || (row.role === "assistant" && last.steps.at(-1)?.kind === "text")) {
      last = reply();
      turns.push(last);
    }
    if (row.role === "tool") last.steps.push(toolStep({ ...row, name: row.name || "tool" }, row.failed ? "error" : "done"));
    else {
      last.steps = withText(last.steps, row.content ?? "");
      if (row.source) last.source = row.source;
    }
  }
  return turns;
}
