// The laptops' Dispatchers on Agents (ADR 0701): one row for each, and under the open one the dashboard's own controls
// (DispatcherElsewhere, ADR 0681), read and changed over the live link. A change goes only through Android, which asks the
// laptop what it does there and takes the PIN for what turns something on or raises a limit.
import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import { DispatcherElsewhere } from "@/components/agents/board/dispatcher-elsewhere";
import { ROLES } from "@/components/agents/board/dispatcher-roles";
import { clientName } from "@/components/agents/format";
import type { DispatchElsewhere, PairedDispatcher } from "@/lib/api";
import type { LocalApi } from "@/lib/data-source";
import { cn } from "@/lib/utils";
import { nativeAction } from "./agents";
import { hint, PhoneSource, readView, useLocal } from "./local";

const DISPATCHER: LocalApi = {
  getDispatchElsewhere: ({ fingerprint, pair }) => readView<DispatchElsewhere>("dispatcher", { fingerprint, pair }),
  changeDispatchElsewhere: ({ fingerprint, pair }, change) => nativeAction(fingerprint, "dispatcher", { pair, change }),
};

/** What a closed row says of a laptop that takes no change now; open, it says why and what to do. */
const NOT_NOW = { refused: "Doesn't let this device control it", offline: "Offline", paused: "Pairing paused", one_way: "Paired one way" };

/** A switch takes a tap as far around it as a finger needs, 44 px high (ADR 0559). */
const SWITCHES = "[&_[role=switch]]:relative [&_[role=switch]]:after:absolute [&_[role=switch]]:after:-inset-3 [&_[role=switch]]:after:content-['']";

function summary({ state, roles, unknown }: PairedDispatcher) {
  const on = ROLES.filter(r => roles.includes(r.role)).map(r => r.label).join(", ");
  if (state !== "ready") return NOT_NOW[state] + (on ? ` · last on: ${on}` : "");
  return on ? `On: ${on}` : unknown ? "Open to see its roles" : "Off";
}

/** Every paired laptop's Dispatcher. Only the open one is asked for what it is now. */
export function DispatcherList() {
  const id = useId();
  const { data, reload } = useLocal<PairedDispatcher[]>("dispatchers", {}, 10_000);
  const [open, setOpen] = useState("");
  const devices = Array.isArray(data) ? data : [];
  if (!devices.length) return null;
  return <section aria-labelledby={`${id}-title`} className="grid min-w-0 gap-2">
    <h2 id={`${id}-title`} className="text-sm font-medium text-muted-foreground">Dispatcher</h2>
    <ul className="grid min-w-0 overflow-hidden rounded-2xl border bg-card">
      {devices.map(device => {
        const shown = open === device.pair, panel = `${id}-${device.pair}`;
        const several = devices.some(other => other.fingerprint === device.fingerprint && other.pair !== device.pair);
        return <li key={device.pair} className="min-w-0 border-b last:border-b-0">
          <button type="button" aria-expanded={shown} aria-controls={shown ? panel : undefined} onClick={() => setOpen(shown ? "" : device.pair)}
            className="flex min-h-16 w-full min-w-0 items-center gap-3 px-4 py-2.5 text-left active:bg-muted">
            <span className="grid min-w-0 flex-1">
              <span className="truncate text-[15px] font-medium">{device.name}{several && ` · ${device.workspace}`}</span>
              {/* Open, its own switches say it, sooner than the Board that the roles here are from. */}
              {!(shown && device.state === "ready") && <span className="text-xs text-muted-foreground">{summary(device)}</span>}
            </span>
            <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", shown && "rotate-180")} aria-hidden />
          </button>
          {shown && <div className={cn("border-t text-sm", SWITCHES)}>
            <PhoneSource api={DISPATCHER}>
              <DispatcherElsewhere device={device} open heading={null} toggle={null} panelId={panel} clientLabel={clientName} onChanged={reload} />
            </PhoneSource>
          </div>}
        </li>;
      })}
    </ul>
    <p className={hint}>Starts agents on a laptop to work on the Board&apos;s tasks. Turning something on or raising a limit takes your PIN.</p>
  </section>;
}
