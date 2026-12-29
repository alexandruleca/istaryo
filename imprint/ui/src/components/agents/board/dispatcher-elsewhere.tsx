"use client";

import Link from "next/link";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { Info, RotateCw } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Spinner } from "@/components/ui/spinner";
import { ApiError, type DispatchElsewhere, type DispatchLimit, type PairedDispatcher } from "@/lib/api";
import { useApi, type Api } from "@/lib/data-source";
import { revalidateCached, useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";
import { plural } from "../format";
import { KeepSwitch, Part, Pulse, ROLES, RolePills, RoleSwitches, turnRole, Usage, type Switches } from "./dispatcher-roles";

/** The limits as Settings on that device has them, in the words of the strip. */
const LIMITS: { key: DispatchLimit; label: string; hint?: string }[] = [
  { key: "dispatch.concurrency", label: "Sessions at once", hint: "0 starts none" },
  { key: "dispatch.daily_limit", label: "Sessions a day", hint: "Mendings aside; 0 starts none" },
  { key: "dispatch.mend.daily_limit", label: "Mendings a day", hint: "0 starts none" },
  { key: "dispatch.session_minutes", label: "Minutes a session may run" },
  { key: "dispatch.failure_limit", label: "Failures in a row", hint: "Then every role but Mend goes off; 0 is no limit" },
  { key: "dispatch.review_rounds", label: "Review rounds", hint: "Then a task comes to you" },
  { key: "dispatch.unlanded_limit", label: "Tasks waiting to land", hint: "Then Work pauses in their project; 0 is no limit" },
];

type Limits = DispatchElsewhere["limits"];

/** That device's limits, saved together: they are one change there, made whole or not at all. */
function LimitsForm({ limits, device, disabled, onSave }: {
  limits: Limits; device: string; disabled: boolean; onSave: (limits: Partial<Record<DispatchLimit, number>>) => Promise<boolean>;
}) {
  const id = useId();
  // Only what the person typed and has not saved: the rest follows the device.
  const [draft, setDraft] = useState<Partial<Record<DispatchLimit, string>>>({});
  const rows = LIMITS.flatMap((row) => {
    const limit = limits[row.key];
    if (!limit) return [];
    const text = draft[row.key] ?? String(limit.value);
    const value = Number(text);
    return [{ ...row, limit, text, value, changed: text !== String(limit.value),
      wrong: text.trim() === "" || !Number.isInteger(value) || value < limit.low || value > limit.high }];
  });
  const changed = rows.filter((row) => row.changed);
  async function save(event: FormEvent) {
    event.preventDefault();
    if (await onSave(Object.fromEntries(changed.map((row) => [row.key, row.value])))) setDraft({});
  }
  return (
    <form onSubmit={(event) => void save(event)} noValidate className="grid gap-3">
      <p className="text-xs text-muted-foreground">These hold for all of {device}, in every workspace there.</p>
      <ul className="grid gap-x-6 gap-y-2.5 sm:grid-cols-2">
        {rows.map((row) => (
          <li key={row.key} className="flex items-start gap-3">
            <div className="min-w-0 flex-1">
              <label htmlFor={`${id}-${row.key}`} className="text-xs font-medium">{row.label}</label>
              <p id={`${id}-${row.key}-hint`} className={cn("text-xs text-muted-foreground", row.wrong && "text-destructive")}>
                {row.limit.fixed ? "An environment variable there sets it"
                  : row.wrong ? `A whole number from ${row.limit.low} to ${row.limit.high}` : row.hint}
              </p>
            </div>
            <Input id={`${id}-${row.key}`} type="number" inputMode="numeric" min={row.limit.low} max={row.limit.high} step={1}
              className="w-20 shrink-0 tabular-nums" value={row.text} disabled={disabled || row.limit.fixed}
              aria-describedby={`${id}-${row.key}-hint`} aria-invalid={row.wrong || undefined}
              onChange={(event) => setDraft({ ...draft, [row.key]: event.target.value })} />
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={disabled || changed.length === 0 || changed.some((row) => row.wrong)}>
          Save limits on {device}
        </Button>
        {changed.length > 0 && <Button type="button" variant="ghost" size="sm" disabled={disabled} onClick={() => setDraft({})}>Undo</Button>}
      </div>
    </form>
  );
}

/** What that device's Dispatcher does now, in a sentence. */
function NowLine({ view, device }: { view: DispatchElsewhere; device: string }) {
  if (!view.board) return <>Board work is off on {device}, so its Dispatcher takes no role. Turn it on there, in Settings under Forge.</>;
  if (view.held && view.roles.length > 0) return <span className="text-amber-700 dark:text-amber-300">On hold: {view.held}.</span>;
  if (view.running > 0) {
    return <span className="inline-flex items-center gap-2"><Pulse /> {plural(view.running, "session")} running there, counting every workspace.</span>;
  }
  if (view.roles.length === 0) return <>Off. Switch on a role to let {device} take the Board&apos;s tasks while nobody works on them.</>;
  return <>No session is running there now.</>;
}

/**
 * A paired device's Dispatcher in the strip (ADR 0681): the switches this device's own has, and its limits, asked
 * for over the live link while that device lets this one control it. Otherwise the roles it last said on the
 * Board, which nothing here changes, with the reason and what to do. The device's name stands beside every control.
 */
export function DispatcherElsewhere({ device, heading, toggle, open, panelId, clientLabel, onChanged }: {
  device: PairedDispatcher; heading: ReactNode; toggle: ReactNode; open: boolean; panelId: string;
  clientLabel: (client: string) => string;
  /** Read this device's status again, which says which devices can be asked and what each last announced. */
  onChanged: () => void;
}) {
  const { name } = device;
  const { changeDispatchElsewhere, getDispatchElsewhere } = useApi();
  const ready = device.state === "ready";
  const asked = useCached<DispatchElsewhere>(ready ? `tasks-dispatch-on:${device.pair}` : null,
    () => getDispatchElsewhere(device), { refreshInterval: 10_000, persist: false });
  const [saving, setSaving] = useState(false);
  // A change got no answer, and the device is being asked what it is now.
  const [lost, setLost] = useState(false);
  // An offline device's last answer is newer than its last word on the Board, and has its limits and pins.
  const [last, setLast] = useState(asked.data);
  if (asked.data && asked.data !== last) setLast(asked.data);
  const view = ready ? asked.data : device.state === "offline" ? last : undefined;
  const live = ready && !!view && !asked.error;
  const switches: Switches = {
    roles: view?.roles ?? device.roles, role_clients: view?.role_clients, keep: view?.keep ?? device.keep,
    mend_decides: view?.mend_decides ?? device.mend_decides,
    clients: (view?.clients ?? []).map((client) => ({ client, label: clientLabel(client), allowed: true })),
  };
  const offered = view ? ROLES.filter((r) => view.all_roles.includes(r.role)) : ROLES;
  const frozen = saving || !live;
  // With nothing to switch, why not comes before the switches where the two stand under each other.
  const closed = !ready || (!view && !!asked.error);

  async function change(request: Parameters<Api["changeDispatchElsewhere"]>[1], done: string): Promise<boolean> {
    setSaving(true);
    try {
      asked.mutate(await changeDispatchElsewhere(device, request));
      if (request.mend_decides !== undefined || request.roles) void revalidateCached("tasks-needs-you");
      toast.success(done);
      return true;
    } catch (error) {
      if (error instanceof ApiError && error.body.canceled) return false;
      const description = error instanceof Error ? error.message : String(error);
      const unanswered = error instanceof ApiError && !!error.body.unanswered;
      if (unanswered) toast.warning(`No answer from ${name}`, { description });
      else toast.error(`Not changed on ${name}`, { description });
      setLost(unanswered);
      await asked.refresh();  // the controls stay closed until the device says what it is now
      return false;
    } finally {
      setSaving(false);
      setLost(false);
      onChanged();
    }
  }
  const toggleRole = (role: (typeof ROLES)[number]["role"], on: boolean) => {
    const turned = turnRole(switches.roles, role, on, { device: name });
    void change(turned.change, turned.done);
  };

  const again = (
    <Button variant="outline" size="xs" disabled={asked.refreshing || asked.loading}
      onClick={() => { void asked.refresh(); onChanged(); }}><RotateCw aria-hidden /> Ask again</Button>
  );
  const state = !ready ? (
    <span className="text-foreground">{device.why}
      {(device.state === "paused" || device.state === "one_way") && <>{" "}<Link href="/sync/" className="underline underline-offset-2">Open Devices</Link></>}
    </span>
  ) : lost ? <span className="inline-flex items-center gap-2"><Spinner /> No answer to the change. Asking {name} what it is now…</span> : asked.error ? (
    <span className="inline-flex flex-wrap items-center gap-2 text-foreground">{asked.error.message} {again}</span>
  ) : view ? <NowLine view={view} device={name} /> : <span className="inline-flex items-center gap-2"><Spinner /> Asking {name}…</span>;
  const lastKnown = !live && (!ready || !!asked.error) && (
    <Badge variant="outline" className="shrink-0 font-normal" title={`What ${name} last said; nothing here changes it now`}>Last known</Badge>
  );
  const daily = view?.limits["dispatch.daily_limit"]?.value;
  const mendDaily = view?.limits["dispatch.mend.daily_limit"]?.value;
  const usage = live && daily !== undefined && <Usage today={view.today} daily={daily} />;

  if (!open) {
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-1.5 text-xs">
        {heading}
        <RolePills roles={switches.roles} offered={offered} device={name} disabled={frozen || !view?.board} onToggle={toggleRole} />
        {lastKnown}
        <Separator orientation="vertical" className="hidden h-5 md:block" />
        <div className="min-w-0 basis-full text-muted-foreground md:flex-1 md:basis-60" aria-live="polite">{state}</div>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2 text-muted-foreground">{usage}{toggle}</div>
      </div>
    );
  }
  return (
    <>
      {(heading || toggle || lastKnown || usage) && <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b bg-muted/30 px-3 py-2">
        <span className="flex min-w-0 items-center gap-2">{heading}{lastKnown}</span>
        <div className="ml-auto flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground">
          {usage}
          {live && view.roles.includes("mend") && mendDaily !== undefined && (
            <span className="tabular-nums" title={`${view.mend_today} of ${plural(mendDaily, "mending")} started today`}>Mend {view.mend_today}/{mendDaily}</span>
          )}
          {toggle}
        </div>
      </div>}
      <div id={panelId} className="grid divide-y lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)] lg:divide-x lg:divide-y-0">
        {(view || !device.unknown) && <div className={cn("grid min-w-0 grid-cols-[minmax(0,1fr)] content-start gap-0.5 p-3", closed && "max-lg:border-b-0")}>
          <Part title={`What ${name} does`}>
            <RoleSwitches switches={switches} offered={offered} device={name} disabled={frozen || !view?.board} onRole={toggleRole}
              onTurn={(turned) => void change(turned.change, turned.done)} />
          </Part>
          <Separator className="my-1.5" />
          <KeepSwitch keep={!!switches.keep} device={name} disabled={frozen} onTurn={(turned) => void change(turned.change, turned.done)} />
          <p className="px-2 pt-1.5 text-xs text-muted-foreground">
            These switches are for {name}&apos;s workspace <span className="font-mono text-foreground">{device.workspace}</span>.
          </p>
        </div>}
        <div className={cn("grid min-w-0 grid-cols-[minmax(0,1fr)] content-start gap-4 p-3", closed && "max-lg:order-first max-lg:not-only:border-b")}>
          <Part title={`Now on ${name}`}>
            <div className="flex items-start gap-2 rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground" aria-live="polite">
              {!ready && <Info aria-hidden className="mt-px size-3.5 shrink-0" />}<div className="min-w-0">{state}</div>
            </div>
          </Part>
          {view && (
            <Part title={`Limits of ${name}`}>
              <LimitsForm limits={view.limits} device={name} disabled={frozen}
                onSave={(limits) => change({ limits }, `Limits changed on ${name}`)} />
            </Part>
          )}
        </div>
      </div>
    </>
  );
}
