"use client";

import { useId, useState } from "react";
import { BadgeCheck, ChevronDown, MessageSquareReply, Plug, SlidersHorizontal, SquarePlus, Zap, type LucideIcon } from "lucide-react";
import { toast } from "sonner";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Switch } from "@/components/ui/switch";
import { useApi } from "@/lib/data-source";
import type { PairedDevice, PairedDeviceAction } from "@/lib/sync-api";

interface Grant {
  action: Extract<PairedDeviceAction, keyof PairedDevice>;
  icon: LucideIcon;
  /** The switch's name. Ranyar, the controller page and the guides quote it to say what to turn on. */
  label: (host: string) => string;
  /** What a closed list calls it. */
  short: string;
  detail: string;
  /** What a phone or tablet running Ranyar can do with it besides. */
  onRanyar?: string;
  failure: string;
  /** Only a phone or tablet running Ranyar uses it, and only beside "answer". */
  ranyar?: boolean;
  /** Only a device whose agents could use it, so not a phone or tablet running Ranyar. */
  agents?: boolean;
}

/** What this device can let a paired one do here. Each is a local grant on one pair, set only on this device, off by
 * default and never synced. */
const GRANTS: Grant[] = [
  // ADR 0252
  { action: "lets_peer_answer", icon: MessageSquareReply, label: (host) => `Let ${host} answer my agents`, short: "answer",
    detail: "It can approve commands, answer questions, send messages, prompt the sessions you host here, and stop their turns and Dispatched runs.",
    onRanyar: "It can also approve the changes they ask to make in your connectors, and the copies to another workspace they prepare.", // ADRs 0702, 0678
    failure: "Could not change agent access" },
  // ADR 0531
  { action: "lets_peer_start", icon: SquarePlus, label: (host) => `Let ${host} start sessions here`, short: "start sessions",
    detail: "From that device, or from a phone paired with it.",
    failure: "Could not change who starts sessions here" },
  // ADR 0610
  { action: "lets_peer_dispatch", icon: SlidersHorizontal, label: (host) => `Let ${host} control this Dispatcher`, short: "control the Dispatcher",
    detail: "It can switch the roles in that workspace on and off, which starts agents here, and change the limits, which hold for this whole device in every workspace.",
    failure: "Could not change who controls this Dispatcher" },
  // ADR 0685
  { action: "lets_peer_connectors", icon: Plug, label: (host) => `Let ${host} use my connectors`, short: "use connectors", agents: true,
    detail: "Its agents can read through the connectors that agents in that workspace use here, such as your mail. Your sign-ins stay on this device.",
    failure: "Could not change who uses your connectors" },
  // ADR 0554
  { action: "lets_peer_automode", icon: Zap, label: (host) => `Let ${host} turn on automode`, short: "turn on automode", ranyar: true,
    detail: "In automode this device allows its agents' permission requests by itself. It lasts 1, 8 or 24 hours, and can be extended up to 24 hours from now.",
    failure: "Could not change who turns on automode" },
  // ADR 0629
  { action: "takes_peer_words", icon: BadgeCheck, label: (host) => `Take what I confirm on ${host} as my own words`, short: "confirm in your name", ranyar: true,
    detail: "A message you send there under Ranyar's PIN then counts as your approval. Sessions of Claude Code in a terminal take it so once they are restarted.",
    failure: "Could not change what counts as your own words" },
];

/** Whether a pair shows a grant: Ranyar's own only for a phone or tablet, one for agents only for the others, and any
 * where it is still allowed. */
const offers = (peer: PairedDevice, grant: Grant) => peer[grant.action] === true
  || (peer.peer_satellite ? !grant.agents : !grant.ranyar);

/** Why a grant has no effect on this pair as it stands. */
function blockedBy(peer: PairedDevice, grant: Grant): string | undefined {
  if (peer.direction === "receive") return "This pair only receives from the other device";
  // Automode allows what answering allows, without asking, and own words are about the messages it lets through.
  return grant.ranyar && peer.lets_peer_answer !== true ? `Let ${peer.peer.hostname} answer your agents first` : undefined;
}

/** Whether the person lets this pair's device act here at all: Ranyar's own grants add nothing without "answer". */
export const letsAct = (peer: PairedDevice) => peer.state === "active"
  && GRANTS.some((grant) => peer[grant.action] === true && !blockedBy(peer, grant));

