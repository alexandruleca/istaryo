"use client";

import { useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAgentsWindow } from "@/lib/agents-window";
import { useLocalData } from "@/lib/data-source";
import { cn } from "@/lib/utils";

/** The longest reason the API keeps (permission_prompts.ANSWER_CHARS). */
export const WHY_CHARS = 2000;

/**
 * The optional "Why?" beside the controls that answer an agent (ADR 0703).
 * `word` goes after the last of them and `field` opens below them all, so
 * none of them moves. The reason goes with whichever answer is given next;
 * Enter in the field gives none, and nothing waits for a reason.
 */
export function useWhy({ hint, disabled }: { hint: string; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const word = useRef<HTMLButtonElement>(null);
  const id = useId();
  return {
    open,
    /** The reason to send with an answer; undefined without one. */
    why: (open && text.trim()) || undefined,
    word: (
      <Button ref={word} type="button" size="xs" variant="ghost" aria-expanded={open} aria-controls={open ? id : undefined} disabled={disabled}
        title="Say why, if you like" className="font-normal text-muted-foreground" onClick={() => setOpen(!open)}>Why?</Button>
    ),
    field: open && (
      <div id={id} className="grid gap-1">
        <Input autoFocus value={text} onChange={(e) => setText(e.target.value)} aria-label="Why (optional)" aria-describedby={`${id}-hint`}
          placeholder="Why (optional)" maxLength={WHY_CHARS} className="h-8 text-xs" onKeyDown={(e) => {
            if (e.key === "Enter") e.preventDefault();
            else if (e.key === "Escape") { e.preventDefault(); setOpen(false); word.current?.focus(); }
          }} />
        <p id={`${id}-hint`} className="text-[11px] text-muted-foreground">{hint}</p>
      </div>
    ),
  };
}

/** For the notice that an answer was given without a reason: a button that opens the decision to add one. Not on the
 * phone, which has no Decisions page, nor in the desktop app's Agents window, which has no way back from it. */
export function useAddWhy(): (decision: string | undefined) => { duration: number; action: { label: string; onClick: () => void } } | undefined {
  const router = useRouter();
  const phone = useLocalData() !== null;
  const agentsWindow = useAgentsWindow();
  return (decision) => (!decision || phone || agentsWindow ? undefined : {
    duration: 8000,
    action: { label: "Add why", onClick: () => router.push(`/decisions/?why=${encodeURIComponent(decision)}`) },
  });
}

/** The person's reason, set apart as their own words. */
export function Quote({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("flex items-start gap-1 border-l-2 border-foreground/25 pl-2.5", className)} {...props} />;
}
