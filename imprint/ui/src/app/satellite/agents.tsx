// Agents in the phone and tablet app (ADR 0539): the sessions running on every
// paired device and those it saw end, each opened as a chat on the shared
// conversation component (T-hh9tz) with what it asks pinned above the
// composer, Stop, messages and a details sheet. The conversation is read on
// the agent's own device over the live link while it shows; every action is
// confirmed by Android itself and sent there (ADR 0252).
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, Clock, Info, MessageCircleQuestion, Pencil, Plus, X } from "lucide-react";
import { toast } from "sonner";
import {
  Composer, ConversationView, DEFAULT_LIMITS, agentTurns, diffCounts, type AttachOptions, type ComposerProps,
  type ConversationViewHandle, type OutgoingAttachment, type TrailRow,
} from "@/components/conversation";
import { AsksCard, MessageMeta, TrailNotes, useAgentTrail, type AgentTrail } from "@/components/agents/conversation";
import { agentAttach, useMessageDraft } from "@/components/agents/files";
import { PromptAnswer } from "@/components/agents/prompt-answer";
import { arrives, noTurn, ownWords, promptsTo, sent, stops } from "@/components/agents/remote-write";
import { clientName } from "@/components/agents/format";
import { STOP_LABEL, StopRunDialog } from "@/components/agents/stop-dialog";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { absoluteTime, clockTime, useNow } from "@/components/timestamp";
import {
  ApiError, type BoardTask, type ConversationPart, type LiveAgent, type LiveDevice, type NeedsYouRow, type TaskDetails,
  type TokenUse,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { AndroidDictate } from "./dictate";
import { DispatcherList } from "./dispatchers";
import { change, hint, request, useLocal } from "./local";
import type { Activity } from "./home";
import { useWidth } from "./shell";

/** A device's automode for this phone, as its report says, and when the device read it (ADR 0554). */
export type AutomodeState = { on: boolean; since: number | null; until: number | null; at?: number | null };

/** Whether the device's report has overtaken the answer to this phone's own action: it was read after the answer,
 * or, from a device that does not say when, it agrees with the answer. From then on the device's reports say. */
function automodeReported(reported: AutomodeState | null | undefined, told: AutomodeState) {
  if (!reported) return false;
  if (typeof reported.at === "number" && typeof told.at === "number") return reported.at >= told.at;
  return reported.on === told.on;
}

/** A linked device as the phone's live link reports it, with the workspaces
 * where it lets this device answer its agents (ADR 0252), start sessions (ADR 0531)
 * and turn on its automode (ADR 0554), and its agents' token use (T-xdpj8; absent from an older release). */
export type Peer = LiveDevice & {
  report?: { agents: LiveAgent[]; needs_you?: NeedsYouRow[]; automode?: AutomodeState | null; tokens?: TokenUse | null };
  /** The token use it last sent, while its link is up without a report yet (ADR 0569). */
  last_tokens?: TokenUse | null;
  start_workspaces?: string[];
};

/** A session the phone saw run that its device no longer reports (ADR 0540). */
export type Seen = {
  id: string; fingerprint: string; device: string; client: string | null; name: string | null; project: string | null;
  title: string | null; hosted: boolean; task: { id: string; title: string | null } | null; started_at: number | null; seen_at: number;
};

/** A session's name in a list: its Task, its title, what it asks, its name, else its client. */
export const agentTitle = (agent: {
  task?: { title?: string | null } | null; title?: string | null; question?: string | null; name?: string | null; client: string | null;
}) => agent.task?.title || agent.title || agent.question || agent.name || clientName(agent.client);

/** Each state in words and as a dot, in the order Agents lists them (ADR 0246). */
export const STATES: Record<LiveAgent["state"], { label: string; dot: string; order: number }> = {
  needs_answer: { label: "Needs your answer", dot: "bg-warning", order: 0 },
  waiting: { label: "Waiting for you", dot: "bg-sky-500", order: 1 },
  working: { label: "Working", dot: "bg-success", order: 2 },
  idle: { label: "Idle", dot: "bg-muted-foreground/40", order: 3 },
};

/** Ask the Android host to confirm `op` and send it to that device over the
 * live link; only the host can, while the person's last PIN counts or once it
 * is entered now (ADRs 0622, 0693). No HTTP action. The host answers the
 * prompt at once with a token and sends the reply under it later, so the page
 * stays live while the person confirms and the device works (ADR 0594). `own`:
 * the page said that it counts as the person's own words, for which the host
 * asks for the PIN once the last one is older than the device takes. */
export async function nativeAction(fingerprint: string, op: string, body: object, own = false) {
  const token = window.prompt("agent", JSON.stringify({ op, fingerprint, body, ...(own && { own }) }));
  const reply = token && await nativeReply(token);
  if (!reply) throw new ApiError("Confirmation canceled.", { canceled: true });
  const result = JSON.parse(reply);
  if (result.error) throw new ApiError(result.error, result);
  return result;
}

/** The host's reply for `token` (AgentReplies.kt), null when Android's confirmation was canceled. */
function nativeReply(token: string) {
  return new Promise<string | null>(resolve => {
    const hear = (event: Event) => {
      const { detail } = event as CustomEvent<{ token: string; reply: string | null }>;
      if (detail.token !== token) return;
      window.removeEventListener("ranyar-agent-reply", hear);
      resolve(detail.reply);
    };
    window.addEventListener("ranyar-agent-reply", hear);
  });
}

/** `nativeAction` for one of that device's agents. */
export function confirmed(device: Pick<Peer, "fingerprint">, agent: Pick<LiveAgent, "id">, op: string, body: object, own = false) {
  return nativeAction(device.fingerprint, op, { ...body, agent: agent.id }, own);
}

const errorText = (e: unknown) => e instanceof Error ? e.message : String(e);

/** A message's files, posted to the phone's own server to wait for Android's confirmation, which names
 * them by id and says how many go: megabytes never pass through the prompt (ADR 0602). */
type Staged = { id: string; count: number };
const stage = (files: OutgoingAttachment[]): Promise<Staged> =>
  request("staged/add", JSON.stringify({ attachments: files }));
/** Let them go: the confirmation was cancelled or the action failed. Once it ran, the phone already let them go. */
const unstage = (staged: Staged) => request("staged/drop", JSON.stringify({ id: staged.id })).catch(() => undefined);

/** A message that waits on the phone until its device is back (ADR 0669): `unsure` may have arrived, `old` waited a day,
 * `refused` says why in `error`; those three wait for the person. `confirmed`: it still goes under the PIN. */
export type Waiting = {
  id: string; fingerprint: string; agent: string; title: string; text: string; at: number;
  state: "waiting" | "sending" | "unsure" | "refused" | "old"; error: string | null; confirmed: boolean;
};

/** What the person may write while the device is away: room for the line that says it waited. */
const WAITING_CHARS = 3600;

/** Take a waiting message back; false once it is on its way. */
async function takeBack(message: Waiting) {
  const { taken } = await change("take-back", { id: message.id }) as { taken: boolean };
  if (!taken) toast.info("It has just gone.");
  return taken;
}

function waitingState(message: Waiting, device: string, own: boolean) {
  if (message.state === "sending") return "Sending…";
  if (message.state === "unsure") return `The connection dropped as it went, so it may have reached ${device}. Look there before you send it again.`;
  if (message.state === "old") return `Not sent: ${device} was away for a day.`;
  if (message.state === "refused") return `Not sent: ${message.error}`;
  return `Goes when ${device} is back${own && !message.confirmed ? ", as a message and not as your own words: your PIN no longer counts" : ""}.`;
}

/** The messages that wait for one agent, or on the Agents page for any: each can be removed, and in its session
 * rewritten, which puts it back in the box for the person to confirm again. */
function WaitingList({ messages, device, own = false, rewrite, changed }: {
  messages: Waiting[]; device: (message: Waiting) => string; own?: boolean;
  rewrite?: (text: string) => void; changed: () => void;
}) {
  async function take(message: Waiting, then?: () => void) {
    try { if (await takeBack(message)) then?.(); } catch (e) { toast.error("Not removed", { description: errorText(e) }); }
    changed();
  }
  if (!messages.length) return null;
  return <section aria-label="Waiting to go" className="grid min-w-0 overflow-hidden rounded-2xl border bg-card">
    {messages.map(message => {
      const stopped = !["waiting", "sending"].includes(message.state);
      return <div key={message.id} data-state={message.state} className="flex min-w-0 items-start gap-2 border-b py-1.5 pr-1.5 pl-3 last:border-b-0">
        <Clock className={cn("mt-2 size-4 shrink-0 text-muted-foreground", stopped && "text-amber-700 dark:text-warning")} aria-hidden />
        <div className="grid min-w-0 flex-1 gap-0.5 py-1.5">
          {!rewrite && <p className="truncate text-xs font-medium">{message.title || "An agent"} · {device(message)}</p>}
          <p className="line-clamp-3 text-sm break-words whitespace-pre-wrap">{message.text}</p>
          <p className={cn(hint, stopped && "text-amber-700 dark:text-warning")}>{waitingState(message, device(message), own)}</p>
        </div>
        {rewrite && <Button variant="ghost" className="size-11" aria-label="Edit this message" title="Edit" disabled={message.state === "sending"}
          onClick={() => void take(message, () => rewrite(message.text))}><Pencil className="size-4" /></Button>}
        <Button variant="ghost" className="size-11" aria-label="Remove this message" title="Remove" disabled={message.state === "sending"}
          onClick={() => void take(message)}><X className="size-4" /></Button>
      </div>;
    })}
  </section>;
}

/** What a session view shows: an agent on a device, or the agent that asked a
 * notification's prompt until a report names it. `at` tells openings apart. */
export type SessionTarget = { fingerprint?: string; agent?: string; prompt?: string; at: number };

function findSession(peers: Peer[], target: SessionTarget) {
  for (const peer of peers) {
    if (!peer.online || (target.fingerprint && peer.fingerprint !== target.fingerprint)) continue;
    const agent = (peer.report?.agents ?? []).find(a => target.agent ? a.id === target.agent
      : !!target.prompt && !!a.prompts?.some(p => p.id === target.prompt));
    if (agent) return { peer, agent };
  }
  return undefined;
}

export type OpenSession = { peer: Peer; agent: LiveAgent; ended: boolean } | { searching: true };

/** The open session as the latest reports show it. Once found, it stays that
 * agent (a notification's prompt may be answered meanwhile), and the last
 * report of it stays: marked ended when its device stops reporting it, and
 * with that device offline while it is out of reach (ADR 0669). */
export function useOpenSession(target: SessionTarget | undefined, peers: Peer[]): OpenSession | undefined {
  const [kept, setKept] = useState<{ at: number; peer: Peer; agent: LiveAgent }>();
  const pinned = target && kept?.at === target.at ? { fingerprint: kept.peer.fingerprint, agent: kept.agent.id } : undefined;
  const live = target ? findSession(peers, pinned ? { ...target, ...pinned } : target) : undefined;
  if (target && live && (kept?.at !== target.at || kept.agent !== live.agent || kept.peer !== live.peer)) {
    setKept({ at: target.at, ...live });
  }
  if (!target) return undefined;
  if (live) return { ...live, ended: false };
  if (pinned) {
    // Back a moment ago, its first report is still to come.
    const away = peers.some(peer => peer.fingerprint === pinned.fingerprint && (!peer.online || !peer.report));
    return { peer: away ? { ...kept!.peer, online: false } : kept!.peer, agent: kept!.agent, ended: !away };
  }
  return { searching: true };
}

/** How long the phone offers automode for, and extends it by (ADR 0565). */
const AUTOMODE_HOURS = [1, 8, 24];

/** Automode on each online device (ADRs 0554, 0565): Android confirms each start, extension and stop.
 * The device allows its agents' permission requests by itself, also while this phone is locked. */
function AutomodeList({ peers, now }: { peers: Peer[]; now: Date }) {
  const [told, setTold] = useState<Record<string, AutomodeState>>({});
  // One change at a time, on whichever device: Android confirms one action at a time.
  const [busy, setBusy] = useState(false);
  // An answer stands only until the device's report overtakes it, so a later Off from the device (its own Turn off,
  // a switch taken back) shows at once. Dropped as the report arrives, while rendering, as React adjusts state to props.
  const overtaken = Object.keys(told).filter(fingerprint =>
    automodeReported(peers.find(peer => peer.fingerprint === fingerprint)?.report?.automode, told[fingerprint]));
  if (overtaken.length) {
    setTold(Object.fromEntries(Object.entries(told).filter(([fingerprint]) => !overtaken.includes(fingerprint))));
  }
  if (!peers.length) return null;
  async function change(peer: Peer, body: { on: false } | { on: true; hours: number; extend?: true }) {
    if (busy) return;
    setBusy(true);
    try {
      const state = await nativeAction(peer.fingerprint, "automode", body) as AutomodeState;
      setTold(was => ({ ...was, [peer.fingerprint]: state }));
    } catch (error) {
      if (!(error instanceof ApiError && error.body.canceled)) {
        toast.error("Automode did not change", { description: error instanceof Error ? error.message : String(error) });
      }
    } finally {
      setBusy(false);
    }
  }
  // One compact row per device, at the top of the page (the owner, 2026-12-22): its name and state, then its actions.
  return <section aria-labelledby="agents-automode" className="grid min-w-0 gap-2">
    <h2 id="agents-automode" className="text-sm font-medium text-muted-foreground">Automode</h2>
    <ul className="grid min-w-0 overflow-hidden rounded-2xl border bg-card">
      {peers.map(peer => {
        const reported = peer.report?.automode ?? undefined;
        const mine = told[peer.fingerprint];
        // What the action answered stands until a report read after it arrives, or the time it gave passes.
        const state = mine && !automodeReported(reported, mine) ? mine : reported;
        const on = !!state?.on && !!state.until && state.until * 1000 > now.getTime();
        const allowed = !!peer.automode_workspaces?.length;
        const hours = (n: number) => `${n} ${n === 1 ? "hour" : "hours"}`;
        return <li key={peer.fingerprint} className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 border-b px-4 py-2.5 last:border-b-0">
          <span className="grid min-w-0 flex-1 basis-32">
            <span className="truncate text-[15px] font-medium">{peer.name}</span>
            <span className={cn("text-xs", on ? "font-medium text-amber-700 dark:text-warning" : "text-muted-foreground")}>
              {on ? `On until ${untilWhen(state!.until!, now)}` : allowed ? "Off" : `Allow it in ${peer.name}'s Devices page`}
            </span>
          </span>
          {on ? <span className="flex shrink-0 gap-2">
            <DropdownMenu>
              <DropdownMenuTrigger disabled={busy} render={<Button variant="outline" className="min-h-11" aria-label={`Extend automode on ${peer.name}`} />}>
                Extend <ChevronDown aria-hidden />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-auto min-w-36">
                {AUTOMODE_HOURS.map(n => <DropdownMenuItem key={n} aria-label={`Extend automode on ${peer.name} by ${hours(n)}`}
                  onClick={() => void change(peer, { on: true, hours: n, extend: true })}>+{n} h</DropdownMenuItem>)}
              </DropdownMenuContent>
            </DropdownMenu>
            <Button variant="outline" className="min-h-11" disabled={busy} onClick={() => void change(peer, { on: false })}>Turn off</Button>
          </span> : allowed && <span role="group" aria-label={`Turn on automode on ${peer.name}`} className="flex shrink-0 gap-2">
            {AUTOMODE_HOURS.map(n => <Button key={n} variant="outline" className="min-h-11 min-w-11 px-2.5" disabled={busy}
              aria-label={`Turn on automode on ${peer.name} for ${hours(n)}`}
              onClick={() => void change(peer, { on: true, hours: n })}>{n} h</Button>)}
          </span>}
        </li>;
      })}
    </ul>
    <p className={hint}>Allows each permission request once, also while this phone is locked, for up to 24 hours. Questions and plans still wait.</p>
  </section>;
}

function Dot({ className }: { className: string }) {
  return <span aria-hidden className={cn("size-2.5 shrink-0 rounded-full", className)} />;
}

/** When automode ends, short enough to sit beside its buttons on a phone: the time today, else the weekday and time. */
function untilWhen(seconds: number, now: Date) {
  const day = new Date(seconds * 1000);
  return day.toDateString() === now.toDateString() ? clockTime(seconds)
    : day.toLocaleDateString(undefined, { weekday: "short" }) + " " + clockTime(seconds);
}

function seenWhen(seconds: number, now: Date) {
  const day = new Date(seconds * 1000);
  return day.toDateString() === now.toDateString() ? clockTime(seconds)
    : day.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }) + " " + clockTime(seconds);
}

