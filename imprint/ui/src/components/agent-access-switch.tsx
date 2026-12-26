"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Switch } from "@/components/ui/switch";
import { useApi } from "@/lib/data-source";
import type { PairedDevice } from "@/lib/sync-api";

const ACTIONS = { answer: "lets_peer_answer", start: "lets_peer_start", automode: "lets_peer_automode",
  dispatch: "lets_peer_dispatch", words: "takes_peer_words" } as const;
const FAILURES = { answer: "Could not change agent access", start: "Could not change who starts sessions here",
  automode: "Could not change who turns on automode", dispatch: "Could not change who controls this Dispatcher",
  words: "Could not change what counts as your own words" };

/** A local grant on one pair, set only on this device and never synced: "answer" lets the other device answer,
 * message and stop this device's agents (ADR 0252); "start" lets it start new sessions here (ADR 0531);
 * "automode" lets it have this device allow its agents' permission requests for a while (ADR 0554);
 * "dispatch" lets it read and change this device's Dispatcher roles and limits (ADR 0610);
 * "words" has agents take what the person sends from Ranyar under its PIN as their own words, approvals too (ADR 0624). */
export function AgentAccessSwitch({ peer, onChanged, grant = "answer" }: {
  peer: PairedDevice; onChanged: () => Promise<unknown>; grant?: keyof typeof ACTIONS;
}) {
  const [busy, setBusy] = useState(false);
  const { controlPairedDevice } = useApi();
  if (peer.state !== "active") return null;
  const action = ACTIONS[grant];
  // Automode allows what answering allows, without asking, and "words" is about the messages it lets through: both
  // need that switch on too.
  const blocked = peer.direction === "receive" ? "This pair only receives from the other device"
    : (grant === "automode" || grant === "words") && peer.lets_peer_answer !== true ? `Let ${peer.peer.hostname} answer your agents first` : undefined;
  // The label alone names the Switch, workspace included: the grant is per pair, and one device can be paired
  // in several workspaces, so the name tells them apart as the visible text does.
  return (
    <label className="flex items-center gap-2 text-xs">
      <Switch checked={peer[action] === true} disabled={busy || (!!blocked && peer[action] !== true)} title={blocked}
        onCheckedChange={async (checked) => {
          setBusy(true);
          try {
            await controlPairedDevice(peer.id, action, checked);
            await onChanged();
          } catch (error) {
            toast.error(FAILURES[grant], { description: error instanceof Error ? error.message : String(error) });
          } finally {
            setBusy(false);
          }
        }} />
      {grant === "start" ? <>Let {peer.peer.hostname} start sessions here</>
        : grant === "automode" ? <>Let {peer.peer.hostname} turn on automode</>
        : grant === "dispatch" ? <>Let {peer.peer.hostname} control this Dispatcher</>
        : grant === "words" ? <>Take what I confirm on {peer.peer.hostname} as my own words</>
        : <>Let {peer.peer.hostname} answer my agents</>}
      {" "}<span className="text-muted-foreground">· {peer.workspace}</span>
    </label>
  );
}

/** The grants of one pair, as Live and the Devices page show them: automode and own words only for a phone or
 * tablet, which alone turns the one on and confirms the other with a PIN, or where it is still allowed. */
export function AgentAccessSwitches({ peer, onChanged }: { peer: PairedDevice; onChanged: () => Promise<unknown> }) {
  if (peer.state !== "active") return null;
  return (
    <>
      <AgentAccessSwitch peer={peer} onChanged={onChanged} />
      <AgentAccessSwitch peer={peer} onChanged={onChanged} grant="start" />
      <AgentAccessSwitch peer={peer} onChanged={onChanged} grant="dispatch" />
      {(peer.peer_satellite || peer.lets_peer_automode) && <AgentAccessSwitch peer={peer} onChanged={onChanged} grant="automode" />}
      {(peer.peer_satellite || peer.takes_peer_words) && <div className="grid gap-1">
        <AgentAccessSwitch peer={peer} onChanged={onChanged} grant="words" />
        <p className="max-w-prose text-xs text-muted-foreground">
          A message you send there under Ranyar&apos;s PIN then counts as your approval. Sessions of Claude Code in a terminal
          take it so once they are restarted.
        </p>
      </div>}
    </>
  );
}
