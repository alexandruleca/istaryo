"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import type { WorkspaceCopy, WorkspaceCopyItem } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { cn } from "@/lib/utils";

const KIND: Record<WorkspaceCopyItem["kind"], string> = {
  project: "Project", topic: "Topic", source: "Source", passages: "Conversation", memory: "Memory", note: "Note", artifact: "Artifact",
};
const SHOWN = 8;
const some = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

function size(item: WorkspaceCopyItem): string | null {
  if (item.kind === "passages") {
    return item.whole ? `all ${some(item.memories, "passage")}` : `${item.fits.toLocaleString()} of ${some(item.memories, "passage")}`;
  }
  return item.kind === "project" || item.kind === "topic" || item.kind === "source" ? some(item.memories, "memory", "memories") : null;
}

/** What a copy holds, in words. */
export function copySize({ memories, sources, notes, artifacts, facts }: Partial<WorkspaceCopy["counts"]>): string {
  const parts = [
    memories && some(memories, "memory", "memories") + (sources ? ` from ${some(sources, "source")}` : ""),
    notes && some(notes, "note"), artifacts && some(artifacts, "Artifact"), facts && some(facts, "fact"),
  ].filter(Boolean);
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : String(parts[0] ?? "nothing");
}

/**
 * Approve or decline a copy to another workspace that an agent prepared (ADR
 * 0678). The person sees every item it would take and can untick what does
 * not belong; the approval names this very list (`seal`), so one that changed
 * meanwhile is refused. The originals stay either way.
 */
export function WorkspaceCopyApproval({ copy, onAnswered, className }: {
  copy: WorkspaceCopy; onAnswered?: (now: WorkspaceCopy) => void; className?: string;
}) {
  const api = useApi();
  const [left, setLeft] = useState<ReadonlySet<number>>(new Set());
  const [all, setAll] = useState(false);
  const [sending, setSending] = useState(false);
  const [answered, setAnswered] = useState<WorkspaceCopy>();
  const { counts, items } = copy;
  const failed = copy.state === "failed";
  const taken = items.length - left.size;

  async function answer(approve: boolean) {
    if (sending) return;
    setSending(true);
    try {
      const now = approve ? await api.approveWorkspaceCopy(copy.id, copy.seal, [...left]) : await api.declineWorkspaceCopy(copy.id);
      setAnswered(now);
      if (approve) toast.success(`Copying to ${copy.to}`, { description: "It runs in the background. The originals stay where they are." });
      else toast.success(failed ? "Put away" : "Declined", { description: failed ? "What was copied stays." : "Nothing was copied." });
      onAnswered?.(now);
    } catch (e) {
      toast.error(approve ? "Not approved" : "Not declined", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setSending(false);
    }
  }

  if (answered) return <p className={cn("text-xs text-muted-foreground", className)}>{answered.state === "declined" ? "Declined." : `Copying to ${copy.to}…`}</p>;

  return (
    <div className={cn("grid gap-2", className)} data-testid="workspace-copy">
      <p className="text-xs text-muted-foreground">
        {copySize(counts)} from <span className="font-medium text-foreground">{copy.from}</span> to{" "}
        <span className="font-medium text-foreground">{copy.to}</span>
        {copy.target_exists ? counts.existing ? `, which has ${counts.existing.toLocaleString()} of them already` : "" : ", a new workspace"}.
        {" "}The originals stay.
      </p>
      {copy.reaches.length > 0 && (
        <p className="text-xs font-medium text-amber-700 dark:text-amber-400">
          {copy.to} syncs with {copy.reaches.join(", ")}: what you copy goes there too.
        </p>
      )}
      <ul className="grid gap-1" aria-label={`What would be copied to ${copy.to}`}>
        {(all ? items : items.slice(0, SHOWN)).map((item) => {
          const id = `${copy.id}-${item.n}`;
          return (
            <li key={item.n} className="flex items-start gap-2 text-xs">
              <Checkbox id={id} className="mt-px" checked={!left.has(item.n)} disabled={sending} onCheckedChange={(on) => setLeft((now) => {
                const next = new Set(now);
                if (on) next.delete(item.n); else next.add(item.n);
                return next;
              })} />
              <label htmlFor={id} className="min-w-0 flex-1 break-words">
                <span className="text-muted-foreground">{KIND[item.kind]}</span> {item.title}
                <span className="text-muted-foreground">
                  {item.project && item.project !== item.title && ` · ${item.project}`}{size(item) && ` · ${size(item)}`}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {items.length > SHOWN && (
        <Button variant="link" size="xs" className="justify-self-start px-0" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${items.length}`}
        </Button>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        <Button size="sm" disabled={sending || !taken} onClick={() => void answer(true)}>
          <Check aria-hidden /> {failed ? "Try again" : left.size ? `Copy ${taken} of ${items.length}` : items.length === 1 ? "Copy it" : `Copy all ${items.length}`}
        </Button>
        <Button size="sm" variant="outline" disabled={sending} onClick={() => void answer(false)}>
          <X aria-hidden /> {failed ? "Put away" : "Decline"}
        </Button>
      </div>
    </div>
  );
}

/** The same decision in a chat, under the reply that asked for it, and then how the copy went. */
export function WorkspaceCopyCard({ id }: { id: string }) {
  const api = useApi();
  const [copy, setCopy] = useState<WorkspaceCopy>();
  const [problem, setProblem] = useState("");
  const read = useCallback(() => api.getWorkspaceCopy(id).then((now) => { setCopy(now); setProblem(""); },
    (e) => setProblem(e instanceof Error ? e.message : String(e))), [api, id]);
  const open = !copy ? !problem : copy.state === "waiting" || copy.state === "copying" || copy.state === "failed";
  const pace = copy?.state === "copying" ? 1500 : 5000;
  useEffect(() => { void read(); }, [read]);
  useEffect(() => {
    if (!open) return;
    const timer = setInterval(() => { if (!document.hidden) void read(); }, pace);
    return () => clearInterval(timer);
  }, [open, pace, read]);

  if (!copy) return problem ? <p className="text-xs text-muted-foreground">This copy can no longer be read here.</p> : null;
  return (
    <section aria-label={`Copy to workspace ${copy.to}`} className="rounded-xl border bg-card p-3 text-sm">
      <h3 className="font-medium">Copy “{copy.subject}” to {copy.target_exists ? "" : "a new "}workspace {copy.to}</h3>
      {copy.state === "failed" && <p role="alert" className="mt-1 text-xs text-destructive">It stopped: {copy.result.error}</p>}
      {copy.state === "waiting" || copy.state === "failed"
        ? <WorkspaceCopyApproval key={copy.seal} copy={copy} onAnswered={setCopy} className="mt-2" />
        : <p role="status" className="mt-1 text-xs text-muted-foreground">{outcome(copy)}</p>}
    </section>
  );
}

function outcome({ state, to, result }: WorkspaceCopy): React.ReactNode {
  if (state === "copying") return <>Copying… <Link href="/queue/" className="underline underline-offset-2">Follow it in the queue</Link></>;
  if (state === "declined") return "Declined. Nothing was copied.";
  if (state !== "done") return "The agent is still choosing what to copy.";
  const all = copySize({ memories: result.memories, notes: result.notes, artifacts: result.artifacts, facts: result.facts });
  return `Copied ${all} to ${to}.${result.left?.length ? ` Left out: ${result.left.join("; ")}.` : ""}`;
}