/** The Agents page: what runs on every paired device, the agents that need
 * an answer first, and History, the sessions this app saw end. */
export function AgentList({ activity, open }: { activity: Activity; open: (target: Omit<SessionTarget, "at">) => void }) {
  const now = useNow(30_000);
  const history = useLocal<Seen[]>("history", {}, 10_000);
  const outbox = useLocal<Waiting[]>("waiting", {}, 5000);
  const waiting = Array.isArray(outbox.data) ? outbox.data : [];
  const { peers, running } = activity;
  const sorted = [...running].sort((a, b) => STATES[a.agent.state].order - STATES[b.agent.state].order
    || (b.agent.last_seen ?? 0) - (a.agent.last_seen ?? 0));
  const offline = peers.filter(peer => !peer.online);
  const ran = new Set(running.map(({ peer, agent }) => peer.fingerprint + agent.id));
  const ended = (Array.isArray(history.data) ? history.data : []).filter(seen => !ran.has(seen.fingerprint + seen.id));
  return <div className="grid min-w-0 gap-6 pt-1">
    <AutomodeList peers={peers.filter(peer => peer.online)} now={now} />
    <DispatcherList />
    {!!waiting.length && <div className="grid min-w-0 gap-2">
      <h2 className="text-sm font-medium text-muted-foreground">Waiting to go · {waiting.length}</h2>
      <WaitingList messages={waiting} device={message => peers.find(peer => peer.fingerprint === message.fingerprint)?.name ?? "its device"}
        changed={outbox.reload} />
    </div>}
    <section aria-labelledby="agents-running" className="grid min-w-0 gap-2">
      <h2 id="agents-running" className="text-sm font-medium text-muted-foreground">Running{running.length ? ` · ${running.length}` : ""}</h2>
      {!running.length && <p className={hint}>
        {peers.some(peer => peer.online) ? "No agents run on your devices now." : "Open Istaryo on a paired laptop to see its agents."}
      </p>}
      {!!sorted.length && <ul className="grid min-w-0 overflow-hidden rounded-2xl border bg-card">
        {sorted.map(({ peer, agent }) => {
          const state = STATES[agent.state];
          return <li key={peer.fingerprint + agent.id} className="border-b last:border-b-0">
            <button type="button" onClick={() => open({ fingerprint: peer.fingerprint, agent: agent.id })}
              className="flex min-h-16 w-full min-w-0 items-center gap-3 px-4 py-3 text-left active:bg-muted">
              <Dot className={state.dot} />
              <span className="grid min-w-0 flex-1 gap-0.5">
                <span className="truncate text-[15px] font-medium">{agentTitle(agent)}</span>
                {/* Each part stays whole and the line wraps between them, so the device always shows (T-9xpmw);
                    only a part wider than the row is cut. The spaces read between the parts. */}
                <span className="flex min-w-0 flex-wrap gap-x-1 text-xs text-muted-foreground [&>span]:min-w-0 [&>span]:truncate">
                  <span className={cn(agent.state === "needs_answer" && "font-medium text-amber-700 dark:text-warning")}>{state.label}</span>
                  {" "}<span>· {clientName(agent.client)}</span>
                  {agent.project && <>{" "}<span>· {agent.project}</span></>}
                  {" "}<span>· {peer.name}</span>
                </span>
              </span>
              <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            </button>
          </li>;
        })}
      </ul>}
      {offline.map(peer => <p key={peer.fingerprint} className={hint}>{peer.name} is offline: its agents show once it is reachable.</p>)}
    </section>
    <section aria-labelledby="agents-history" className="grid min-w-0 gap-2">
      <h2 id="agents-history" className="text-sm font-medium text-muted-foreground">History</h2>
      {!ended.length && <p className={hint}>Sessions this app saw run show here once they end.</p>}
      {!!ended.length && <ul className="grid min-w-0 overflow-hidden rounded-2xl border bg-card">
        {ended.map(seen => {
          const online = peers.some(peer => peer.fingerprint === seen.fingerprint && peer.online);
          return <li key={seen.fingerprint + seen.id} className="flex min-h-14 min-w-0 items-center gap-3 border-b px-4 py-3 last:border-b-0">
            <Dot className="bg-transparent ring-1 ring-muted-foreground/50" />
            <span className="grid min-w-0 flex-1 gap-0.5">
              <span className="truncate text-sm">{agentTitle(seen)}</span>
              <span className="truncate text-xs text-muted-foreground">
                {online ? "Ended" : "Last seen"} {seenWhen(seen.seen_at, now)} · {clientName(seen.client)}
                {seen.project ? ` · ${seen.project}` : ""} · {seen.device}{online ? "" : " is offline"}
              </span>
            </span>
          </li>;
        })}
      </ul>}
    </section>
  </div>;
}

