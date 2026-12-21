// Home (ADR 0537): layout B's ask box and Needs-you cards, then layout C's
// device cards, one per paired device, each with New session (ADR 0542).
// From 768 px the paired laptop's memory follows them (A-dbdje's portrait
// stack), with this device's Newest Artifacts; from 1024 px it stands in a
// column of its own beside them (look B's landscape Home), each column
// scrolling on its own.
import { useId } from "react";
import { Laptop, Mic, Plus } from "lucide-react";
import type { AgentPrompt, LiveAgent, NeedsYouRow } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { PromptAnswer } from "@/components/agents/prompt-answer";
import { clientName } from "@/components/agents/format";
import { cn } from "@/lib/utils";
import { hint, useLocal } from "./local";
import { agentTitle, confirmed, type Peer, type SessionTarget } from "./agents";
import { startRefusal } from "./start";
import { LaptopMemory } from "./memory";
import { useWidth } from "./shell";

export type { Peer } from "./agents";
/** last: when data last moved; checked: when an exchange last found both sides already equal. */
export type Pair = { name: string; workspace: string; last: number | null; checked?: number | null; error: string; active: boolean };

/** When a pair was last known in sync: an exchange that moved data, or a later one that found nothing to move (T-56tvw). */
export function inSyncAt(pair: Pair) {
  return Math.max(pair.last ?? 0, pair.checked ?? 0) || null;
}
export type Running = { peer: Peer; agent: LiveAgent };
/** An agent that waits for the person's answer, with what its client asks that can be answered here. */
export type Waiting = Running & { prompts: AgentPrompt[] };

/** One Needs-you entry, as the laptop's list counts them (ADR 0248): the
 * agents waiting for an answer on a Task and that Task's Board requests are
 * one entry, an agent without a Task is one, and a request without a Task is
 * one (ADR 0539). */
export type NeedsEntry = { key: string; agents: Waiting[]; rows: NeedsYouRow[] };

export function needsEntries(waiting: Waiting[], rows: NeedsYouRow[]): NeedsEntry[] {
  const byKey = new Map<string, NeedsEntry>();
  const entry = (key: string) => {
    if (!byKey.has(key)) byKey.set(key, { key, agents: [], rows: [] });
    return byKey.get(key)!;
  };
  for (const item of waiting) {
    entry(item.agent.task?.id ? `task:${item.agent.task.id}` : `agent:${item.peer.fingerprint}:${item.agent.id}`).agents.push(item);
  }
  for (const row of rows) entry(row.task ? `task:${row.task}` : `row:${row.id}`).rows.push(row);
  const since = (e: NeedsEntry) => Math.max(0, ...e.rows.map(r => r.since ?? 0), ...e.agents.map(a => a.agent.since ?? 0));
  // An agent waiting for an answer is blocked now, then a Task's Question (ADR 0256), then the newest.
  const blocked = (e: NeedsEntry) => e.agents.length ? 0 : e.rows.some(r => r.kind === "question") ? 1 : 2;
  return [...byKey.values()].sort((a, b) => blocked(a) - blocked(b) || since(b) - since(a));
}

/** What the shell counts and Home shows: the agents on every online device,
 * those waiting for an answer and the Board's requests, counted as the
 * laptop's Needs you counts its entries. Read while the app is open, which is
 * only while it is unlocked and on screen (ADR 0518); `every` ms apart. */
export function useActivity(every = 5000) {
  const live = useLocal<Peer[]>("live", {}, every);
  const board = useLocal<NeedsYouRow[]>("needs", {}, "sync");
  // An older host may answer a view it lacks with an object: count nothing then.
  const peers = Array.isArray(live.data) ? live.data : [];
  const running: Running[] = peers.filter(peer => peer.online)
    .flatMap(peer => (peer.report?.agents ?? []).map(agent => ({ peer, agent })));
  // As the laptop's list, an agent counts while its state is needs_answer, which a pending prompt sets.
  const waiting: Waiting[] = running.filter(({ agent }) => agent.state === "needs_answer")
    .map(item => ({ ...item, prompts: item.agent.prompts ?? [] }));
  const needs = Array.isArray(board.data) ? board.data : [];
  const entries = needsEntries(waiting, needs);
  return {
    peers, running, waiting, needs, entries, counts: { agents: running.length, needs: entries.length },
    reload: () => { live.reload(); board.reload(); },
  };
}
export type Activity = ReturnType<typeof useActivity>;

/** What a card opens: a Task on the Board, or an agent's session at what it asks. */
export type OpenTask = (id: string) => void;
export type OpenSessionAt = (target: Omit<SessionTarget, "at">) => void;

/** Opens the start sheet on a device (ADR 0542). */
export type StartSession = (peer: Peer) => void;

