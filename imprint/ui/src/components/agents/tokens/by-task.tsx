"use client";

// What this device's last 7 days were for: each Task's tokens and those of no Task (ADR 0661), at API prices (ADR 0662). The Tokens tab only.
import { useId, type ReactNode } from "react";
import { Timestamp, useNow } from "@/components/timestamp";
import type { UsageFigures, WorkspaceUsage } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";
import { TaskLink } from "../board/links";
import { compact, exact } from "./data";
import { Amount, EstimateNote } from "./estimate";
import { REASONS } from "./usage";

const CELL = "px-3 py-2 text-right whitespace-nowrap tabular-nums";

export function UsageByTask({ onOpenTask }: { onOpenTask: (id: string) => void }) {
  const api = useApi();
  const id = useId();
  const now = useNow(15_000);
  const { data } = useCached<WorkspaceUsage>("agents-usage", () => api.getWorkspaceUsage(), { refreshInterval: 60_000, revalidateOnJobs: false });
  if (!data || !Array.isArray(data.tasks) || !(data.tokens > 0)) return null;
  const row = (key: string, name: ReactNode, part: UsageFigures) => (
    <tr key={key} data-usage={key} className="border-b border-border/60 last:border-0">
      <th scope="row" className="max-w-0 px-3 py-2 text-left font-normal"><span className="flex min-w-0 items-baseline gap-2">{name}</span></th>
      <td className={CELL}><span title={exact(part.tokens)}>{compact(part.tokens)}</span></td>
      <td className={CELL}><Amount estimate={part.estimate} /></td>
    </tr>
  );
  return (
    <section aria-labelledby={id} className="space-y-2 px-4 pb-10 sm:px-8">
      <h2 id={id} className="text-sm font-semibold">What it was for{" "}
        <span className="font-normal text-muted-foreground">· this device, last {data.days} days{data.workspace !== "default" && <> in {data.workspace}</>}</span>
      </h2>
      <div className="overflow-x-auto rounded-xl bg-card ring-1 ring-foreground/10">
        <table className="w-full text-sm">
          <caption className="sr-only">Token use by Task on this device, last {data.days} days</caption>
          <thead>
            <tr className="border-b border-border text-xs text-muted-foreground">
              <th scope="col" className="px-3 py-2 text-left font-medium">Task</th>
              <th scope="col" className={`${CELL} w-24 font-medium`}>Total</th>
              <th scope="col" className={`${CELL} w-32 font-medium`}>At API prices</th>
            </tr>
          </thead>
          <tbody>
            {data.tasks.map((task, i) => row(task.id ?? `gone-${i}`, task.id
              ? <><TaskLink id={task.id} onOpen={onOpenTask} className="shrink-0" /><span className="truncate" title={task.title ?? undefined}>{task.title}</span></>
              : <span className="text-muted-foreground">A Task that was deleted</span>, task))}
            {data.unassigned.map((part) => row(part.why, <><span className="shrink-0 font-medium">Unassigned</span>
              <span className="truncate text-muted-foreground">{REASONS[part.why]}</span></>, part))}
          </tbody>
          <tfoot>
            <tr className="border-t border-border font-medium" data-usage="total">
              <th scope="row" className="px-3 py-2 text-left font-medium">Total</th>
              <td className={CELL}><span title={exact(data.tokens)}>{compact(data.tokens)}</span></td>
              <td className={CELL}><Amount estimate={data.estimate} /></td>
            </tr>
          </tfoot>
        </table>
      </div>
      <EstimateNote estimate={data.estimate} plans={data.plans} />
      <p className="text-xs text-muted-foreground">
        A Task has only what a session used while it held that Task alone, or in a Dispatched run on it.
        Sub-agents are included here, and not in the totals above.
        {data.more_tasks > 0 && ` ${data.more_tasks} smaller Tasks are in the total.`}
        {data.unplaced > 0 && ` ${compact(data.unplaced)} more tokens belong to sessions without a workspace.`}
        {data.counted_at !== null && <> Counted <Timestamp seconds={data.counted_at} now={now} />.</>}
      </p>
    </section>
  );
}