/** Read a page of an agent's trail on its device, through the phone's host (ADR 0539). */
async function readTrail(fingerprint: string, agent: string, at: { after?: number; before?: number }): Promise<ConversationPart> {
  const part = await request("read/conversation", JSON.stringify({ fingerprint, agent, ...at }));
  if (part.offline) throw Object.assign(new Error(part.error), { offline: true });
  return part;
}

/** The files a trail's calls changed, with the lines each added and removed. */
export function changedFiles(rows: TrailRow[]) {
  const files = new Map<string, { added: number; removed: number }>();
  for (const row of rows) {
    if (row.type !== "entry" || row.entry.kind !== "tool") continue;
    const { added, removed } = diffCounts(row.entry.tool, row.entry.input);
    if (added === undefined && removed === undefined) continue;
    const path = row.entry.detail || row.entry.label || row.entry.tool || "A file";
    const sum = files.get(path) ?? { added: 0, removed: 0 };
    files.set(path, { added: sum.added + (added ?? 0), removed: sum.removed + (removed ?? 0) });
  }
  return [...files].map(([path, counts]) => ({ path, ...counts }));
}

/** How the session runs: where it was started and by whom. */
function runsAs(agent: LiveAgent) {
  if (agent.dispatched) return `Dispatched${agent.dispatched.role ? ` · ${agent.dispatched.role}` : ""}`;
  return promptsTo(agent, true) ? "Hosted by Istaryo" : "In a terminal";
}

