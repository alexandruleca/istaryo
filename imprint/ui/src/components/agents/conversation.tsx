"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { MessageCircleQuestion, ShieldQuestion } from "lucide-react";
import { toast } from "sonner";
import { AttachDropZone, Composer, ConversationView, agentTurns, useCoarsePointer, type FileAddress, type TrailRow } from "@/components/conversation";
import { Spinner } from "@/components/loaders";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import {
  ApiError, getConversation, getRemoteConversation,
  type AgentMessage, type AgentPrompt, type ConversationEntry, type ConversationPart, type LiveAgent,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { agentAttach, useMessageDraft, type FilesDevice } from "./files";
import { clientName, isHosted, messageState } from "./format";
import { PromptAnswer } from "./prompt-answer";
import { arrives, noTurn, sent, stops, write } from "./remote-write";
import { StopDialog } from "./stop-dialog";

/** How often an open panel asks for what was written since. */
const POLL_MS = 2500;

/** A linked device whose agent's trail this panel reads over the live link (ADR 0251); `files` when its release
 * takes files with a message (ADR 0596). */
export type RemoteDevice = { fingerprint: string; name: string; refusal?: string; files?: boolean };

export type Row = TrailRow;

/** The conversation's entries and the person's messages, in time order; each
 * tool call carries its result, and results are not shown on their own. An
 * entry without a time (most of Cursor's, ADR 0276) takes the one before it,
 * and no entry sorts before an earlier one: Cursor's prompt times are only
 * to the minute. */
export function rows(entries: ConversationEntry[], messages: AgentMessage[], answers: ConversationEntry[] = []): Row[] {
  const results = new Map(entries.filter((e) => e.kind === "result" && e.call).map((e) => [e.call!, e]));
  const shown: Row[] = [];
  let last = 0;
  for (const entry of entries) {
    if (entry.kind === "result") continue;
    last = Math.max(last, entry.at ?? 0);
    shown.push({ type: "entry", at: last, entry, result: entry.kind === "tool" && entry.call ? results.get(entry.call) : undefined });
  }
  for (const message of messages) shown.push({ type: "message", at: message.sent_at, message });
  for (const entry of answers) shown.push({ type: "entry", at: entry.at ?? 0, entry });
  // Stable: entries keep their order; a message goes after what was written before it was sent.
  return shown.map((row, i) => ({ row, i })).sort((a, b) => a.row.at - b.row.at || a.i - b.i).map(({ row }) => row);
}

/** A poll's entries merged into those the panel shows. One it already has is
 * replaced where it stands: a hosted record rewrites a reply while it is
 * written, and a tool call when it ends, under the same id (ADR 0278). Hosted
 * entries carry their order `n` and stay in it, since a page split by version
 * can bring an earlier entry after a later one; a transcript's polls only add
 * lines after those already read. */
export function merged(current: ConversationEntry[], found: ConversationEntry[]): ConversationEntry[] {
  if (!found.length) return current;
  const where = new Map(current.map((e, i) => [e.id, i]));
  const shown = [...current];
  for (const entry of found) {
    const i = where.get(entry.id);
    if (i === undefined) {
      where.set(entry.id, shown.length);
      shown.push(entry);
    } else {
      shown[i] = entry;
    }
  }
  return shown.every((e) => typeof e.n === "number") ? shown.sort((a, b) => a.n! - b.n!) : shown;
}

/** Reads one page of an agent's conversation: its end (`{}`), what was written
 * `after` a page, or the part `before` one. It throws an error with
 * `offline: true` (or an ApiError whose body says so) while the agent's
 * device is offline. */
export type TrailReader = (at: { after?: number; before?: number }) => Promise<ConversationPart>;

/** Whether a failed read means the agent's device is offline, so what was already loaded stays. */
function offlineError(e: unknown): boolean {
  if (e instanceof ApiError) return !!e.body.offline;
  return !!e && typeof e === "object" && (e as { offline?: unknown }).offline === true;
}

/** An agent's conversation while it is shown: the entries polled every few
 * seconds through `read`, the person's messages and how far each got, the
 * answers its requests got from other devices, and Load earlier. `source`
 * names where `read` reads (a device's fingerprint): a new agent or source
 * starts over. Desktop Live's panel reads over the dashboard's API, the phone
 * and tablet app over its local host (ADR 0539); both keep the same trail.
 * `paused` stops reading, for a session that ended: what was loaded stays,
 * without the failed reads' notes or Load earlier, since its device no
 * longer serves it. */
export function useAgentTrail(agent: LiveAgent, read: TrailReader, source = "", { paused = false }: { paused?: boolean } = {}) {
  const [entries, setEntries] = useState<ConversationEntry[]>([]);
  const [messages, setMessages] = useState<AgentMessage[]>(agent.messages ?? []);
  const [answers, setAnswers] = useState<ConversationEntry[]>([]);
  const [messagesLeftOut, setMessagesLeftOut] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [transcript, setTranscript] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [earlier, setEarlier] = useState<{ start: number; more: boolean }>({ start: 0, more: false });
  const [loadingEarlier, setLoadingEarlier] = useState(false);
  const next = useRef<number | null>(null);
  const conversation = useRef<string | undefined>(undefined);
  // The page passes a new function each render; the poll reads the latest.
  const reader = useRef(read);
  useEffect(() => { reader.current = read; });

  useEffect(() => {
    if (paused) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    next.current = null;
    conversation.current = undefined;
    const add = (found: ConversationEntry[]) => setEntries((current) => merged(current, found));
    async function poll() {
      try {
        let part = await reader.current(next.current === null ? {} : { after: next.current });
        if (!alive) return;
        if (next.current !== null && part.conversation !== conversation.current) {
          // The session went on with another conversation (Grok's /new): the panel starts over with it.
          next.current = null;
          setEntries([]);
          part = await reader.current({});
          if (!alive) return;
        }
        conversation.current = part.conversation;
        if (next.current === null) setEarlier({ start: part.start, more: part.more_before });
        next.current = part.next;
        setTranscript(part.transcript);
        setMessages(part.messages);
        setAnswers((current) => merged(current, part.remote_actions ?? []));
        setMessagesLeftOut(part.messages_left_out ?? 0);
        add(part.entries);
        setLoaded(true);
        setOffline(false);
        setError(null);
      } catch (e) {
        if (!alive) return;
        if (offlineError(e)) {
          setOffline(true);
          setError(null);
        } else {
          setError(e instanceof Error ? e.message : String(e));
        }
      }
      if (alive) timer = setTimeout(poll, POLL_MS);
    }
    void poll();
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, [agent.id, source, paused]);

  async function loadEarlier() {
    setLoadingEarlier(true);
    try {
      const part = await reader.current({ before: earlier.start });
      if (part.conversation !== conversation.current) return; // the next poll starts over
      setEntries((current) => {
        const known = new Set(current.map((e) => e.id));
        return [...part.entries.filter((e) => !known.has(e.id)), ...current];
      });
      setEarlier({ start: part.start, more: part.more_before });
      setOffline(false);
    } catch (e) {
      if (offlineError(e)) {
        setOffline(true);
      } else {
        toast.error("Could not load earlier", { description: e instanceof Error ? e.message : String(e) });
      }
    } finally {
      setLoadingEarlier(false);
    }
  }

  return {
    /** The trail in time order, as agentTurns takes it. */
    rows: rows(entries, messages, answers),
    loaded: loaded || paused, transcript, error: paused ? null : error, offline: !paused && offline, messagesLeftOut,
    more: !paused && earlier.more, loadingEarlier, loadEarlier,
    /** Show a message just sent until the next poll brings it with its state. */
    sent: (message: AgentMessage) => setMessages((m) => [...m, message]),
  };
}
export type AgentTrail = ReturnType<typeof useAgentTrail>;

/** What heads a trail: its device being offline, a failed read, loading, a
 * transcript not found yet, Load earlier and the messages a frame left out. */
export function TrailNotes({ trail, remote }: { trail: AgentTrail; remote?: { name: string } }) {
  const { offline, error, loaded, transcript, more, loadingEarlier, loadEarlier, messagesLeftOut } = trail;
  return (
    <>
      {offline && remote && (
        <Alert><AlertDescription>{remote.name} is offline. What was already loaded stays.</AlertDescription></Alert>
      )}
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      {!loaded && !error && !offline && <div className="flex justify-center py-8"><Spinner /></div>}
      {loaded && !transcript && (
        <p className="text-sm text-muted-foreground">Its transcript is not found yet, so only your messages show.</p>
      )}
      {more && (
        <Button variant="ghost" size="sm" className="self-center text-muted-foreground pointer-coarse:h-11" disabled={loadingEarlier}
          onClick={() => void loadEarlier()}>
          Load earlier
        </Button>
      )}
      {remote && messagesLeftOut > 0 && (
        <p className="self-center text-center text-xs text-muted-foreground">
          {messagesLeftOut === 1 ? "Your oldest message to it is" : `Your ${messagesLeftOut} oldest messages to it are`} not
          shown: too much to send over the live link. {remote.name} shows them all.
        </p>
      )}
    </>
  );
}

/** One agent's whole conversation, read from its transcript while this panel
 * is open, with the person's messages and how far each got (ADR 0244). A remote
 * agent's trail is read on its own device over the live link (ADR 0251). */
export function ConversationPanel({ agent, now, remote, remoteControl, onChanged }: {
  agent: LiveAgent; now: Date; remote?: RemoteDevice; remoteControl?: ReactNode; onChanged?: () => void;
}) {
  const [stopping, setStopping] = useState(false);
  const fingerprint = remote?.fingerprint;
  const trail = useAgentTrail(agent, (at) => fingerprint
    ? getRemoteConversation(fingerprint, agent.id, at) : getConversation(agent.id, at), fingerprint);
  const refusal = remote && (trail.offline ? `${remote.name} is offline` : remote.refusal);
  // A message goes to a session's Imprint server, which here serves other open conversations as well.
  const notAddressed = agent.served_by
    ? `${clientName(agent.client)} has one connection to Istaryo for several open conversations, and nothing tells it yet which one is meant, so a message could reach another one.`
    : undefined;
  const name = agent.name || clientName(agent.client);
  // The files sent to an agent of this device are served here (ADR 0601); another device's show by name.
  const files: FileAddress | undefined = remote ? undefined
    : (file) => `/api/agents/${encodeURIComponent(agent.id)}/attachments/${encodeURIComponent(file)}`;
  // Another device's Dispatched run, or its hosted session's running turn (ADR 0530).
  const stop = remote ? stops(agent, true) : null;
  const stopOff = refusal ?? (stop === "turn" ? noTurn(agent) : undefined);

  return (
    <>
      <SheetHeader className="gap-1 border-b border-border pr-12">
        <SheetTitle>{name}</SheetTitle>
        <SheetDescription className="text-xs">
          {clientName(agent.client)}{agent.task ? ` · ${agent.task.id} ${agent.task.title}` : ""}.
          {remote
            ? ` Read from ${isHosted(agent) ? "Istaryo's session record" : "its transcript"} on ${remote.name} while this is open; thinking is left out and secrets are redacted there.`
            : " Read from its transcript on this device while this is open; thinking is left out and secrets are redacted."}
        </SheetDescription>
        {remoteControl}
        {stop && (
          <Button size="xs" variant="outline" className="self-start" disabled={!!stopOff}
            focusableWhenDisabled title={stopOff ?? (stop === "turn" ? "Stop the turn" : undefined)} onClick={() => setStopping(true)}>Stop</Button>
        )}
      </SheetHeader>
      <AttachDropZone className="flex min-h-0 flex-1 flex-col">
        <ConversationView
          turns={agentTurns(trail.rows, { client: clientName(agent.client), message: (m) => <MessageMeta message={m} />, files })}
          now={now}
          label={`Conversation with ${name}`}
          before={<TrailNotes trail={trail} remote={remote} />}
          prompt={agent.prompts && agent.prompts.length > 0 && (
            <AsksCard prompts={agent.prompts}>
              {refusal && !agent.prompts.some((p) => p.hosted)
                ? <Button size="xs" variant="outline" className="justify-self-start" disabled focusableWhenDisabled title={refusal}>Answer</Button>
                : agent.prompts.map((p) => <PromptAnswer key={p.id} prompt={p} onAnswered={onChanged} refusal={refusal}
                  remote={fingerprint ? { fingerprint, agent: agent.id } : undefined} />)}
            </AsksCard>
          )}
          composer={<MessageComposer agent={agent} name={name} remote={remote} refusal={refusal ?? notAddressed}
            onSent={(message) => {
              // A prompt shows as its turn's first entry once it goes, read from the session's record.
              if (message) trail.sent(message);
              onChanged?.();
            }} />}
        />
      </AttachDropZone>
      {remote && stop && !stopOff && <StopDialog agent={agent} remote={remote} name={name}
        open={stopping} onOpenChange={setStopping} onChanged={() => onChanged?.()} />}
    </>
  );
}

/** What an agent asks the person, pinned above the composer so it stays in
 * view while they scroll: Live's permission card (PromptAnswer) or its
 * question, in the chat's look. */
export function AsksCard({ prompts, children, className }: { prompts: AgentPrompt[]; children: ReactNode; className?: string }) {
  const question = prompts[0]?.kind === "question";
  const Icon = question ? MessageCircleQuestion : ShieldQuestion;
  return (
    <section aria-label="It asks you" className={cn("rounded-2xl border border-warning/40 bg-warning/5 p-4 shadow-sm",
      // Touch-sized answers on a phone or tablet.
      "pointer-coarse:[&_[data-slot=button]]:min-h-11 pointer-coarse:[&_[data-slot=input]]:h-11", className)}>
      <div className="flex items-start gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-warning/15 text-amber-700 dark:text-warning" aria-hidden>
          <Icon className="size-5" />
        </span>
        <div className="grid min-w-0 flex-1 gap-3">
          <p className="pt-1.5 text-sm font-medium">{question ? "It asks you to choose" : "It asks your permission"}</p>
          {children}
        </div>
      </div>
    </section>
  );
}

/** How far a message from the dashboard got, under its bubble (ADR 0245). `from` says where it was sent. */
export function MessageMeta({ message, from = "From the dashboard" }: { message: AgentMessage; from?: string }) {
  const warn = message.state === "held" || message.state === "refused" || message.state === "failed";
  return (
    <>
      {from} ·{" "}
      <span className={cn(warn && "text-amber-700 dark:text-amber-300")} data-testid="message-state">
        {messageState(message)}{message.seen_at ? " · seen" : ""}{message.task ? ` · also on ${message.task}` : ""}
      </span>
    </>
  );
}

/** The panel's message box, with images and files as the agent and its device take them (ADRs 0596, 0601). On another
 * device's agent it sends what the session takes (ADR 0530): a prompt to a hosted one, a message to the rest, and says
 * which it sent. Enter sends; a message to a working agent goes as it works. The box empties of what a send took only
 * once it succeeded. */
function MessageComposer({ agent, name, remote, refusal, onSent }: {
  agent: LiveAgent; name: string; remote?: RemoteDevice; refusal?: string; onSent: (message?: AgentMessage) => void;
}) {
  const fingerprint = remote?.fingerprint;
  const device: FilesDevice | undefined = remote && { name: remote.name, files: remote.files };
  const attach = agentAttach(agent, name, device);
  const draft = useMessageDraft(attach);
  const [busy, setBusy] = useState(false);
  // A touch keyboard has no Shift+Enter: Enter adds a line there, and Send sends.
  const keys = useCoarsePointer() ? "" : " Enter sends, Shift+Enter adds a line.";
  async function send() {
    if (refusal || !draft.ready || busy) return;
    const taken = draft.take();
    if (taken.refusal !== undefined) {
      toast.error("Not sent", { description: taken.refusal });
      return;
    }
    setBusy(true);
    try {
      const written = await write(agent, taken.text, fingerprint, taken.attachments);
      if (fingerprint) {
        const { title, description } = sent(written, name);
        toast.success(title, { description });
      }
      onSent(written.kind === "message" ? written.message : undefined);
      taken.sent();
    } catch (e) {
      toast.error("Not sent", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Composer value={draft.text} onValueChange={draft.setText} attach={attach} files={draft.files} onSend={() => void send()}
      busy={busy} disabled={!!refusal} label={`Message to ${name}`} placeholder={`Message ${name}`} sendLabel="Send" maxLength={4000}
      footnote={<p data-testid="message-note">{refusal ?? `${arrives(agent, !!fingerprint)}${keys}`}</p>} />
  );
}
