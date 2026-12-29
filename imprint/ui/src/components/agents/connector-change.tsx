"use client";

import { useState, type ReactNode } from "react";
import { Check, CircleAlert, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import type { ConnectorChange, ConnectorChangeState, ShownArgument } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { cn } from "@/lib/utils";

/** With more characters than this, the person opens all of it before they can approve. */
const FOLD_CHARS = 900;
/** What shows as nothing or turns the text around it: control, format and unassigned characters, what a
 * font leaves out, line separators and the blank braille letter. A recipient or a date could hide behind one. */
const UNSEEN = /[^\P{C}\n\t]|[\p{Default_Ignorable_Code_Point}\p{Zl}\p{Zp}\u2800]/u;
const EMOJI = /\p{Extended_Pictographic}|\p{Emoji_Modifier}|\ufe0f/u;

/** `text` in runs of what can be seen, and each character that cannot. What makes up an emoji, and
 * the first half of a Windows line end, are part of what one sees. */
function runs(text: string): { text: string; unseen: boolean }[] {
  const found: { text: string; unseen: boolean }[] = [];
  const points = [...text];
  points.forEach((point, i) => {
    const seen = !UNSEEN.test(point) || (point === "\r" && points[i + 1] === "\n")
      || (point === "\ufe0f" && EMOJI.test(points[i - 1] ?? ""))
      || (point === "\u200d" && EMOJI.test(points[i - 1] ?? "") && EMOJI.test(points[i + 1] ?? ""));
    const last = found.at(-1);
    if (seen && last && !last.unseen) last.text += point;
    else found.push({ text: point, unseen: !seen });
  });
  return found;
}

/** Text as it is sent, with each character nobody can see spelled out. */
function Exact({ text }: { text: string }) {
  return (
    <bdi>
      {runs(text).map((run, i) => !run.unseen ? run.text : (
        <span key={i} title="A character that does not show" className="mx-px rounded bg-warning/20 px-0.5 font-mono text-[0.85em] text-warning">
          U+{run.text.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}
        </span>
      ))}
    </bdi>
  );
}

/** One argument, all of it. */
function Argument({ shown }: { shown: ShownArgument }): ReactNode {
  if ("text" in shown) return shown.text ? <span className="whitespace-pre-wrap"><Exact text={shown.text} /></span> : <span className="text-muted-foreground italic">empty text</span>;
  if ("value" in shown) return <code className="font-mono">{shown.value}</code>;
  if ("fields" in shown) return shown.fields.length ? <Arguments of={shown.fields} /> : <span className="text-muted-foreground italic">nothing</span>;
  if (!shown.list.length) return <span className="text-muted-foreground italic">an empty list</span>;
  return <ul className="grid gap-1">{shown.list.map((item, i) => <li key={i} className="border-l-2 border-border pl-2"><Argument shown={item} /></li>)}</ul>;
}

function Arguments({ of }: { of: [string, ShownArgument][] }) {
  return (
    <dl className="grid gap-1.5">
      {of.map(([name, shown], i) => (
        <div key={i} className="grid gap-x-3 sm:grid-cols-[minmax(5rem,auto)_minmax(0,1fr)]">
          <dt className="font-mono text-muted-foreground wrap-anywhere"><Exact text={name} /></dt>
          <dd className="min-w-0 wrap-anywhere"><Argument shown={shown} /></dd>
        </div>
      ))}
    </dl>
  );
}

function length(shown: ShownArgument): number {
  if ("text" in shown) return shown.text.length + 40 * (shown.text.split("\n").length - 1);
  if ("value" in shown) return shown.value.length;
  return "list" in shown ? shown.list.reduce((all, item) => all + 40 + length(item), 0) : lengthOf(shown.fields);
}
const lengthOf = (named: [string, ShownArgument][]): number => named.reduce((all, [name, item]) => all + 40 + name.length + length(item), 0);

const when = (at: number) => new Date(at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

/** What became of the same change when it was asked for before. */
function earlier([state, at]: [string, number]): string {
  if (state === "declined") return `You declined exactly this on ${when(at)}.`;
  if (state === "lost") return `You approved exactly this on ${when(at)}, and no answer came back. It may have been made already: look before you approve it again.`;
  if (state === "failed") return `You approved exactly this on ${when(at)}, and the service answered with an error.`;
  if (state === "doing") return `You approved exactly this on ${when(at)}, and it was still being made when this was asked for. Approving makes it a second time.`;
  return `You approved exactly this on ${when(at)}, and it was made. Approving makes it a second time.`;
}

function outcome({ state, why }: ConnectorChangeState, connector: string): { said: string; good: boolean } {
  if (state === "done") return { said: `${connector} says it is done.`, good: true };
  if (state === "doing") return { said: `Approved. ${connector} is still working on it; the agent hears how it went.`, good: true };
  if (state === "declined") return { said: "Declined. Nothing was changed.", good: true };
  if (state === "failed") return { said: `${connector} answered with an error. The agent hears what it said.`, good: false };
  if (state === "lost") return { said: `It was sent, but no answer came back from ${connector}. Look there whether it was made.`, good: false };
  return { said: `Nothing was changed${why ? `: ${why}` : ""}.`, good: false };
}

/**
 * Approve or decline a change an agent asks to make in a connector (ADR 0697).
 * The person sees where it goes and everything it would send, exactly; the
 * approval names this very change (`seal`) and counts once.
 */
export function ConnectorChangeApproval({ change, onAnswered, className }: {
  change: ConnectorChange; onAnswered?: () => void; className?: string;
}) {
  const api = useApi();
  const [opened, setOpened] = useState(false);
  const [sending, setSending] = useState(false);
  const [answered, setAnswered] = useState<ConnectorChangeState>();
  const { connector, service, account, address, tool, says, destructive, note, left_out, before } = change;
  const folded = !opened && lengthOf(change.arguments) > FOLD_CHARS;

  async function answer(approve: boolean) {
    if (sending) return;
    setSending(true);
    try {
      const now = approve ? await api.approveConnectorChange(change.id, change.seal) : await api.declineConnectorChange(change.id);
      setAnswered(now);
      const { said, good } = outcome(now, connector);
      if (good) toast.success(said); else toast.warning(said, { duration: 12_000 });
      onAnswered?.();
    } catch (e) {
      toast.error(approve ? "Not approved" : "Not declined", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setSending(false);
    }
  }

  if (answered) return <p role="status" className={cn("text-xs text-muted-foreground", className)}>{outcome(answered, connector).said}</p>;

  return (
    <div className={cn("grid gap-2 text-xs", className)} data-testid="connector-change">
      <p className="wrap-anywhere text-muted-foreground">
        In <span className="font-medium text-foreground"><Exact text={connector} /></span>
        {address ? <>, the server <span className="font-medium text-foreground"><Exact text={address} /></span></>
          : <>, {service} {account ? <>of <span className="font-medium text-foreground"><Exact text={account} /></span></> : "of an account it did not name"}</>}
        , with the tool <code className="font-mono font-medium text-foreground"><Exact text={tool} /></code>.
        {says && <> {address ? "Its server" : service} says: “<Exact text={says} />”</>}
      </p>
      {before && <Notice>{earlier(before)}</Notice>}
      {note && <p className="font-medium text-foreground wrap-anywhere">{note}.</p>}
      {destructive === true ? <Notice>{address ? "Its server" : service} marks this as something that can delete or overwrite.</Notice>
        : destructive === null && !note && <Notice>{address ? "Its server" : service} does not say whether this deletes or overwrites anything.</Notice>}
      <div className="relative">
        <div className={cn("rounded-md border border-border bg-muted/40 p-2 text-foreground", folded && "max-h-40 overflow-hidden")} inert={folded}
          aria-label="What would be sent" role="group">
          {change.arguments.length ? <Arguments of={change.arguments} /> : <p className="text-muted-foreground">It is called without any details.</p>}
        </div>
        {folded && (
          <div className="absolute inset-x-px bottom-px flex justify-center rounded-b-md bg-linear-to-t from-card from-40% to-transparent pt-10 pb-2">
            <Button size="xs" variant="outline" onClick={() => setOpened(true)}>Show all of it</Button>
          </div>
        )}
      </div>
      {left_out.length > 0 && !folded && (
        <p className="wrap-anywhere text-muted-foreground">
          Left out, so {address ? "the server" : service} decides:{" "}
          {left_out.map(([name, value], i) => <span key={i}>{i > 0 && ", "}<code className="font-mono"><Exact text={name} /></code>{value !== null && <> (else <Exact text={value} />)</>}</span>)}.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
        <Button size="sm" disabled={sending || folded} onClick={() => void answer(true)}><Check aria-hidden /> Approve this once</Button>
        <Button size="sm" variant="outline" disabled={sending} onClick={() => void answer(false)}><X aria-hidden /> Decline</Button>
        <span className="text-muted-foreground">{folded ? "Look at all of it to approve." : `Refused by itself at ${new Date(change.until * 1000).toLocaleTimeString(undefined, { timeStyle: "short" })}.`}</span>
      </div>
    </div>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return <p className="flex items-start gap-1.5 font-medium text-warning"><CircleAlert className="mt-px size-3.5 shrink-0" aria-hidden /><span className="min-w-0 wrap-anywhere">{children}</span></p>;
}