/** The details sheet's Task, from the Board on this phone: its branch and the
 * files its last checkpoint named. Nothing while the Task has not synced here. */
function useTask(id: string | undefined) {
  const [task, setTask] = useState<BoardTask>();
  useEffect(() => {
    if (!id) return;
    let alive = true;
    request("read/task", JSON.stringify({ id })).then((found: TaskDetails) => { if (alive) setTask(found.task); }, () => {});
    return () => { alive = false; };
  }, [id]);
  return id && task?.id === id ? task : undefined;
}

function Fact({ term, children }: { term: string; children: React.ReactNode }) {
  return <><dt className="text-muted-foreground">{term}</dt><dd className="min-w-0 break-words">{children}</dd></>;
}

function SessionSheet({ open, onOpenChange, peer, agent, trail, stop, stopOff, onStop, openTask }: {
  open: boolean; onOpenChange: (open: boolean) => void; peer: Peer; agent: LiveAgent; trail: AgentTrail;
  stop: "run" | "turn" | null; stopOff?: string; onStop: () => void; openTask: (id: string) => void;
}) {
  const tablet = useWidth(768);
  const task = useTask(open ? agent.task?.id : undefined);
  const branch = task?.last_checkpoint?.branch;
  const changed = changedFiles(trail.rows);
  const named = (task?.last_checkpoint?.files ?? []).filter(path => !changed.some(file => file.path.endsWith(path)));
  const state = STATES[agent.state];
  return <Sheet open={open} onOpenChange={onOpenChange}>
    <SheetContent side={tablet ? "right" : "bottom"} showCloseButton={false}
      className={cn("gap-0 p-0", tablet ? "w-[380px] sm:max-w-[380px]" : "max-h-[85vh] rounded-t-3xl")}>
      <SheetHeader className="flex-row items-start gap-2 border-b border-border px-4 py-3">
        <div className="grid min-w-0 flex-1 gap-1">
          <SheetTitle className="truncate">{agentTitle(agent)}</SheetTitle>
          <SheetDescription className="flex items-center gap-2 text-xs"><Dot className={state.dot} />{state.label} · {clientName(agent.client)}</SheetDescription>
        </div>
        <Button variant="ghost" className="min-h-11 min-w-11" onClick={() => onOpenChange(false)}>Close</Button>
      </SheetHeader>
      <div className="relative grid min-h-0 gap-5 overflow-y-auto px-4 py-4 text-sm">
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2">
          <Fact term="Device">{peer.name} · {peer.online ? "online" : "offline"}</Fact>
          <Fact term="Project">{agent.project || "—"}</Fact>
          {agent.directory && <Fact term="Folder"><span className="font-mono text-xs break-all">{agent.directory}</span></Fact>}
          {branch && <Fact term="Branch"><span className="font-mono text-xs break-all">{branch}</span></Fact>}
          <Fact term="Runs">{runsAs(agent)}{agent.model ? ` · ${agent.model}` : ""}</Fact>
          {agent.started_at > 0 && <Fact term="Started">{absoluteTime(agent.started_at)}</Fact>}
          {agent.tokens?.window ? <Fact term="Context">{Math.round(agent.tokens.context / agent.tokens.window * 100)}% of its window</Fact> : null}
          {agent.task && <Fact term="Task">{agent.task.id} · {agent.task.title}</Fact>}
        </dl>
        {agent.task && <Button variant="outline" className="min-h-11 justify-self-start rounded-full px-4"
          onClick={() => { onOpenChange(false); openTask(agent.task!.id); }}>Open {agent.task.id}</Button>}
        <section aria-labelledby="session-files" className="grid gap-2">
          <h3 id="session-files" className="text-xs font-medium text-muted-foreground">Files</h3>
          {!changed.length && !named.length && <p className={hint}>No changed files in what is loaded of its conversation.</p>}
          <ul className="grid gap-1.5">
            {changed.map(file => <li key={file.path} className="flex min-w-0 items-baseline gap-2">
              <span className="min-w-0 flex-1 truncate font-mono text-xs" title={file.path}>{file.path}</span>
              <span className="shrink-0 text-xs tabular-nums">
                <span className="text-emerald-700 dark:text-emerald-400">+{file.added}</span>{" "}
                <span className="text-rose-700 dark:text-rose-400">−{file.removed}</span>
              </span>
            </li>)}
            {named.map(path => <li key={path} className="truncate font-mono text-xs text-muted-foreground" title={path}>{path}</li>)}
          </ul>
        </section>
        <div className="grid gap-2 border-t pt-4">
          {stop ? <>
            <Button variant="destructive" className="min-h-11 rounded-full" disabled={!!stopOff}
              onClick={() => { onOpenChange(false); onStop(); }}>{STOP_LABEL[stop]}</Button>
            {stopOff && <p className={hint}>{stopOff}</p>}
          </> : <p className={hint}>Started in a terminal on {peer.name}: stop it there.</p>}
        </div>
      </div>
    </SheetContent>
  </Sheet>;
}

