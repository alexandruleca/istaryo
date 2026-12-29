"use client";

import { useId, useRef, useState } from "react";
import Link from "next/link";
import { Check, CheckCheck, ChevronDown, MessageSquarePlus, MessagesSquare, Pencil, Sparkles, Trash2, Wrench, X } from "lucide-react";
import { toast } from "sonner";
import { useOpenTask } from "@/components/home/needs-you";
import { clockTime, dayLabel, Timestamp } from "@/components/timestamp";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { deleteDecision, explainDecision, type Decision, type DecisionQuestion } from "@/lib/api";
import { useUiMode } from "@/lib/ui-mode";
import { useActiveWorkspace } from "@/lib/use-cached";
import { cn } from "@/lib/utils";
import { answeredWhere, asker, LEARNED, LEARNED_TAB, sentences } from "./words";
import { Quote, WHY_CHARS } from "./why-field";

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

export type EntryProps = {
  now: Date;
  /** The decision whose reason is being written, one at a time. */
  editing: string | null;
  onEditing: (id: string | null) => void;
  onExplained: (id: string, reason: { why: string; why_at: number | null }) => void;
  onDeleted: (d: Decision) => void;
};

function OutcomeIcon({ d }: { d: Decision }) {
  const [Icon, tone] = d.source === "mend" ? [Wrench, "text-warning"] as const
    : d.outcome === "deny" || d.outcome === "skip" ? [X, d.source === "request" ? "text-destructive" : "text-muted-foreground"] as const
    : d.source !== "request" ? [MessagesSquare, "text-muted-foreground"] as const
    : [d.outcome === "allow" ? Check : CheckCheck, "text-muted-foreground"] as const;
  return <Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", tone)} />;
}

// ── The reason ───────────────────────────────────────────────────

/** Write or change the reason in place. Enter saves; an empty one takes it away. */
function WhyEditor({ d, onExplained, onClose }: { d: Decision; onExplained: EntryProps["onExplained"]; onClose: () => void }) {
  const [draft, setDraft] = useState(d.why);
  const [saving, setSaving] = useState(false);
  const id = useId();
  const emptied = !!d.why && !draft.trim();
  async function save() {
    if (saving) return;
    if (draft.trim() === d.why) { onClose(); return; }
    setSaving(true);
    try {
      onExplained(d.id, await explainDecision(d.id, draft.trim()));
      onClose();
    } catch (e) {
      toast.error("Your reason was not kept", { description: message(e) });
      setSaving(false);
    }
  }
  return (
    <form className="mt-1.5 grid gap-1.5" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <label htmlFor={id} className="sr-only">Why you decided this</label>
      <Textarea id={id} value={draft} autoFocus maxLength={WHY_CHARS} aria-describedby={`${id}-hint`} className="min-h-14 bg-background text-sm"
        placeholder="Why? One sentence is enough." onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => {
          if (e.key === "Escape") { e.preventDefault(); onClose(); }
          else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void save(); }
        }} />
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Button type="submit" size="xs" disabled={saving}><Check aria-hidden />{emptied ? "Take it away" : "Save"}</Button>
        <Button type="button" size="xs" variant="ghost" onClick={onClose}>Cancel</Button>
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {emptied && d.learned ? "What was learned from it stays." : "Kept with the decision. The agent that asked is not told."}
        </p>
      </div>
    </form>
  );
}

/** The person's reason with a pencil, or the button to add one. */
function Why({ d, quiet, now, editing, onEditing, onExplained }: { d: Decision; quiet: boolean } & EntryProps) {
  const button = useRef<HTMLButtonElement>(null);
  if (editing === d.id) {
    return <WhyEditor d={d} onExplained={onExplained} onClose={() => { onEditing(null); requestAnimationFrame(() => button.current?.focus()); }} />;
  }
  const edit = { ref: button, onClick: () => onEditing(d.id) };
  if (d.why) {
    return (
      <Quote className="mt-1.5">
        <p className="min-w-0 text-sm leading-relaxed text-pretty break-words whitespace-pre-line">
          “{d.why}”{d.why_at !== null && <>{" "}<Timestamp seconds={d.why_at} now={now} text={`added ${dayLabel(d.why_at, now)}`} className="text-xs whitespace-nowrap text-muted-foreground" /></>}
        </p>
        <Button {...edit} variant="ghost" size="icon-xs" className="shrink-0 text-muted-foreground" aria-label="Change why"><Pencil aria-hidden /></Button>
      </Quote>
    );
  }
  return quiet ? null : (
    <Button {...edit} variant="ghost" size="xs" className="mt-1 -ml-2 text-muted-foreground"><MessageSquarePlus aria-hidden />Add why</Button>
  );
}

