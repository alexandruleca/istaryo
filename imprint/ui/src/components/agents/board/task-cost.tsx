"use client";

// What a Task used on this device, by role, with what is missing (ADR 0661), an estimate at API prices (ADR 0662)
// and the budget the person set for it (ADR 0663).
import { useId } from "react";
import { Timestamp } from "@/components/timestamp";
import type { BoardTask, TaskUsage } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";
import { plural } from "../format";
import { compact, exact } from "../tokens/data";
import { Amount, EstimateNote } from "../tokens/estimate";
import { missingText, ROLE_HINTS, ROLE_NAMES } from "../tokens/usage";
import { TaskLink } from "./links";
import { TaskBudgetControl } from "./task-budget";

/** A Feature's Tasks listed before "and N more". */
const TASKS_SHOWN = 6;

function Tokens({ value }: { value: number | null }) {
  return value === null ? <span title="No record of its use">—</span> : <span title={exact(value)}>{compact(value)}</span>;
}

export function TaskCost({ task, now, onOpenTask }: { task: BoardTask; now: Date; onOpenTask: (id: string) => void }) {
  const api = useApi();
  const heading = useId();
  const usage = useCached<TaskUsage>(`task-usage:${task.id}`, () => api.getTaskUsage(task.id), { refreshInterval: 15_000, persist: false });
  const data = usage.data;
  if (!data || !Array.isArray(data.roles)) {   // an older server has no such report: the drawer shows the Task without it
    return usage.error && data === undefined
      ? <p className="text-xs text-muted-foreground">Could not read its token use: {usage.error.message}</p> : null;
  }
  const failed = data.roles.reduce((sum, role) => sum + role.failed, 0);
  const tasks = data.tasks.filter((t) => t.tokens !== null).sort((a, b) => b.tokens! - a.tokens!);
  return (
    <section aria-labelledby={heading} className="grid gap-1.5" data-testid="task-usage">
      <h3 id={heading} className="flex items-baseline gap-2 text-sm font-semibold">
        Tokens
        <span className="text-xs font-normal text-muted-foreground">
          on this device{data.counted_at !== null && <> · counted <Timestamp seconds={data.counted_at} now={now} /></>}
        </span>
      </h3>
      {data.roles.length === 0 && <p className="text-xs text-muted-foreground">
        {data.elsewhere > 0 ? "Nothing recorded on this device." : "Nothing recorded yet."}
      </p>}
      {data.roles.length > 0 && (
        <table className="w-full text-sm">
          <caption className="sr-only">Tokens of {task.id} by role</caption>
          <thead className="sr-only"><tr><th scope="col">Role</th><th scope="col">Tokens</th><th scope="col">At API prices</th></tr></thead>
          <tbody>
            {data.roles.map((role) => (
              <tr key={role.role} data-role={role.role}>
                <th scope="row" className="py-0.5 text-left font-normal" title={ROLE_HINTS[role.role]}>{ROLE_NAMES[role.role]}</th>
                <td className={cn("py-0.5 text-right tabular-nums", role.tokens === null && "text-muted-foreground")}><Tokens value={role.tokens} /></td>
                <td className="w-28 py-0.5 text-right text-muted-foreground tabular-nums">{role.tokens !== null && <Amount estimate={role.estimate} />}</td>
              </tr>
            ))}
            {data.roles.length > 1 && data.tokens !== null && (
              <tr className="border-t border-border font-medium" data-role="total">
                <th scope="row" className="py-0.5 text-left font-medium">In all</th>
                <td className="py-0.5 text-right tabular-nums"><Tokens value={data.tokens} /></td>
                <td className="w-28 py-0.5 text-right tabular-nums"><Amount estimate={data.estimate} /></td>
              </tr>
            )}
          </tbody>
        </table>
      )}
      <ul className="grid gap-0.5 text-xs text-muted-foreground empty:hidden">
        {data.stale && data.counted_at !== null && <li className="text-amber-800 dark:text-amber-200">The count is old: Istaryo has not read the transcripts since.</li>}
        {failed > 0 && <li>{compact(failed)} of it went to runs that did not finish.</li>}
        {data.missing.map((item) => <li key={`${item.role} ${item.client} ${item.why}`}>Missing: {ROLE_NAMES[item.role]}, {missingText(item)}.</li>)}
        {data.elsewhere > 0 && <li>{plural(data.elsewhere, "claim")} on other devices: each device counts its own.</li>}
      </ul>
      <EstimateNote estimate={data.estimate} plans={data.plans} />
      {data.budget !== undefined && <TaskBudgetControl key={task.id} usage={data} budget={data.budget} onChange={usage.mutate} />}
      {tasks.length > 0 && (
        <ul aria-label="Its Tasks by tokens" className="grid gap-0.5 text-xs">
          {tasks.slice(0, TASKS_SHOWN).map((t) => (
            <li key={t.id} className="flex min-w-0 items-center gap-2">
              <TaskLink id={t.id} onOpen={onOpenTask} className="shrink-0" /><span className="min-w-0 truncate" title={t.title}>{t.title}</span>
              <span className="ml-auto shrink-0 tabular-nums"><Tokens value={t.tokens} /></span>
            </li>
          ))}
          {tasks.length > TASKS_SHOWN && <li className="text-muted-foreground">and {tasks.length - TASKS_SHOWN} more</li>}
        </ul>
      )}
    </section>
  );
}