/** An open session: its conversation, what it asks pinned above the message
 * box, Stop, and the details sheet. `focus`: the prompt a notification named. */
export function AgentSession({ peer, agent, ended, focus, changed, details, setDetails, openTask }: {
  peer: Peer; agent: LiveAgent; ended: boolean; focus?: string; changed: () => void;
  details: boolean; setDetails: (open: boolean) => void; openTask: (id: string) => void;
}) {
  const now = useNow(30_000);
  const view = useRef<ConversationViewHandle>(null);
  const [busy, setBusy] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [askingStop, setAskingStop] = useState(false);
  const name = agent.name || clientName(agent.client);
  // An ended session is no longer served by its device: keep what was read, stop reading.
  const trail = useAgentTrail(agent, at => readTrail(peer.fingerprint, agent.id, at), peer.fingerprint, { paused: ended });
  const allowed = !!agent.workspace && !!peer.answer_workspaces?.includes(agent.workspace);
  // What the person writes while the device is out of reach waits here (ADR 0669); everything else needs it now.
  const away = !ended && (!peer.online || trail.offline);
  const closed = ended ? `${peer.name} no longer reports this session: it ended.`
    : !allowed ? `On ${peer.name}, allow this device to answer agents in Devices and sync.` : undefined;
  const refusal = closed ?? (away ? `${peer.name} is offline.` : undefined);
  const outbox = useLocal<Waiting[]>("waiting", {}, 2000);
  const waiting = (Array.isArray(outbox.data) ? outbox.data : []).filter(m => m.fingerprint === peer.fingerprint && m.agent === agent.id);
  // An absent device says nothing of its switches: what it said last tells what the person expects of their words.
  const takes = ownWords(agent, peer.words_workspaces);
  const [own, setOwn] = useState(takes);
  if (peer.online && own !== takes) setOwn(takes);
  // A Dispatched run, or a hosted session's running turn (ADR 0530).
  const stop = stops(agent, true);
  const stopOff = refusal ?? (stopping ? "Stopping…" : stop === "turn" ? noTurn(agent) : undefined);
  const prompts = agent.prompts ?? [];
  const question = agent.state === "needs_answer" && !prompts.length
    ? agent.question || agent.activity?.question || "It is waiting for your answer." : null;

  // What the agent and its device take, as the desktop's box says it (ADRs 0596, 0601); nothing while the box is off.
  const attach: AttachOptions = refusal ? { limits: DEFAULT_LIMITS, refusal: closed ?? `Files go once ${peer.name} is back. Text can wait for it here.` }
    : agentAttach(agent, name, { name: peer.name, files: peer.attachments });

  /** True once sent: only then does the box empty, of its text and of the files that went. */
  async function send(text: string, attached: OutgoingAttachment[]): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    let staged: Staged | undefined;
    let done = false;
    try {
      if (attached.length) staged = await stage(attached);
      const body = { text, ...(staged ? { staged } : { waits: { title: agentTitle(agent) } }) };
      const prompt = promptsTo(agent, true);
      const reply = await confirmed(peer, agent, prompt ? "prompt" : "message", body, own);
      if (reply.waiting) outbox.reload();   // the device was out of reach: the list above the box shows it
      else if (prompt) {
        const { title, description } = sent({ kind: "prompt", prompt: reply.prompt }, name);
        toast.success(title, { description });
      } else if (reply.message) trail.sent(reply.message);
      done = true;
      changed();
      return true;
    } catch (e) {
      toast.error("Not sent", { description: errorText(e) });
      return false;
    } finally {
      if (staged && !done) void unstage(staged);
      setBusy(false);
    }
  }

  async function stopTurn() {
    setStopping(true);
    try {
      const { cancelled } = await confirmed(peer, agent, "cancel", {});
      if (cancelled) toast.success(`Stopping ${name}'s turn`);
      else toast.info(`${name} was not running a turn`);
      changed();
    } catch (e) {
      toast.error("Not stopped", { description: errorText(e) });
    } finally {
      setStopping(false);
    }
  }

  /** A run asks first, with what ends with it (ADR 0220); a turn stops at once, for the session stays open. */
  function askStop() {
    if (stopping) return;
    if (stop === "run") setAskingStop(true);
    else void stopTurn();
  }

  async function stopRun() {
    setStopping(true);
    try { return await confirmed(peer, agent, "stop", { run: agent.dispatched?.run }); }
    finally { setStopping(false); }
  }

  const asks = prompts.length ? <div data-focused={prompts.some(p => p.id === focus) || undefined}>
    <AsksCard prompts={prompts} className={cn(prompts.some(p => p.id === focus && !p.answered) && "ring-2 ring-primary")}>
      {prompts.map(p => <PromptAnswer key={p.id} prompt={p} quiet refusal={closed ? "No permission" : away ? `${peer.name} is offline: it takes an answer once it is back.` : undefined}
        onAnswered={() => { changed(); view.current?.follow(); }}
        confirmAnswer={answer => confirmed(peer, agent, "answer", { prompt: p.id, answer })} />)}
    </AsksCard>
  </div> : question ? <section aria-label="It asks you" className="rounded-2xl border border-warning/40 bg-warning/5 p-4 text-sm shadow-sm">
    <div className="flex items-start gap-3">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-warning/15 text-amber-700 dark:text-warning" aria-hidden>
        <MessageCircleQuestion className="size-5" />
      </span>
      <div className="grid min-w-0 flex-1 gap-1 pt-1.5">
        <p className="font-medium">{question}</p>
        <p className={hint}>Answer it on {peer.name}, or send {name} a message.</p>
      </div>
    </div>
  </section> : undefined;

  return <>
    <ConversationView ref={view} scroll="page" scrollKey={peer.fingerprint + agent.id}
      turns={agentTurns(trail.rows, { client: clientName(agent.client), message: m => <MessageMeta message={m} from="From this device" />, copy: true })}
      now={now} label={`Conversation with ${name}`}
      before={<TrailNotes trail={trail} remote={peer} />}
      prompt={asks}
      composer={<SessionComposer onSend={send} attach={attach} busy={busy} disabled={!!closed}
        waiting={waiting.length ? rewrite => <WaitingList messages={waiting} device={() => peer.name} own={own} rewrite={rewrite} changed={outbox.reload} /> : undefined}
        running={!!stop && (stopping || !stopOff)} onStop={stop && (stopping || !stopOff) ? askStop : undefined} sendWhileRunning
        label={`Message to ${name}`} placeholder={`Message ${name}`} sendLabel="Send" stopLabel={stopping ? "Stopping…" : stop ? STOP_LABEL[stop] : undefined}
        dictation={AndroidDictate} maxLength={away ? WAITING_CHARS : 4000}
        footnote={<p data-testid="message-note">{closed ?? (away ? `${peer.name} is out of reach. What you send waits here and goes when it is back.` : arrives(agent, true, own))}</p>} />} />
    <SessionSheet open={details} onOpenChange={setDetails} peer={peer} agent={agent} trail={trail} stop={stop} stopOff={stopOff}
      onStop={askStop} openTask={openTask} />
    {stop === "run" && !refusal && <StopRunDialog name={name} task={agent.task?.id} known={agent.dispatched?.children} on={peer.name}
      open={askingStop} onOpenChange={setAskingStop} stop={stopRun} onStopped={changed} />}
  </>;
}

