"use client";

import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { ArrowRight, Bot, ChevronDown, CircleAlert, CircleHelp, Clock, Copy, ExternalLink, Eye, FolderCheck, Forward, GitMerge, Hand, MessageSquare, MessagesSquare, Plug, RotateCw, UserRound, Wrench, X, type LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Timestamp } from "@/components/timestamp";
import { useNow } from "@/components/home/activity";
import type { NeedsYouList, NeedsYouRow } from "@/lib/api";
import { useApi, useLocalData } from "@/lib/data-source";
import { PromptAnswer } from "@/components/agents/prompt-answer";
import { QuestionAnswer } from "@/components/agents/question-answer";
import { WorkspaceApproval } from "@/components/agents/workspace-approval";
import { WorkspaceCopyApproval } from "@/components/agents/workspace-copy";
import { ConnectorChangeApproval } from "@/components/agents/connector-change";
import { MendDigestLines, openMendLog } from "@/components/agents/mend";
import { MendLine } from "@/components/agents/mend-line";
import { ReviewEvidence } from "@/components/agents/board/review-evidence";
import { WhyYou } from "@/components/agents/mend-settled";
import { useUiMode } from "@/lib/ui-mode";
import { useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";

const FOLD_KEY = "imprint.board.needs-you-folded";
// The Board list's fold, kept in this browser, and in memory when storage is unavailable.
const foldListeners = new Set<() => void>();
let foldedInMemory = false;
function readFolded(): boolean {
  try { return window.localStorage.getItem(FOLD_KEY) === "1"; } catch { return foldedInMemory; }
}
function subscribeFolded(notify: () => void) {
  foldListeners.add(notify);
  return () => { foldListeners.delete(notify); };
}
function writeFolded(next: boolean) {
  foldedInMemory = next;
  try { window.localStorage.setItem(FOLD_KEY, next ? "1" : "0"); } catch { /* kept in memory */ }
  foldListeners.forEach((notify) => notify());
}

type Kind = NeedsYouRow["kind"];
/** Each reason: its icon, what one row of it is, and the filter's name for them, in the order the filters show;
 * `one` is that name after a 1, where it differs. */
export const KINDS: Record<Kind, { icon: LucideIcon; label: string; plural: string; one?: string }> = {
  answer: { icon: CircleHelp, label: "Waiting for your answer", plural: "Answers", one: "Answer" },
  question: { icon: MessagesSquare, label: "Question for you", plural: "Questions", one: "Question" },
  workspace: { icon: FolderCheck, label: "Workspace to approve", plural: "Workspaces", one: "Workspace" },
  copy: { icon: Copy, label: "Copy to approve", plural: "Copies", one: "Copy" },
  change: { icon: Plug, label: "Change to approve", plural: "Changes", one: "Change" },
  comment: { icon: MessageSquare, label: "Comment for you", plural: "Comments", one: "Comment" },
  assigned: { icon: UserRound, label: "Assigned to you", plural: "Assigned" },
  review: { icon: Eye, label: "To review", plural: "To review" },
  fed: { icon: Hand, label: "Waiting for your move", plural: "Your move" },
  stale: { icon: Clock, label: "Stale", plural: "Stale" },
  blocker: { icon: Hand, label: "Waiting for a blocker to land", plural: "Blockers", one: "Blocker" },
  blocker_cycle: { icon: CircleAlert, label: "Blocker cycle", plural: "Blocker cycles", one: "Blocker cycle" },
  merge: { icon: GitMerge, label: "Ready to merge", plural: "To merge" },
  landing: { icon: GitMerge, label: "Waiting to land", plural: "Waiting to land" },
  symptom: { icon: Bot, label: "Symptom", plural: "Symptoms", one: "Symptom" },
  digest: { icon: Wrench, label: "Mend digest", plural: "Mend digests", one: "Mend digest" },
  dispatcher: { icon: Bot, label: "Dispatcher", plural: "Dispatcher" },
};
export const KIND_ORDER = Object.keys(KINDS) as Kind[];
/** What an agent asks and the person decides right in the list. */
const DECIDED: Kind[] = ["workspace", "copy", "change"];

/** What a count of a reason says after its number: "1 answer", "2 answers", "1 assigned". */
function counted(kind: Kind, count: number): string {
  const { plural, one = plural } = KINDS[kind];
  return (count === 1 ? one : plural).toLowerCase();
}

/** Dismissing a folder, a copy or a change declines it on its own device. Ranyar only reads
 * the other device-only rows, too. Its agents still have their own dismissal. */
export function canDismiss(row: NeedsYouRow, phone: boolean): boolean {
  return !(DECIDED.includes(row.kind) && row.device) && !(phone && row.remote);
}

/** One Task's rows together (or one row without a Task), newest first (ADR 0248). */
export type NeedsYouEntry = {
  key: string; task: string | null; title: string; workspace: string; project: string | null;
  rows: NeedsYouRow[]; since: number | null; kinds: Kind[];
  /** Mend looks at every one of its rows first, so it does not count as waiting yet (ADR 0497). */
  looking: boolean;
  /** One line on why it needs the person, from Mend or the boundary it keeps. */
  why: string | null;
};

/** The rows grouped by Task, so a Task with three comments and an assignment
 * is one entry. Agents waiting for an answer come first, as they are blocked;
 * then the newest. */
export function groupNeedsYou(rows: NeedsYouRow[]): NeedsYouEntry[] {
  const byKey = new Map<string, NeedsYouRow[]>();
  for (const row of rows) {
    const key = `${row.workspace}\u0000${row.task ?? row.id}`;
    byKey.set(key, [...(byKey.get(key) ?? []), row]);
  }
  const entries = [...byKey.entries()].map(([key, list]): NeedsYouEntry => {
    const sorted = [...list].sort((a, b) => (b.since ?? 0) - (a.since ?? 0));
    const first = sorted[0];
    return {
      key, task: first.task, title: first.title, workspace: first.workspace,
      project: sorted.find((r) => r.project)?.project ?? null, rows: sorted, since: first.since,
      kinds: KIND_ORDER.filter((k) => sorted.some((r) => r.kind === k)),
      looking: sorted.every((r) => r.mend?.state === "looking"), why: sorted.find((r) => r.mend?.why)?.mend?.why ?? null,
    };
  });
  // An agent waiting for an answer, or to change something in a connector, is blocked now; a Task's Question holds its work (ADR 0256).
  // Waiting-to-land entries older than a day come next (ADR 0288).
  const blocked = (e: NeedsYouEntry) => (
    e.kinds.includes("answer") || e.kinds.includes("change") ? 0
      : e.kinds.includes("question") ? 1
        : e.rows.some((r) => r.kind === "landing" && r.escalated) ? 2
          : 3
  );
  return entries.sort((a, b) => blocked(a) - blocked(b) || (b.since ?? 0) - (a.since ?? 0));
}

/** The reasons Ready for pickup ends (ADR 0266); a Task in Review that no device reviews still waits. */
const PICKUP_CLEARS: Kind[] = ["comment", "assigned", "fed", "stale"];
/** Whether an entry can be handed back to agents from the list: a Task of the workspace on show, waiting for a reason pickup ends. */
export function canPickUp(entry: NeedsYouEntry, here: string | null): boolean {
  return !!entry.task && (!here || entry.workspace === here) && entry.kinds.some((k) => PICKUP_CLEARS.includes(k));
}

/** Open a Task where the person works on it: the desktop app's Agents window, else the Board on this page. */
export function useOpenTask() {
  const router = useRouter();
  return (id: string | null) => {
    if (!id) { router.push("/agents/#board"); return; }
    if (window.electronAPI?.openAgents) window.electronAPI.openAgents(id);
    else router.push(`/agents/?task=${encodeURIComponent(id)}#board`);
  };
}

/**
 * The Needs-you list (ADR 0241), shared by Home, the Board and the Agents
 * page's tab, which each read the same cached answer: its rows without those
 * the person just dismissed, grouped into entries, and a dismissal of one
 * entry or many through one call, whatever workspaces they belong to (ADR 0248).
 * `entries` wait for the person; `looking` are those Mend looks at first (ADR 0497).
 */
export function useNeedsYou() {
  const api = useApi();
  const { board } = useUiMode();
  // A failed or slow answer is tried again at the list's own pace, not every few seconds.
  const list = useCached<NeedsYouList>("tasks-needs-you", () => api.getNeedsYou(),
    { refreshInterval: 15_000, retryMs: 15_000, persist: false, revalidateOnPrompts: true });
  const [gone, setGone] = useState<Set<string>>(new Set());
  // An older API answers without the list: nothing to show.
  const ready = !!list.data && Array.isArray(list.data.rows);
  const rows = ready ? list.data!.rows.filter((row) => !gone.has(row.id) && (board || row.kind === "answer" || DECIDED.includes(row.kind))) : [];

  /** Dismiss rows in one call; true once every one is dismissed, false when the call failed and they are back. */
  async function dismiss(dropped: NeedsYouRow[]): Promise<boolean> {
    if (!dropped.length) return false;
    const ids = dropped.map((row) => row.id);
    setGone((before) => new Set([...before, ...ids]));
    try {
      await (dropped.length === 1 ? api.dismissNeedsYou(dropped[0]) : api.dismissNeedsYouRows(dropped));
      void list.refresh();
      return true;
    } catch (e) {
      setGone((before) => { const after = new Set(before); ids.forEach((id) => after.delete(id)); return after; });
      toast.error("Not dismissed", { description: e instanceof Error ? e.message : String(e) });
      return false;
    }
  }

  /** Ready for pickup (ADR 0266): the Task goes back to agents, and what it waited for the person for ends. */
  async function pickup(entry: NeedsYouEntry) {
    if (!entry.task) return;
    const ids = entry.rows.filter((row) => PICKUP_CLEARS.includes(row.kind)).map((row) => row.id);
    setGone((before) => new Set([...before, ...ids]));
    try {
      const { task } = await api.readyForPickup(entry.task);
      toast.success(`${task.id} is ready for pickup`, {
        description: task.status === "review" ? "It stays in Review for an agent to review." : "Agents can take it again.",
      });
      void list.refresh();
    } catch (e) {
      setGone((before) => { const after = new Set(before); ids.forEach((id) => after.delete(id)); return after; });
      toast.error("Not handed back", { description: e instanceof Error ? e.message : String(e) });
    }
  }

  const grouped = groupNeedsYou(rows);
  return {
    mend: list.data?.mend,
    ready, rows, entries: grouped.filter((e) => !e.looking), looking: grouped.filter((e) => e.looking), here: list.data?.workspace ?? null, dismiss, pickup, refresh: list.refresh,
    // Why there is nothing to show yet, and whether a new request is on its way.
    error: ready ? undefined : list.error, retrying: list.loading,
  };
}

/** The list could not be read: what went wrong, and a way to try again now. */
export function NeedsYouError({ error, retrying, onRetry, className }: {
  error: Error; retrying: boolean; onRetry: () => void; className?: string;
}) {
  return (
    <div role="alert" className={cn("flex flex-wrap items-center gap-2 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm", className)}>
      <CircleAlert aria-hidden className="size-4 shrink-0 text-destructive" />
      <span className="min-w-0 flex-1">
        <span className="font-medium">Needs you could not be loaded.</span>{" "}
        <span className="text-muted-foreground">{error.message}</span>
      </span>
      <Button variant="outline" size="xs" disabled={retrying} onClick={onRetry}>
        <RotateCw aria-hidden className={cn("size-3", retrying && "animate-spin")} />
        {retrying ? "Retrying" : "Retry"}
      </Button>
    </div>
  );
}

/** How many entries hold each reason, for the filters and the preview's summary. */
export function kindCounts(entries: NeedsYouEntry[]): { kind: Kind; count: number }[] {
  return KIND_ORDER.map((kind) => ({ kind, count: entries.filter((e) => e.kinds.includes(kind)).length })).filter((k) => k.count > 0);
}

/** One entry: its Task, its newest reason, the others behind "+N more", one dismissal for all of them, and Ready for pickup. */
export function NeedsYouItem({ entry, here, now, showProject, dense = false, onOpen, onDismiss, onPickup, onAnswered }: {
  entry: NeedsYouEntry; here: string | null; now: Date; showProject: boolean;
  /** One line, its reason cut short after the title: the previews on Home and the Board. */
  dense?: boolean;
  onOpen: (task: string | null) => void; onDismiss: (rows: NeedsYouRow[]) => void;
  /** Hand the Task back to agents (ADR 0266); without it the entry offers no pickup. */
  onPickup?: (entry: NeedsYouEntry) => void;
  /** After a prompt is answered here (ADR 0249). */
  onAnswered?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [first, ...rest] = entry.rows;
  const kind = KINDS[first.kind] ?? KINDS.assigned;
  const Icon = kind.icon;
  const elsewhere = !!entry.workspace && !!here && entry.workspace !== here;
  const phone = useLocalData() !== null;
  // Each waiting agent contributes its first prompt. Keep the agent names visible together
  // and, on Ranyar, the whole reason that explains where to allow answers (ADR 0563).
  const answers = entry.rows.filter((row) => row.kind === "answer");
  const fullReason = first.kind === "answer" && (answers.length > 1 || (phone && !first.prompt));
  const dismissible = entry.rows.filter((row) => canDismiss(row, phone));
  const count = dismissible.length;
  // A Task's Question is answered in the entry too, so its work can go on (ADR 0256).
  const question = entry.rows.find((row) => row.question);
  // A day's Mend digest is read in the entry; its title opens the Mend log where there is one (ADR 0315).
  const digest = first.digest;
  // An agent's request to approve a project folder for a workspace is answered in the entry (ADR 0386).
  const approval = first.approval;
  // What the review and checks of work waiting to land rest on (ADR 0660).
  const evidence = entry.rows.find((row) => row.evidence)?.evidence;
  const { simple } = useUiMode();
  const openEntry = () => (digest && !simple ? openMendLog() : onOpen(entry.task));
  // So is a copy to another workspace that an agent prepared (ADR 0678).
  const copy = first.copy;
  // And a change it asks to make in a connector (ADR 0702).
  const change = first.change;
  const plainTitle = approval || copy || change || (first.device?.name && !entry.task);
  // Ranyar's two-column Home can be narrower than a phone. In a narrow entry
  // the title wraps beside the time and Dismiss, and prompts get the full row below.
  const compactTitle = dense && "max-w-[60%] shrink-0 truncate @max-md/entry:max-w-full @max-md/entry:whitespace-normal";
  return (
    <li className={cn("grid grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-2.5 px-3 text-sm",
      phone && "@container/entry", dense ? "py-1.5" : "py-2.5")} data-entry={entry.task ?? first.id}>
      <Icon aria-label={kind.label} className={cn("mt-0.5 size-4 text-muted-foreground", first.kind === "answer" && "text-rose-600 dark:text-rose-400")} />
      <div className={cn("flex min-w-0 items-baseline gap-x-2 gap-y-0.5", dense ? "@max-md/entry:flex-wrap" : "flex-wrap")}>
        {elsewhere || plainTitle ? (
          <span className={cn("min-w-0 break-words font-medium", plainTitle && compactTitle)}>
            {entry.task && <span className="font-mono text-xs">{entry.task} </span>}{entry.title}{" "}
            {elsewhere && <span className="text-xs font-normal text-muted-foreground">(workspace {entry.workspace})</span>}
          </span>
        ) : (
          <button type="button" onClick={openEntry}
            className={cn("min-w-0 rounded text-left font-medium underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring/50",
              compactTitle, "@max-md/entry:break-words")}>
            {entry.task && <span className="mr-1.5 font-mono text-xs text-muted-foreground">{entry.task}</span>}{entry.title}
          </button>
        )}
        {showProject && entry.project && (
          <Badge variant="outline" className="h-4 shrink-0 px-1.5 text-[10px] font-normal text-muted-foreground">{entry.project}</Badge>
        )}
        {first.device?.name && <span className="max-w-[40%] truncate text-xs text-muted-foreground" title={first.device.name}>on {first.device.name}</span>}
        {dense && !fullReason && (
          <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground @max-md/entry:basis-full @max-md/entry:whitespace-normal @max-md/entry:break-words"
            title={entry.why ? `${first.reason} ${entry.why}` : first.reason}>
            {entry.why ?? first.reason}
          </span>
        )}
      </div>
      {/* On a phone the reason and the controls have the entry's whole width, below its title.
        * Elsewhere what a change would send gets all the room there is. */}
      <div className={cn("col-start-2 min-w-0 max-sm:col-span-full @max-md/entry:col-span-full", change && "col-end-4")}>
        {(!dense || fullReason) && <p className={cn("text-xs break-words text-muted-foreground", !fullReason && "line-clamp-2")}>{first.reason}</p>}
        {/* A Question's own line says already that only the person answers its category. */}
        {!dense && entry.why && !(question?.mend?.state === "yours" && !elsewhere) && <WhyYou why={entry.why} className="mt-0.5" />}
        {entry.rows.some((row) => row.links?.length) && (
          <p className="mt-0.5 flex flex-wrap gap-x-3 text-xs">
            {entry.rows.flatMap((row) => row.links ?? []).map((link) => (
              <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded text-primary underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring/50">
                <ExternalLink aria-hidden className="size-3" />{link.label}
              </a>
            ))}
          </p>
        )}
        {digest && !dense && (
          <MendDigestLines digest={digest} title={entry.title} onOpenTask={first.remote ? undefined : onOpen} />
        )}
        {answers.map((row) => {
          const { device, agent, prompt } = row;
          const remote = device && row.answerable && agent ? { fingerprint: device.fingerprint, agent } : undefined;
          const canAnswer = device ? !!remote : !elsewhere;
          return (
            <div key={row.id} className="text-xs text-muted-foreground">
              {row !== first && !open && <p className="mt-3 break-words">{row.reason}{device && <> · on {device.name}</>}</p>}
              {prompt && canAnswer
                ? <PromptAnswer key={prompt.id} prompt={prompt} onAnswered={onAnswered} className="mt-2 text-foreground" remote={remote} />
                : device && <>
                  {prompt?.questions.map((q, index) => !row.reason.includes(q.question) && (
                    <p className="break-words" key={index}>{q.question}</p>
                  ))}
                  {prompt?.preview && <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-words">{prompt.preview}</pre>}
                  <p className="break-words">Answer on {device.name}</p>
                </>}
            </div>
          );
        })}
        {first.kind === "workspace" && first.device
          ? <p className="mt-1 text-xs text-muted-foreground">Approve on {first.device.name}</p>
          : approval && "id" in approval && <WorkspaceApproval key={approval.id} request={approval} onAnswered={onAnswered} className="mt-2" />}
        {copy && (!first.device || phone)
          ? <WorkspaceCopyApproval key={copy.seal} copy={copy} onAnswered={() => onAnswered?.()} className="mt-2" />
          : first.kind === "copy" && first.device && <p className="mt-1 text-xs text-muted-foreground">Decide on {first.device.name}</p>}
        {change && (!first.device || phone) && <ConnectorChangeApproval key={change.seal} change={change} onAnswered={onAnswered} className="mt-2" />}
        {question?.question && question.task && !elsewhere && (
          <QuestionAnswer key={question.question.id} task={question.task} workspace={question.workspace} question={question.question}
            now={now} onAnswered={onAnswered} className="mt-2" />
        )}
        {rest.length > 0 && (
          <>
            <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
              className={cn("inline-flex items-center gap-0.5 rounded text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50",
                !dense && "mt-0.5")}>
              <ChevronDown aria-hidden className={cn("size-3 transition-transform", !open && "-rotate-90")} />
              {open ? "Show less" : `${rest.length} more`}
            </button>
            {open && (
              <ul className="mt-1 grid gap-1 border-l border-border pl-2.5" aria-label={`More for ${entry.task ?? entry.title}`}>
                {rest.map((row) => {
                  const RowIcon = (KINDS[row.kind] ?? KINDS.assigned).icon;
                  return (
                    <li key={row.id} className="flex items-start gap-1.5 text-xs text-muted-foreground">
                      <RowIcon aria-label={(KINDS[row.kind] ?? KINDS.assigned).label} className="mt-0.5 size-3 shrink-0" />
                      <span className="min-w-0 flex-1 break-words">{row.reason}{row.device?.name && <> · on {row.device.name}</>}</span>
                      {row.since !== null && <Timestamp seconds={row.since} now={now} className="shrink-0 tabular-nums" />}
                      {canDismiss(row, phone) && (
                        <Button variant="ghost" size="icon-xs" className="-my-0.5 size-5" aria-label={`Dismiss this one: ${row.reason.slice(0, 60)}`}
                          title="Dismiss this one" onClick={() => onDismiss([row])}><X aria-hidden /></Button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        )}
      </div>
      <div className="col-start-3 row-start-1 flex items-start gap-2.5">
        {entry.since !== null && <Timestamp seconds={entry.since} now={now} className="mt-0.5 shrink-0 text-xs text-muted-foreground tabular-nums" />}
        {onPickup && canPickUp(entry, here) && (
          <Button variant="ghost" size="icon-xs" aria-label={`Ready for pickup: ${entry.title}`}
            title="Ready for pickup: hand it back to agents and clear what it waits on you for" onClick={() => onPickup(entry)}>
            <Forward aria-hidden />
          </Button>
        )}
        {count > 0 && (
          <Button variant="ghost" size="icon-xs" aria-label={count > 1 ? `Dismiss all ${count}: ${entry.title}` : `Dismiss: ${entry.title}`}
            title={count > 1 ? `Dismiss all ${count}` : "Dismiss"} onClick={() => onDismiss(dismissible)}>
            <X aria-hidden />
          </Button>
        )}
      </div>
      {!dense && evidence && <ReviewEvidence evidence={evidence} now={now} folded className="col-span-full mt-1.5 sm:col-start-2" />}
    </li>
  );
}

/**
 * What waits for the person, at a glance (ADRs 0241, 0248): how many
 * entries of each reason, the first few, and the way to the whole list on
 * the Agents page's Needs-you tab. Each entry is one Task's reasons: comments
 * written to the person, tasks assigned to them or waiting for their review
 * or move, stale work left elsewhere, Dispatcher Symptoms (including automatic switch-offs),
 * agents waiting for an answer, and Questions agents asked on Tasks (ADR 0256). An entry leaves when its reasons end,
 * or when the person dismisses it.
 */
export function NeedsYou({ className, onOpen, onOpenEntry, onSeeAll, foldable = false, limit = 5, dense = true, showMend = true }: {
  className?: string;
  /** Open a Task in place, as the Board does in its drawer; else on the Board page or the Agents window. */
  onOpen?: (task: string) => void;
  /** Open an entry where this device acts on it, in place of its Task (Ranyar: a waiting agent's session, else its Task). */
  onOpenEntry?: (entry: NeedsYouEntry) => void;
  /** Show the whole list, filtered to one reason or not; else the Agents page's tab. */
  onSeeAll?: (kind?: Kind) => void;
  /** The Board's list folds away, remembered in this browser (ADR 0241). */
  foldable?: boolean;
  /** How many entries show here. */
  limit?: number;
  /** Each entry on one line; else its title and reason wrap, as a phone's width needs. */
  dense?: boolean;
  /** The Board already names the deciding devices when it shows the Dispatcher strip. */
  showMend?: boolean;
}) {
  const { ready, entries, looking, mend, here, dismiss, pickup, refresh, error, retrying } = useNeedsYou();
  // A device that answers from its own data (Ranyar, ADR 0556) has no Ready for pickup.
  const local = useLocalData() !== null;
  const navigate = useOpenTask();
  const router = useRouter();
  const openTask = (id: string | null) => (id && onOpen ? onOpen(id) : navigate(id));
  const seeAll = (kind?: Kind) => (onSeeAll ? onSeeAll(kind)
    : router.push(`/agents/${kind ? `?needs=${kind}` : ""}#needs-you`));
  const now = new Date(useNow(30_000));
  const folded = useSyncExternalStore(subscribeFolded, () => foldable && readFolded(), () => false);
  if (!ready) {
    if (!error) return null;
    return (
      <Card className={cn("gap-3", className)} size="sm" data-tour="home-needs-you" aria-labelledby="needs-you-title">
        <CardHeader><CardTitle className="text-sm"><h2 id="needs-you-title">Needs you</h2></CardTitle></CardHeader>
        <CardContent><NeedsYouError error={error} retrying={retrying} onRetry={() => void refresh()} /></CardContent>
      </Card>
    );
  }
  const shown = entries.slice(0, limit);
  const counts = kindCounts(entries);
  const projects = new Set(entries.map((e) => e.project).filter(Boolean));
  const title = `Needs you${entries.length > 0 ? ` (${entries.length})` : ""}`;

  return (
    <Card className={cn("gap-3", className)} size="sm" data-tour="home-needs-you" aria-labelledby="needs-you-title">
      <CardHeader>
        <CardTitle className="text-sm">
          {foldable ? (
            <h2 id="needs-you-title">
              <Button variant="ghost" size="sm" className="-ml-2 h-auto gap-1 px-2 py-0.5 text-sm font-semibold" aria-expanded={!folded}
                onClick={() => writeFolded(!folded)}>
                <ChevronDown aria-hidden className={cn("size-4 transition-transform", folded && "-rotate-90")} />
                {title}
              </Button>
            </h2>
          ) : <h2 id="needs-you-title">{title}</h2>}
        </CardTitle>
        {entries.length > 0 && (
          <CardDescription>
            <ul className="flex flex-wrap gap-1.5" aria-label="Needs you by reason">
              {counts.map(({ kind, count }) => (
                <li key={kind}>
                  <Button variant="outline" size="xs" className="h-6 gap-1 font-normal" onClick={() => seeAll(kind)}
                    aria-label={`${count} ${counted(kind, count)}: show ${count === 1 ? "it" : "them all"}`}>
                    <span className="font-semibold tabular-nums">{count}</span> {counted(kind, count)}
                  </Button>
                </li>
              ))}
            </ul>
          </CardDescription>
        )}
        {entries.length > limit && (
          <CardAction>
            <Button variant="ghost" size="sm" className="h-7 gap-1 text-xs" onClick={() => seeAll()}>
              See all {entries.length} <ArrowRight aria-hidden />
            </Button>
          </CardAction>
        )}
        {showMend && (entries.length > 0 || looking.length > 0) && <MendLine devices={mend?.devices} className="col-span-full" />}
      </CardHeader>
      {!folded && (
        <CardContent>
          {entries.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nothing waits for you.</p>
          ) : (
            <ul className="divide-y divide-border overflow-hidden rounded-lg border bg-card" aria-label="What needs you">
              {shown.map((entry) => (
                <NeedsYouItem key={entry.key} entry={entry} here={here} now={now} showProject={projects.size > 1} dense={dense}
                  onOpen={onOpenEntry ? () => onOpenEntry(entry) : openTask} onDismiss={(rows) => void dismiss(rows)}
                  onPickup={local ? undefined : (e) => void pickup(e)}
                  onAnswered={() => void refresh()} />
              ))}
            </ul>
          )}
          {looking.length > 0 && (
            <p className="mt-2 text-xs text-muted-foreground">
              Mend looks at {looking.length === 1 ? "1 more thing" : `${looking.length} more things`} before {looking.length === 1 ? "it reaches" : "they reach"} you.
            </p>
          )}
        </CardContent>
      )}
    </Card>
  );
}
