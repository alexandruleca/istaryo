// New session on a paired device from the phone and tablet app (ADR 0542).
// One sheet, opened from the sidebar, Home's device cards and a session's
// header: it asks the chosen device what it lets this phone start there (its
// workspaces, projects, clients and modes), and the start goes through
// Android's own confirmation to that device, which checks its grant again.
import { useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { SearchSelect } from "@/components/ui/search-select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { StartFields, useStartForm } from "@/components/agents/start-form";
import type { StartOptions } from "@/lib/api";
import { cn } from "@/lib/utils";
import { nativeAction, type Peer } from "./agents";
import { hint, request } from "./local";
import { useWidth } from "./shell";

/** What the sheet opens on: a device chosen already, or none. `at` tells openings apart. */
export type StartTarget = { fingerprint?: string; at: number };

/** Why a new session cannot start on that device, or "" when it can (ADR 0531's grant). */
export function startRefusal(name: string, peer: Peer | undefined) {
  if (!peer?.online) return `${name} is not reachable. Open Istaryo there to start sessions from here.`;
  if (!peer.start_workspaces?.length) {
    return `${name} doesn't let this device start sessions. On ${name}, turn on Let this device start sessions here in Devices and sync.`;
  }
  return "";
}

/** Asked of that device over the live link, with no confirmation. */
async function readOptions(fingerprint: string): Promise<StartOptions> {
  const answer: StartOptions & { offline?: boolean; error?: string } = await request("read/start-options", JSON.stringify({ fingerprint }));
  if (answer.offline) throw new Error(answer.error);
  return answer;
}

const field = "grid min-w-0 gap-1.5";

function StartForm({ peers, preferred, target, close, started }: {
  peers: Peer[]; preferred?: string; target: StartTarget; close: () => void; started: (peer: Peer, agent: string) => void;
}) {
  const ids = useId();
  // The device the sheet opened on, else the default device, or the first other that lets this one start sessions.
  const [fingerprint, setFingerprint] = useState(() => {
    const open = peers.filter(p => !startRefusal(p.name, p));
    return target.fingerprint ?? (open.find(p => p.fingerprint === preferred) ?? open[0] ?? peers[0])?.fingerprint ?? "";
  });
  const peer = peers.find(p => p.fingerprint === fingerprint);
  const name = peer?.name ?? "That device";
  const refusal = startRefusal(name, peer);
  const form = useStartForm({ device: fingerprint, ready: !refusal, name, answers: peer?.answer_workspaces ?? [], ask: readOptions,
    look: "touch" });
  const note = refusal || form.note;
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  // A start may outlast the sheet: the person can close it and go on elsewhere meanwhile.
  const showing = useRef(true);
  useEffect(() => {
    showing.current = true;
    return () => { showing.current = false; };
  }, []);

  async function start() {
    if (!peer || note || busy) return;
    const asking = form.request();
    setBusy(true);
    setFailed("");
    try {
      const { session } = await nativeAction(peer.fingerprint, "start", { request: asking });
      const open = () => started(peer, session.id);
      toast.success(`Started on ${name}`, { description: asking.idea ? `In a new folder for “${asking.idea}”` : `In ${asking.project}`,
        action: showing.current ? undefined : { label: "Open", onClick: open } });
      if (showing.current) {
        close();
        open();
      }
    } catch (e) {
      const why = e instanceof Error ? e.message : String(e);
      setFailed(`Not started: ${why}`);
      toast.error("Not started", { description: why });
    } finally {
      setBusy(false);
    }
  }

  return <form aria-label="New session" className="flex min-h-0 flex-1 flex-col" onSubmit={e => { e.preventDefault(); void start(); }}>
    <div className="relative grid min-h-0 flex-1 content-start gap-4 overflow-y-auto px-4 py-4">
      {!peers.length && <p className={hint}>Pair a laptop to start sessions on it from here.</p>}
      {!!peers.length && <div className={field}>
        <label htmlFor={ids + "device"} className="text-xs font-medium text-muted-foreground">Device</label>
        <SearchSelect id={ids + "device"} className="w-full min-w-0 bg-card data-[size=default]:h-11" searchPlaceholder="Find a device"
          items={peers.map(p => ({ value: p.fingerprint, label: p.name, detail: startRefusal(p.name, p) ? (p.online ? "not allowed" : "offline") : undefined }))}
          value={fingerprint} onValueChange={value => { setFingerprint(value); setFailed(""); }} />
        {refusal && <p role="alert" data-testid="start-reason" className="rounded-xl bg-muted px-3 py-2 text-sm">{refusal}</p>}
      </div>}
      <StartFields start={form} name={name} />
      {failed && <p role="alert" className="text-sm text-destructive">{failed}</p>}
    </div>
    <div className="flex min-w-0 items-center gap-3 border-t border-border px-4 py-3">
      <p data-testid="start-note" aria-live="polite" className={cn("min-w-0 flex-1 text-xs", note && !refusal ? "text-foreground" : "text-muted-foreground")}>
        {busy ? `Starting on ${name}… This can take up to 90 seconds. You can close this meanwhile.`
          : refusal ? "" : note || "Android asks you to confirm the start."}
      </p>
      <Button type="submit" className="min-h-11 shrink-0 rounded-full px-5" disabled={!!note || busy || !peer}>
        {busy ? "Starting…" : "Start"}
      </Button>
    </div>
  </form>;
}

/** The start sheet: from the right on a tablet, from the bottom on a phone. `preferred` is the default device's fingerprint, if any. */
export function StartSheet({ target, setTarget, peers, preferred, started }: {
  target: StartTarget | undefined; setTarget: (target: StartTarget | undefined) => void; peers: Peer[]; preferred?: string;
  started: (peer: Peer, agent: string) => void;
}) {
  const tablet = useWidth(768);
  const close = () => setTarget(undefined);
  return <Sheet open={!!target} onOpenChange={open => { if (!open) close(); }}>
    <SheetContent side={tablet ? "right" : "bottom"} showCloseButton={false}
      className={cn("gap-0 p-0", tablet ? "w-[420px] sm:max-w-[420px]" : "max-h-[90vh] rounded-t-3xl")}>
      <SheetHeader className="flex-row items-start gap-2 border-b border-border px-4 py-3">
        <div className="grid min-w-0 flex-1 gap-1">
          <SheetTitle className="truncate">New session</SheetTitle>
          <SheetDescription className="text-xs">A hosted session there, with remote control on. It opens here once it starts.</SheetDescription>
        </div>
        <Button variant="ghost" className="min-h-11 min-w-11" onClick={close}>Close</Button>
      </SheetHeader>
      {target && <StartForm key={target.at} peers={peers} preferred={preferred} target={target} close={close} started={started} />}
    </SheetContent>
  </Sheet>;
}