// ── What was learned, and deleting ───────────────────────────────

/** What was learned from a decision, as one line that opens its list in Core memories. */
function LearnedLine({ learned }: { learned: NonNullable<Decision["learned"]> }) {
  const { simple } = useUiMode();
  const page = simple ? "About you" : "Core memories";
  return (
    <Link href={`/core/#${LEARNED_TAB[learned.state]}`} title={`Open ${page}`}
      className="mt-1.5 flex w-fit max-w-full items-start gap-1.5 rounded text-xs text-muted-foreground underline-offset-2 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring/50">
      <Sparkles aria-hidden className="mt-0.5 size-3 shrink-0" />
      <span className="min-w-0 break-words">
        {learned.state !== "recorded" ? <>{LEARNED[learned.state]}: <span className="text-foreground">{learned.text}</span></>
          : learned.times > 1 ? `Recorded in ${page}: you decided the same ${learned.times} times` : `Recorded in ${page}`}
      </span>
    </Link>
  );
}

/** Delete, asked first: what goes, and what stays. */
function DeleteButton({ d, onDeleted }: { d: Decision; onDeleted: EntryProps["onDeleted"] }) {
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const { simple } = useUiMode();
  async function remove() {
    setDeleting(true);
    try {
      await deleteDecision(d.id);
      setOpen(false);
      onDeleted(d);
      toast.success("Decision deleted");
    } catch (e) {
      toast.error("The decision was not deleted", { description: message(e) });
    } finally {
      setDeleting(false);
    }
  }
  return (
    <>
      <Button variant="ghost" size="icon-xs" aria-label="Delete this decision" title="Delete this decision"
        className="text-muted-foreground hover:text-destructive" onClick={() => setOpen(true)}><Trash2 aria-hidden /></Button>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this decision?</AlertDialogTitle>
            <AlertDialogDescription>
              {d.task ? "It leaves this page, and nothing more is learned from it on this device. The task keeps your answer in its history."
                : "What was asked, your answer and your reason are deleted from this device."}
              {d.learned && ` What was learned from it stays in ${simple ? "About you" : "Core memories"}, where you can retire it.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <Button variant="destructive" disabled={deleting} onClick={() => void remove()}>Delete</Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

// ── All of it ────────────────────────────────────────────────────

/** One option, or the answer they typed, as it was offered: which was recommended and which the person chose. */
function Choice({ label, detail, mine, notes }: { label: string; detail?: string; mine: boolean; notes: string[] }) {
  return (
    <li className={cn("flex items-start gap-2 rounded-lg border px-2.5 py-2", mine ? "border-foreground/40 bg-muted" : "border-border")}>
      <span aria-hidden className={cn("mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full border", mine ? "border-primary bg-primary text-primary-foreground" : "border-input")}>
        {mine && <Check className="size-3" />}
      </span>
      <span className="min-w-0 flex-1 break-words">
        <span className={cn("text-sm", mine && "font-medium")}>{label}</span>
        {detail && <span className="block text-xs text-muted-foreground">{detail}</span>}
      </span>
      {notes.length > 0 && <span className={cn("shrink-0 text-xs leading-5", mine ? "font-medium" : "text-muted-foreground")}>{notes.join(" · ")}</span>}
    </li>
  );
}

function Question({ question }: { question: DecisionQuestion }) {
  return (
    <div className="grid gap-2">
      <p className="text-sm leading-relaxed break-words">{question.question}</p>
      <ul aria-label="Its options" className="grid gap-1.5">
        {question.options.map((option, i) => {
          const mine = question.chose.includes(i);
          return <Choice key={i} label={option.label} detail={option.detail} mine={mine} notes={[
            ...(mine ? ["You chose this"] : []), ...(question.recommended.includes(i) ? ["Recommended"] : []),
            ...(question.mend === i ? ["Mend chose this"] : []),
          ]} />;
        })}
        {question.said && <Choice label={question.said} mine notes={["In your words"]} />}
      </ul>
    </div>
  );
}

/** All that was asked and answered, with who asked, where and when. */
function Details({ d, id }: { d: Decision; id: string }) {
  const openTask = useOpenTask();
  const { board } = useUiMode();
  const elsewhere = useActiveWorkspace() !== d.workspace;
  const where = answeredWhere(d);
  return (
    <div id={id} className="mt-2 grid gap-3 rounded-lg border bg-background p-3">
      {d.questions.map((question, i) => <Question key={i} question={question} />)}
      {!d.questions.length && d.asked && <p className="text-sm leading-relaxed break-words">{d.source === "mend" && "Mend had decided: "}{d.asked}</p>}
      {d.command && <pre className="max-h-60 overflow-auto rounded-md bg-muted/70 px-2.5 py-2 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap">{d.command}</pre>}
      <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-muted-foreground">
        {d.task ? <>
          <span>On{" "}
            {elsewhere || !board ? <span className="font-mono">{d.task.id}</span>
              : <button type="button" className="rounded font-mono underline underline-offset-2 outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50" onClick={() => openTask(d.task!.id)}>{d.task.id}</button>}
            {" "}{d.task.title}{elsewhere && `, in the workspace ${d.workspace}`}</span>
        </> : <span>{asker(d)} asked{d.tool && d.source === "request" && ` to use ${d.tool}`}</span>}
        {where && <><span aria-hidden>·</span><span>{where}</span></>}
        <span aria-hidden>·</span><span>{new Date(d.at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</span>
      </p>
    </div>
  );
}

// ── An entry ─────────────────────────────────────────────────────

/** One decision: what the person did as a sentence that opens all of it, their reason, and what was learned from it. */
export function Entry({ d, folded = false, ...props }: { d: Decision; /** Among the routine ones: a line each. */ folded?: boolean } & EntryProps) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const said = sentences(d);
  const spoke = said.some((s) => s.verb === "Answered");
  const several = said.length > 1;
  const under = open || several ? null
    : said[0]?.asked ? <>{asker(d)} asked: {said[0].asked}</>
    : d.source === "mend" ? <>{d.said && <span className="text-foreground">Wanted instead: “{d.said}” </span>}Mend had decided: {d.asked}</>
    : d.source === "request" && said[0]?.code ? d.asked : null;
  return (
    <li data-decision={d.id} className={cn("grid grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-2.5 px-3 text-sm", folded ? "py-2" : "py-3")}>
      <OutcomeIcon d={d} />
      <button type="button" data-open-decision aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)}
        className="grid w-full min-w-0 gap-1 rounded text-left leading-snug break-words outline-none focus-visible:ring-2 focus-visible:ring-ring/50">
        {said.map((sentence, i) => (
          <span key={i} className="min-w-0">
            <span className="text-muted-foreground">{sentence.verb} </span>
            <span className={cn("font-medium", sentence.code && "font-mono text-[13px]")}>{sentence.what}</span>
            {sentence.over && <span className="text-muted-foreground"> {sentence.over}</span>}
            {several && sentence.asked && !open && <span className="mt-0.5 line-clamp-2 text-xs leading-relaxed text-muted-foreground">{asker(d)} asked: {sentence.asked}</span>}
          </span>
        ))}
      </button>
      <div className="-my-0.5 flex items-center gap-1 text-xs text-muted-foreground tabular-nums">
        {d.project && <span className="max-w-40 truncate max-sm:hidden">{d.project} ·</span>}
        <Timestamp seconds={d.at} now={props.now} text={clockTime(d.at)} />
        <DeleteButton d={d} onDeleted={props.onDeleted} />
      </div>
      <div className="col-span-2 col-start-2 min-w-0">
        {(under || d.project) && !open && (
          <p className={cn("mt-0.5 line-clamp-2 text-xs leading-relaxed break-words text-muted-foreground", !under && "sm:hidden")}>
            {d.project && <span className="sm:hidden">{d.project}{under && " · "}</span>}{under}
          </p>
        )}
        {open && <Details d={d} id={id} />}
        <Why d={d} quiet={(folded || spoke || !!d.said) && !open} {...props} />
        {d.learned && <LearnedLine learned={d.learned} />}
      </div>
    </li>
  );
}

/** A day's routine allows as one line, which opens to them all. */
export function Routine({ items, ...props }: { items: Decision[] } & EntryProps) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const shown = open || items.some((d) => d.id === props.editing);
  return (
    <li>
      <button type="button" aria-expanded={shown} aria-controls={shown ? id : undefined} onClick={() => setOpen(!shown)}
        className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-muted-foreground outline-none hover:bg-muted/50 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:ring-inset">
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 transition-transform", !shown && "-rotate-90")} />
        <span className="shrink-0 font-medium">{items.length} routine {items.length === 1 ? "allow" : "allows"}</span>
        {!shown && <span className="min-w-0 truncate">{items.map((d) => sentences(d)[0].what).join(" · ")}</span>}
      </button>
      {shown && <ul id={id} aria-label="Routine allows" className="divide-y divide-border border-t bg-background/60">
        {items.map((d) => <Entry key={d.id} d={d} folded {...props} />)}
      </ul>}
    </li>
  );
}
