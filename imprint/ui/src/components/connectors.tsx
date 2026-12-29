"use client";

import { useCallback, useEffect, useId, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { CalendarDays, CircleAlert, CircleCheck, ExternalLink, LogIn, LogOut, Mail, Plug, Plus, Trash2 } from "lucide-react";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Spinner } from "@/components/loaders";
import { PageHeader } from "@/components/split-page";
import {
  addConnector, cancelSignIn, changeGoogleClient, getConnectors, letConnectorChange, removeConnector, shareConnector, signOutConnector, startSignIn,
  type Connector, type Connectors as Listing,
} from "@/lib/api";
import { useCached } from "@/lib/use-cached";

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));
const ICONS: Record<string, typeof Plug> = { gmail: Mail, "google-calendar": CalendarDays };
const isGoogle = (kind: string) => kind === "gmail" || kind === "google-calendar";
/** Google's own page for a client that only its maker uses: a program on this computer, for agents. */
const GOOGLE_SETUP = "https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp&clientType=desktop&isAgent=true";
const POLL_MS = 1500;
const list = new Intl.ListFormat("en");

type Open = { on: "add" } | { on: "google" | "sign-in" | "changes" | "sign-out" | "remove"; id: string };

/** The services the person signed in to, which their agents read through Istaryo (imprint/connectors). */
export function Connectors() {
  const [open, setOpen] = useState<Open | null>(null);
  const listing = useCached("connectors", getConnectors, { persist: false, revalidateOnJobs: false, workspaceOf: (answer) => answer.workspace });
  const { data } = listing;
  const several = (data?.workspaces ?? 1) > 1;
  const at = open && "id" in open ? data?.connectors?.find((found) => found.id === open.id) : undefined;
  const client = data?.google_clients?.find((found) => found.id === (open?.on === "google" ? open.id : at?.google_client));
  const close = () => setOpen(null);

  return (
    <div className="mx-auto w-full max-w-4xl pb-10">
      <PageHeader title="Connectors" count={data?.connectors?.length}
        description={`Services you sign in to once, so that ${several ? `the agents of the workspace ${data?.workspace}` : "your agents on this computer"} can read from them. They change nothing, unless you let them ask: then you approve each change yourself.`}
        actions={<Button data-tour="connectors-new" onClick={() => setOpen({ on: "add" })} disabled={!data?.services}><Plus />Add a connector</Button>} />
      <div className="space-y-4 px-4 sm:px-8">
        {listing.error && !data ? <p role="alert" className="text-sm text-destructive">Connectors could not load: {listing.error.message}</p>
          : !data ? <Skeleton className="h-24 w-full rounded-lg" />
          : !data.connectors?.length ? (
            <Empty className="border border-dashed">
              <EmptyHeader>
                <EmptyTitle>No connectors yet</EmptyTitle>
                <EmptyDescription>Add Gmail, Google Calendar, or an MCP server by its address.</EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : (
            <ul aria-label="Connectors" data-tour="connectors-list" className="divide-y divide-border rounded-lg border border-border">
              {data.connectors.map((found) => (
                <Row key={found.id} connector={found} workspace={several || found.shared ? data.workspace : ""}
                  onOpen={(on) => setOpen({ on, id: found.id })} onChanged={listing.mutate} />
              ))}
            </ul>
          )}
        {!!data?.connectors?.length && !!data.lent_to?.length && (
          <p className="text-xs wrap-anywhere text-muted-foreground">
            Agents on {list.format(data.lent_to)} may read {data.connectors.length === 1 ? "this one" : "these"} through this device.{" "}
            <Link href="/sync/" className="font-medium text-foreground underline underline-offset-4">Change it under Devices</Link>
          </p>
        )}
        {!!data?.paired?.length && <OnOtherDevices rows={data.paired} />}
        {!!data?.elsewhere?.length && (
          <p className="text-xs wrap-anywhere text-muted-foreground">
            In other workspaces: {list.format(data.elsewhere.map((other) => `${other.name} (${other.workspace})`))}.
          </p>
        )}
        {!!data?.google_clients?.length && (
          <div>
            {data.google_clients.map((client) => (
              <p key={client.id} className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                <span className="wrap-anywhere">Google client of {list.format(client.used_by)}: {client.id}</span>
                <Button variant="link" size="xs" className="px-0" aria-label={`Change the Google client of ${list.format(client.used_by)}`}
                  onClick={() => setOpen({ on: "google", id: client.id })}>Change it</Button>
              </p>
            ))}
          </div>
        )}
        {!!data?.connectors?.length && (
          <p className="max-w-2xl text-xs text-muted-foreground">
            Istaryo does not save what a connector returns. An agent&apos;s own replies are learned as usual, including what it tells you from your mail or calendar.
          </p>
        )}
      </div>
      {open?.on === "add" && data && (
        <AddDialog listing={data} onClose={close} onAdded={(next, id) => {
          listing.mutate(next);
          const added = next.connectors.find((found) => found.id === id);
          if (added?.open) toast.success(`Added ${added.name}`);
          setOpen(added && !added.open ? { on: "sign-in", id } : null);
        }} />
      )}
      {open?.on === "google" && client && <GoogleDialog client={client} onClose={close} onSaved={(next) => { listing.mutate(next); toast.success("Saved the Google client"); close(); }} />}
      {open?.on === "sign-in" && at && <SignInDialog key={at.id} connector={at} refresh={listing.refresh} onClose={close} />}
      {open?.on === "changes" && at && <ChangesDialog key={at.id} connector={at} refresh={listing.refresh} onClose={close} />}
      {(open?.on === "sign-out" || open?.on === "remove") && at && (
        <EndDialog connector={at} remove={open.on === "remove"} alike={client?.used_by.filter((name) => name !== at.name) ?? []} onClose={close} onEnded={(next) => { listing.mutate(next); close(); }} />
      )}
    </div>
  );
}

/** `workspace` is the open one, where a connector goes that is no longer shared; "" when there is no other. */
function Row({ connector, workspace, onOpen, onChanged }: {
  connector: Connector; workspace: string; onOpen: (on: "sign-in" | "changes" | "sign-out" | "remove") => void; onChanged: (next: Listing) => void;
}) {
  const Icon = ICONS[connector.kind] ?? Plug;
  const { ready, problem, name, writes, account } = connector;
  const [busy, setBusy] = useState(false);
  // The service still allows it, although agents here cannot.
  const wider = ready && !writes && connector.wider.length > 0;

  async function flip(change: () => Promise<Listing>, done?: string) {
    setBusy(true);
    try {
      onChanged(await change());
      if (done) toast.success(done);
    } catch (e) {
      toast.error(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-3">
      <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 flex-1 basis-56 space-y-0.5">
        <p className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
          <span className="wrap-anywhere">{name}</span>
          <Badge variant={ready ? "secondary" : "outline"}>{ready ? "Connected" : problem ? "Sign in again" : "Not signed in"}</Badge>
        </p>
        <p className="text-xs wrap-anywhere text-muted-foreground">
          {connector.kind === "server" ? connector.url : <>{account && <span className="text-foreground">{account} · </span>}{connector.reads}</>}
        </p>
        {connector.kind === "server" && ready && connector.granted.length > 0 && (
          <p className="text-xs wrap-anywhere text-muted-foreground">Allowed: {connector.granted.join(", ")}</p>
        )}
        {problem && (
          <p className="flex items-start gap-1 text-xs text-warning"><CircleAlert className="mt-0.5 size-3 shrink-0" aria-hidden />{problem}. Agents cannot read it until you sign in again.</p>
        )}
        {workspace && (
          <label className="flex w-fit items-center gap-2 pt-1 text-xs text-muted-foreground">
            <Switch checked={connector.shared} disabled={busy} aria-label={`Share ${name} with all workspaces`}
              onCheckedChange={(on) => void flip(() => shareConnector(connector.id, on, workspace))} />
            {connector.shared ? "Shared with all workspaces" : `Only in the workspace ${workspace}`}
          </label>
        )}
        {ready && (
          <label className="flex w-fit items-center gap-2 pt-1 text-xs text-muted-foreground">
            <Switch checked={writes} disabled={busy} aria-label={`Let agents ask to change things in ${name}`}
              onCheckedChange={(on) => { if (on) onOpen("changes"); else void flip(() => letConnectorChange(connector.id, false), `Agents can only read ${name} now`); }} />
            {writes ? "Agents may ask to change things. You approve each change" : "Agents only read"}
          </label>
        )}
        {wider && (
          <p className="max-w-prose pt-1 text-xs wrap-anywhere text-muted-foreground">
            {isGoogle(connector.kind) ? "Google" : "The server"} still allows changes with this sign-in, but Istaryo lets agents make none.
            To give that up there too, sign out and sign in again.
          </p>
        )}
      </div>
      <div className="flex items-center gap-1">
        {!connector.open && (ready
          ? <Button variant="ghost" size="sm" aria-label={`Sign out of ${name}`} onClick={() => onOpen("sign-out")}><LogOut />Sign out</Button>
          : <Button variant="outline" size="sm" aria-label={`Sign in to ${name}`} onClick={() => onOpen("sign-in")}><LogIn />Sign in</Button>)}
        <Button variant="ghost" size="icon-sm" aria-label={`Remove ${name}`} onClick={() => onOpen("remove")}><Trash2 /></Button>
      </div>
    </li>
  );
}

/** What agents here read through a paired device, which alone can sign in, share or remove it. */
function OnOtherDevices({ rows }: { rows: Listing["paired"] }) {
  const id = useId();
  return (
    <section className="space-y-2 pt-2" aria-labelledby={id}>
      <h2 id={id} className="text-sm font-semibold">On your other devices</h2>
      <ul aria-labelledby={id} className="divide-y divide-border rounded-lg border border-border">
        {rows.map((found) => {
          const Icon = ICONS[found.kind] ?? Plug;
          return (
            <li key={found.id} className="flex items-center gap-3 px-3 py-3">
              <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1 space-y-0.5">
                <p className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
                  <span className="wrap-anywhere">{found.name}</span>
                  <Badge variant={found.ready && found.online ? "secondary" : "outline"}>
                    {!found.ready ? "Not signed in" : found.online ? "Connected" : "Out of reach"}
                  </Badge>
                </p>
                <p className="text-xs wrap-anywhere text-muted-foreground">
                  {!found.ready ? `Sign in on ${found.device} for your agents to read it.`
                    : found.online ? `Signed in on ${found.device}. Your agents here read it while that device is on.`
                    : `Signed in on ${found.device}, which is not connected now. Wake it for your agents to read this.`}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ── Adding ───────────────────────────────────────────────────

/** The service's name, with a number when a connector has it already. */
function freeName(title: string, listing: Listing): string {
  const taken = new Set([...listing.connectors, ...listing.elsewhere].map((found) => found.name.toLowerCase()));
  let name = title;
  for (let count = 2; taken.has(name.toLowerCase()); count++) name = `${title} ${count}`;
  return name;
}

/** The Google client of an account that agents here read already, but not this kind of it; "" for another account. */
function likelyClient(kind: string, listing: Listing): string {
  const uses = (client: string) => listing.connectors.filter((found) => found.google_client === client);
  return listing.google_clients.find(({ id }) => uses(id).length && !uses(id).some((found) => found.kind === kind))?.id ?? "";
}

function AddDialog({ listing, onClose, onAdded }: { listing: Listing; onClose: () => void; onAdded: (next: Listing, id: string) => void }) {
  const id = useId();
  const { services, workspace } = listing;
  const suggested = (kind: string) => (isGoogle(kind) ? freeName(services.find((service) => service.id === kind)!.title, listing) : "");
  const [kind, setKind] = useState(services[0]?.id ?? "server");
  const [name, setName] = useState(() => suggested(kind));
  const [url, setUrl] = useState("");
  const [account, setAccount] = useState(() => likelyClient(kind, listing));
  const [client, setClient] = useState({ id: "", secret: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const accounts = [
    ...listing.google_clients.map((known) => ({ value: known.id, label: `The account of ${list.format(known.used_by)}` })),
    { value: "", label: "Another Google account" },
  ];

  function choose(next: string) {
    if (!name || name === suggested(kind)) setName(suggested(next));
    setKind(next); setAccount(likelyClient(next, listing)); setError("");
  }

  async function add() {
    setBusy(true); setError("");
    try {
      const next = await addConnector({ kind, name, workspace,
        ...(isGoogle(kind) ? { google: account ? { client_id: account } : { client_id: client.id, client_secret: client.secret } } : { url }) });
      onAdded(next, next.id);
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg" aria-busy={busy}>
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); if (!busy) void add(); }}>
          <DialogHeader>
            <DialogTitle>Add a connector</DialogTitle>
            <DialogDescription>You sign in next, in your browser. Istaryo never sees your password.</DialogDescription>
          </DialogHeader>
          <FieldGroup className="gap-4">
            <Field>
              <FieldLabel htmlFor={`${id}-kind`}>Service</FieldLabel>
              <Select items={services.map((service) => ({ value: service.id, label: service.title }))} value={kind}
                onValueChange={(value) => choose(value as string)}>
                <SelectTrigger id={`${id}-kind`} className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent alignItemWithTrigger={false}>
                  {services.map((service) => <SelectItem key={service.id} value={service.id}>{service.title}</SelectItem>)}
                </SelectContent>
              </Select>
              <FieldDescription className="text-xs">
                {kind === "server" ? "Any MCP server this computer can reach, such as one of your own. Agents can use the tools it marks as reading."
                  : `${services.find((service) => service.id === kind)?.reads}.`}
              </FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor={`${id}-name`}>Name</FieldLabel>
              <Input id={`${id}-name`} value={name} maxLength={60} required placeholder="Example app"
                aria-describedby={`${id}-name-help`} onChange={(event) => setName(event.target.value)} />
              <FieldDescription id={`${id}-name-help`} className="text-xs">Your agents call it by this name, so say whose it is when you have several.</FieldDescription>
            </Field>
            {kind === "server" && (
              <Field>
                <FieldLabel htmlFor={`${id}-url`}>Address</FieldLabel>
                <Input id={`${id}-url`} value={url} required inputMode="url" spellCheck={false} autoComplete="off" placeholder="https://app.example.org/mcp"
                  aria-describedby={`${id}-url-help`} onChange={(event) => setUrl(event.target.value)} />
                <FieldDescription id={`${id}-url-help`} className="text-xs">It usually ends in /mcp.</FieldDescription>
              </Field>
            )}
            {isGoogle(kind) && accounts.length > 1 && (
              <Field>
                <FieldLabel htmlFor={`${id}-account`}>Google account</FieldLabel>
                <Select items={accounts} value={account} onValueChange={(value) => { setAccount(value as string); setError(""); }}>
                  <SelectTrigger id={`${id}-account`} className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent alignItemWithTrigger={false}>
                    {accounts.map((known) => <SelectItem key={known.value} value={known.value}>{known.label}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
            )}
            {isGoogle(kind) && !account && <GoogleFields client={client} onChange={setClient} />}
          </FieldGroup>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
            <Button type="submit" disabled={busy}>{busy && <Spinner />}Continue</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

type GoogleClient = { id: string; secret: string };

function GoogleFields({ client, onChange }: { client: GoogleClient; onChange: (next: GoogleClient) => void }) {
  const id = useId();
  return (
    <>
      <div className="space-y-2 rounded-lg border border-border bg-muted/40 p-3 text-sm">
        <p className="font-medium">Once for each Google account</p>
        <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
          <li><a href={GOOGLE_SETUP} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-foreground underline underline-offset-2">Open Google&apos;s setup for personal use<ExternalLink className="size-3" aria-hidden /></a> with the account to read, in a new project.</li>
          <li>Make a client of the type <span className="text-foreground">Desktop app</span>, with <span className="text-foreground">Use this client for an AI-powered agent</span> ticked.</li>
          <li>Copy its client ID and secret into the fields below.</li>
        </ol>
      </div>
      <Field>
        <FieldLabel htmlFor={`${id}-client`}>Client ID</FieldLabel>
        <Input id={`${id}-client`} value={client.id} required spellCheck={false} autoComplete="off" placeholder="123-abc.apps.googleusercontent.com" onChange={(event) => onChange({ ...client, id: event.target.value })} />
      </Field>
      <Field>
        <FieldLabel htmlFor={`${id}-secret`}>Client secret</FieldLabel>
        <Input id={`${id}-secret`} type="password" value={client.secret} required spellCheck={false} autoComplete="new-password" onChange={(event) => onChange({ ...client, secret: event.target.value })} />
      </Field>
    </>
  );
}

function GoogleDialog({ client: { id, used_by }, onClose, onSaved }: {
  client: Listing["google_clients"][number]; onClose: () => void; onSaved: (next: Listing) => void;
}) {
  const [client, setClient] = useState({ id, secret: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    setBusy(true); setError("");
    try {
      onSaved(await changeGoogleClient(id, client.id, client.secret));
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg" aria-busy={busy}>
        <form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); if (!busy) void save(); }}>
          <DialogHeader>
            <DialogTitle>Change the Google client</DialogTitle>
            <DialogDescription>With another client ID you sign in to {list.format(used_by)} again. A new secret for the same client keeps your sign-ins.</DialogDescription>
          </DialogHeader>
          <FieldGroup className="gap-4"><GoogleFields client={client} onChange={setClient} /></FieldGroup>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
            <Button type="submit" disabled={busy}>{busy && <Spinner />}Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// ── Signing in ───────────────────────────────────────────────

/** Opens the service's page in the browser and waits for it to come back to
 * this computer, which the listing then says: `begin` starts the sign-in and
 * answers with its page, "" when it takes none; `done` is that it worked. */
function useSignInPage({ connector: { id, waiting, error: problem }, refresh, begin, done, onDone, onClose }: {
  connector: Connector; refresh: () => Promise<unknown>; begin: () => Promise<{ url: string }>; done: boolean; onDone: () => void; onClose: () => void;
}) {
  const [page, setPage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const finished = page !== "" && done;

  useEffect(() => {
    if (!finished) return;
    onDone();
    onClose();
  }, [finished, onDone, onClose]);

  const failed = page && !waiting && !done ? problem || "The sign-in stopped. Start again" : "";
  const waits = page !== "" && !failed;

  useEffect(() => {
    if (!waits) return;
    const timer = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [waits, refresh]);

  async function start() {
    setBusy(true); setError(""); setPage("");
    try {
      const { url } = await begin();
      if (url) window.open(url, "_blank", "noopener,noreferrer");
      await refresh(); // so that `waiting` and `error` above are this sign-in's
      if (url) setPage(url);
      else { onDone(); onClose(); }
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  function leave() {
    if (waits) void cancelSignIn(id).catch(() => {});
    onClose();
  }

  return { page, busy, waits, failed, problem: error || failed, start, leave };
}

function Waiting({ page }: { page: string }) {
  return (
    <div role="status" className="space-y-1 text-sm">
      <p className="flex items-center gap-2"><Spinner />Waiting for you to sign in</p>
      <p className="text-xs text-muted-foreground">No page? <a href={page} target="_blank" rel="noopener noreferrer" className="text-foreground underline underline-offset-2">Open it here</a>, in a browser on this computer.</p>
    </div>
  );
}

function Permissions({ offered, chosen, onChange, children }: {
  offered: string[]; chosen: string[]; onChange: (change: (now: string[]) => string[]) => void; children: React.ReactNode;
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 text-sm font-medium">Permissions to ask for</legend>
      {offered.map((scope) => (
        <label key={scope} className="flex items-center gap-2 text-sm">
          <Checkbox checked={chosen.includes(scope)} onCheckedChange={(on) => onChange((now) => on === true ? [...now, scope] : now.filter((other) => other !== scope))} />
          <span className="wrap-anywhere">{scope}</span>
        </label>
      ))}
      <p className="text-xs text-muted-foreground">{children}</p>
    </fieldset>
  );
}

function SignInDialog({ connector, refresh, onClose }: { connector: Connector; refresh: () => Promise<unknown>; onClose: () => void }) {
  const { id, name, offered, ready } = connector;
  const [chosen, setChosen] = useState<string[]>(connector.scopes);
  const connected = useCallback(() => { toast.success(`Connected ${name}`); }, [name]);
  const { page, busy, waits, failed, problem, start, leave } = useSignInPage({
    connector, refresh, begin: () => startSignIn(id, offered.length ? chosen : undefined), done: ready, onDone: connected, onClose,
  });

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) leave(); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md" aria-busy={busy}>
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">Sign in to {name}</DialogTitle>
          <DialogDescription>
            {connector.kind === "server" ? "Its own page opens in your browser and asks what Istaryo may do." : `Google's page opens in your browser. Istaryo asks to read only: ${connector.reads.toLowerCase()}.`}
          </DialogDescription>
        </DialogHeader>
        {waits ? <Waiting page={page} /> : offered.length > 0 && (
          <Permissions offered={offered} chosen={chosen} onChange={setChosen}>
            This sign-in is for reading, so leave out what allows changes. You can let agents ask for those afterwards.
          </Permissions>
        )}
        {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={leave} disabled={busy}>{waits ? "Stop waiting" : "Later"}</Button>
          {!waits && <Button onClick={start} disabled={busy || (offered.length > 0 && !chosen.length)}>{busy && <Spinner />}{failed ? "Try again" : "Open the sign-in page"}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** What Google's own page will ask for, which is more than agents get. */
const GOOGLE_ASKS: Record<string, string> = {
  gmail: "to read, write and send your mail. It has no smaller permission for drafts and labels; Istaryo gives agents no tool that sends",
  "google-calendar": "to see and change the events of all your calendars",
};

/** Turning on that agents may ask to change things, with the sign-in it takes (ADR 0697). */
function ChangesDialog({ connector, refresh, onClose }: { connector: Connector; refresh: () => Promise<unknown>; onClose: () => void }) {
  const { id, name, kind, offered, granted, writes } = connector;
  const [chosen, setChosen] = useState<string[]>(() => offered.filter((scope) => connector.scopes.includes(scope) || connector.adds.includes(scope)));
  const on = useCallback(() => { toast.success(`Agents may now ask to change things in ${name}`); }, [name]);
  const { page, busy, waits, failed, problem, start, leave } = useSignInPage({
    connector, refresh, begin: () => letConnectorChange(id, true, offered.length ? chosen : undefined), done: writes, onDone: on, onClose,
  });
  const signsIn = !connector.open && (isGoogle(kind) ? connector.wider.length === 0 : chosen.some((scope) => !granted.includes(scope)));

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) leave(); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md" aria-busy={busy}>
        <DialogHeader>
          <DialogTitle className="pr-6 leading-snug wrap-anywhere">Let agents ask to change things in {name}?</DialogTitle>
          <DialogDescription>
            An agent{connector.shared ? " of any workspace" : ""} can then ask, and nothing happens until you approve: you see each change in full, in Needs you or in Ranyar.
            Automode and an agent&apos;s “always allow” do not count.
          </DialogDescription>
        </DialogHeader>
        {waits ? <Waiting page={page} /> : (
          <div className="space-y-3 text-sm">
            <p><span className="font-medium">What they can ask for:</span> {lower(connector.changes)}.</p>
            {signsIn && isGoogle(kind) && <p className="text-muted-foreground">You sign in again. Google&apos;s page asks {GOOGLE_ASKS[kind]}.</p>}
            {!signsIn && !offered.length && (
              <p className="text-muted-foreground">
                {isGoogle(kind) ? "Your sign-in allows it already." : connector.open ? "The server asks for no sign-in, so only Istaryo holds agents back." : "The server names no permissions, so your sign-in may allow changes already and only Istaryo holds agents back."}
              </p>
            )}
            {offered.length > 0 && (
              <Permissions offered={offered} chosen={chosen} onChange={setChosen}>
                {signsIn ? "You sign in again for these. Tick what agents need to change things." : "Your sign-in allows these already."}
              </Permissions>
            )}
          </div>
        )}
        {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={leave} disabled={busy}>{waits ? "Stop waiting" : "Cancel"}</Button>
          {!waits && <Button onClick={start} disabled={busy || (offered.length > 0 && !chosen.length)}>{busy && <Spinner />}{failed ? "Try again" : signsIn ? "Open the sign-in page" : "Let them ask"}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

// ── Ending ───────────────────────────────────────────────────

/** `alike` are the other connectors that sign in with the same Google client. */
function EndDialog({ connector, remove, alike, onClose, onEnded }: {
  connector: Connector; remove: boolean; alike: string[]; onClose: () => void; onEnded: (next: Listing) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { id, name } = connector;

  async function end() {
    setBusy(true); setError("");
    try {
      const next = await (remove ? removeConnector(id) : signOutConnector(id));
      const done = remove ? `Removed ${name}` : `Signed out of ${name}`;
      if (next.confirmed) toast.success(done, { icon: <CircleCheck className="size-4" aria-hidden /> });
      else toast.warning(done, {
        description: !isGoogle(connector.kind) ? "Its server did not confirm it. You can also end the sign-in there."
          : alike.length ? `Google may still list Istaryo until you also sign out of ${list.format(alike)}, or remove it in your Google Account.`
          : "Google did not confirm it. You can also remove Istaryo in your Google Account.",
      });
      onEnded(next);
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  return (
    <AlertDialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
      <AlertDialogContent aria-busy={busy}>
        <AlertDialogHeader>
          <AlertDialogTitle className="wrap-anywhere">{remove ? `Remove ${name}?` : `Sign out of ${name}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            Agents{connector.shared ? " of every workspace" : ""} can no longer read it{connector.open ? "" : ", and its sign-in is deleted from this computer"}. Nothing changes at the service itself.
            {remove && isGoogle(connector.kind) && !alike.length && " Its Google client is deleted from this computer too, so keep the client ID and secret if you want to add it again."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>Cancel</AlertDialogCancel>
          <Button variant="destructive" onClick={end} disabled={busy}>{busy && <Spinner />}{remove ? "Remove" : "Sign out"}</Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
