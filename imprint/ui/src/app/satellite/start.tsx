// New session on a paired device from the phone and tablet app (ADR 0542).
// One sheet, opened from the sidebar, Home's device cards and a session's
// header: it asks the chosen device what it lets this phone start there (its
// workspaces, projects, clients and modes), and the start goes through
// Android's own confirmation to that device, which checks its grant again.
import { useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SearchSelect } from "@/components/ui/search-select";
import { Textarea } from "@/components/ui/textarea";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { nativeAction, type Peer } from "./agents";
import { hint, request } from "./local";
import { useWidth } from "./shell";

type Offered = { client: string; label: string; modes: string[]; available: boolean; reason: string | null };
/** What a device lets this phone start there, as its `start_options` gives it (imprint/remote_start.py). */
export type StartOptions = {
  workspaces: string[];
  projects: { workspace: string; project: string; place: string; available: boolean; reason: string | null }[];
  clients: Record<string, Offered[]>;
  ideas: { dir: string; place: string; reason?: string };
  max: number; running: number;
};

/** What the sheet opens on: a device chosen already, or none. `at` tells openings apart. */
export type StartTarget = { fingerprint?: string; at: number };

/** Why a new session cannot start on that device, or "" when it can (ADR 0531's grant). */
export function startRefusal(name: string, peer: Peer | undefined) {
  if (!peer?.online) return `${name} is not reachable. Open Istaryo there to start sessions from here.`;
  if (!peer.start_workspaces?.length) {
    return `${name} doesn't let this device start sessions. On ${name}, turn on Let this device start sessions here in Devices and sync.`;
  }
  return "";
}

type Form = {
  workspace: string; where: "project" | "idea"; project: string; idea: string; client: string; mode: string; text: string;
};
const EMPTY: Form = { workspace: "", where: "project", project: "", idea: "", client: "", mode: "", text: "" };

/** The projects that can run in the form's workspace. */
const projectsIn = (options: StartOptions | undefined, form: Form) =>
  (options?.projects ?? []).filter(p => p.workspace === form.workspace);

/** The clients installed where the session would run: a project's place, or where ideas go. */
function clientsAt(options: StartOptions | undefined, form: Form) {
  if (!options) return [];
  const project = form.where === "project" ? options.projects.find(p => p.workspace === form.workspace && p.project === form.project) : null;
  const place = project ? project.place : options.ideas?.place ?? "";
  return (options.clients?.[place] ?? []).filter(client => client.available);
}

/** Keep the workspace, project, client and mode among what the device offers now. */
function fitted(form: Form, options: StartOptions | undefined): Form {
  if (!options) return form;
  const next = { ...form };
  if (!options.workspaces.includes(next.workspace)) next.workspace = options.workspaces[0] ?? "";
  const runnable = projectsIn(options, next).filter(p => p.available);
  if (next.where === "project" && !runnable.some(p => p.project === next.project)) next.project = runnable[0]?.project ?? "";
  const offered = clientsAt(options, next);
  if (!offered.some(c => c.client === next.client)) next.client = offered[0]?.client ?? "";
  const modes = offered.find(c => c.client === next.client)?.modes ?? [];
  if (!modes.includes(next.mode)) next.mode = "";
  return next;
}

/** The request in the shape the device checks: a project or an idea, and the
 * first prompt, which for an idea is the idea itself when left empty. */
export function startRequest(form: Form) {
  const idea = form.where === "idea" ? form.idea.trim() : "";
  return { workspace: form.workspace, project: form.where === "project" ? form.project : "", idea, client: form.client,
    model: "", mode: form.mode, text: form.text.trim() ? form.text : idea };
}

