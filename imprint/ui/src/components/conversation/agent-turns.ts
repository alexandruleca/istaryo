import type { AgentMessage, ConversationEntry, SentFile } from "@/lib/api";
import type { ActionStep, AssistantTurn, Attachment, Turn } from "./types";

/** One line of an agent's trail as Live orders it: a transcript entry (a tool
 * call carrying its result) or a message the person sent from the dashboard. */
export type TrailRow =
  | { type: "entry"; at: number; entry: ConversationEntry; result?: ConversationEntry }
  | { type: "message"; at: number; message: AgentMessage };

const lineCount = (text: unknown) => (typeof text === "string" && text ? text.split("\n").length : 0);

/** The lines a patch adds and removes. */
function patchCounts(patch: string): { added?: number; removed?: number } {
  let added = 0;
  let removed = 0;
  for (const line of patch.split("\n")) {
    if (line.startsWith("+") && !line.startsWith("+++")) added += 1;
    else if (line.startsWith("-") && !line.startsWith("---")) removed += 1;
  }
  return { added, removed };
}

/** The lines an edit adds and removes, read from the call's input where it is
 * whole: Claude Code's Edit, MultiEdit and Write, Codex's patches. An input
 * Istaryo shortened is no longer JSON and gets no counts. */
export function diffCounts(tool?: string, input?: string): { added?: number; removed?: number } {
  if (!tool || !input) return {};
  if (input.startsWith("*** Begin Patch")) return patchCounts(input);
  let args: unknown;
  try {
    args = JSON.parse(input);
  } catch {
    return {};
  }
  if (typeof args === "string") return args.startsWith("*** Begin Patch") ? patchCounts(args) : {};
  if (!args || typeof args !== "object") return {};
  const call = args as Record<string, unknown>;
  const patch = [call.input, call.patch].find((value) => typeof value === "string" && value.startsWith("*** Begin Patch"));
  if (typeof patch === "string") return patchCounts(patch);
  if (/^(edit|str_replace|str_replace_editor|search_replace|edit_file)$/i.test(tool)) {
    return { added: lineCount(call.new_string ?? call.new_str), removed: lineCount(call.old_string ?? call.old_str) };
  }
  if (/^multi_?edit$/i.test(tool) && Array.isArray(call.edits)) {
    return (call.edits as Record<string, unknown>[]).reduce<{ added: number; removed: number }>((sum, edit) => ({
      added: sum.added + lineCount(edit?.new_string), removed: sum.removed + lineCount(edit?.old_string),
    }), { added: 0, removed: 0 });
  }
  if (/^(write|write_file|create_file)$/i.test(tool)) return { added: lineCount(call.content ?? call.contents ?? call.file_text) };
  return {};
}

function action(entry: ConversationEntry, result: ConversationEntry | undefined, client: string): ActionStep {
  if (entry.kind === "context") {
    return {
      kind: "action", id: entry.id, label: entry.origin === "peer" ? "A message delivered to its inbox" : "Context its client added",
      input: entry.text, at: entry.at,
    };
  }
  return {
    kind: "action", id: entry.id, tool: entry.tool, label: entry.label ?? entry.tool ?? "Tool", detail: entry.detail,
    input: entry.input, result: result?.text, ...diffCounts(entry.tool, entry.input),
    state: entry.no_result ? undefined : result ? (result.error ? "error" : "done") : "running",
    note: entry.no_result ? `${client} records no tool results.` : undefined, at: entry.at,
  };
}

/** Where a device serves the files sent to one of its agents, by their ids. */
export type FileAddress = (id: string) => string;

/** A message's files as its turn shows them (ADRs 0596, 0601): served from `address` where this device keeps them, an
 * image as a thumbnail and another file as a download; without it, as on another device, by name, kind and size. */
export function sentFiles(files: SentFile[] | undefined, address?: FileAddress): Attachment[] | undefined {
  if (!files?.length) return undefined;
  return files.map(({ id, name, kind, mime, size, width, height }) => ({
    name, kind, mime, size, width, height, ...(address ? { url: address(id) } : {}),
  }));
}

/** An agent's trail as turns: its prompts and the person's messages as
 * bubbles ("Prompt", "Your message") with the files sent with them, each reply as plain text ("Reply"), the
 * tool calls between them as one run of rows, and the end of each turn, the
 * answers its requests got and its notices as marks (ADRs 0244, 0276, 0278). */
export function agentTurns(rows: TrailRow[], { client, message, files, copy = false }: {
  /** The client's name, for a call whose result it never records. */
  client: string;
  /** The line under a message: how far it got. */
  message?: (message: AgentMessage) => React.ReactNode;
  /** Where this device serves the files sent to the agent; left out for another device's agent. */
  files?: FileAddress;
  /** Offer Copy on each prompt, message and reply. */
  copy?: boolean;
}): Turn[] {
  const turns: Turn[] = [];
  let run: AssistantTurn | null = null;
  for (const row of rows) {
    if (row.type === "message") {
      run = null;
      const sent = row.message;
      turns.push({
        role: "user", id: `m-${sent.id}`, label: "Your message", text: sent.text, attachments: sentFiles(sent.attachments, files),
        meta: message?.(sent), copy, at: sent.sent_at,
      });
      continue;
    }
    const { entry, result } = row;
    if (entry.kind === "tool" || entry.kind === "context") {
      if (!run) {
        run = { role: "assistant", id: `run-${entry.id}`, label: null, steps: [], streaming: false, copy: false };
        turns.push(run);
      }
      run.steps.push(action(entry, result, client));
      continue;
    }
    run = null;
    if (entry.kind === "prompt") {
      turns.push({ role: "user", id: entry.id, label: "Prompt", text: entry.text ?? "", attachments: sentFiles(entry.attachments, files), copy, at: entry.at });
    } else if (entry.kind === "reply") {
      turns.push({
        role: "assistant", id: entry.id, label: "Reply", steps: [{ kind: "text", text: entry.text ?? "" }], streaming: !!entry.open,
        copy, at: entry.at,
      });
    } else if (entry.kind === "turn") {
      // The end of a turn, between one prompt's work and the next (ADRs 0276, 0278).
      const said = entry.status === "cancelled" ? "Turn stopped" : entry.error ? `Turn ended: ${entry.status}` : "Turn ended";
      turns.push({ role: "mark", id: entry.id, kind: "divider", text: said, tone: entry.error ? "error" : undefined, at: entry.at });
    } else if (entry.kind === "permission") {
      // The person's answer to a hosted session's permission request (ADR 0278).
      turns.push({
        role: "mark", id: entry.id, kind: "event", text: entry.text ?? "", detail: entry.detail,
        tone: entry.decision === "rejected" ? "warning" : undefined, at: entry.at,
      });
    } else {
      turns.push({ role: "mark", id: entry.id, kind: "notice", text: entry.text ?? "", tone: entry.error ? "error" : undefined, at: entry.at });
    }
  }
  return turns;
}
