"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { MessageCircleQuestion, ShieldQuestion } from "lucide-react";
import { toast } from "sonner";
import { Composer, ConversationView, agentTurns, useCoarsePointer, type TrailRow } from "@/components/conversation";
import { Spinner } from "@/components/loaders";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import {
  ApiError, getConversation, getRemoteConversation,
  type AgentMessage, type AgentPrompt, type ConversationEntry, type LiveAgent,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { clientName, isHosted, messageState } from "./format";
import { PromptAnswer } from "./prompt-answer";
import { arrives, noTurn, sent, stops, write } from "./remote-write";
import { StopDialog } from "./stop-dialog";

/** How often an open panel asks for what was written since. */
const POLL_MS = 2500;

/** A linked device whose agent's trail this panel reads over the live link (ADR 0251). */
export type RemoteDevice = { fingerprint: string; name: string; refusal?: string };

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

/** One agent's whole conversation, read from its transcript while this panel
 * is open, with the person's messages and how far each got (ADR 0244). A remote
 * agent's trail is read on its own device over the live link (ADR 0251). */
export function ConversationPanel({ agent, now, remote, remoteControl, onChanged }: {
  agent: LiveAgent; now: Date; remote?: RemoteDevice; remoteControl?: ReactNode; onChanged?: () => void;
}) {
  const [entries, setEntries] = useState<ConversationEntry[]>([]);
  const [messages, setMessages] = useState<AgentMessage[]>(agent.messages ?? []);
  const [answers, setAnswers] = useState<ConversationEntry[]>([]);
  const [stopping, setStopping] = useState(false);
  const [messagesLeftOut, setMessagesLeftOut] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [transcript, setTranscript] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [earlier, setEarlier] = useState<{ start: number; more: boolean }>({ start: 0, more: false });
  const [loadingEarlier, setLoadingEarlier] = useState(false);
  const next = useRef<number | null>(null);
  const conversation = useRef<string | undefined>(undefined);
  const fingerprint = remote?.fingerprint;
  const refusal = remote && (offline ? `${remote.name} is offline` : remote.refusal);
  // A message goes to a session's Imprint server, which here serves other open conversations as well.
  const notAddressed = agent.served_by
    ? `${clientName(agent.client)} has one connection to Istaryo for every conversation in this folder, and more than one is open, so a message could reach another one.`
    : undefined;
  const name = agent.name || clientName(agent.client);
  // Another device's Dispatched run, or its hosted session's running turn (ADR 0530).
  const stop = remote ? stops(agent, true) : null;
  const stopOff = refusal ?? (stop === "turn" ? noTurn(agent) : undefined);

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const add = (found: ConversationEntry[]) => setEntries((current) => merged(current, found));
    const read = (at: { after?: number }) => fingerprint
      ? getRemoteConversation(fingerprint, agent.id, at) : getConversation(agent.id, at);
    async function poll() {
      try {
        let part = await read(next.current === null ? {} : { after: next.current });
        if (!alive) return;
        if (next.current !== null && part.conversation !== conversation.current) {
          // The session went on with another conversation (Grok's /new): the panel starts over with it.
          next.current = null;
          setEntries([]);
          part = await read({});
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
        if (e instanceof ApiError && e.body.offline) {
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
  }, [agent.id, fingerprint]);

  async function loadEarlier() {
    setLoadingEarlier(true);
    try {
      const part = remote
        ? await getRemoteConversation(remote.fingerprint, agent.id, { before: earlier.start })
        : await getConversation(agent.id, { before: earlier.start });
      if (part.conversation !== conversation.current) return; // the next poll starts over
      setEntries((current) => {
        const known = new Set(current.map((e) => e.id));
        return [...part.entries.filter((e) => !known.has(e.id)), ...current];
      });
      setEarlier({ start: part.start, more: part.more_before });
      setOffline(false);
    } catch (e) {
      if (e instanceof ApiError && e.body.offline) {
        setOffline(true);
      } else {
        toast.error("Could not load earlier", { description: e instanceof Error ? e.message : String(e) });
      }
    } finally {
      setLoadingEarlier(false);
    }
  }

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
      <ConversationView
        turns={agentTurns(rows(entries, messages, answers), { client: clientName(agent.client), message: (m) => <MessageMeta message={m} /> })}
        now={now}
        label={`Conversation with ${name}`}
        before={<>
          {offline && remote && (
            <Alert><AlertDescription>{remote.name} is offline. What was already loaded stays.</AlertDescription></Alert>
          )}
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          {!loaded && !error && !offline && <div className="flex justify-center py-8"><Spinner /></div>}
          {loaded && !transcript && (
            <p className="text-sm text-muted-foreground">Its transcript is not found yet, so only your messages show.</p>
          )}
          {earlier.more && (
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
        </>}
        prompt={agent.prompts && agent.prompts.length > 0 && (
          <AsksCard prompts={agent.prompts}>
            {refusal && !agent.prompts.some((p) => p.hosted)
              ? <Button size="xs" variant="outline" className="justify-self-start" disabled focusableWhenDisabled title={refusal}>Answer</Button>
              : agent.prompts.map((p) => <PromptAnswer key={p.id} prompt={p} onAnswered={onChanged} refusal={refusal}
                remote={fingerprint ? { fingerprint, agent: agent.id } : undefined} />)}
          </AsksCard>
        )}
        composer={<MessageComposer agent={agent} name={name} fingerprint={fingerprint} refusal={refusal ?? notAddressed}
          onSent={(message) => {
            // A prompt shows as its turn's first entry once it goes, read from the session's record.
            if (message) setMessages((m) => [...m, message]);
            onChanged?.();
          }} />}
      />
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

/** How far a message from the dashboard got, under its bubble. */
function MessageMeta({ message }: { message: AgentMessage }) {
  const warn = message.state === "held" || message.state === "refused" || message.state === "failed";
  return (
    <>
      From the dashboard ·{" "}
      <span className={cn(warn && "text-amber-700 dark:text-amber-300")} data-testid="message-state">
        {messageState(message)}{message.seen_at ? " · seen" : ""}{message.task ? ` · also on ${message.task}` : ""}
      </span>
    </>
  );
}

/** The panel's message box. On another device's agent it sends what the session takes (ADR 0530): a prompt to a
 * hosted one, a message to the rest, and says which it sent. Enter sends; a message to a working agent goes as it works. */
function MessageComposer({ agent, name, fingerprint, refusal, onSent }: {
  agent: LiveAgent; name: string; fingerprint?: string; refusal?: string; onSent: (message?: AgentMessage) => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  // A touch keyboard has no Shift+Enter: Enter adds a line there, and Send sends.
  const keys = useCoarsePointer() ? "" : " Enter sends, Shift+Enter adds a line.";
  async function send(value: string) {
    if (refusal || !value || busy) return;
    setBusy(true);
    try {
      const written = await write(agent, value, fingerprint);
      if (fingerprint) {
        const { title, description } = sent(written, name);
        toast.success(title, { description });
      }
      onSent(written.kind === "message" ? written.message : undefined);
      setText("");
    } catch (e) {
      toast.error("Not sent", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Composer value={text} onValueChange={setText} onSend={(value) => void send(value)} busy={busy} disabled={!!refusal}
      label={`Message to ${name}`} placeholder={`Message ${name}`} sendLabel="Send" maxLength={4000}
      footnote={<p data-testid="message-note">{refusal ?? `${arrives(agent, !!fingerprint)}${keys}`}</p>} />
  );
}
