"use client";

// The budget the person sets for a Task (ADR 0663): off until they do, one warning on the way to it, and new Dispatched
// sessions held at the limit only when they ask for that. A running session is never stopped for it.
import { useId, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { TaskBudget, TaskUsage } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { cn } from "@/lib/utils";
import { compact, exact } from "../tokens/data";
import { coverage, dollars } from "../tokens/estimate";

type Unit = TaskBudget["unit"];
const UNITS: { value: Unit; label: string }[] = [{ value: "tokens", label: "Tokens" }, { value: "usd", label: "Dollars, estimated" }];
const TIMES = { "": 1, k: 1e3, m: 1e6, b: 1e9 } as const;

/** `1.5M`, `800k`, `2,000,000` or `$12.50` as a number; null when it is not an amount above 0. A comma only separates
 *  thousands: `2,5M` may mean 2.5 or 25, so it is no amount. */
export function parseAmount(text: string, unit: Unit): number | null {
  const found = /^\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?)\s*([kmb]?)$/i.exec(text.trim());
  if (!found) return null;
  const amount = Number(found[1].replaceAll(",", "")) * TIMES[found[2].toLowerCase() as keyof typeof TIMES];
  const rounded = unit === "tokens" ? Math.round(amount) : Math.round(amount * 100) / 100;
  return rounded > 0 ? rounded : null;
}

const shown = (amount: number, unit: Unit) => unit === "tokens" ? compact(amount) : dollars(amount);

export function TaskBudgetControl({ usage, budget, onChange }: {
  usage: TaskUsage; budget: TaskBudget | null; onChange: (usage: TaskUsage) => void;
}) {
  const api = useApi();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [unit, setUnit] = useState<Unit>("tokens");
  const [text, setText] = useState("");
  const [pause, setPause] = useState(false);
  const amount = parseAmount(text, unit);

  const start = () => {
    setUnit(budget?.unit ?? "tokens");
    setText(budget ? budget.unit === "tokens" ? budget.amount.toLocaleString("en-US") : String(budget.amount) : "");
    setPause(budget?.pause ?? false);
    setProblem(null);
    setOpen(true);
  };
  const change = async (work: () => Promise<TaskUsage>) => {
    setBusy(true);
    setProblem(null);
    try {
      onChange(await work());
      setOpen(false);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (amount !== null) void change(() => api.setTaskBudget(usage.task, { unit, amount, pause }));
  };

  if (!open) {
    return (
      <div className="grid gap-1 text-xs" data-testid="task-budget">
        {budget && <Spent budget={budget} usage={usage} />}
        <div><Button variant="outline" size="sm" onClick={start}>{budget ? "Change budget" : "Set a budget"}</Button></div>
      </div>
    );
  }
  return (
    <form onSubmit={save} className="grid gap-2 rounded-md border border-border p-3 text-sm" data-testid="task-budget" aria-label={`Budget of ${usage.task}`}>
      <div className="flex flex-wrap items-end gap-2">
        <div className="grid min-w-32 flex-1 gap-1.5">
          <Label htmlFor={`${id}-amount`}>Budget on this device</Label>
          <Input id={`${id}-amount`} value={text} onChange={(e) => setText(e.target.value)} autoFocus autoComplete="off"
            placeholder={unit === "tokens" ? "2M" : "10"} aria-describedby={`${id}-help`} aria-invalid={text.trim() !== "" && amount === null} />
        </div>
        <Select items={UNITS} value={unit} onValueChange={(value) => { if (value) setUnit(value as Unit); }}>
          <SelectTrigger className="w-44" aria-label="Budget unit"><SelectValue /></SelectTrigger>
          <SelectContent>{UNITS.map((u) => <SelectItem key={u.value} value={u.value}>{u.label}</SelectItem>)}</SelectContent>
        </Select>
      </div>
      <p id={`${id}-help`} className="text-xs text-muted-foreground">
        {unit === "tokens" ? "Everything its sessions and their sub-agents read and write, cached input included: 2M or 800,000."
          : "At API prices. Tokens without a price are not counted."}
        {" "}You get one comment before it is used up.
      </p>
      <div className="flex items-start gap-2">
        <Checkbox id={`${id}-pause`} checked={pause} onCheckedChange={(checked) => setPause(checked === true)} aria-describedby={`${id}-pause-help`} />
        <div className="grid gap-0.5">
          <Label htmlFor={`${id}-pause`}>Hold new Dispatched sessions at the limit</Label>
          <p id={`${id}-pause-help`} className="text-xs text-muted-foreground">A session that runs goes on and may use more.</p>
        </div>
      </div>
      {problem && <p role="alert" className="text-xs text-destructive">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={busy || amount === null}>Save</Button>
        <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button>
        {budget && <Button type="button" size="sm" variant="ghost" className="ml-auto" disabled={busy}
          onClick={() => void change(() => api.removeTaskBudget(usage.task))}>Remove budget</Button>}
      </div>
    </form>
  );
}

/** How much of the budget is used, and what that leaves out. */
function Spent({ budget, usage }: { budget: TaskBudget; usage: TaskUsage }) {
  const { unit, share } = budget;
  const near = share !== null && share * 100 >= budget.warn_percent;
  const unpriced = unit === "usd" && usage.estimate !== null && usage.estimate.unpriced.length > 0;
  return (
    <>
      <p className="flex items-baseline gap-2">
        <span className="font-medium">Budget</span>
        <span className="ml-auto tabular-nums" title={unit === "tokens" ? `${budget.used === null ? "—" : budget.used.toLocaleString()} of ${exact(budget.amount)}` : "Estimated at API prices"}>
          {budget.used === null ? "—" : shown(budget.used, unit)} of {shown(budget.amount, unit)}{unit === "tokens" && " tokens"}
          {share !== null && ` · ${Math.floor(share * 100)}%`}
        </span>
      </p>
      <div role="meter" aria-label="Budget used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.floor((share ?? 0) * 100))}
        aria-valuetext={share === null ? "Not known" : `${Math.floor(share * 100)}%`} className="h-1 overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full", budget.reached ? "bg-destructive" : near ? "bg-amber-500" : "bg-primary")}
          style={{ width: `${Math.min(100, (share ?? 0) * 100)}%` }} />
      </div>
      {budget.reached && <p className={budget.pause ? "text-destructive" : "text-muted-foreground"}>
        {budget.pause ? "Used up: new Dispatched sessions wait until you raise or remove it." : "Used up. New sessions still start: the budget only warns."}
      </p>}
      {!budget.reached && budget.pause && <p className="text-muted-foreground">New Dispatched sessions wait for you at the limit.</p>}
      {budget.used === null && <p className="text-muted-foreground">
        {usage.tokens === null ? "Nothing recorded to count yet." : "None of its tokens has a price: a budget in tokens can count them."}
      </p>}
      {budget.used !== null && unpriced && <p className="text-muted-foreground">Counts only the {coverage(usage.estimate!)} of its tokens that have a price.</p>}
      {(usage.missing.length > 0 || usage.elsewhere > 0) && <p className="text-muted-foreground">
        {usage.missing.length > 0 && usage.elsewhere > 0 ? "The missing use and the claims on other devices are not in it."
          : usage.missing.length > 0 ? "The missing use above is not in it." : "The claims on other devices are not in it."}
      </p>}
    </>
  );
}
