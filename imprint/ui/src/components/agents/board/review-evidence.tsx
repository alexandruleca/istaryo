"use client";

import { ChevronDown, ExternalLink } from "lucide-react";
import { Timestamp } from "@/components/timestamp";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import type { EvidenceCheck, ReviewEvidence as Evidence } from "@/lib/api";
import { cn } from "@/lib/utils";

const link = "inline-flex items-center gap-1 rounded text-primary underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring/50";
/** The states that ask somebody to look before anything merges. */
const LOOK = new Set(["failed", "new_commit", "approval_withdrawn", "unreviewed", "held", "ended", "no_checks", "unknown", "offline"]);
/** Checks listed before "All checks": the ones somebody may have to act on. */
const SETTLED = new Set(["passed", "skipped", "neutral"]);

const short = (commit: string | null | undefined) => commit?.slice(0, 7) ?? "";

/** What a Task's review and checks rest on, for reading only (ADR 0660): the next step and its owner, then
 * each piece with its revision and its source. It offers links and no action, so nothing here approves work.
 * `folded` keeps the pieces behind a button, for a list of Tasks and for simple mode. */
export function ReviewEvidence({ evidence, now, folded = false, className }: {
  evidence: Evidence; now: Date; folded?: boolean; className?: string;
}) {
  const { next } = evidence;
  const pieces = evidence.checks && <Pieces evidence={evidence} now={now} />;
  return (
    <div className={cn("@container grid gap-2 rounded-lg border border-border p-3 text-sm", className)} data-evidence={next.state}>
      <div className={cn("border-l-2 pl-2.5", next.state === "passed" || next.state === "landed" ? "border-success"
        : next.state === "failed" ? "border-destructive" : LOOK.has(next.state) ? "border-warning" : "border-border")}>
        <p className="font-medium break-words">{next.label}</p>
        <p className="text-xs break-words text-muted-foreground">{next.advice}</p>
        <p className="mt-0.5 text-xs break-words text-muted-foreground"><span className="text-foreground">Next: {next.owner}.</span> {next.reason}</p>
      </div>
      {pieces && (folded ? (
        <Collapsible>
          <CollapsibleTrigger className="group flex items-center gap-1 rounded text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
            Revisions and checks <ChevronDown aria-hidden className="size-3.5 transition-transform group-data-[panel-open]:rotate-180" />
          </CollapsibleTrigger>
          <CollapsibleContent className="pt-2">{pieces}</CollapsibleContent>
        </Collapsible>
      ) : pieces)}
      <p className="text-xs text-muted-foreground">
        {evidence.observed_at ? <>Observed on GitHub <Timestamp seconds={evidence.observed_at} now={now} /> · </> : "Nothing observed on GitHub · "}
        No decisions or changes are made here.
      </p>
    </div>
  );
}

function Pieces({ evidence, now }: { evidence: Evidence; now: Date }) {
  const { head, base, pull, review, earlier = [], approval, checks, native, reported = [], independence, landed } = evidence;
  const open = checks?.items.filter((item) => !SETTLED.has(item.outcome)) ?? [];
  const settled = checks?.items.filter((item) => SETTLED.has(item.outcome)) ?? [];
  return (
    <dl className="grid gap-x-3 text-xs @sm:grid-cols-[auto_minmax(0,1fr)] @sm:gap-y-2">
      <Piece name="Current head" source={head?.source} more={pull && (
        <a href={pull.url} target="_blank" rel="noopener noreferrer" className={cn(link, "flex w-fit")}>
          <ExternalLink aria-hidden className="size-3" />Pull request #{pull.number}{pull.draft && " (draft)"}</a>
      )}>
        {head ? <span title={head.commit}>{head.text}</span> : "No revision recorded"}
      </Piece>
      {base && <Piece name="Base" source={base.source} more={<Notes notes={base.notes} />}>{base.text}</Piece>}
      <Piece name="Review" source={review?.source} more={<>
        {approval && <span className="block">{approval.text}{approval.stale && ", stale"}</span>}
        {earlier.map((past) => (
          <span key={past.at} className="block text-muted-foreground">Before: {past.outcome} {short(past.commit)}, by {past.by}</span>
        ))}
      </>}>
        {review ? <>{review.text}, by {review.by}, <Timestamp seconds={review.at} now={now} /></> : "No verdict recorded"}
      </Piece>
      <Piece name="PR checks" source={checks?.source} more={<>
        {open.length > 0 && <CheckList checks={open} />}
        {settled.length > 0 && (
          <details className="mt-1">
            <summary className="w-fit cursor-pointer rounded text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
              {open.length ? "Other checks" : "All checks"} ({settled.length})</summary>
            <CheckList checks={settled} />
          </details>
        )}
        <Notes notes={checks?.notes} />
      </>}>
        {checks?.text}{checks?.commit && <> on {short(checks.commit)}{!checks.current && ", not the current head"}</>}
      </Piece>
      <Piece name="Native coverage" source={native && checks?.commit ? "from the checks' names" : undefined} more={<Notes notes={native?.notes} />}>
        {native?.text}
      </Piece>
      <Piece name="Reported checks">
        {reported.length === 0 ? "None reported" : (
          <ul className="grid gap-1">
            {reported.map((check, index) => (
              <li key={index} className={cn("break-words", !check.current && "text-muted-foreground")}>
                <Check check={check} />{check.platform && ` (${check.platform})`}
                <span className="block text-muted-foreground">
                  {check.source} · {check.commit ? `on ${short(check.commit)}${check.current ? "" : ", an earlier revision"}` : "no revision recorded"} · <Timestamp seconds={check.at} now={now} />
                </span>
              </li>
            ))}
          </ul>
        )}
      </Piece>
      <Piece name="Independence">{independence?.text}</Piece>
      {landed && <Piece name="Landed as" source={landed.source}><span title={landed.commit}>{landed.text}</span></Piece>}
    </dl>
  );
}

/** One fact with where it came from, then what else belongs to it. In a narrow place its name stands above it. */
function Piece({ name, source, more, children }: { name: string; source?: string; more?: React.ReactNode; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="min-w-0 pb-2 break-words @sm:pb-0">
        {children}{source && <span className="text-muted-foreground"> · {source}</span>}{more}
      </dd>
    </>
  );
}

function Notes({ notes = [] }: { notes?: string[] }) {
  return notes.map((note) => <span key={note} className="block text-muted-foreground">{note}</span>);
}

function CheckList({ checks }: { checks: EvidenceCheck[] }) {
  return <ul className="mt-1 grid gap-0.5">{checks.map((check, index) => <li key={index} className="break-words"><Check check={check} /></li>)}</ul>;
}

function Check({ check }: { check: EvidenceCheck }) {
  return (
    <>
      <span className={cn("font-medium", check.outcome === "failed" && "text-destructive")}>{check.outcome}</span>{" "}
      {check.url ? <a href={check.url} target="_blank" rel="noopener noreferrer" className={link}>{check.name}</a> : check.name}
    </>
  );
}
