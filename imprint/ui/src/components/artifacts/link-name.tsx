"use client";

import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Link2 } from "lucide-react";
import { Spinner } from "@/components/loaders";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { getLinkName, getShareHost, setLinkName, type ArtifactShareHost, type LinkName } from "@/lib/api";
import { controlPairedDevice, getPairedDevices, type PairedDevice } from "@/lib/sync-api";

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** As public_link.NAME_CHARS. */
const NAME_CHARS = 30;
/** The only site whose addresses carry a name. */
const SITE = "quentistaryo.com";

/** What was typed, as a link name may be written: "Ada Lovelace" is "ada-lovelace". A hyphen at the end stays
 * while the person types on. */
export function linkNameOf(typed: string): string {
  return typed.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-/, "").slice(0, NAME_CHARS);
}

/** A named address without its secret end: the site, then `part`, then the link's own id. */
export function NamedAddress({ part }: { part: string }) {
  return <span className="font-mono text-xs break-all">
    <span className="text-muted-foreground">{SITE}/</span>{part && <>{part}<span className="text-muted-foreground">/</span></>}
    <span className="text-muted-foreground">…</span>
  </span>;
}

/** The paired devices, each once: a name belongs to no workspace, and a phone or tablet makes no links. */
function devicesOf(pairs: PairedDevice[]): PairedDevice[] {
  const found = new Map<string, PairedDevice>();
  for (const pair of pairs) {
    if (pair.state !== "active" || pair.peer_satellite) continue;
    const kept = found.get(pair.peer.fingerprint);
    if (!kept || (kept.direction === "receive" && pair.direction !== "receive")) found.set(pair.peer.fingerprint, pair);
  }
  return [...found.values()].sort((a, b) => a.peer.hostname.localeCompare(b.peer.hostname));
}

function ShareName({ device, onChanged }: { device: PairedDevice; onChanged: () => Promise<unknown> }) {
  const [busy, setBusy] = useState(false);
  const blocked = device.direction === "receive" ? "This pair only receives from the other device" : undefined;
  return (
    <label className="flex min-h-8 items-center justify-between gap-3 text-sm pointer-coarse:min-h-11">
      <span className="min-w-0 truncate">{device.peer.hostname}</span>
      <Switch aria-label={`Share my link name with ${device.peer.hostname}`} checked={device.shares_link_name === true}
        disabled={busy || (!!blocked && !device.shares_link_name)} title={blocked}
        onCheckedChange={async (checked) => {
          setBusy(true);
          try {
            await controlPairedDevice(device.id, "shares_link_name", checked);
            await onChanged();
          } catch (error) {
            toast.error("Could not change who gets your link name", { description: message(error) });
          } finally {
            setBusy(false);
          }
        }} />
    </label>
  );
}

function LinkNameForm({ kept, host, onSaved, onClose }: {
  kept: LinkName; host: ArtifactShareHost | null; onSaved: (kept: LinkName) => void; onClose: () => void;
}) {
  const [name, setName] = useState(kept.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [devices, setDevices] = useState<PairedDevice[]>([]);
  // The relay answered, and a link through it carries no name.
  const unread = !!host?.host && !host.reads_names;
  const official = host?.viewer_mode !== "embedded" && host?.viewer_host === SITE;
  const readDevices = () => getPairedDevices().then((pairs) => setDevices(devicesOf(pairs)));
  useEffect(() => { void readDevices().catch(() => undefined); }, []);

  const wanted = name.replace(/-$/, "");
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      onSaved(await setLinkName(wanted));
      toast.success(!wanted ? "New links carry no name" : unread ? "Name saved" : "New links carry your name");
      onClose();
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void save(event)} className="grid gap-4">
      <div className="grid gap-2">
        <Input aria-label="Link name" aria-describedby="link-name-address" autoComplete="off" spellCheck={false} autoCapitalize="none"
          placeholder="No name" value={name} aria-invalid={!!error} disabled={busy}
          onChange={(event) => { setName(linkNameOf(event.target.value)); setError(""); }} />
        <p id="link-name-address" className="rounded-md bg-muted px-2.5 py-2">
          <NamedAddress part={wanted && `${wanted}-${kept.code || "······"}`} />
        </p>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <p className="text-xs text-muted-foreground">
          {kept.code ? "The six characters after your name" : "Istaryo adds six random characters, which"} tell your links from those of
          someone who picked the same name. They stay when you change it. Links you already sent keep their address.
        </p>
        {kept.heard_from && <p className="text-xs text-muted-foreground">This name came from {kept.heard_from}. Type another to use your own here.</p>}
        {unread && !!kept.name && <p role="status" className="text-xs text-amber-700 dark:text-amber-400">
          {official ? "Your relay does not put names in links yet. Until it does, new links leave yours out."
            : `Only links through ${SITE} carry a name. Your links open elsewhere and leave yours out.`}
        </p>}
      </div>
      {devices.length > 0 && (
        <fieldset className="grid gap-1">
          <legend className="mb-1 text-sm font-medium">Use this name on my other devices</legend>
          {devices.map((device) => <ShareName key={device.peer.fingerprint} device={device} onChanged={readDevices} />)}
          <p className="text-xs text-muted-foreground">
            A device where you set no name takes this one. If you share from that device too, the newest name wins on both.
          </p>
        </fieldset>
      )}
      <DialogFooter>
        <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Close</Button>
        <Button type="submit" disabled={busy || wanted === kept.name}>{busy && <Spinner />} {kept.name && !wanted ? "Remove name" : "Save"}</Button>
      </DialogFooter>
    </form>
  );
}

/** The button on the Artifacts page that opens the person's link name (ADR 0625). */
export function LinkNameButton() {
  const [open, setOpen] = useState(false);
  const [kept, setKept] = useState<LinkName | null>(null);
  const [host, setHost] = useState<ArtifactShareHost | null>(null);
  const [error, setError] = useState("");

  function show() {
    setOpen(true); setKept(null); setHost(null); setError("");
    getLinkName().then(setKept, (err) => setError(message(err)));
    getShareHost().then(setHost, () => undefined);  // it only adds a hint
  }

  return (
    <>
      <Button variant="outline" size="sm" className="pointer-coarse:h-11" onClick={show}><Link2 /> Link name</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent showCloseButton={false} className="max-h-[90dvh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Your name in Public links</DialogTitle>
            <DialogDescription>
              Everyone who gets a link sees it, and so do the chat apps it is sent through. It does not prove who made the link.
            </DialogDescription>
          </DialogHeader>
          {kept ? <LinkNameForm kept={kept} host={host} onSaved={setKept} onClose={() => setOpen(false)} />
            : error ? <p role="alert" className="text-sm text-destructive">{error}</p>
            : <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> Loading…</p>}
        </DialogContent>
      </Dialog>
    </>
  );
}
