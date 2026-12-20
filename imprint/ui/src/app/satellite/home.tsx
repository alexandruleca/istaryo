// Home (ADR 0537): layout B's ask box and Needs-you cards, then layout C's
// device cards, one per paired device, each with New session.
import { useId } from "react";
import { Laptop, Mic, Plus } from "lucide-react";
import type { AgentPrompt, LiveAgent, LiveDevice, NeedsYouRow } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { PromptAnswer } from "@/components/agents/prompt-answer";
import { clientName } from "@/components/agents/format";
import { cn } from "@/lib/utils";
import { hint, useLocal } from "./local";
import { confirmed } from "./work";

/** A linked device as the phone's live link reports it, with the workspaces
 * where it lets this device answer its agents (ADR 0252) and start sessions (ADR 0531). */
export type Peer = LiveDevice & { report?: { agents: LiveAgent[] }; start_workspaces?: string[] };
export type Pair = { name: string; workspace: string; last: number | null; error: string; active: boolean };
export type Waiting = { peer: Peer; agent: LiveAgent; prompt: AgentPrompt };
export type Running = { peer: Peer; agent: LiveAgent };

/** What the shell counts and Home shows: the agents on every online device,
 * their open prompts and the Board's requests. Read while the app is open,
 * which is only while it is unlocked and on screen (ADR 0518). */
export function useActivity() {
  const live = useLocal<Peer[]>("live", {}, 5000);
  const board = useLocal<NeedsYouRow[]>("needs", {}, "sync");
  // An older host may answer a view it lacks with an object: count nothing then.
  const peers = Array.isArray(live.data) ? live.data : [];
  const running: Running[] = peers.filter(peer => peer.online)
    .flatMap(peer => (peer.report?.agents ?? []).map(agent => ({ peer, agent })));
  const waiting: Waiting[] = running.flatMap(({ peer, agent }) =>
    (agent.prompts ?? []).filter(prompt => !prompt.answered).map(prompt => ({ peer, agent, prompt })));
  const needs = Array.isArray(board.data) ? board.data : [];
  return {
    peers, running, waiting, needs, counts: { agents: running.length, needs: waiting.length + needs.length },
    reload: () => { live.reload(); board.reload(); },
  };
}
export type Activity = ReturnType<typeof useActivity>;

export const agentTitle = (agent: LiveAgent) =>
  agent.task?.title || agent.title || agent.question || agent.name || clientName(agent.client);

/** What a notification or a card opens: a prompt in Needs you, or a Task on the Board. */
export type Open = (target: { kind: "agent" | "task"; id: string }) => void;

/** Starts a session on a device: Task T-z9w5j fills it in. */
export type StartSession = (peer: Peer) => void;

function WaitingCard({ item, open, refresh }: { item: Waiting; open: Open; refresh: () => void }) {
  const { peer, agent, prompt } = item;
  const allowed = peer.answer_workspaces?.includes(agent.workspace ?? "");
  return <article className="grid min-w-0 content-start gap-2 rounded-2xl border bg-card p-4 text-sm">
    <p className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-warning" />
      <span className="truncate">{agent.name || clientName(agent.client)} on {peer.name} · {agent.project}</span>
    </p>
    <h3 className="font-medium">{agentTitle(agent)}</h3>
    <PromptAnswer prompt={prompt} onAnswered={refresh} refusal={allowed ? undefined : "No permission"}
      confirmAnswer={answer => confirmed(peer, agent, "answer", { prompt: prompt.id, answer })} />
    {!allowed && <p className={hint}>On {peer.name}, allow this device to answer agents in Devices and sync.</p>}
    <Button variant="ghost" className="justify-self-end rounded-full" onClick={() => open({ kind: "agent", id: prompt.id })}>
      Open in Needs you
    </Button>
  </article>;
}

function RequestCard({ row, open }: { row: NeedsYouRow; open: Open }) {
  return <article className="grid min-w-0 content-start gap-2 rounded-2xl border bg-card p-4 text-sm">
    <p className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-warning" />
      <span className="truncate">{[row.task, row.project].filter(Boolean).join(" · ") || "Board"}</span>
    </p>
    <h3 className="font-medium">{row.title}</h3>
    <p className="text-muted-foreground">{row.reason}</p>
    {row.task && <Button variant="outline" className="justify-self-end rounded-full px-4"
      onClick={() => open({ kind: "task", id: row.task! })}>Open {row.task}</Button>}
  </article>;
}

