"use client";

import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { cancelRemoteTurn, stopDispatched, stopRemoteAgent, type LiveAgent } from "@/lib/api";
import type { RemoteDevice } from "./conversation";
import { stops } from "./remote-write";

/** Ask before stopping a Dispatched session, or the running turn of a session a linked device hosts (ADR 0514). */
export function StopDialog({ agent, remote, name, open, onOpenChange, onChanged }: {
  agent: LiveAgent; remote?: RemoteDevice; name: string; open: boolean; onOpenChange: (open: boolean) => void; onChanged: () => void;
}) {
  const turn = remote && stops(agent, true) === "turn" ? remote : null;
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{turn ? `Stop ${name}'s turn?` : `Stop ${name}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            {turn
              ? `It stops what ${name} is doing on ${turn.name} and answers the requests it waits on as cancelled. The session stays open for your next prompt.`
              : `The Dispatcher stops this session and keeps its worktree${agent.task ? `; ${agent.task.id} goes back to the Board` : ""}.`}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Keep it running</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={async () => {
            onOpenChange(false);
            try {
              if (turn) {
                const { cancelled } = await cancelRemoteTurn(turn.fingerprint, agent.id);
                if (cancelled) toast.success(`Stopping ${name}'s turn`);
                else toast.info(`${name} was not running a turn`);
              } else {
                const run = agent.dispatched!.run;
                if (remote) await stopRemoteAgent(remote.fingerprint, agent.id, run);
                else await stopDispatched(run);
                toast.success(`Stopping ${name}`);
              }
              onChanged();
            }
            catch (e) { toast.error("Not stopped", { description: e instanceof Error ? e.message : String(e) }); }
          }}>{turn ? "Stop the turn" : "Stop"}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
