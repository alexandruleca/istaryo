"use client";

import type { ReactNode } from "react";
import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { cancelRemoteTurn, stopDispatched, stopRemoteAgent, type LiveAgent, type RunChild, type StopOutcome } from "@/lib/api";
import { clientName } from "./format";
import type { RemoteDevice } from "./conversation";
import { stops } from "./remote-write";

/** What the button that asks says: a Dispatched run ends, a hosted session's turn is cancelled. */
export const STOP_LABEL = { run: "Stop run", turn: "Stop the turn" } as const;

function AskFirst({ title, children, action, open, onOpenChange, onStop }: {
  title: string; children: ReactNode; action: string; open: boolean; onOpenChange: (open: boolean) => void; onStop: () => Promise<void>;
}) {
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription render={<div className="grid gap-2" />}>{children}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Keep it running</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={async () => {
            onOpenChange(false);
            try { await onStop(); }
            catch (e) { toast.error("Not stopped", { description: e instanceof Error ? e.message : String(e) }); }
          }}>{action}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** Ask before a Dispatched run ends (ADR 0220): it names the sub-agents in use lately, which end with it. `known` is
 * null or undefined where that is not known: its client does not report them, or the device's release does not say. */
export function StopRunDialog({ name, task, known, on, open, onOpenChange, stop, onStopped }: {
  name: string; task?: string | null; known: RunChild[] | null | undefined; on?: string; open: boolean; onOpenChange: (open: boolean) => void;
  stop: () => Promise<{ outcome?: StopOutcome }>; onStopped: () => void;
}) {
  return (
    <AskFirst title={`Stop ${name}?`} action={STOP_LABEL.run} open={open} onOpenChange={onOpenChange} onStop={async () => {
      const { outcome } = await stop();
      if (outcome === "already_ended") toast.info(`Already ended: ${name}`);
      else toast.success(`Stopped ${name}`);
      onStopped();
    }}>
      <p>This Dispatched run ends{on ? ` on ${on}` : ""}, with everything its client started. Its worktree stays{task ? `, and ${task} goes back to the Board` : ""}.</p>
      {known && known.length > 0 && (
        <div>
          <p>{known.length === 1 ? "The sub-agent it started ends with it:" : `The ${known.length} sub-agents it started end with it:`}</p>
          <ul className="mx-auto mt-1 w-fit list-disc pl-5 text-left sm:mx-0" aria-label="Sub-agents that end with it">
            {known.map((child) => (
              <li key={child.id}>{child.name || clientName(child.client)}{child.name ? ` (${clientName(child.client)})` : ""}{child.task ? ` on ${child.task}` : ""}</li>
            ))}
          </ul>
        </div>
      )}
      {known?.length === 0 && <p>It used no sub-agent in the last 10 minutes.</p>}
      <p>Other sessions in the same folder keep running.</p>
    </AskFirst>
  );
}

/** Ask before stopping a Dispatched run, or the running turn of a session a linked device hosts (ADR 0530). */
export function StopDialog({ agent, remote, name, open, onOpenChange, onChanged }: {
  agent: LiveAgent; remote?: RemoteDevice; name: string; open: boolean; onOpenChange: (open: boolean) => void; onChanged: () => void;
}) {
  if (remote && stops(agent, true) === "turn") {
    return (
      <AskFirst title={`Stop ${name}'s turn?`} action={STOP_LABEL.turn} open={open} onOpenChange={onOpenChange} onStop={async () => {
        const { cancelled } = await cancelRemoteTurn(remote.fingerprint, agent.id);
        if (cancelled) toast.success(`Stopping ${name}'s turn`);
        else toast.info(`${name} was not running a turn`);
        onChanged();
      }}>
        <p>It stops what {name} is doing on {remote.name} and answers the requests it waits on as cancelled. The session stays open for your next prompt.</p>
        <p>Other sessions in the same folder keep running.</p>
      </AskFirst>
    );
  }
  if (!agent.dispatched) return null;
  const run = agent.dispatched.run;
  return (
    <StopRunDialog name={name} task={agent.task?.id} known={agent.dispatched.children} on={remote?.name} open={open} onOpenChange={onOpenChange}
      stop={() => remote ? stopRemoteAgent(remote.fingerprint, agent.id, run) : stopDispatched(run)} onStopped={onChanged} />
  );
}