/** Why the form cannot start yet, or "". */
function blocked(form: Form, options: StartOptions | undefined) {
  if (!options) return "";
  if (options.running >= options.max) {
    return `${options.running} hosted session${options.running === 1 ? " runs" : "s run"} there already, the most it allows: stop one first.`;
  }
  if (form.where === "project" && !form.project) return "Choose a project, or start a new idea.";
  if (form.where === "idea" && options.ideas?.reason) return options.ideas.reason;
  if (form.where === "idea" && !form.idea.trim()) return "Write the idea.";
  if (!form.client) return "No client Istaryo hosts is installed there.";
  if (!startRequest(form).text.trim()) return "Write the first prompt.";
  return "";
}

const field = "grid min-w-0 gap-1.5";
const label = "text-xs font-medium text-muted-foreground";
const select = "h-11 w-full min-w-0 rounded-lg border bg-card px-2 text-sm";
/** A searchable picker the size of the selects above. */
const picker = "w-full min-w-0 bg-card data-[size=default]:h-11";

function StartForm({ peers, preferred, target, close, started }: {
  peers: Peer[]; preferred?: string; target: StartTarget; close: () => void; started: (peer: Peer, agent: string) => void;
}) {
  const ids = useId();
  // The device the sheet opened on, else the default device, or the first other that lets this one start sessions.
  const [fingerprint, setFingerprint] = useState(() => {
    const open = peers.filter(p => !startRefusal(p.name, p));
    return target.fingerprint ?? (open.find(p => p.fingerprint === preferred) ?? open[0] ?? peers[0])?.fingerprint ?? "";
  });
  const peer = peers.find(p => p.fingerprint === fingerprint);
  const name = peer?.name ?? "That device";
  const refusal = startRefusal(name, peer);
  const [asked, setAsked] = useState<{ fingerprint: string; options?: StartOptions; error?: string }>();
  const [form, setForm] = useState<Form>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  // A start may outlast the sheet: the person can close it and go on elsewhere meanwhile.
  const showing = useRef(true);
  useEffect(() => {
    showing.current = true;
    return () => { showing.current = false; };
  }, []);
  const ready = !refusal;
  // Where that device lets this phone answer its agents, which a started session needs to be driven from here.
  const answering = (peer?.answer_workspaces ?? []).join("\n");

  // Ask the device what it lets this phone start, once per device chosen and allowed.
  useEffect(() => {
    if (!ready || !fingerprint) return;
    let alive = true;
    request("read/start-options", JSON.stringify({ fingerprint })).then(
      (answer: StartOptions & { offline?: boolean; error?: string }) => {
        if (!alive) return;
        if (answer.offline) return setAsked({ fingerprint, error: answer.error });
        if (!Array.isArray(answer.workspaces) || !Array.isArray(answer.projects)) {
          return setAsked({ fingerprint, error: "That device did not say what it can start." });
        }
        setAsked({ fingerprint, options: answer });
        setForm(f => {
          // First a workspace where this phone may answer what it starts; a new idea when no project can run there.
          const workspace = answer.workspaces.includes(f.workspace) ? f.workspace
            : answer.workspaces.find(w => answering.split("\n").includes(w)) ?? answer.workspaces[0] ?? "";
          const runnable = answer.projects.some(p => p.workspace === workspace && p.available);
          return fitted({ ...f, workspace, where: runnable ? f.where : "idea" }, answer);
        });
      },
      (e: unknown) => { if (alive) setAsked({ fingerprint, error: e instanceof Error ? e.message : String(e) }); });
    return () => { alive = false; };
  }, [fingerprint, ready, answering]);

  const current = asked?.fingerprint === fingerprint ? asked : undefined;
  const options = current?.options;
  const loading = ready && !current;
  const note = refusal || (loading ? `Asking ${name} what it can start…` : current?.error || blocked(form, options));
  const set = (changes: Partial<Form>) => setForm(f => fitted({ ...f, ...changes }, options));
  const projects = projectsIn(options, form);
  const offered = clientsAt(options, form);
  const modes = offered.find(c => c.client === form.client)?.modes ?? [];
  // The start grant does not let this phone answer there: say which switch does (ADR 0531).
  const answers = !options || !form.workspace || peer?.answer_workspaces?.includes(form.workspace);

  async function start() {
    if (!peer || note || busy) return;
    const asking = startRequest(form);
    setBusy(true);
    setFailed("");
    try {
      const { session } = await nativeAction(peer.fingerprint, "start", { request: asking });
      const open = () => started(peer, session.id);
      toast.success(`Started on ${name}`, { description: asking.idea ? `In a new folder for “${asking.idea}”` : `In ${asking.project}`,
        action: showing.current ? undefined : { label: "Open", onClick: open } });
      if (showing.current) {
        close();
        open();
      }
    } catch (e) {
      const why = e instanceof Error ? e.message : String(e);
      setFailed(`Not started: ${why}`);
      toast.error("Not started", { description: why });
    } finally {
      setBusy(false);
    }
  }

  return <form aria-label="New session" className="flex min-h-0 flex-1 flex-col" onSubmit={e => { e.preventDefault(); void start(); }}>
    <div className="relative grid min-h-0 flex-1 content-start gap-4 overflow-y-auto px-4 py-4">
      {!peers.length && <p className={hint}>Pair a laptop to start sessions on it from here.</p>}
      {!!peers.length && <div className={field}>
        <label htmlFor={ids + "device"} className={label}>Device</label>
        <SearchSelect id={ids + "device"} className={picker} searchPlaceholder="Find a device"
          items={peers.map(p => ({ value: p.fingerprint, label: p.name, detail: startRefusal(p.name, p) ? (p.online ? "not allowed" : "offline") : undefined }))}
          value={fingerprint} onValueChange={value => { setFingerprint(value); setFailed(""); }} />
        {refusal && <p role="alert" data-testid="start-reason" className="rounded-xl bg-muted px-3 py-2 text-sm">{refusal}</p>}
      </div>}
      {options && options.workspaces.length > 1 && <div className={field}>
        <label htmlFor={ids + "workspace"} className={label}>Workspace</label>
        <SearchSelect id={ids + "workspace"} className={picker} searchPlaceholder="Find a workspace"
          items={options.workspaces.map(w => ({ value: w, label: w }))} value={form.workspace} onValueChange={workspace => set({ workspace })} />
      </div>}
      {options && <>
        <fieldset className={field}>
          <legend className={cn(label, "mb-1.5")}>Where it works</legend>
          <div className="grid grid-cols-2 gap-1 rounded-xl bg-muted p-1">
            {(["project", "idea"] as const).map(where => <label key={where} className={cn(
              "flex min-h-11 cursor-pointer items-center justify-center rounded-lg px-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring",
              form.where === where ? "bg-card font-medium shadow-sm" : "text-muted-foreground")}>
              <input type="radio" name={ids + "where"} value={where} checked={form.where === where} className="sr-only"
                onChange={() => set({ where })} />
              {where === "project" ? "A project" : "A new idea"}
            </label>)}
          </div>
        </fieldset>
        {form.where === "project" ? <div className={field}>
          <label htmlFor={ids + "project"} className={label}>Project</label>
          {projects.length ? <SearchSelect id={ids + "project"} className={picker} searchPlaceholder="Find a project" placeholder="Choose a project"
            items={projects.map(p => ({ value: p.project, label: p.project, detail: p.available ? undefined : p.reason ?? undefined, disabled: !p.available }))}
            value={form.project || null} onValueChange={project => set({ project })} />
            : <p id={ids + "project"} className={hint}>{name} knows no project folder in this workspace: start a new idea.</p>}
        </div> : <div className={field}>
          <label htmlFor={ids + "idea"} className={label}>The idea</label>
          <Input id={ids + "idea"} className="h-11" maxLength={2000} value={form.idea} placeholder="A plant-watering reminder app"
            aria-describedby={ids + "idea-hint"} onChange={e => set({ idea: e.target.value })} />
          <p id={ids + "idea-hint"} className={hint}>{options.ideas?.reason || `A new folder in ${options.ideas?.dir || "its ideas folder"}`
            + `${options.ideas?.place ? ` (in ${options.ideas.place})` : ""}, named by today’s date and the idea, made a git repository.`}</p>
        </div>}
        <div className="grid min-w-0 gap-4 sm:grid-cols-2">
          <div className={field}>
            <label htmlFor={ids + "client"} className={label}>Client</label>
            {offered.length ? <SearchSelect id={ids + "client"} className={picker} searchPlaceholder="Find a client"
              items={offered.map(c => ({ value: c.client, label: c.label }))} value={form.client} onValueChange={client => set({ client })} />
              : <p id={ids + "client"} className={hint}>No client Istaryo hosts is installed there.</p>}
          </div>
          {!!modes.length && <div className={field}>
            <label htmlFor={ids + "mode"} className={label}>Mode</label>
            <select id={ids + "mode"} className={select} value={form.mode} onChange={e => set({ mode: e.target.value })}>
              <option value="">Its default</option>
              {modes.map(m => <option key={m} value={m}>{m[0].toUpperCase() + m.slice(1)}</option>)}
            </select>
          </div>}
        </div>
        <div className={field}>
          <label htmlFor={ids + "text"} className={label}>First prompt</label>
          <Textarea id={ids + "text"} rows={4} maxLength={20000} value={form.text} className="min-h-28"
            placeholder={form.where === "idea" ? "What to do first. Empty sends the idea itself." : "What to do first"}
            onChange={e => set({ text: e.target.value })} />
        </div>
        <p className={hint}>{options.running} of {options.max} hosted sessions run on {name}. It starts with remote control on.</p>
        {!answers && <p className={hint} data-testid="start-answers">
          It opens here, but {name} doesn&apos;t let this device answer its agents in {form.workspace}: to write to it, answer it
          or stop it, turn on Let this device answer my agents on {name}.
        </p>}
      </>}
      {failed && <p role="alert" className="text-sm text-destructive">{failed}</p>}
    </div>
    <div className="flex min-w-0 items-center gap-3 border-t border-border px-4 py-3">
      <p data-testid="start-note" aria-live="polite" className={cn("min-w-0 flex-1 text-xs", note && !refusal ? "text-foreground" : "text-muted-foreground")}>
        {busy ? `Starting on ${name}… This can take up to 90 seconds. You can close this meanwhile.`
          : refusal ? "" : note || "Android asks you to confirm the start."}
      </p>
      <Button type="submit" className="min-h-11 shrink-0 rounded-full px-5" disabled={!!note || busy || !peer}>
        {busy ? "Starting…" : "Start"}
      </Button>
    </div>
  </form>;
}