/** `row` starts the ids of the row's title and explanation. */
function GrantSwitch({ peer, grant, row, onChanged }: {
  peer: PairedDevice; grant: Grant; row: string; onChanged: () => Promise<unknown>;
}) {
  const workspace = useId();
  const [busy, setBusy] = useState(false);
  const { controlPairedDevice } = useApi();
  const blocked = blockedBy(peer, grant);
  const on = peer[grant.action] === true;
  // The grant is per pair, and one device can be paired in several workspaces: the name is the row's title and the
  // workspace beside the switch, as in "Let Tablet answer my agents · default".
  return (
    <label className="flex items-center gap-2.5">
      <span id={workspace} className="font-mono text-xs text-muted-foreground"><span className="sr-only">· </span>{peer.workspace}</span>
      {/* Blocked, it can still be turned off. */}
      <Switch checked={on} disabled={busy || (!!blocked && !on)} title={blocked}
        aria-labelledby={`${row}-title ${workspace}`} aria-describedby={`${row}-detail`}
        onCheckedChange={async (checked) => {
          setBusy(true);
          try {
            await controlPairedDevice(peer.id, grant.action, checked);
            await onChanged();
          } catch (error) {
            toast.error(grant.failure, { description: error instanceof Error ? error.message : String(error) });
          } finally {
            setBusy(false);
          }
        }} />
    </label>
  );
}

function GrantRow({ peers, grant, onChanged }: { peers: PairedDevice[]; grant: Grant; onChanged: () => Promise<unknown> }) {
  const id = useId();
  const several = peers.length > 1;
  const waiting = peers.filter((peer) => peer.direction !== "receive" && blockedBy(peer, grant));
  return (
    <div className="flex flex-col gap-x-4 gap-y-2.5 py-3.5 @lg/page:flex-row">
      <div className="flex min-w-0 flex-1 gap-3">
        <grant.icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
        <div className="min-w-0 space-y-0.5">
          <p id={`${id}-title`} className="text-sm font-medium">{grant.label(peers[0].peer.hostname)}</p>
          <div id={`${id}-detail`} className="max-w-prose space-y-0.5 text-xs text-muted-foreground">
            <p>{grant.detail}{grant.onRanyar && peers.some((peer) => peer.peer_satellite) && ` ${grant.onRanyar}`}</p>
            {waiting.length > 0 && (
              <p>{blockedBy(waiting[0], grant)}{several && <> in <span className="font-mono">{waiting.map((peer) => peer.workspace).join(", ")}</span></>}.</p>
            )}
          </div>
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap gap-x-6 gap-y-2 pl-7 @lg/page:flex-col @lg/page:items-end @lg/page:pl-0">
        {peers.map((peer) => <GrantSwitch key={peer.id} peer={peer} grant={grant} row={id} onChanged={onChanged} />)}
      </div>
    </div>
  );
}

/** What one paired device may do here, over every workspace it is paired in: closed, a line saying what is allowed;
 * open, a row for each grant with a switch per workspace. */
export function DeviceAccess({ peers, onChanged }: { peers: PairedDevice[]; onChanged: () => Promise<unknown> }) {
  const active = peers.filter((peer) => peer.state === "active");
  if (!active.length) return null;
  const host = active[0].peer.hostname;
  const several = active.length > 1;
  const allowed = active.map((peer) => ({ peer, names: GRANTS.filter((grant) => peer[grant.action] === true).map((grant) => grant.short) }))
    .filter(({ names }) => names.length > 0);
  const receiving = active.filter((peer) => peer.direction === "receive");
  return (
    <Collapsible className="rounded-xl border border-border">
      <CollapsibleTrigger className="group flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-left outline-none hover:bg-muted/40 focus-visible:ring-3 focus-visible:ring-ring/50">
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-medium">What {host} may do here</span>
          <span className="mt-0.5 block text-xs text-muted-foreground">
            {allowed.length === 0 ? "Nothing allowed" : allowed.map(({ peer, names }) => (
              <span key={peer.id} className="block">{several ? <span className="font-mono">{peer.workspace}: </span> : "Allowed: "}{names.join(", ")}</span>
            ))}
          </span>
        </span>
        <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-data-[panel-open]:rotate-180" aria-hidden />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="border-t border-border px-3.5 pt-3">
          <p className="max-w-prose text-xs text-muted-foreground">
            Each switch is off until you turn it on here, and holds for the workspace beside it.
            {receiving.length > 0 && <> In <span className="font-mono">{receiving.map((peer) => peer.workspace).join(", ")}</span> this
              device only receives from {host}, so nothing can be turned on there.</>}
          </p>
          <div className="divide-y divide-border">
            {GRANTS.map((grant) => {
              const offered = active.filter((peer) => offers(peer, grant));
              return offered.length > 0 && <GrantRow key={grant.action} peers={offered} grant={grant} onChanged={onChanged} />;
            })}
          </div>
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}