function AgentAsks({ item, openSession, refresh }: { item: Waiting; openSession: OpenSessionAt; refresh: () => void }) {
  const { peer, agent, prompts } = item;
  const allowed = peer.answer_workspaces?.includes(agent.workspace ?? "");
  return <div className="grid min-w-0 gap-2">
    <p className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-warning" />
      <span className="truncate">{agent.name || clientName(agent.client)} on {peer.name} · {agent.project}</span>
    </p>
    <h3 className="font-medium">{agentTitle(agent)}</h3>
    {prompts.map(prompt => <PromptAnswer key={prompt.id} prompt={prompt} onAnswered={refresh} refusal={allowed ? undefined : "No permission"}
      confirmAnswer={answer => confirmed(peer, agent, "answer", { prompt: prompt.id, answer })} />)}
    {!prompts.length && <p>{agent.question || agent.activity?.question || "It is waiting for your answer."}</p>}
    {!allowed && <p className={hint}>On {peer.name}, allow this device to answer agents in Devices and sync.</p>}
    <Button variant="ghost" className="justify-self-end rounded-full"
      onClick={() => openSession({ fingerprint: peer.fingerprint, agent: agent.id, prompt: prompts.find(p => !p.answered)?.id })}>
      Open session
    </Button>
  </div>;
}

/** One Needs-you entry: the agents that wait for an answer, answered in place
 * through the native confirmation, and the Board's requests of the same Task.
 * `dismiss`, on the Needs-you page, puts a request away. */
export function NeedsCard({ entry, openSession, openTask, refresh, dismiss }: {
  entry: NeedsEntry; openSession: OpenSessionAt; openTask: OpenTask; refresh: () => void; dismiss?: (row: NeedsYouRow) => void;
}) {
  const task = entry.rows.find(r => r.task)?.task ?? entry.agents.find(a => a.agent.task)?.agent.task?.id;
  const first = entry.rows[0];
  return <article className="grid min-w-0 content-start gap-3 rounded-2xl border bg-card p-4 text-sm">
    {entry.agents.map(item => <AgentAsks key={item.peer.fingerprint + item.agent.id} item={item} openSession={openSession} refresh={refresh} />)}
    {!!entry.rows.length && <div className={cn("grid min-w-0 gap-2", entry.agents.length && "border-t pt-3")}>
      {!entry.agents.length && <>
        <p className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
          <span aria-hidden className="size-2 shrink-0 rounded-full bg-warning" />
          <span className="truncate">{[first.task, first.project].filter(Boolean).join(" · ") || "Board"}</span>
        </p>
        <h3 className="font-medium">{first.title}</h3>
      </>}
      {entry.rows.map(row => <div key={row.id} className="flex min-w-0 items-start gap-2">
        <p className="min-w-0 flex-1 text-muted-foreground">{row.reason}</p>
        {dismiss && <Button variant="ghost" className="shrink-0 rounded-full" onClick={() => dismiss(row)}>Dismiss</Button>}
      </div>)}
    </div>}
    {task && <Button variant="outline" className="justify-self-end rounded-full px-4" onClick={() => openTask(task)}>Open {task}</Button>}
  </article>;
}

/** When a pair last synced, in words: "Synced 4 min ago". */
export function syncedAt(last: number | null | undefined) {
  if (!last) return "Waiting for first sync";
  const minutes = Math.floor((Date.now() / 1000 - last) / 60);
  return minutes < 1 ? "Synced just now" : minutes < 60 ? `Synced ${minutes} min ago`
    : "Synced " + new Date(last * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "short" });
}

/** A device's sync over every workspace it is paired in: any error first, else the newest exchange. */
function synced(pairs: Pair[]) {
  if (!pairs.length) return "";
  if (pairs.some(pair => pair.error)) return "Sync needs a look";
  return syncedAt(Math.max(...pairs.map(pair => inSyncAt(pair) ?? 0)));
}

function DeviceCard({ name, pairs, peer, running, start }: {
  name: string; pairs: Pair[]; peer?: Peer; running: Running[]; start: StartSession;
}) {
  const reason = startRefusal(name, peer);
  const reasonId = useId();
  const waiting = (agent: LiveAgent) => agent.prompts?.some(p => !p.answered);
  return <article className="flex min-w-0 flex-col rounded-3xl bg-muted/70 p-4 text-sm">
    <div className="flex min-w-0 items-center gap-2">
      <Laptop className="size-5 shrink-0" aria-hidden />
      <h3 className="min-w-0 flex-1 truncate font-medium">{name}</h3>
      <span role="img" aria-label={peer?.online ? "Online" : "Offline"}
        className={cn("size-2 shrink-0 rounded-full", peer?.online ? "bg-success" : "bg-muted-foreground/40")} />
    </div>
    <p className="mt-1 text-xs text-muted-foreground">
      {[peer?.online ? (running.length ? `${running.length} running` : "Nothing running") : "Offline", synced(pairs)]
        .filter(Boolean).join(" · ")}
    </p>
    {!!running.length && <ul className="mt-3 space-y-1.5">
      {running.slice(0, 3).map(({ agent }) => <li key={agent.id} className="flex min-w-0 items-center gap-2">
        <span aria-hidden className={cn("size-2 shrink-0 rounded-full", waiting(agent) ? "bg-warning" : "bg-success")} />
        <span className="truncate">{agentTitle(agent)}</span>
      </li>)}
      {running.length > 3 && <li className={hint}>and {running.length - 3} more</li>}
    </ul>}
    <span className="flex-1" />
    <Button variant="outline" className="mt-3 h-11 w-full rounded-full bg-card" disabled={!!reason}
      aria-describedby={reason ? reasonId : undefined} onClick={() => peer && start(peer)}>
      <Plus />New session
    </Button>
    {reason && <p id={reasonId} className={cn(hint, "mt-2")}>{reason}</p>}
  </article>;
}