/** The message box keeps its own draft, so typing re-renders the box and not
 * the conversation (T-w81en). The text and the files stay when a send fails or
 * Android's confirmation is cancelled; once it is sent, what was sent goes and
 * what was added meanwhile stays. */
function SessionComposer({ onSend, attach, waiting, ...props }: Omit<ComposerProps, "value" | "onValueChange" | "onSend" | "attach" | "files"> & {
  onSend: (text: string, files: OutgoingAttachment[]) => Promise<boolean>;
  attach: AttachOptions;
  /** What waits for the device, above the box; `rewrite` puts a message's text back in it, before what it holds. */
  waiting?: (rewrite: (text: string) => void) => ReactNode;
}) {
  const draft = useMessageDraft(attach);
  const box = <Composer {...props} attach={attach} files={draft.files} value={draft.text} onValueChange={draft.setText}
    onSend={() => {
      if (!draft.ready) return;
      // A message never goes without the files the box shows: one the agent cannot take now is refused, not dropped.
      const taken = draft.take();
      if (taken.refusal !== undefined) {
        toast.error("Not sent", { description: taken.refusal });
        return;
      }
      void onSend(taken.text, taken.attachments).then(sent => { if (sent) taken.sent(); });
    }} />;
  return <div className="grid min-w-0 gap-2">
    {waiting?.(text => draft.setText(draft.text.trim() ? `${text}\n\n${draft.text}` : text))}
    {box}
  </div>;
}

/** The session header's chip in the top bar, on a tablet: its state, client,
 * project and device, which give way to its title (T-7jtxn) and stay in
 * Session details. */
export function SessionChip({ peer, agent }: { peer: Peer; agent: LiveAgent }) {
  return <span className="flex min-w-0 items-center gap-1.5 rounded-full bg-muted px-3 py-1.5 text-xs">
    <Dot className={STATES[agent.state].dot} /><span className="truncate">{clientName(agent.client)}{agent.project ? ` · ${agent.project}` : ""} · {peer.name}</span>
  </span>;
}

/** The session header's actions in the top bar: New session on that device
 * (ADR 0542) and the details sheet's button. */
export function SessionActions({ peer, openDetails, newSession }: {
  peer: Peer; openDetails: () => void; newSession: () => void;
}) {
  return <>
    <Button variant="ghost" className="size-11" aria-label={`New session on ${peer.name}`} onClick={newSession}><Plus className="size-5" /></Button>
    <Button variant="ghost" className="size-11" aria-label="Session details" onClick={openDetails}><Info className="size-5" /></Button>
  </>;
}
