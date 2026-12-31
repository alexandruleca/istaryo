"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { toast } from "sonner";
import { Check, Copy, Link2Off, Presentation, RefreshCw, Share2, TriangleAlert } from "lucide-react";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Timestamp, absoluteTime } from "@/components/timestamp";
import { copyText } from "@/components/agents/board/links";
import {
  ApiError,
  type ArtifactDetail, type ArtifactLink, type ArtifactLinks, type ArtifactShared, type ArtifactShareHost, type ArtifactVersion,
} from "@/lib/api";
import { useApi, type Api } from "@/lib/data-source";
import { cn } from "@/lib/utils";
import { authorName } from "./artifact-card";
import { NamedAddress } from "./link-name";

// Public links (ADR 0412). A link's address holds its key, so it lives only in
// this page's memory: it comes from the answers to the person's POSTs and goes
// to the clipboard, never into the page's address, a GET, a log or storage.
//
// Ranyar shows the same dialogs over the phone's data (ADR 0711): a laptop
// makes and serves its links, so they have neither a preview nor a name there.

/** What the dialogs do otherwise in Ranyar. */
export type OnPhone = {
  /** One link's address, read only when the person copies or shares it. */
  address: (link: ArtifactLink) => Promise<string>;
  /** Hands an address to Android's share sheet. */
  share: (url: string) => void;
};

/** How long a link lasts: from an hour to the 7 days the API allows. */
const EXPIRIES = [
  { hours: 1, label: "1 hour" },
  { hours: 6, label: "6 hours" },
  { hours: 24, label: "24 hours" },
  { hours: 72, label: "3 days" },
  { hours: 168, label: "7 days" },
];

const REVOCATION_DETAILS = "Your other devices stop when the revocation reaches them or the link expires. People keep any copies they saved.";
const REVOCATION_ON_PHONE = "Your laptops stop serving it when the revocation reaches them or the link expires. People keep any copies they saved.";

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** The relay's answer, or why it could not be asked, as an unavailable host. */
function askShareHost(api: Api, workspace?: string, fresh = false): Promise<ArtifactShareHost> {
  return api.getShareHost(workspace, fresh).catch((error) => ({
    host: null, reason: `Could not ask whether Public links work here: ${message(error)}`, default_hours: 24, max_hours: 168,
  }));
}

/** "in 40 min", "in 23 h", "in 6 d": how long until a moment ahead. */
export function untilLabel(seconds: number, now: Date): string {
  const left = seconds - now.getTime() / 1000;
  const minutes = Math.round(left / 60);
  if (minutes < 60) return `in ${Math.max(1, minutes)} min`;
  const hours = Math.round(left / 3600);
  return hours < 48 ? `in ${hours} h` : `in ${Math.round(left / 86400)} d`;
}

/** A link's address, or how to read it once it is needed. */
type Address = string | (() => Promise<string>);

/** Reads an address, or says why there is none. */
async function read(url: Address): Promise<string | undefined> {
  try {
    return typeof url === "string" ? url : await url();
  } catch (e) {
    toast.error("Could not read the link", { description: message(e) });
  }
}

/** Copy a Public link, with a tick for a moment once it is on the clipboard. */
function CopyLink({ url, size = "sm" }: { url: Address; size?: "xs" | "sm" }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    const address = await read(url);
    if (!address) return;
    try {
      await copyText(address);
    } catch {
      toast.error("Could not copy the link", { description: "Select it and copy it instead." });
      return;
    }
    toast.success("Public link copied");
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <Button size={size} variant="outline" onClick={() => void copy()}>
      {copied ? <Check className="text-emerald-600 dark:text-emerald-400" /> : <Copy />} {copied ? "Copied" : "Copy"}
    </Button>
  );
}

/** Hands a Public link to another app on the phone. */
function SendLink({ url, share, size = "sm" }: { url: Address; share: OnPhone["share"]; size?: "xs" | "sm" }) {
  return (
    <Button size={size} variant="outline" onClick={() => void read(url).then((address) => { if (address) share(address); })}><Share2 /> Share</Button>
  );
}

/** The address of a link just made, ready to copy, and when it ends. */
function MadeLink({ created, now, phone }: { created: ArtifactShared["created"]; now: Date; phone?: OnPhone }) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
        {/* Takes the focus from "Create the link", which this replaces, and selects the link. */}
        <Input readOnly value={created.url} aria-label="Public link" className="font-mono text-xs" autoFocus
          onFocus={(e) => e.currentTarget.select()} />
        <CopyLink url={created.url} />
        {phone && <SendLink url={created.url} share={phone.share} />}
      </div>
      <p className="text-xs text-muted-foreground">
        Expires <Timestamp seconds={created.expires_at} now={now} text={untilLabel(created.expires_at, now)} />, on {absoluteTime(created.expires_at)}.
        You can revoke it sooner from Public links.
      </p>
    </div>
  );
}

