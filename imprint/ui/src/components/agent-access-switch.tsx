"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Switch } from "@/components/ui/switch";
import { useApi } from "@/lib/data-source";
import type { PairedDevice } from "@/lib/sync-api";

/** A local grant on one pair, set only on this device and never synced: "answer" lets the other device answer,
 * message and stop this device's agents (ADR 0252); "start" lets it start new sessions here (ADR 0531). */
export function AgentAccessSwitch({ peer, onChanged, grant = "answer" }: {
  peer: PairedDevice; onChanged: () => Promise<unknown>; grant?: "answer" | "start";
}) {
  const [busy, setBusy] = useState(false);
  const { controlPairedDevice } = useApi();
  if (peer.state !== "active") return null;
  const action = grant === "start" ? "lets_peer_start" : "lets_peer_answer";
  // The label alone names the Switch, workspace included: the grant is per pair, and one device can be paired
  // in several workspaces, so the name tells them apart as the visible text does.
  return (
    <label className="flex items-center gap-2 text-xs">
      <Switch checked={peer[action] === true} disabled={busy || peer.direction === "receive"}
        title={peer.direction === "receive" ? "This pair only receives from the other device" : undefined}
        onCheckedChange={async (checked) => {
          setBusy(true);
          try {
            await controlPairedDevice(peer.id, action, checked);
            await onChanged();
          } catch (error) {
            toast.error(grant === "start" ? "Could not change who starts sessions here" : "Could not change agent access",
              { description: error instanceof Error ? error.message : String(error) });
          } finally {
            setBusy(false);
          }
        }} />
      {grant === "start" ? <>Let {peer.peer.hostname} start sessions here</> : <>Let {peer.peer.hostname} answer my agents</>}
      {" "}<span className="text-muted-foreground">· {peer.workspace}</span>
    </label>
  );
}

/** Both grants of one pair, as Live and the Devices page show them. */
export function AgentAccessSwitches({ peer, onChanged }: { peer: PairedDevice; onChanged: () => Promise<unknown> }) {
  if (peer.state !== "active") return null;
  return (
    <>
      <AgentAccessSwitch peer={peer} onChanged={onChanged} />
      <AgentAccessSwitch peer={peer} onChanged={onChanged} grant="start" />
    </>
  );
}
