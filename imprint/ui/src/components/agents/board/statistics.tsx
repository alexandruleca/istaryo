"use client";

import { useState } from "react";
import { ChartColumnIncreasing } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { SearchSelect } from "@/components/ui/search-select";
import type { TaskStats } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";

const STAGES = [
  ["new", "New"], ["started", "Started"], ["review", "In review"], ["landed", "Landed"],
] as const;

/** Mount the report only when opened, including on a Board with only archived Tasks. */
export function TaskStatistics({ project }: { project?: string }) {
  return (
    <Dialog>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        <ChartColumnIncreasing aria-hidden /> Statistics
      </DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] grid-cols-1 gap-3 overflow-y-auto [&>button]:min-h-11 [&>button]:min-w-11">
        <DialogTitle className="flex min-h-8 items-center pr-10 font-semibold">Task statistics</DialogTitle>
        <Report initialProject={project} />
      </DialogContent>
    </Dialog>
  );
}

function Report({ initialProject = "" }: { initialProject?: string }) {
  const api = useApi();
  const [project, setProject] = useState(initialProject);
  const [days, setDays] = useState(7);
  const { data, error, refresh } = useCached(`tasks-stats:${project}`, () => api.getTaskStats(project || undefined),
    { persist: false, revalidateOnDataChange: true });
  const projects = data?.projects ?? [];
  return (
    <>
      <SearchSelect aria-label="Project" searchPlaceholder="Find a project" className="min-h-11 w-full"
        pinned={[{ value: "", label: "All projects" }]} value={project} onValueChange={setProject}
        items={(project && !projects.includes(project) ? [project, ...projects] : projects).map(name => ({ value: name, label: name }))} />
      {error && <div role="alert" className="text-sm text-destructive">
        {error.message} <Button variant="outline" className="min-h-11" onClick={() => void refresh()}>Retry</Button>
      </div>}
      {!data && !error && <p role="status">Loading statistics…</p>}
      {data && <>
        <div role="group" aria-label="Period" className="grid grid-cols-3 rounded-xl bg-muted p-1">
          {data.periods.map(period => (
            <Button key={period.days} variant="ghost" aria-pressed={days === period.days} onClick={() => setDays(period.days)}
              className="h-11 px-1 text-[13px] text-muted-foreground aria-pressed:bg-card aria-pressed:font-semibold aria-pressed:text-foreground">
              {period.days === 1 ? "24 hours" : `${period.days} days`}
            </Button>
          ))}
        </div>
        <Tiles report={data} days={days} />
      </>}
    </>
  );
}

function Tiles({ report, days }: { report: TaskStats; days: number }) {
  const period = report.periods.find(p => p.days === days)!;
  const span = Math.max(7, days);
  const tiles = STAGES.map(([key, label]) => ({ label, total: period[key], bars: report.daily[key].slice(-span) }));
  const peak = Math.max(1, ...tiles.flatMap(tile => tile.bars));
  return (
    <>
      <div className="grid grid-cols-2 gap-3 tabular-nums" aria-live="polite">
        {tiles.map(({ label, total, bars }) => (
          <div key={label} className="rounded-xl border p-3">
            <span className="text-xs text-muted-foreground">{label}</span>
            <strong className="block text-[26px] leading-tight font-semibold">{total.toLocaleString()}</strong>
            <div className="mt-2 flex h-11 items-end gap-0.5" role="img"
              aria-label={`${label} per day, oldest first: ${bars.join(", ")}`}>
              {bars.map((count, i) => (
                <span key={i} title={`${i === span - 1 ? "Last 24 hours" : `${span - i - 1}d ago`}: ${count}`}
                  className="min-h-px flex-1 rounded-[1px] bg-foreground" style={{ height: `${100 * count / peak}%` }} />
              ))}
            </div>
          </div>
        ))}
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">
        Each Task counts once per stage. Landed includes work merged by hand. Once the merge is confirmed on the base,
        it counts on the day the Task reached Done.{" "}
        {period.unknown.toLocaleString()} Done {period.unknown === 1 ? "Task" : "Tasks"} could not be checked.{" "}
        Bars are days. 24 hours shows the last 7.
      </p>
    </>
  );
}
