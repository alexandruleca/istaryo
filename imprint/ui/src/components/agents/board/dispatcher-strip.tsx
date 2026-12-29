"use client";

import Link from "next/link";
import { useId, useRef, useState, useSyncExternalStore } from "react";
import { AlertTriangle, Bot, ChevronDown, ChevronUp, History, Monitor, Settings2, Square, TerminalSquare } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { SearchSelect } from "@/components/ui/search-select";
import { Separator } from "@/components/ui/separator";
import { Timestamp } from "@/components/timestamp";
import { GitHubUsage } from "@/components/agents/board/github-usage";
import { MendLine } from "@/components/agents/mend-line";
import { STOP_LABEL, StopRunDialog } from "@/components/agents/stop-dialog";
import {
  canActForPerson, getDispatch, refreshDispatch, setConfigValue, setDispatch, stopDispatched,
  type DispatchRole, type DispatchRun, type DispatchStatus, type PairedDispatcher,
} from "@/lib/api";
import { revalidateCached, useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";
import { clientName, plural } from "../format";
import { DispatcherElsewhere } from "./dispatcher-elsewhere";
import { KeepSwitch, Part, Pulse, ROLES, RolePills, RoleSwitches, turnRole, Usage, type Switches } from "./dispatcher-roles";

const OUTCOMES: Record<string, { label: string; tone: string }> = {
  review: { label: "reached Review", tone: "text-emerald-700 dark:text-emerald-300" },
  passed: { label: "review passed: Done", tone: "text-emerald-700 dark:text-emerald-300" },
  returned: { label: "review sent it back", tone: "text-amber-700 dark:text-amber-300" },
  unchecked: { label: "review could not run the tests", tone: "text-amber-700 dark:text-amber-300" },
  refined: { label: "refined: still in Backlog", tone: "text-emerald-700 dark:text-emerald-300" },
  mended: { label: "mended: diagnosis recorded", tone: "text-emerald-700 dark:text-emerald-300" },
  failed: { label: "failed", tone: "text-destructive" },
  stopped: { label: "stopped", tone: "text-muted-foreground" },
  lost: { label: "another device took it", tone: "text-muted-foreground" },
  refused: { label: "not started", tone: "text-muted-foreground" },
  deployed: { label: "deployed", tone: "text-emerald-700 dark:text-emerald-300" },
  "pull-request": { label: "pull request for you to merge", tone: "text-emerald-700 dark:text-emerald-300" },
  conflict: { label: "conflicts: back to Ready", tone: "text-amber-700 dark:text-amber-300" },
  "handed-back": { label: "handed back to agents", tone: "text-emerald-700 dark:text-emerald-300" },
  kept: { label: "needs you", tone: "text-amber-700 dark:text-amber-300" },
};

/** The roles on, from an API that may predate them (ADR 0237): its on switch meant Work and Review. */
function rolesOf(data: DispatchStatus): DispatchRole[] {
  if (data.roles) return data.roles;
  return [...(data.on ? (["work", "review"] as DispatchRole[]) : []), ...(data.refine ? (["refine"] as DispatchRole[]) : [])];
}

function capital(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function clientLabel(data: DispatchStatus, client: string) {
  return data.clients.find((c) => c.client === client)?.label ?? clientName(client);
}

const THIS_DEVICE = "";
/** Why a paired device takes no change from here, in a word for the list; the strip says it in full. */
const NOT_NOW: Record<PairedDispatcher["state"], string | undefined> = {
  ready: undefined, refused: "not allowed", offline: "offline", paused: "paused", one_way: "one way",
};

/** Whose Dispatcher the strip shows: this device's, or that of one paired in this workspace (ADR 0681). */
function DevicePicker({ paired, chosen, onChoose }: {
  paired: PairedDispatcher[]; chosen: PairedDispatcher | null; onChoose: (device: PairedDispatcher | null) => void;
}) {
  return (
    <SearchSelect aria-label="Dispatcher of" searchPlaceholder="Find a device" size="sm" className="max-w-52 min-w-0 text-xs font-medium"
      icon={<Monitor aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />}
      pinned={[{ value: THIS_DEVICE, label: "This device" }]}
      items={paired.map((device) => ({ value: device.fingerprint, label: device.name, detail: NOT_NOW[device.state] }))}
      value={chosen?.fingerprint ?? THIS_DEVICE}
      onValueChange={(next) => onChoose(paired.find((device) => device.fingerprint === next) ?? null)} />
  );
}

// Whether the strip is open is kept in this browser, and in memory when storage is unavailable.
const OPEN_KEY = "imprint.board.dispatcher.open";
const openListeners = new Set<() => void>();
let openInMemory = false;

function readOpen(): boolean {
  try { return window.localStorage.getItem(OPEN_KEY) === "1"; } catch { return openInMemory; }
}

function subscribeOpen(notify: () => void) {
  openListeners.add(notify);
  return () => { openListeners.delete(notify); };
}

function writeOpen(open: boolean) {
  openInMemory = open;
  try { window.localStorage.setItem(OPEN_KEY, open ? "1" : "0"); } catch { /* kept in memory */ }
  openListeners.forEach((notify) => notify());
}

type Symptom = NonNullable<DispatchStatus["symptoms"]>[number];
/** Symptoms of one kind with the same cause and action, such as every Done Task not landed because
 * its branch is not pushed; a symptom without a cause is a group of its own. */
type SymptomGroup = { key: string; kind: string; cause: string | null; action: string | null; items: Symptom[] };

function isUnknownLanding(item: { kind: string; cause?: string | null }): boolean {
  return item.kind === "not_landed" && item.cause === "unknown here";
}

function groupSymptoms(symptoms: Symptom[]): SymptomGroup[] {
  const groups = new Map<string, SymptomGroup>();
  for (const s of symptoms) {
    const key = s.cause ? `${s.kind}\n${s.cause}\n${s.action ?? ""}` : `\n${s.id}`;
    const group = groups.get(key) ?? { key, kind: s.kind, cause: s.cause ?? null, action: s.action ?? null, items: [] };
    group.items.push(s);
    groups.set(key, group);
  }
  // Inconclusive landing answers go last, even when they outnumber actionable symptoms.
  return [...groups.values()].sort((a, b) => Number(isUnknownLanding(a)) - Number(isUnknownLanding(b))
    || b.items.length - a.items.length);
}

/** Groups' Task ids as chips that open the Task, the first few, then "+N more". */
function TaskChips({ items, onOpen, limit = 8 }: { items: Symptom[]; onOpen: (task: string) => void; limit?: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, limit);
  return (
    <ul className="flex flex-wrap items-center gap-1" aria-label="Tasks">
      {shown.map((s) => s.task && (
        <li key={s.id} className="flex items-center gap-1">
          <button type="button" title={s.title} onClick={() => onOpen(s.task!)}
            className="rounded-md border bg-background px-1.5 py-0.5 font-mono text-[11px] text-foreground transition-colors hover:border-foreground/30 hover:bg-muted">
            {s.task}
          </button>
          {s.links?.map((link) => (
            <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer"
              className="px-1 text-[11px] underline underline-offset-2">{link.label}</a>
          ))}
        </li>
      ))}
      {items.length > limit && (
        <li>
          <button type="button" onClick={() => setAll(!all)} className="px-1 text-[11px] text-muted-foreground underline-offset-2 hover:underline">
            {all ? "fewer" : `+${items.length - limit} more`}
          </button>
        </li>
      )}
    </ul>
  );
}

/** A due mending can run while other sessions wait for tomorrow, and vice versa (ADR 0579). */
function nextHold(data: DispatchStatus) {
  const next = data.next[0];
  if (!next) return data.mend_held ?? data.held;
  return next.role === "mend" && data.mend_held !== undefined ? data.mend_held : data.held;
}

/** Off, Working, Holding or Idle, for the open strip's header. */
function StatusPill({ data, roles }: { data: DispatchStatus; roles: DispatchRole[] }) {
  const [label, dot, text] = roles.length === 0 ? ["Off", "bg-muted-foreground/50", "text-muted-foreground"]
    : data.running.length > 0 ? [`Working · ${data.running.length}`, "", "text-emerald-700 dark:text-emerald-300"]
    : nextHold(data) ? ["Holding", "bg-amber-500", "text-amber-700 dark:text-amber-300"]
    : ["Idle", "bg-sky-500", "text-sky-700 dark:text-sky-300"];
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full border bg-background px-2 py-0.5 text-xs font-medium", text)}>
      {dot ? <span aria-hidden className={cn("size-2 rounded-full", dot)} /> : <Pulse />} {label}
    </span>
  );
}

/** What Stop and its toast name: the Task id, or the symptom title when the run has none. */
function runSubject(run: DispatchRun): string {
  return run.task || run.title;
}

/** A run's Task link, omitted for a device mending that has no Task (ADR 0299 / Mend). */
function RunTask({ run, onOpen }: { run: DispatchRun; onOpen: (task: string) => void }) {
  if (!run.task) return null;
  return (
    <Button variant="link" size="sm" className="h-auto shrink-0 px-0 font-mono text-xs" onClick={() => onOpen(run.task)}>
      {run.task}
    </Button>
  );
}

/** What the Dispatcher would take next, in a sentence, or why it takes nothing. */
function NextLine({ data, roles, onOpen }: { data: DispatchStatus; roles: DispatchRole[]; onOpen: (task: string) => void }) {
  if (roles.length === 0) return <>Off. Switch on a role to let this device take the Board&apos;s tasks while nobody works on them.</>;
  const held = nextHold(data);
  if (held) return <span className="text-amber-700 dark:text-amber-300">On hold: {held}.</span>;
  const next = data.next[0];
  if (!next) return <>Nothing to take for its roles right now.</>;
  const client = clientLabel(data, next.client);
  const action = next.role === "land" ? "to land"
    : next.role === "mend" ? `to mend with ${client}`
    : next.role === "refine" ? `to refine with ${client}`
    : next.handback ? `to judge with ${client}`
    : `for ${client}`;
  // A device symptom has no Task id: show its title without a fake link (ADR 0299 / Mend).
  if (!next.id) {
    return <>Next: <span className="font-medium text-foreground">{next.title}</span>, {action}</>;
  }
  return (
    <>
      Next: <Button variant="link" size="sm" className="h-auto px-0 font-mono text-xs" onClick={() => onOpen(next.id)}>{next.id}</Button>{" "}
      {next.title}, {action}
    </>
  );
}

/** "In turn": unassigned Tasks go to the allowed clients one after another (ADR 0261). */
const IN_TURN = "in-turn";

/** The clients the Dispatcher may start here: tick or untick each, and choose who works unassigned
 * Tasks, the clients in turn or one of them (ADRs 0222, 0261). */
function ClientsPicker({ data, onChanged }: { data: DispatchStatus; onChanged: () => void }) {
  // Ticks and the choice are per client, wherever it was found; the list shows each place.
  const allowed = [...new Map(data.clients.filter((c) => c.allowed).map((c) => [c.client, c])).values()];
  const fixed = data.default_client && allowed.some((c) => c.client === data.default_client) ? data.default_client : null;
  const choice = data.default_client === undefined
    ? (data.clients.find((c) => c.allowed && c.default && !c.where) ?? allowed[0])?.client ?? null  // an older API
    : fixed ?? IN_TURN;
  const choices = [{ value: IN_TURN, label: "In turn" }, ...allowed.map((c) => ({ value: c.client, label: c.label }))];
  const places = [...new Set(data.clients.map((c) => c.where))];
  async function save(key: string, value: string, done: string) {
    try { await setConfigValue(key, value); onChanged(); toast.success(done); }
    catch (e) { toast.error("Not changed", { description: e instanceof Error ? e.message : String(e) }); }
  }
  function tick(client: string, on: boolean) {
    // From the saved list, so unticking one client keeps the exclusion of another this device cannot start right now.
    const off = new Set(data.excluded ?? data.clients.filter((c) => c.available && !c.allowed).map((c) => c.client));
    if (on) off.delete(client); else off.add(client);
    void save("dispatch.excluded_clients", [...off].join(","), on ? "Client allowed" : "Client unticked");
  }
  return (
    <Popover>
      <PopoverTrigger render={<Button variant="outline" size="xs" className="max-w-full" aria-label="Clients the Dispatcher may start" />}>
        <TerminalSquare aria-hidden /> <span className="truncate">{allowed.length ? allowed.map((c) => c.label).join(", ") : "No client"}</span>
      </PopoverTrigger>
      <PopoverContent align="end" className="grid w-96 max-w-[calc(100vw-2rem)] gap-3 text-xs">
        <p className="text-muted-foreground">
          Clients this device can start unattended: each runs in its own sandbox or checks each action, never with its
          safety switched off. A task assigned to a client goes to that client.
        </p>
        {places.map((where) => (
          <div key={where ?? "here"} className="grid gap-2">
            {places.length > 1 && <div className="font-medium text-muted-foreground">{where ? `In WSL: ${where}` : "On this system"}</div>}
            <ul className="grid gap-2" aria-label={where ? `Clients in ${where}` : "Clients on this system"}>
              {data.clients.filter((c) => c.where === where).map((c) => (
                <li key={`${where}:${c.client}`} className="flex items-start gap-2">
                  <Checkbox aria-label={`Allow ${c.label}${where ? ` in ${where}` : ""}`} checked={c.allowed} disabled={!c.available}
                    onCheckedChange={(on) => tick(c.client, on === true)} />
                  <div className="min-w-0">
                    <div className="font-medium">{c.label}{c.version && <span className="ml-1 font-normal text-muted-foreground">{c.version}</span>}
                      {c.allowed && c.next && !fixed && allowed.length > 1 && <span className="ml-1 font-normal text-muted-foreground">· next</span>}</div>
                    {!c.available && c.reason && <div className="text-muted-foreground">{c.reason}</div>}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ))}
        {allowed.length > 1 && (
          <label className="flex flex-wrap items-center gap-2">
            <span>For tasks assigned to no client:</span>
            <SearchSelect aria-label="Client for unassigned tasks" searchPlaceholder="Find a client"
              size="sm" className="text-xs" items={choices} value={choice}
              onValueChange={(next) => {
                void save("dispatch.default_client", next === IN_TURN ? "" : next,
                  next === IN_TURN ? "Clients take tasks in turn" : "Default client changed");
              }} />
          </label>
        )}
      </PopoverContent>
    </Popover>
  );
}

/**
 * This device's Dispatcher for the workspace on show (ADR 0220), or a paired device's once the person chooses it
 * (`DispatcherElsewhere`); every visit starts with this one, so no other device is changed by habit. Folded, one line: the roles
 * (ADR 0237) as toggles, what runs now with its Stop, today's count and what needs a look.
 * Open, the roles with their clients (ADR 0298), Keep to this device (ADR 0272) and the other
 * devices on one side; what runs, what is next, what needs a look (symptoms grouped by cause,
 * ADR 0299) and the last results on the other. Only the person switches it; agents have no tool for it.
 */
export function DispatcherStrip({ now, onOpen }: { now: Date; onOpen: (task: string) => void }) {
  // The clients are checked again when the strip first opens, then hourly by the server (ADR 0222).
  // The check is the person's POST (ADR 0367): a page that can only read shows the last one.
  const checked = useRef(false);
  const status = useCached<DispatchStatus>("tasks-dispatch", () => {
    const refresh = !checked.current && canActForPerson();
    checked.current = true;
    return refresh ? refreshDispatch() : getDispatch();
  }, { refreshInterval: 5000 });
  const [saving, setSaving] = useState(false);
  const [stopping, setStopping] = useState<DispatchRun | null>(null);
  // A role switch the person marks temporary: a stopgap with what restores it (ADR 0331).
  const [temporary, setTemporary] = useState(false);
  const [untilTasks, setUntilTasks] = useState("");
  const [untilDate, setUntilDate] = useState("");
  // The paired device whose Dispatcher is shown; null for this one.
  const [chosen, setChosen] = useState<PairedDispatcher | null>(null);
  // The static page renders without the browser's storage; the remembered choice applies once it loads.
  const open = useSyncExternalStore(subscribeOpen, readOpen, () => false);
  const panelId = useId();
  const data = status.data;
  if (!data) return null;

  const roles = rolesOf(data);
  const deciding = data.devices.filter(device => device.decides);
  const mendDevices = roles.includes("mend") && data.mend_decides ? [{ here: true as const }, ...deciding] : deciding;
  const switches: Switches = {
    ...data, roles,
    // A client may be found in several places, and allowed in one of them.
    clients: [...new Map(data.clients.map((c) => [c.client, c])).values()],
  };

  async function change(request: Parameters<typeof setDispatch>[0], done: string): Promise<boolean> {
    setSaving(true);
    try {
      // The switch answers with its own state at once; the rest of the status, which takes
      // seconds on a busy device, follows in the background (ADR 0337).
      const switched = await setDispatch(request);
      if (data) status.mutate({ ...data, ...switched });
      if (request.mend_decides !== undefined || (request.roles && request.roles.includes("mend") !== roles.includes("mend"))) {
        void revalidateCached("tasks-needs-you");
      }
      void status.refresh();
      toast.success(done);
      return true;
    } catch (e) {
      toast.error("Not changed", { description: e instanceof Error ? e.message : String(e) });
      return false;
    } finally {
      setSaving(false);
    }
  }

  function stopgapUntil(): { until_tasks?: string; until_date?: string } | null {
    if (!temporary) return {};
    if (untilTasks.trim()) return { until_tasks: untilTasks.trim() };
    if (untilDate.trim()) return { until_date: untilDate.trim() };
    return null;
  }

  async function toggleRole(role: DispatchRole, on: boolean) {
    const until = stopgapUntil();
    if (until === null) {
      toast.error("Not changed", { description: "Give the tasks or the date that end the stopgap." });
      return;
    }
    const turned = turnRole(roles, role, on, { note: temporary ? " until restored" : "" });
    const done = await change({ ...turned.change, ...until }, turned.done);
    if (done && temporary) {
      setTemporary(false);
      setUntilTasks("");
      setUntilDate("");
    }
  }

  const ended = data.recent.filter((run) => run.ended_at !== null);
  const symptoms = data.symptoms ?? [];
  const groups = groupSymptoms(symptoms);
  const notLanded = symptoms.filter((s) => s.kind === "not_landed" && !isUnknownLanding(s)).length;
  const paused = roles.includes("work") ? data.paused ?? [] : [];
  const notes = data.role_client_notes ?? [];
  const githubNotes = data.github?.notes ?? [];
  const failedSetup = (data.setup ?? []).filter((s) => s.state === "failed");
  const setupShown = (data.setup ?? []).filter((s) => s.state !== "ready" || s.imprint_clone);
  const waiting = roles.length > 0 ? data.waiting ?? [] : [];
  const workIdle = roles.includes("work") && data.autonomy === "off";
  const claimHold = roles.length > 0 ? data.claim_hold : null;
  const attention = symptoms.length + paused.length + notes.length + githubNotes.length + failedSetup.length
    + (workIdle ? 1 : 0) + (claimHold ? 1 : 0);
  const first = data.running[0];

  const toggle = (
    <Button variant="ghost" size="xs" className="text-muted-foreground" aria-expanded={open} aria-controls={panelId}
      onClick={() => writeOpen(!open)}>
      {open ? <><ChevronUp aria-hidden /> Less</> : <><ChevronDown aria-hidden /> More</>}
    </Button>
  );
  // An answer that could not read the paired devices keeps the chosen one: its controls never turn into this device's
  // under the person's hand. Once it is no longer paired, the strip is this device's again and stays so.
  const paired = data.paired ?? (chosen ? [chosen] : []);
  const elsewhere = chosen && (paired.find((device) => device.fingerprint === chosen.fingerprint) ?? null);
  if (chosen && !elsewhere) setChosen(null);
  const title = (
    <span className="flex min-w-0 items-center gap-1.5">
      <Bot aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      <h2 id="dispatcher-title" className="shrink-0 text-sm font-semibold">Dispatcher</h2>
      {paired.length > 0 && <DevicePicker paired={paired} chosen={elsewhere} onChoose={setChosen} />}
    </span>
  );
  const frame = "mx-4 overflow-hidden rounded-lg border bg-card text-sm shadow-xs sm:mx-8";

  if (elsewhere) {
    return (
      <section aria-labelledby="dispatcher-title" data-tour="board-dispatcher" className={frame}>
        <DispatcherElsewhere key={elsewhere.fingerprint} device={elsewhere} heading={title} toggle={toggle} open={open} panelId={panelId}
          clientLabel={(client) => clientLabel(data, client)} onChanged={() => void status.refresh()} />
      </section>
    );
  }
  return (
    <section aria-labelledby="dispatcher-title" data-tour="board-dispatcher" className={frame}>
      {stopping && (
        <StopRunDialog name={`the run on ${runSubject(stopping)}`} task={stopping.task || null} known={stopping.children}
          open onOpenChange={(asking) => { if (!asking) setStopping(null); }}
          stop={() => stopDispatched(stopping.id)} onStopped={() => void status.refresh()} />
      )}
      {!open ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-1.5 text-xs">
          {title}
          <RolePills roles={roles} disabled={saving} onToggle={(role, on) => void toggleRole(role, on)} />
          <MendLine devices={mendDevices} className="max-w-full md:max-w-sm md:truncate" />
          <Separator orientation="vertical" className="hidden h-5 md:block" />
          <div className="flex min-w-0 basis-full items-center gap-2 md:flex-1 md:basis-40" aria-live="polite">
            {first ? <>
              <Pulse />
              <span className="min-w-0 truncate">
                <span className="text-muted-foreground">{ROLES.find((r) => r.role === first.role)?.verb ?? capital(first.role)} </span>
                <RunTask run={first} onOpen={onOpen} />
                {first.task ? " " : null}
                <span className="font-medium">{first.title}</span>
                <span className="text-muted-foreground"> · {clientLabel(data, first.client)} · <Timestamp seconds={first.started_at} now={now} /></span>
              </span>
              {data.running.length > 1 && <Badge variant="secondary" className="shrink-0">+{data.running.length - 1}</Badge>}
              <Button variant="ghost" size="icon-xs" className="shrink-0" onClick={() => setStopping(first)} aria-label={`Stop the run on ${runSubject(first)}`} title={STOP_LABEL.run}>
                <Square aria-hidden />
              </Button>
            </> : (
              <span className="min-w-0 truncate text-muted-foreground"><NextLine data={data} roles={roles} onOpen={onOpen} /></span>
            )}
          </div>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
            {data.limits && <Usage today={data.limits.today} daily={data.limits.daily} className="text-muted-foreground" />}
            {attention > 0 && (
              <Button variant="outline" size="xs" className="border-amber-500/40 text-amber-700 dark:text-amber-300"
                aria-controls={panelId} onClick={() => writeOpen(true)}>
                <AlertTriangle aria-hidden /> {notLanded === attention ? `${attention} not landed` : `${attention} ${attention === 1 ? "needs" : "need"} a look`}
              </Button>
            )}
            {toggle}
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b bg-muted/30 px-3 py-2">
          <span className="flex items-center gap-2">{title}<StatusPill data={data} roles={roles} /></span>
          <div className="ml-auto flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground">
            {data.limits && <Usage today={data.limits.today} daily={data.limits.daily} />}
            {roles.includes("mend") && data.limits?.mend_daily !== undefined && (
              <span className="tabular-nums" title={`${data.limits.mend_today ?? 0} of ${plural(data.limits.mend_daily, "mending")} started today`}>
                Mend {data.limits.mend_today ?? 0}/{data.limits.mend_daily}
              </span>
            )}
            {data.limits && <span>{data.limits.concurrency === 1 ? "one" : data.limits.concurrency} at a time</span>}
            <GitHubUsage github={data.github} />
            <ClientsPicker data={data} onChanged={() => void status.refresh()} />
            <Button variant="ghost" size="xs" render={<Link href="/settings/#settings-dispatch" />}><Settings2 aria-hidden /> Limits</Button>
            {toggle}
          </div>
        </div>
      )}

      {open && (
        <div id={panelId} className="grid divide-y lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)] lg:divide-x lg:divide-y-0">
          <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] content-start gap-0.5 p-3">
            <Part title="What this device does">
              <RoleSwitches switches={switches} disabled={saving} onRole={(role, on) => void toggleRole(role, on)}
                onTurn={(turned) => void change(turned.change, turned.done)}
                mendNote={<MendLine devices={mendDevices} className="basis-full pl-11" />} />
              <div className="grid gap-1.5 px-2 pt-1.5">
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Checkbox checked={temporary} disabled={saving} aria-label="Mark the next switch as a temporary stopgap"
                    onCheckedChange={(value) => setTemporary(value === true)} />
                  Mark the next switch as a temporary stopgap
                </label>
                {temporary && (
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    <Input aria-label="Restore when the installed release carries these tasks" placeholder="Until tasks (T-99bj7,T-28cja)"
                      value={untilTasks} onChange={(e) => { setUntilTasks(e.target.value); if (e.target.value) setUntilDate(""); }} />
                    <Input aria-label="Restore on date" type="date" value={untilDate}
                      onChange={(e) => { setUntilDate(e.target.value); if (e.target.value) setUntilTasks(""); }} />
                  </div>
                )}
              </div>
            </Part>
            {data.keep !== undefined && <>
              <Separator className="my-1.5" />
              <KeepSwitch keep={data.keep} disabled={saving} onTurn={(turned) => void change(turned.change, turned.done)} />
            </>}
            {data.board_off?.map((name) => (
              <p key={name} className="text-xs text-muted-foreground">Board work is off on {name}.</p>
            ))}
            {data.devices.length > 0 && (
              <ul className="flex flex-wrap items-center gap-1.5 px-2 pt-2 text-xs text-muted-foreground" aria-label="Also on">
                <li>Also on</li>
                {data.devices.map((d) => (
                  <li key={d.device} className="inline-flex max-w-full items-center gap-1 rounded-full border bg-background px-2 py-0.5">
                    <Monitor aria-hidden className="size-3 shrink-0" />
                    <span className="truncate">
                      <span className="text-foreground">{d.name}</span>
                      {d.roles?.length ? ` · ${d.roles.map(capital).join(", ")}` : ""}{d.keep ? " · keeps to itself" : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] content-start gap-4 p-3">
            <Part title="Now">
              {data.running.map((run) => (
                <div key={run.id} className="flex items-center gap-3 rounded-md border bg-background px-3 py-2">
                  <Pulse />
                  <div className="min-w-0 flex-1">
                    <div className="flex min-w-0 items-center gap-2">
                      <RunTask run={run} onOpen={onOpen} />
                      <span className="truncate font-medium" title={run.title}>{run.title}</span>
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {capital(run.role)} with {clientLabel(data, run.client)} · started <Timestamp seconds={run.started_at} now={now} />
                    </div>
                  </div>
                  <Button variant="outline" size="xs" onClick={() => setStopping(run)} aria-label={`Stop the run on ${runSubject(run)}`}>
                    <Square aria-hidden /> {STOP_LABEL.run}
                  </Button>
                </div>
              ))}
              {/* What comes next shows beside running sessions too; only "nothing to take" is left out then. */}
              {(data.running.length === 0 || roles.length === 0 || nextHold(data) || data.next.length > 0) && (
                <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground"><NextLine data={data} roles={roles} onOpen={onOpen} /></p>
              )}
              {waiting.length > 0 && (
                <ul className="grid gap-1 text-xs text-muted-foreground" aria-label="Tasks waiting to land">
                  {waiting.map((s) => (
                    <li key={s.id} className="flex flex-wrap items-center gap-x-2">
                      <Button variant="link" size="sm" className="h-auto px-0 font-mono text-xs" onClick={() => onOpen(s.id)}>{s.id}</Button>
                      <span className="min-w-0 truncate text-foreground">{s.title}</span>
                      <span>{s.waits}</span>
                    </li>
                  ))}
                </ul>
              )}
              {setupShown.length > 0 && (
                <ul className="grid gap-1 text-xs" aria-label="Projects this device sets up">
                  {setupShown.map((s) => (
                    <li key={s.project} className="flex flex-wrap items-center gap-x-2 text-muted-foreground">
                      <span className="font-medium text-foreground">{s.project}</span>
                      {s.state === "cloning" && <span>being cloned from {s.remote}</span>}
                      {s.state === "ready" && <span>set up by Istaryo{s.path ? ` at ${s.path}` : ""}</span>}
                      {s.state === "failed" && (
                        <span className="text-destructive">
                          could not be set up: {s.reason}{s.next_at ? <> · tried again <Timestamp seconds={s.next_at} now={now} /></> : null}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Part>

            {attention > 0 && (
              <Part title="Needs a look" count={attention}>
                {claimHold && (
                  <p className="text-xs text-amber-700 dark:text-amber-300">Dispatched claims on hold · {claimHold}</p>
                )}
                {workIdle && (
                  <p className="text-xs text-amber-700 dark:text-amber-300">
                    Agents take nothing unasked in this workspace, so Work starts nothing.
                  </p>
                )}
                {paused.length > 0 && (
                  <ul className="grid gap-1 text-xs text-amber-700 dark:text-amber-300" aria-label="Work paused while reviewed Tasks wait to land">
                    {paused.map((p) => (
                      <li key={p.project}>
                        {p.message}.{" "}
                        <Link href="/agents/?needs=landing#needs-you" className="underline underline-offset-2">Waiting to land</Link>
                      </li>
                    ))}
                  </ul>
                )}
                {githubNotes.length > 0 && (
                  <ul className="grid gap-1 text-xs text-amber-700 dark:text-amber-300" aria-label="GitHub budget">
                    {githubNotes.map((note) => <li key={note}>{note}</li>)}
                  </ul>
                )}
                {notes.length > 0 && (
                  <ul className="grid gap-1 text-xs text-amber-700 dark:text-amber-300" aria-label="Role client notes">
                    {notes.map((note) => <li key={`${note.kind}:${note.role}:${note.task ?? ""}`}>{note.text}</li>)}
                  </ul>
                )}
                {groups.length > 0 && (
                  <ul className="grid gap-2" aria-label="Dispatcher symptoms">
                    {groups.map((g) => (
                      <li key={g.key} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs">
                        <span className="text-right text-sm font-semibold text-amber-700 tabular-nums dark:text-amber-300">
                          {g.cause ? g.items.length : <AlertTriangle aria-hidden className="ml-auto size-3.5" />}
                        </span>
                        {g.cause ? (
                          <div className="grid min-w-0 gap-1">
                            <div>
                              <span className="font-medium text-foreground">
                                {g.kind === "not_landed" && !isUnknownLanding(g) ? `Not landed: ${g.cause}` : capital(g.cause)}
                              </span>
                              {g.action && <span className="text-muted-foreground"> · {g.action}</span>}
                            </div>
                            <TaskChips items={g.items} onOpen={onOpen} />
                          </div>
                        ) : (
                          <div className="flex min-w-0 flex-wrap items-center gap-x-2">
                            {g.items[0].task ? (
                              <Button variant="link" size="sm" className="h-auto px-0 font-mono text-xs" onClick={() => onOpen(g.items[0].task!)}>{g.items[0].task}</Button>
                            ) : (
                              <span className="font-medium text-foreground">{g.items[0].title}</span>
                            )}
                            <span className="min-w-0">{g.items[0].facts || g.items[0].reason}</span>
                            {g.items[0].since != null && <Timestamp seconds={g.items[0].since} now={now} className="text-muted-foreground" />}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {notLanded > 0 && (
                  <Link href="/agents/?needs=landing#needs-you" className="justify-self-start text-xs underline underline-offset-2">
                    Waiting to land on Needs you
                  </Link>
                )}
              </Part>
            )}

            {ended.length > 0 && (
              <Collapsible>
                <CollapsibleTrigger render={<Button variant="ghost" size="xs" className="-ml-2 text-muted-foreground" />}>
                  <History aria-hidden /> Recent results ({ended.length})
                </CollapsibleTrigger>
                <CollapsibleContent>
                  <ul className="mt-1 grid gap-1.5 text-xs" aria-label="Recent Dispatched sessions">
                    {ended.map((run) => {
                      const outcome = OUTCOMES[run.outcome ?? ""] ?? { label: run.outcome ?? "ended", tone: "" };
                      return (
                        <li key={run.id} className="flex flex-wrap items-center gap-x-2">
                          <RunTask run={run} onOpen={onOpen} />
                          <span className="min-w-0 flex-1 truncate" title={run.title}>{run.title}</span>
                          <Badge variant="outline" className="font-normal">{run.role === "land" ? "land" : clientLabel(data, run.client)}</Badge>
                          <span className={cn("font-medium", outcome.tone)} title={run.detail ?? undefined}>{outcome.label}</span>
                          <Timestamp seconds={run.ended_at ?? run.started_at} now={now} className="text-muted-foreground" />
                        </li>
                      );
                    })}
                  </ul>
                </CollapsibleContent>
              </Collapsible>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