/** The start sheet: from the right on a tablet, from the bottom on a phone. `preferred` is the default device's fingerprint, if any. */
export function StartSheet({ target, setTarget, peers, preferred, started }: {
  target: StartTarget | undefined; setTarget: (target: StartTarget | undefined) => void; peers: Peer[]; preferred?: string;
  started: (peer: Peer, agent: string) => void;
}) {
  const tablet = useWidth(768);
  const close = () => setTarget(undefined);
  return <Sheet open={!!target} onOpenChange={open => { if (!open) close(); }}>
    <SheetContent side={tablet ? "right" : "bottom"} showCloseButton={false}
      className={cn("gap-0 p-0", tablet ? "w-[420px] sm:max-w-[420px]" : "max-h-[90vh] rounded-t-3xl")}>
      <SheetHeader className="flex-row items-start gap-2 border-b border-border px-4 py-3">
        <div className="grid min-w-0 flex-1 gap-1">
          <SheetTitle className="truncate">New session</SheetTitle>
          <SheetDescription className="text-xs">A hosted session there, with remote control on. It opens here once it starts.</SheetDescription>
        </div>
        <Button variant="ghost" className="min-h-11 min-w-11" onClick={close}>Close</Button>
      </SheetHeader>
      {target && <StartForm key={target.at} peers={peers} preferred={preferred} target={target} close={close} started={started} />}
    </SheetContent>
  </Sheet>;
}
