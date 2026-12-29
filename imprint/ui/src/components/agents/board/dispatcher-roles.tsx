"use client";

import { useId, type ReactNode } from "react";
import { Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { SearchSelect } from "@/components/ui/search-select";
import { Switch } from "@/components/ui/switch";
import type { DispatchChange, DispatchRole, DispatchStatus } from "@/lib/api";
import { cn } from "@/lib/utils";
import { plural } from "../format";

/** The roles a device's Dispatcher can take on, each switched on its own (ADR 0237), in the order a pass
 * takes them: `short` describes it on the open strip, `hint` in full on hover, `verb` names a running session. */
export const ROLES: { role: DispatchRole; label: string; short: string; verb: string; hint: string }[] = [
  { role: "mend", label: "Mend", short: "Diagnoses symptoms that show the flow has stopped", verb: "Mending",
    hint: "When a symptom is due, starts a read-only agent first in the pass to diagnose why the flow stopped. It writes a diagnosis and a Mend log entry, and may ask for one of five checked repairs, which Istaryo makes only when its own check holds. One mending at a time, once per symptom until its facts change." },
  { role: "review", label: "Review", short: "Reviews tasks waiting in Review", verb: "Reviewing",
    hint: "Reviews tasks in Review, with another client than the one that did the work where one is available. It can also hand tasks stopped by the review-round limit back to agents." },
  { role: "work", label: "Work", short: "Starts Ready tasks and takes over Stale ones", verb: "Working on",
    hint: "Takes over Stale tasks and starts Ready ones while nobody works on them, each in a worktree of its own." },
  { role: "refine", label: "Refine Backlog", short: "Adds detail to Backlog tasks when nothing else waits", verb: "Refining",
    hint: "When nothing waits for review or work, an agent adds acceptance criteria and detail to Backlog tasks that have none. They stay in Backlog for you to move." },
  { role: "land", label: "Land", short: "Merges reviewed work into its base branch", verb: "Landing",
    hint: "Merges reviewed work and approved pull requests where this device may push. For a protected base it opens a GitHub pull request when gh is available. The remote’s default branch must be listed in Settings for Land to merge into it. A client pin applies to landing sessions that prepare stacked or conflicting work." },
];

/** "Any client": unassigned Tasks for this role follow default_client then the clients in turn (ADR 0298). */
const ANY_CLIENT = "any";

/** What the person switches of one device's Dispatcher, wherever it runs. */
export type Switches = Pick<DispatchStatus, "role_clients" | "mend_decides" | "keep" | "stopgaps"> & {
  roles: DispatchRole[];
  /** The clients there, by name; a role may be pinned to those `allowed`. */
  clients: { client: string; label: string; allowed: boolean }[];
};

/** Which device the switches are of: this one, or a paired one by the name the person knows it by. */
type Where = { device?: string };

const labelOf = (role: DispatchRole) => ROLES.find((r) => r.role === role)?.label ?? role;

/** One switch turned, as the change to send and the words that say it was made. */
export type Turned = { change: DispatchChange; done: string };

export function turnRole(roles: DispatchRole[], role: DispatchRole, on: boolean, { device, note = "" }: Where & { note?: string } = {}): Turned {
  const others = roles.filter((r) => r !== role);
  return {
    change: { roles: on ? [...others, role] : others },
    done: on ? `${labelOf(role)} on for ${device ?? "this device"}${note}`
      : `${labelOf(role)} off${device ? ` on ${device}` : ""}${note}${role === "refine" ? "" : ": running sessions finish"}`,
  };
}

function turnPin(role: DispatchRole, client: string, name: string, { device }: Where): Turned {
  return { change: { role_clients: { [role]: client } }, done: `${labelOf(role)}${device ? ` on ${device}` : ""}: ${client ? name : "any client"}` };
}

/** The folded strip's roles as toggle buttons. */
export function RolePills({ roles, offered = ROLES, device, disabled, onToggle }: Where & {
  roles: DispatchRole[]; offered?: typeof ROLES; disabled: boolean; onToggle: (role: DispatchRole, on: boolean) => void;
}) {
  return (
    <div role="group" aria-label={`Roles on ${device ?? "this device"}`} className="flex flex-wrap items-center gap-1">
      {offered.map((r) => {
        const on = roles.includes(r.role);
        return (
          <button key={r.role} type="button" aria-pressed={on} disabled={disabled} title={r.hint}
            onClick={() => onToggle(r.role, !on)}
            className={cn("inline-flex h-6 items-center gap-1 rounded-full border px-2.5 font-medium transition-colors disabled:opacity-60",
              "focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none",
              on ? "border-primary/30 bg-primary/10 text-primary" : "border-dashed text-muted-foreground hover:bg-muted")}>
            {on && <Check aria-hidden className="size-3" />}{r.label}
          </button>
        );
      })}
    </div>
  );
}

/** A role's client: Any client, or one it is pinned to (ADR 0298). */
function RoleClient({ switches, role, disabled, onPin }: {
  switches: Switches; role: DispatchRole; disabled: boolean; onPin: (client: string, name: string) => void;
}) {
  const allowed = switches.clients.filter((c) => c.allowed);
  const pin = switches.role_clients?.[role] ?? "";
  if (allowed.length === 0 && !pin) return null;
  // A pinned client the device cannot start now stays in the list, so the pin still shows.
  const choices = [
    { value: ANY_CLIENT, label: "Any client" },
    ...allowed.map((c) => ({ value: c.client, label: c.label })),
    ...(pin && !allowed.some((c) => c.client === pin)
      ? [{ value: pin, label: switches.clients.find((c) => c.client === pin)?.label ?? pin }] : []),
  ];
  return (
    <SearchSelect aria-label={`Client for ${labelOf(role)}`} searchPlaceholder="Find a client"
      size="sm" className="w-32 shrink-0 text-xs max-[430px]:ml-12" disabled={disabled}
      items={choices} value={pin || ANY_CLIENT}
      onValueChange={(next) => {
        if (next !== (pin || ANY_CLIENT)) onPin(next === ANY_CLIENT ? "" : next, choices.find((c) => c.value === next)?.label ?? next);
      }} />
  );
}

/** The open strip's roles, each with its switch and its client, and Decides for you under Mend (ADR 0491).
 * `mendNote` stands under Mend. */
export function RoleSwitches({ switches, offered = ROLES, device, disabled, onRole, onTurn, mendNote }: Where & {
  switches: Switches; offered?: typeof ROLES; disabled: boolean;
  onRole: (role: DispatchRole, on: boolean) => void; onTurn: (turned: Turned) => void; mendNote?: ReactNode;
}) {
  const id = useId();
  const there = device ? "there" : "here";
  return (
    <ul className="grid gap-0.5">
      {offered.map((r) => {
        const on = switches.roles.includes(r.role);
        const stopgap = switches.stopgaps?.find((s) => s.role === r.role);
        return (
          <li key={r.role} title={r.hint} className={cn("flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md px-2 py-1.5", on && "bg-muted/40")}>
            <Switch checked={on} disabled={disabled} aria-label={r.label} aria-describedby={`${id}-${r.role}`}
              onCheckedChange={(value) => onRole(r.role, value === true)} />
            <div className="min-w-0 flex-1 basis-40">
              <div className={cn("flex flex-wrap items-center gap-1.5 font-medium", !on && "text-muted-foreground")}>
                {r.label}
                {stopgap && (
                  <Badge variant="outline" className="text-[10px] font-normal" title={`Back ${stopgap.previous} ${stopgap.condition}`}>
                    Stopgap: back {stopgap.previous} {stopgap.condition}
                  </Badge>
                )}
              </div>
              <div id={`${id}-${r.role}`} className="text-xs text-muted-foreground">{r.short}</div>
            </div>
            <RoleClient switches={switches} role={r.role} disabled={disabled}
              onPin={(client, name) => onTurn(turnPin(r.role, client, name, { device }))} />
            {r.role === "mend" && on && switches.mend_decides !== undefined && (
              <label className="flex basis-full items-start gap-2 pl-11 text-xs"
                title={`Mend may answer a plain decision or an access question that has an option needing nothing from you, hand back tasks agents gave you, correct a task's text and blockers, clear a blocked mark, release follow-ups and settle comments. A task that needs work it sends to a work session on ${device ?? "this device"}, at most twice and within your limits, even while Work is off ${there}. It looks at each thing once it has waited 30 minutes, or as long as Settings says, and tells you why it leaves the rest. Security, data loss and spending, tasks you took yourself and tasks in a live session's hands stay with you. Each decision shows its reason, and your later answer or edit wins.`}>
                <Checkbox className="mt-0.5" checked={switches.mend_decides} disabled={disabled} aria-describedby={`${id}-decides`}
                  onCheckedChange={(value) => onTurn({
                    change: { mend_decides: value === true },
                    done: (value === true ? "Mend decides what does not need you" : "Mend only diagnoses and repairs") + (device ? ` on ${device}` : ""),
                  })} />
                <span>
                  <span className={cn("font-medium", !switches.mend_decides && "text-muted-foreground")}>Decides for you</span>
                  <span id={`${id}-decides`} className="block text-muted-foreground">Settles what waits for you but does not need you, and may start work on it {there} even with Work off</span>
                </span>
              </label>
            )}
            {r.role === "mend" && mendNote}
          </li>
        );
      })}
    </ul>
  );
}

/** Keep to this device (ADR 0272): only Tasks made there, and paired devices leave those alone. */
export function KeepSwitch({ keep, device, disabled, onTurn }: Where & {
  keep: boolean; disabled: boolean; onTurn: (turned: Turned) => void;
}) {
  const id = useId();
  const name = device ?? "this device";
  return (
    <div className="flex items-center gap-3 rounded-md px-2 py-1.5"
      title={`Takes only tasks made on ${name}, for every role and for agents taking work unasked ${device ? "there" : "here"}, and paired devices leave ${device ? `${device}'s` : "this device's"} tasks alone. An agent you ask can still take any task.`}>
      <Switch checked={keep} disabled={disabled} aria-label={`Keep to ${name}`} aria-describedby={id}
        onCheckedChange={(on) => onTurn({
          change: { keep: on === true },
          done: `${device ?? "This device"} ${on === true ? "keeps to itself" : "takes any task again"}`,
        })} />
      <div className="min-w-0 flex-1">
        <div className="font-medium">Keep to {name}</div>
        <div id={id} className="text-xs text-muted-foreground">Only tasks made {device ? "there" : "here"}; other devices leave them alone</div>
      </div>
    </div>
  );
}

export function Pulse() {
  return (
    <span aria-hidden className="relative flex size-2 shrink-0">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-500 opacity-60" />
      <span className="relative inline-flex size-2 rounded-full bg-emerald-500" />
    </span>
  );
}

/** One section of the open strip, with its small heading. */
export function Part({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
      <h3 id={id} className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
        {title}{count !== undefined && <Badge variant="secondary" className="h-4 px-1.5 text-[10px]">{count}</Badge>}
      </h3>
      {children}
    </section>
  );
}

/** Starts today against the daily limit, as a bar and a count. */
export function Usage({ today, daily, className }: { today: number; daily: number; className?: string }) {
  const share = Math.min(1, daily > 0 ? today / daily : 0);
  return (
    <span className={cn("inline-flex items-center gap-2 whitespace-nowrap", className)} title={`${today} of ${plural(daily, "session")} started today`}>
      <span aria-hidden className="h-1.5 w-14 overflow-hidden rounded-full bg-muted">
        <span className={cn("block h-full rounded-full", share >= 0.9 ? "bg-amber-500" : "bg-primary/70")} style={{ width: `${share * 100}%` }} />
      </span>
      <span className="tabular-nums">{today}/{daily} today</span>
    </span>
  );
}
