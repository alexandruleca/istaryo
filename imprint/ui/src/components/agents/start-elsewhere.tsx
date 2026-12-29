"use client";

import { useEffect, useRef, useState } from "react";
import { RotateCw, Send, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Spinner } from "@/components/loaders";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ApiError, getStartOptions, startOnDevice, type LiveDevice, type StartRequest } from "@/lib/api";
import { StartFields, useStartForm } from "./start-form";

/** One press of Start: what it asks for, and the key that device knows it by when it is sent again, if its release reads
 * one (`keyed`): an earlier one starts a second session when it is asked again. */
type Press = { request: StartRequest; key: string; keyed: boolean };

const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");

/** Whether a start that failed started nothing for sure. Without an answer from that device, or from this dashboard, it
 * may have gone through all the same. */
const refused = (error: unknown): error is ApiError => error instanceof ApiError && error.body.unanswered !== true
  && (error.status < 500 || typeof error.body.state === "string");

/**
 * New session on a linked device (ADR 0689), from its section on Live: the form the phone's sheet has too, with what
 * that device offers, and the start over the live link once the person presses Start. That device checks its own
 * switch again. A start may take 90 seconds: the dialog may be closed meanwhile, and stays mounted to say how it ended.
 * When no answer comes, the session may run there, so nothing is started again unless the person says so.
 */
export function NewSessionThere({ device, open, onOpenChange, onStarted }: {
  device: LiveDevice; open: boolean; onOpenChange: (open: boolean) => void; onStarted: (session: string) => void;
}) {
  const { name, fingerprint } = device;
  const ready = device.start?.state === "ready";
  const form = useStartForm({ device: fingerprint, ready: open && ready, name, answers: device.answer_workspaces ?? [],
    ask: getStartOptions, look: "page" });
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  // The start whose answer never came, with what is known of it.
  const [lost, setLost] = useState<{ press: Press; why: string } | null>(null);
  // Whether the dialog, and the page it is on, are still there when the answer comes.
  const showing = useRef({ open, page: true });
  useEffect(() => { showing.current.open = open; }, [open]);
  useEffect(() => {
    const now = showing.current;
    now.page = true;
    return () => { now.page = now.open = false; };
  }, []);

  async function start(press: Press) {
    if (busy) return;
    setBusy(true);
    setFailed(null);
    try {
      const { session } = await startOnDevice(fingerprint, press.request, press.key);
      setLost(null);
      form.set({ text: "", idea: "" });
      if (showing.current.open) {
        onOpenChange(false);
        onStarted(session.id);
      } else {
        toast.success(`Started on ${name}`, { description: press.request.project || press.request.idea,
          action: showing.current.page ? { label: "Open", onClick: () => onStarted(session.id) } : undefined });
      }
    } catch (error) {
      if (!refused(error)) {
        const why = error instanceof ApiError && error.body.unanswered === true ? error.message
          : `This dashboard did not answer, so the session may have started on ${name}.`;
        setLost({ press, why });
        if (!showing.current.open) toast.warning(`No answer from ${name}`, { description: `${why} Look for it on Live.` });
      } else {
        // Asked again, that device refuses only a start that never went through: the first one started nothing either.
        // Without its own word, that stays open.
        const unknown = !!lost && error.status !== 409;
        if (!unknown) setLost(null);
        setFailed(unknown ? error.message : `Not started: ${error.message}`);
        if (!showing.current.open) toast.error(unknown ? `Could not ask ${name}` : `Not started on ${name}`, { description: error.message });
      }
    } finally {
      setBusy(false);
    }
  }
  // Known of a device only while it is linked, so one that went away since is as it was when it was asked.
  const keyed = ready ? device.start?.keys === true : lost?.press.keyed === true;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>New session on {name}</DialogTitle>
          <DialogDescription>
            Istaryo starts an agent on {name} and you talk to it here. It keeps running there while this page is closed, until you stop it.
          </DialogDescription>
        </DialogHeader>
        <form className="grid min-w-0 gap-3.5" aria-label={`New session on ${name}`}
          onSubmit={(e) => { e.preventDefault(); if (!lost && ready && !form.note) void start({ request: form.request(), key: newKey(), keyed }); }}>
          {!ready && <Alert data-testid="start-reason"><AlertDescription>{device.start?.why ?? `${name} starts no sessions from here.`}</AlertDescription></Alert>}
          {ready && form.error && (
            <Alert variant="destructive">
              <AlertDescription className="break-words">{form.error}</AlertDescription>
              <Button type="button" variant="outline" size="xs" className="mt-2 w-fit" onClick={form.retry}><RotateCw aria-hidden /> Try again</Button>
            </Alert>
          )}
          {ready && !form.options && !form.error && (
            <div className="flex items-center justify-center gap-2 py-4 text-xs text-muted-foreground" role="status"><Spinner /> {form.note}</div>
          )}
          {/* What was asked for stays as it is until it is known how it ended. */}
          <fieldset disabled={busy || !!lost} className="grid min-w-0 gap-3.5 disabled:opacity-60" aria-label="What to start">
            <StartFields start={form} name={name} />
          </fieldset>
          {lost && !busy && (
            <Alert role="alert" data-testid="start-lost" className="border-warning/30 bg-warning/10 *:[svg]:text-warning">
              <TriangleAlert aria-hidden />
              <AlertTitle>No answer from {name}</AlertTitle>
              <AlertDescription>
                {lost.why} Look for it under {name} on Live first.{" "}
                {keyed ? "Ask again asks about this same start and never starts a second one." : "Start another may start a second one."}
              </AlertDescription>
            </Alert>
          )}
          {failed && <p role="alert" className="text-sm break-words text-destructive">{failed}</p>}
          {form.options && (busy || (!lost && ready && form.note)) && (
            <p className="text-xs text-muted-foreground" role="status" data-testid="start-note">
              {busy ? `${lost ? `Asking ${name} about that start` : `Starting on ${name}`}… This can take up to 90 seconds. You can close this meanwhile.` : form.note}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>{busy || lost ? "Close" : "Cancel"}</Button>
            {lost ? (
              <>
                <Button type="button" variant="outline" disabled={busy} onClick={() => { setLost(null); setFailed(null); }}>Start another</Button>
                {keyed && (
                  <Button type="button" disabled={busy || !ready} onClick={() => void start(lost.press)}>
                    {busy ? <Spinner /> : <RotateCw aria-hidden />} Ask again
                  </Button>
                )}
              </>
            ) : (
              <Button type="submit" disabled={busy || !ready || !form.options || !!form.note}>
                {busy ? <Spinner /> : <Send aria-hidden />} Start
              </Button>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