/** Share one Version through a Public link: how long it lasts, a warning
 * that anyone holding it can open it, then the link to copy. Says why when
 * the relay this device syncs through offers no Public links, and in Ranyar
 * (`phone`) why each laptop cannot make one. */
export function ShareDialog({ artifact, version, workspace, now, phone, onAnswer, onShowLinks, onClose }: {
  artifact: ArtifactDetail; version: ArtifactVersion; workspace?: string; now: Date; phone?: OnPhone;
  onAnswer: (answer: ArtifactShared) => void; onShowLinks: () => void; onClose: () => void;
}) {
  const api = useApi();
  const [host, setHost] = useState<ArtifactShareHost | null>(null);
  const [asking, setAsking] = useState(true);
  const [publishPreview, setPublishPreview] = useState(!phone);
  const [named, setNamed] = useState(true);
  const [title, setTitle] = useState(() => Array.from(artifact.title.replace(/\s+/g, " ").trim()).slice(0, 100).join(""));
  const [description, setDescription] = useState(() => Array.from(
    artifact.description.replace(/\s+/g, " ").trim() || `View version ${version.number} of this Artifact in Istaryo.`
  ).slice(0, 200).join(""));
  const [hours, setHours] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<ArtifactShared["created"] | null>(null);

  useEffect(() => {
    let live = true;
    void askShareHost(api, workspace).then((answer) => { if (live) { setHost(answer); setAsking(false); } });
    return () => { live = false; };
  }, [api, workspace]);

  function askAgain() {
    setAsking(true);
    setError(null);
    void askShareHost(api, workspace, true).then((answer) => { setHost(answer); setAsking(false); });
  }

  const choices = EXPIRIES.filter((choice) => choice.hours <= (host?.max_hours ?? 168));
  const fallback = choices.some((choice) => choice.hours === host?.default_hours) ? host!.default_hours : 24;
  const chosen = hours ?? fallback;

  async function create() {
    setCreating(true);
    setError(null);
    try {
      const answer = await api.shareArtifactVersion(artifact.id, version.id, chosen, workspace,
        publishPreview ? { title: title.trim(), description: description.trim() } : undefined, named);
      setCreated(answer.created);
      onAnswer(answer);
    } catch (e) {
      if (e instanceof ApiError && e.body.canceled) return;  // no PIN on the phone, so nothing was asked of a laptop
      setError(message(e));
      // A relay that stopped serving links shows as unavailable, with its reason.
      void askShareHost(api, workspace).then(setHost);
    } finally {
      setCreating(false);
    }
  }

  const unavailable = !asking && !host?.host;
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{created ? `v${created.number} is shared` : `Share v${version.number} of “${artifact.title}”`}</DialogTitle>
          <DialogDescription>
            {created
              ? "Anyone with this link can open the Version without signing in."
              : "A Public link shows this Version to people without Istaryo, served from one of your devices that is online and holds it."}
          </DialogDescription>
        </DialogHeader>
        {created ? <MadeLink created={created} now={now} phone={phone} /> : (
          <div className="space-y-4">
            {asking && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> {phone ? "Asking your laptops…" : "Asking your relay…"}</p>}
            {unavailable && (
              <Alert>
                <Link2Off />
                <AlertTitle>Public links are not available</AlertTitle>
                <AlertDescription>
                  <span className="block whitespace-pre-line">{host?.reason || "Your relay serves no Public links."}</span>
                  <Button size="xs" variant="outline" className="mt-2" onClick={askAgain}><RefreshCw /> Check again</Button>
                </AlertDescription>
              </Alert>
            )}
            {!asking && host?.host && (
              <>
                <Alert className="border-amber-500/40 bg-amber-500/5">
                  <TriangleAlert className="text-amber-600 dark:text-amber-400" />
                  <AlertTitle>Anyone with the link can open it</AlertTitle>
                  <AlertDescription>
                    No sign-in is asked. Send it only to people who may see v{version.number}, and revoke it when they are done.
                  </AlertDescription>
                </Alert>
                {!phone && <div className="space-y-2">
                  <label className="flex items-center gap-2 text-sm font-medium">
                    <Checkbox checked={publishPreview} onCheckedChange={setPublishPreview} disabled={creating} />
                    Publish a link preview
                  </label>
                  {publishPreview ? (
                    <>
                      <p className="text-xs text-muted-foreground">
                        The title and description are public. Relay operators and chat apps can see them and may keep them after the link expires.
                      </p>
                      <Input aria-label="Public title" placeholder="Public title" value={title} maxLength={100}
                        disabled={creating} onChange={(e) => setTitle(e.target.value)} />
                      <Input aria-label="Public description" placeholder="Public description" value={description} maxLength={200}
                        disabled={creating} onChange={(e) => setDescription(e.target.value)} />
                    </>
                  ) : <p className="text-xs text-muted-foreground">Chats will show a generic Istaryo card.</p>}
                </div>}
                {host.link_name && (
                  <div className="space-y-1.5">
                    <label className="flex items-center gap-2 text-sm font-medium">
                      <Checkbox checked={named} onCheckedChange={setNamed} disabled={creating} />
                      Put my link name in the address
                    </label>
                    <p><NamedAddress part={named ? host.link_name : ""} /></p>
                  </div>
                )}
                <div className="space-y-1.5">
                  <p id="share-expiry" className="text-sm font-medium">Expires after</p>
                  <ToggleGroup aria-labelledby="share-expiry" size="sm" variant="outline" value={[String(chosen)]} className="flex-wrap"
                    onValueChange={(value) => { if (value[0]) setHours(Number(value[0])); }}>
                    {choices.map((choice) => (
                      <ToggleGroupItem key={choice.hours} value={String(choice.hours)}
                        className="text-muted-foreground aria-pressed:border-foreground/30 aria-pressed:text-foreground">
                        {choice.label}
                      </ToggleGroupItem>
                    ))}
                  </ToggleGroup>
                  <p className="text-xs text-muted-foreground">{host.viewer_mode === "external"
                    ? `Viewer at ${host.viewer_host} can read this link’s key.`
                    : `The relay serving ${host.host} can read this link’s key.`}</p>
                </div>
                {phone && <p className="text-xs text-muted-foreground">{host.device} makes the link. Ranyar may ask for your PIN first. Chats will show a generic Istaryo card.</p>}
              </>
            )}
            {error && <p role="alert" className="text-sm text-destructive">Could not share it: {error}</p>}
          </div>
        )}
        <DialogFooter>
          {created ? (
            <>
              <Button variant="ghost" onClick={onShowLinks}>Public links</Button>
              <Button onClick={onClose}>Done</Button>
            </>
          ) : (
            <>
              <Button variant="ghost" onClick={onClose}>Cancel</Button>
              <Button disabled={asking || !host?.host || creating || (publishPreview && (!title.trim() || !description.trim()))} onClick={() => void create()}>
                {creating ? "Creating…" : "Create the link"}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** How a link stands now: its server answer, or expired since then. */
export function standing(link: ArtifactLink, now: Date): "live" | "revoked" | "expired" {
  if (link.ended) return link.ended.reason === "revoked" ? "revoked" : "expired";
  return link.live && link.expires_at > now.getTime() / 1000 ? "live" : "expired";
}

/** When a link expired: its expiry, even when a device that slept past it
 * recorded the end later (as `_ended_at` in imprint/artifacts/links.py). */
const expiredAt = (link: ArtifactLink) => Math.min(link.ended?.at ?? link.expires_at, link.expires_at);

const viewsLabel = (views: number) => (views === 0 ? "No views yet" : views === 1 ? "1 view" : `${views} views`);

function LinkRow({ link, url, reading, now, phone, onRevoke, onPresent }: {
  link: ArtifactLink; url: Address | null | undefined; reading: boolean; now: Date; phone?: OnPhone; onRevoke: () => void; onPresent?: () => void;
}) {
  const stands = standing(link, now);
  const live = stands === "live";
  return (
    <li aria-label={`Link to v${link.number ?? "?"}, ${stands}`}
      className={cn("flex min-w-0 flex-col gap-1.5 rounded-lg border border-border px-3 py-2.5", !live && "bg-muted/30 opacity-60")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm font-medium">v{link.number ?? "?"}</span>
        <Badge variant={live ? "secondary" : "outline"}>{live ? "Live" : stands === "revoked" ? "Revoked" : "Expired"}</Badge>
        <span className="ml-auto text-xs tabular-nums text-muted-foreground">{viewsLabel(link.views)}</span>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        {live && <span>Expires <Timestamp seconds={link.expires_at} now={now} text={untilLabel(link.expires_at, now)} /></span>}
        {stands === "revoked" && link.ended && (
          <span>Revoked <Timestamp seconds={link.ended.at} now={now} /> by {authorName(link.ended.by)}</span>
        )}
        {stands === "expired" && <span>Expired <Timestamp seconds={expiredAt(link)} now={now} /></span>}
        <span aria-hidden>·</span>
        <span>Made <Timestamp seconds={link.created_at} now={now} />{link.created_by.device_name ? ` on ${link.created_by.device_name}` : ""}</span>
        <span aria-hidden>·</span>
        <span className="truncate">{link.host}</span>
      </div>
      {live && (
        <div className="flex flex-wrap gap-1">
          {url ? <CopyLink url={url} size="xs" />
            : <Button size="xs" variant="outline" disabled title={reading ? "Reading the link…" : "This device does not hold its key"}><Copy /> Copy</Button>}
          {url && phone && <SendLink url={url} share={phone.share} size="xs" />}
          {onPresent && (
            <Button size="xs" variant="outline" onClick={onPresent} title="Everyone with this link follows you in the page">
              <Presentation /> Present
            </Button>
          )}
          <Button size="xs" variant="ghost" className="text-destructive hover:text-destructive" onClick={onRevoke}><Link2Off /> Revoke</Button>
        </div>
      )}
    </li>
  );
}

/** Every Public link of an Artifact: its Version, expiry and views, with
 * Copy and Revoke while it is live. Reads the addresses as it opens; in
 * Ranyar (`phone`) each only when it is copied or shared. */
export function LinksDialog({ artifact, urls = {}, workspace, now, phone, note, onAnswer, onClose, onPresent, onCreate }: {
  artifact: ArtifactDetail; urls?: Record<string, string>; workspace?: string; now: Date; phone?: OnPhone;
  /** Said above the list, such as a link that is not in it yet. */
  note?: string;
  onAnswer: (answer: ArtifactLinks) => void; onClose: () => void;
  /** Present a live link (ADR 0418); absent while one is presented. */
  onPresent?: (link: ArtifactLink) => void;
  /** Make another link, from here where no panel beside it offers one. */
  onCreate?: { label: string; open: () => void };
}) {
  const api = useApi();
  const [reading, setReading] = useState(!phone);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<ArtifactLink | null>(null);
  const [ending, setEnding] = useState(false);
  const took = useEffectEvent((answer: ArtifactLinks) => onAnswer(answer));
  // A confirmed revoke removes the button that opened the confirmation, so
  // the focus goes to Done instead, inside this dialog.
  const done = useRef<HTMLButtonElement>(null);
  const revoked = useRef(false);

  // Once as it opens: the detail is fetched again on every change, without addresses.
  const readsAll = !phone;
  useEffect(() => {
    if (!readsAll) return;
    let live = true;
    api.getArtifactLinkAddresses(artifact.id, workspace)
      .then((answer) => { if (live) took(answer); })
      .catch((e) => { if (live) setError(message(e)); })
      .finally(() => { if (live) setReading(false); });
    return () => { live = false; };
  }, [api, artifact.id, workspace, readsAll]);

  async function revoke(link: ArtifactLink) {
    setEnding(true);
    try {
      onAnswer(await api.revokeArtifactLink(artifact.id, link.link, workspace));
      toast.success(phone ? `Revoked the link to v${link.number ?? "?"}` : `This device has stopped serving the link to v${link.number ?? "?"}`, {
        description: phone ? REVOCATION_ON_PHONE : REVOCATION_DETAILS,
      });
      revoked.current = true;
      setRevoking(null);
    } catch (e) {
      toast.error("Could not revoke it", { description: message(e) });
    } finally {
      setEnding(false);
    }
  }

  const links = artifact.links ?? [];
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="flex max-h-[85dvh] flex-col sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Public links of “{artifact.title}”</DialogTitle>
          <DialogDescription>
            Anyone with a live link can open its Version. Each device stops serving the link when it receives the revocation or the link expires.
          </DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">Could not read the links: {error}</p>}
        {note && <p role="status" className="text-sm text-muted-foreground">{note}</p>}
        {links.length
          ? (
            <ul aria-label="Public links" className="min-h-0 flex-1 space-y-2 overflow-auto">
              {links.map((link) => (
                <LinkRow key={link.link} link={link} url={phone ? () => phone.address(link) : urls[link.link]} reading={reading} now={now} phone={phone}
                  onRevoke={() => { revoked.current = false; setRevoking(link); }}
                  onPresent={onPresent && (() => onPresent(link))} />
              ))}
            </ul>
          )
          : !note && <p className="text-sm text-muted-foreground">No Version of it has been shared yet.</p>}
        <DialogFooter>
          {onCreate && <Button variant="outline" onClick={onCreate.open}>{onCreate.label}</Button>}
          <Button ref={done} onClick={onClose}>Done</Button>
        </DialogFooter>
        <AlertDialog open={!!revoking} onOpenChange={(open) => { if (!open) setRevoking(null); }}>
          <AlertDialogContent finalFocus={() => (revoked.current ? done.current : true)}>
            <AlertDialogHeader>
              <AlertDialogTitle>Revoke the link to v{revoking?.number ?? "?"}?</AlertDialogTitle>
              <AlertDialogDescription>
                {phone ? REVOCATION_ON_PHONE : `This device stops serving the link now. ${REVOCATION_DETAILS}`} You can’t undo this, but you can create a new link.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <Button variant="destructive" disabled={ending} onClick={() => { if (revoking) void revoke(revoking); }}>Revoke</Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </DialogContent>
    </Dialog>
  );
}