/** A column of the landscape Home, which scrolls on its own; its sides leave room for the cards' focus rings. */
const COLUMN = "lg:-mx-1 lg:min-h-0 lg:overflow-y-auto lg:px-1 lg:pb-10";

/** Home. `openArtifact` opens a card of the Newest Artifacts, `artifacts` the whole library. */
export function Home({ pairs, activity, openTask, openSession, ask, pair, start, openArtifact, artifacts }: {
  pairs: Pair[]; activity: Activity; openTask: OpenTask; openSession: OpenSessionAt; ask: () => void; pair: () => void;
  start: StartSession; openArtifact: (id: string) => void; artifacts: () => void;
}) {
  const { peers, running, entries } = activity;
  // A phone keeps its short Home; a landscape tablet puts the devices above Needs you, as look B does.
  const tablet = useWidth(768), wide = useWidth(1024);
  // One card per paired device, by name: the pairs say what syncs, the live link what runs.
  const names = [...new Set(pairs.map(p => p.name))];
  const needs = <section key="needs" aria-labelledby="satellite-needs" className="grid min-w-0 gap-3">
    <h2 id="satellite-needs" className="flex items-center gap-2 text-base font-medium">
      Needs you
      {!!entries.length && <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-warning/15 px-1.5 text-[11px] text-warning tabular-nums">
        {entries.length}
      </span>}
    </h2>
    {!entries.length && <p className={hint}>Nothing waits for you.</p>}
    {/* In the landscape column one card a row, as many as the screen fits elsewhere. */}
    <div className={cn("grid min-w-0 gap-3", !wide && "md:grid-cols-2")}>
      {entries.map(entry => <NeedsCard key={entry.key} entry={entry} openSession={openSession} openTask={openTask}
        refresh={activity.reload} />)}
    </div>
  </section>;
  const devices = <section key="devices" id="satellite-devices" aria-labelledby="satellite-devices-title"
    className={cn("grid min-w-0 scroll-mt-4 gap-3", wide && "@container/devices")}>
    <h2 id="satellite-devices-title" className="text-base font-medium">Your devices</h2>
    {!names.length && <div className="grid justify-items-start gap-3 rounded-3xl bg-muted/70 p-4 text-sm">
      <p>Pair a laptop to see its sessions here and start new ones.</p>
      <Button className="h-11 rounded-full px-5" onClick={pair}>Pair a device</Button>
    </div>}
    <div className={cn("grid min-w-0 gap-3", wide ? "@sm/devices:grid-cols-2" : "sm:grid-cols-2")}>
      {names.map(name => {
        const peer = peers.find(p => p.name === name);
        return <DeviceCard key={name} name={name} pairs={pairs.filter(p => p.name === name)} peer={peer} start={start}
          running={peer ? running.filter(r => r.peer === peer) : []} />;
      })}
    </div>
  </section>;
  return <div className="grid min-w-0 gap-8 pt-2 md:pt-6 lg:min-h-0 lg:flex-1 lg:grid-cols-2 lg:grid-rows-[minmax(0,1fr)]">
    <div className={cn("grid min-w-0 content-start gap-8", COLUMN)}>
      <section className="grid justify-items-center gap-5 lg:justify-items-start">
        <h2 className="text-center text-2xl font-semibold tracking-tight md:text-[28px] lg:text-left">What&apos;s on your mind today?</h2>
        {/* Opens Ask with its message box focused: Ask keeps the conversation (T-dqckg may send from here). */}
        <button type="button" onClick={ask}
          className="flex w-full max-w-3xl items-center gap-2 rounded-[28px] border border-input bg-card py-2 pr-2 pl-5 text-left text-[15px] text-muted-foreground shadow-sm">
          <span className="min-w-0 flex-1 truncate">Ask anything</span>
          <span className="flex size-11 items-center justify-center rounded-full" aria-hidden><Mic className="size-5" /></span>
        </button>
      </section>
      {wide ? [devices, needs] : [needs, devices]}
    </div>
    {tablet && <LaptopMemory className={COLUMN} openArtifact={openArtifact} artifacts={artifacts} />}
  </div>;
}
