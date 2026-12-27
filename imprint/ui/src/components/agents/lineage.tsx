"use client";

// Who started a session and which sub-agents it started, as the clients report it (ADR 0661). Reading only: a parent
// here gives no control over the session, and an unknown one is said to be unknown rather than guessed.
import { useState } from "react";
import { ChevronRight, CornerDownRight, Split } from "lucide-react";
import { ago } from "./board/format";
import { clientName, plural } from "./format";
import { compact, exact } from "./tokens/data";
import type { SessionChildren, SessionParent } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Who started it, in words; null when there is nothing to say on a card. `full` answers in every case. */
export function startedBy(parent: SessionParent | null | undefined, client: string | null, full = false): string | null {
  switch (parent?.state) {
    case "dispatcher": return full ? "The Dispatcher" : "Started by the Dispatcher";
    case "known": {
      const who = parent.name || `session ${(parent.conversation ?? "").slice(0, 8)}`;
      if (parent.relation === "fork") return full ? `A copy of ${who}` : `Copied from ${who}`;
      return full ? who : `Started by ${who}`;
    }
    case "unknown": return full ? "Unknown: its client says that another session started it, not which" : "Started by an unknown session";
    case "unreported": return full ? `Unknown: ${clientName(client)} does not report it` : null;
    case "person": return full ? `No other session, as ${clientName(client)} reports it` : null;
    default: return full ? "Not read yet" : null;
  }
}

/** One line on a card, a row or a session of History. */
export function StartedBy({ parent, client, className }: { parent: SessionParent | null | undefined; client: string | null; className?: string }) {
  const text = startedBy(parent, client);
  if (!text) return null;
  return (
    <p data-parent={parent!.state} className={cn("flex min-w-0 items-center gap-1 text-xs text-muted-foreground", className)}>
      <CornerDownRight className="size-3 shrink-0" aria-hidden /><span className="min-w-0 truncate">{text}</span>
    </p>
  );
}

/** The sub-agents a session started: how many and their tokens, and on request the last ones by type. */
export function SubAgents({ started, now, className }: { started: SessionChildren | null | undefined; now: Date; className?: string }) {
  const [open, setOpen] = useState(false);
  if (!started?.count) return null;
  return (
    <div className={cn("min-w-0 text-xs text-muted-foreground", className)}>
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="inline-flex max-w-full items-center gap-1 rounded outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
        <Split className="size-3 shrink-0" aria-hidden />
        <span className="truncate">{plural(started.count, "sub-agent")} · <span title={exact(started.tokens)}>{compact(started.tokens)} tokens</span></span>
        <ChevronRight className={cn("size-3 shrink-0 transition-transform", open && "rotate-90")} aria-hidden />
      </button>
      {open && (
        <ul aria-label="Its sub-agents" className="mt-1 grid gap-0.5 border-l border-border pl-3">
          {started.recent.map((child) => (
            <li key={child.id} className="flex min-w-0 items-center gap-2">
              <span className="min-w-0 truncate" title={child.id}>{child.label || "Sub-agent"}</span>
              <span className="ml-auto shrink-0 tabular-nums" title={exact(child.tokens)}>{compact(child.tokens)}</span>
              {child.last_at !== null && <span className="w-14 shrink-0 text-right tabular-nums">{ago(child.last_at, now)}</span>}
            </li>
          ))}
          {started.count > started.recent.length && <li>and {started.count - started.recent.length} more</li>}
        </ul>
      )}
    </div>
  );
}

/** The same sessions with each child right after the one that started it, when both are listed; the rest keep their order. */
export function underParents<T extends { id: string; parent?: SessionParent | null }>(sessions: T[]): T[] {
  const here = new Set(sessions.map((s) => s.id));
  const above = (s: T) => (s.parent?.state === "known" && s.parent.session !== s.id && here.has(s.parent.session ?? "") ? s.parent.session! : null);
  if (!sessions.some(above)) return sessions;
  const placed = new Set<string>();
  const ordered: T[] = [];
  const place = (s: T) => {
    if (placed.has(s.id)) return;
    placed.add(s.id);
    ordered.push(s);
    for (const child of sessions) if (above(child) === s.id) place(child);
  };
  for (const s of sessions) if (!above(s)) place(s);
  for (const s of sessions) place(s);   // two that name each other
  return ordered;
}