/** Why New session cannot start on that device, or nothing when it can. */
function refusal(name: string, peer: Peer | undefined, start: StartSession | undefined) {
  if (!peer?.online) return `${name} is not reachable. Open Istaryo there to start sessions from here.`;
  if (!peer.start_workspaces?.length) return `${name} doesn't let this device start sessions. On ${name}, turn on Let this device start sessions here in Devices and sync.`;
  if (!start) return "Starting a session from here is coming in a later update.";
  return "";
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
  return syncedAt(Math.max(...pairs.map(pair => pair.last ?? 0)));
}

function DeviceCard({ name, pairs, peer, running, start }: {
  name: string; pairs: Pair[]; peer?: Peer; running: Running[]; start?: StartSession;
}) {
  const reason = refusal(name, peer, start);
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
      aria-describedby={reason ? reasonId : undefined} onClick={() => peer && start?.(peer)}>
      <Plus />New session
    </Button>
    {reason && <p id={reasonId} className={cn(hint, "mt-2")}>{reason}</p>}
  </article>;
}

export function Home({ pairs, activity, open, ask, pair, start }: {
  pairs: Pair[]; activity: Activity; open: Open; ask: () => void; pair: () => void; start?: StartSession;
}) {
  const { peers, running, waiting, needs } = activity;
  // One card per paired device, by name: the pairs say what syncs, the live link what runs.
  const names = [...new Set(pairs.map(p => p.name))];
  return <div className="grid min-w-0 gap-8 pt-2 md:pt-6">
    <section className="grid justify-items-center gap-5">
      <h2 className="text-center text-2xl font-semibold tracking-tight md:text-[28px]">What&apos;s on your mind today?</h2>
      {/* Opens Ask with its message box focused: Ask keeps the conversation (T-dqckg may send from here). */}
      <button type="button" onClick={ask}
        className="flex w-full max-w-3xl items-center gap-2 rounded-[28px] border border-input bg-card py-2 pr-2 pl-5 text-left text-[15px] text-muted-foreground shadow-sm">
        <span className="min-w-0 flex-1 truncate">Ask anything</span>
        <span className="flex size-11 items-center justify-center rounded-full" aria-hidden><Mic className="size-5" /></span>
      </button>
    </section>
    <section aria-labelledby="satellite-needs" className="grid min-w-0 gap-3">
      <h2 id="satellite-needs" className="flex items-center gap-2 text-base font-medium">
        Needs you
        {!!(waiting.length + needs.length) && <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-warning/15 px-1.5 text-[11px] text-warning tabular-nums">
          {waiting.length + needs.length}
        </span>}
      </h2>
      {!waiting.length && !needs.length && <p className={hint}>Nothing waits for you.</p>}
      <div className="grid min-w-0 gap-3 md:grid-cols-2">
        {waiting.map(item => <WaitingCard key={item.peer.fingerprint + item.prompt.id} item={item} open={open} refresh={activity.reload} />)}
        {needs.map(row => <RequestCard key={row.id} row={row} open={open} />)}
      </div>
    </section>
    <section id="satellite-devices" aria-labelledby="satellite-devices-title" className="grid min-w-0 scroll-mt-4 gap-3">
      <h2 id="satellite-devices-title" className="text-base font-medium">Your devices</h2>
      {!names.length && <div className="grid justify-items-start gap-3 rounded-3xl bg-muted/70 p-4 text-sm">
        <p>Pair a laptop to see its sessions here and start new ones.</p>
        <Button className="h-11 rounded-full px-5" onClick={pair}>Pair a device</Button>
      </div>}
      <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {names.map(name => {
          const peer = peers.find(p => p.name === name);
          return <DeviceCard key={name} name={name} pairs={pairs.filter(p => p.name === name)} peer={peer} start={start}
            running={peer ? running.filter(r => r.peer === peer) : []} />;
        })}
      </div>
    </section>
  </div>;
}
