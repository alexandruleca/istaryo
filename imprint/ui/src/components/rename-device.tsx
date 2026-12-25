"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Spinner } from "@/components/loaders";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useApi } from "@/lib/data-source";
import type { PairedDevice } from "@/lib/sync-api";

/** As sync_pairs.NAME_CHARS. */
const NAME_CHARS = 64;

/** The person's name for a paired device, kept on this device alone (ADR 0623); an empty one shows the device's own. */
export function RenameDevice({ peer, open, onOpenChange, onRenamed }: {
  peer: PairedDevice; open: boolean; onOpenChange: (open: boolean) => void; onRenamed: () => Promise<unknown>;
}) {
  const { renamePairedDevice } = useApi();
  const { hostname, own_name: ownName } = peer.peer;
  const own = ownName ?? hostname;
  const [name, setName] = useState(hostname);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    const wanted = name.trim();
    // Its own name, unchanged, is no name given here: the device may go on changing it.
    const given = ownName === undefined && wanted === own ? "" : wanted;
    setBusy(true); setError("");
    try {
      await renamePairedDevice(peer.id, given);
      await onRenamed();
      toast.success(given ? `Renamed to ${given}` : `Showing its own name${own && `, ${own}`}`);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally { setBusy(false); }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!busy) onOpenChange(next); }}>
      <DialogContent showCloseButton={false} aria-busy={busy}>
        <form onSubmit={(event) => void save(event)} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Rename paired device</DialogTitle>
            <DialogDescription>
              The name you give shows only here. Leave it empty to show the device&apos;s own name{own && `, ${own}`}.
            </DialogDescription>
          </DialogHeader>
          <Input aria-label="Device name" autoComplete="off" maxLength={NAME_CHARS} value={name} placeholder={own}
            aria-invalid={!!error} onFocus={(event) => event.target.select()} onChange={(event) => setName(event.target.value)} />
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={busy}>{busy && <Spinner />} Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
