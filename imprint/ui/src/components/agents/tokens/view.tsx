"use client";

import { useId } from "react";
import { ChartColumnStacked, Clock, RotateCw } from "lucide-react";
import { Alert, AlertAction, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Timestamp, useNow } from "@/components/timestamp";
import type { TokenCounts, TokenDevice, TokensReport } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";
import { ClientKey, DailyChart, RateSparkline } from "./charts";
import {
  cachedShare, clientWeeks, compact, dailyStacks, deviceWeek, exact, hasUse, lateSince, modelWeeks, percent, rate,
  rateSeries, readReport, STACK, total,
} from "./data";

/** The cache key the tab and Home's card share, so either opens on the other's last answer. */
export const TOKENS_KEY = "agents-tokens";
/** Models the tab lists before "and N more". */
const MODELS_SHOWN = 8;

/** Token use on every device (T-xdpj8), read again every `every` ms while shown; null until the first answer. */
export function useTokens(every = 15_000) {
  const api = useApi();
  const cached = useCached(TOKENS_KEY, () => api.getTokens(), { refreshInterval: every, revalidateOnJobs: false });
  return { ...cached, report: cached.data === undefined ? null : readReport(cached.data) };
}

const TILE = "flex min-w-0 flex-col gap-2 rounded-xl bg-card px-4 py-3.5 ring-1 ring-foreground/10";

/** A count in a few characters, its exact value on hover. */
function Count({ value, className }: { value: number; className?: string }) {
  return <span title={exact(value)} className={className}>{compact(value)}</span>;
}

function UseTile({ title, counts }: { title: string; counts: TokenCounts }) {
  const id = useId();
  const share = cachedShare(counts);
  return (
    <section aria-labelledby={id} className={TILE} data-tile={title}>
      <h2 id={id} className="text-sm text-muted-foreground">{title}</h2>
      <p className="text-3xl font-semibold tracking-tight"><Count value={total(counts)} /> <span className="text-sm font-normal text-muted-foreground">tokens</span></p>
      <dl className="grid grid-cols-3 gap-2 text-xs">
        {([["New", counts.new_input], ["Cached", counts.cached_input], ["Output", counts.output]] as const).map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="font-medium tabular-nums"><Count value={value} /></dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-muted-foreground">
        {share === null ? "No input yet" : <><span className="font-medium text-foreground tabular-nums">{percent(share)}</span> of input read from the cache</>}
      </p>
    </section>
  );
}

function RateTile({ report }: { report: TokensReport }) {
  const id = useId();
  const { output_per_s: perSecond, agents } = report.totals.rate;
  return (
    <section aria-labelledby={id} className={TILE} data-tile="Live rate">
      <h2 id={id} className="text-sm text-muted-foreground">Live rate</h2>
      <p className="text-3xl font-semibold tracking-tight">{rate(perSecond)} <span className="text-sm font-normal text-muted-foreground">output tokens/s</span></p>
      <p className="text-xs text-muted-foreground">
        {agents > 0
          ? <>Summed over {agents === 1 ? "1 working agent" : `${agents.toLocaleString()} working agents`}
            {" · "}<span className="font-medium text-foreground tabular-nums">{rate(perSecond / agents)}</span> per agent</>
          : "No agent is working right now"}
      </p>
      <RateSparkline points={rateSeries(report)} className="mt-auto" />
    </section>
  );
}

/** Where a device's numbers stand: this device, offline or late since its last report, or not sent by its release. */
function DeviceState({ device, now, nowDate }: { device: TokenDevice; now: number; nowDate: Date }) {
  const late = lateSince(device, now);
  if (device.here) return <Badge variant="secondary" className="text-[10px]">This device</Badge>;
  if (!device.online) {
    return <span className="text-muted-foreground" data-state="offline">
      Offline{device.report_at !== null && <> · last report <Timestamp seconds={device.report_at} now={nowDate} /></>}
    </span>;
  }
  if (late) {
    return <span className="inline-flex items-center gap-1 text-muted-foreground" data-state="late">
      <Clock className="size-3" aria-hidden />Last report <Timestamp seconds={late} now={nowDate} />
    </span>;
  }
  if (device.unreported) {
    return <span className="text-muted-foreground" data-state="unreported"
      title="Its release sends no token numbers, or it shares no workspace with this device">No token numbers yet</span>;
  }
  if (device.report_at === null) return <span className="text-muted-foreground">Waiting for its first report</span>;
  return null;
}

const CELL = "px-3 py-2 text-right whitespace-nowrap tabular-nums";
/** Columns a narrow column leaves out; the total and output stay. */
const WIDE = "hidden @lg/tokens:table-cell";

function DevicesTable({ report, nowDate }: { report: TokensReport; nowDate: Date }) {
  const id = useId();
  const rows = report.devices.map((device) => ({ device, week: deviceWeek(report, device) }))
    .sort((a, b) => Number(b.device.here) - Number(a.device.here) || total(b.week) - total(a.week));
  return (
    <section aria-labelledby={id} className="space-y-2">
      <h2 id={id} className="text-sm font-semibold">By device <span className="font-normal text-muted-foreground">· last 7 days</span></h2>
      <div className="overflow-x-auto rounded-xl bg-card ring-1 ring-foreground/10">
        <table className="w-full text-sm">
          <caption className="sr-only">Token use by device, last 7 days</caption>
          <thead>
            <tr className="border-b border-border text-xs text-muted-foreground">
              <th scope="col" className="px-3 py-2 text-left font-medium">Device</th>
              <th scope="col" className={cn(CELL, "font-medium")}>Total</th>
              <th scope="col" className={cn(CELL, WIDE, "font-medium")}>New</th>
              <th scope="col" className={cn(CELL, WIDE, "font-medium")}>Cached</th>
              <th scope="col" className={cn(CELL, "font-medium")}>Output</th>
              <th scope="col" className={cn(CELL, "font-medium")}>Now<span className="sr-only">, output tokens per second</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ device, week }) => {
              const missing = !device.online || device.unreported;
              return (
                <tr key={device.fingerprint ?? "here"} data-device={device.name} className="border-b border-border/60 last:border-0">
                  <th scope="row" className="px-3 py-2 text-left font-normal">
                    <span className="block font-medium">{device.name}</span>
                    <span className="block text-xs"><DeviceState device={device} now={report.now} nowDate={nowDate} /></span>
                  </th>
                  {missing && total(week) === 0 ? (
                    <td colSpan={5} className="px-3 py-2 text-right text-xs text-muted-foreground">—</td>
                  ) : (
                    <>
                      <td className={cn(CELL, "font-medium")}><Count value={total(week)} /></td>
                      <td className={cn(CELL, WIDE)}><Count value={week.new_input} /></td>
                      <td className={cn(CELL, WIDE)}><Count value={week.cached_input} /></td>
                      <td className={CELL}><Count value={week.output} /></td>
                      <td className={CELL}>
                        {device.online ? <span title={device.rate.agents ? `${device.rate.agents} working` : "No agent working"}>{rate(device.rate.output_per_s)}/s</span> : "—"}
                      </td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ClientsTable({ report }: { report: TokensReport }) {
  const id = useId();
  const rows = clientWeeks(report);
  return (
    <section aria-labelledby={id} className="min-w-0 space-y-2">
      <h2 id={id} className="text-sm font-semibold">By client <span className="font-normal text-muted-foreground">· last 7 days</span></h2>
      {rows.length === 0 ? <p className="text-xs text-muted-foreground">No client used tokens in the last 7 days.</p> : (
        <div className="overflow-x-auto rounded-xl bg-card ring-1 ring-foreground/10">
          <table className="w-full text-sm">
            <caption className="sr-only">Token use by client, last 7 days</caption>
            <thead>
              <tr className="border-b border-border text-xs text-muted-foreground">
                <th scope="col" className="px-3 py-2 text-left font-medium">Client</th>
                <th scope="col" className={cn(CELL, "font-medium")}>Total</th>
                <th scope="col" className={cn(CELL, WIDE, "font-medium")}>New</th>
                <th scope="col" className={cn(CELL, WIDE, "font-medium")}>Cached</th>
                <th scope="col" className={cn(CELL, "font-medium")}>Output</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const share = cachedShare(row.counts);
                return (
                  <tr key={row.client} data-client={row.client} className="border-b border-border/60 last:border-0">
                    <th scope="row" className="px-3 py-2 text-left font-normal">
                      <span className="flex items-center gap-2 font-medium"><ClientKey client={row.chart} />{row.name}</span>
                    </th>
                    <td className={cn(CELL, "font-medium")}><Count value={total(row.counts)} /></td>
                    <td className={cn(CELL, WIDE)}><Count value={row.counts.new_input} /></td>
                    <td className={cn(CELL, WIDE)}>
                      <Count value={row.counts.cached_input} />
                      {share !== null && <span className="ml-1 text-xs text-muted-foreground">{percent(share)}</span>}
                    </td>
                    <td className={CELL}><Count value={row.counts.output} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ModelsList({ report }: { report: TokensReport }) {
  const id = useId();
  const rows = modelWeeks(report);
  const top = rows.slice(0, MODELS_SHOWN);
  const most = top[0] ? total(top[0].counts) : 1;
  return (
    <section aria-labelledby={id} className="min-w-0 space-y-2">
      <h2 id={id} className="text-sm font-semibold">Top models <span className="font-normal text-muted-foreground">· last 7 days</span></h2>
      {top.length === 0 ? <p className="text-xs text-muted-foreground">No model used tokens in the last 7 days.</p> : (
        <div className="rounded-xl bg-card px-3 py-2 ring-1 ring-foreground/10">
          <table className="w-full text-sm">
            <caption className="sr-only">Top models by tokens, last 7 days</caption>
            <thead className="sr-only"><tr><th scope="col">Model</th><th scope="col">Total</th><th scope="col">Output</th></tr></thead>
            <tbody>
              {top.map((row) => (
                <tr key={row.model} data-model={row.model}>
                  <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                    <span className="block truncate font-medium" title={row.model}>{row.model}</span>
                    <span aria-hidden className="mt-1 block h-1.5 rounded-full bg-foreground/10">
                      <span className="block h-full rounded-full bg-foreground/60" style={{ width: `${Math.max(1, (total(row.counts) / most) * 100)}%` }} />
                    </span>
                  </th>
                  <td className="py-1.5 text-right font-medium tabular-nums"><Count value={total(row.counts)} /></td>
                  <td className="py-1.5 pl-3 text-right text-xs whitespace-nowrap text-muted-foreground tabular-nums">
                    <Count value={row.counts.output} /> out
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length > top.length && <p className="pt-1 text-xs text-muted-foreground">and {rows.length - top.length} more</p>}
        </div>
      )}
    </section>
  );
}

/**
 * The Agents page's Tokens tab, and Ranyar's Tokens page inside its phone
 * source: today, the last 7 days and the live output rate, 30 days by client,
 * and the last 7 days by device, client and model, read again every 15 s.
 * `className` holds the page's side padding.
 */
export function TokensView({ className = "px-4 sm:px-8" }: { className?: string }) {
  const { report, error, refresh } = useTokens();
  const nowDate = useNow(15_000);
  const chartId = useId();
  const retry = <Button variant="outline" size="sm" onClick={() => void refresh()}><RotateCw aria-hidden /> Retry</Button>;

  if (!report) {
    return (
      <div className={cn("space-y-4 pb-10", className)} aria-busy={!error}>
        {error ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load token use</AlertTitle>
            <AlertDescription>{error.message}. The dashboard keeps trying every 15 seconds.</AlertDescription>
            <AlertAction>{retry}</AlertAction>
          </Alert>
        ) : (
          <>
            <div className="grid gap-4 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-36 rounded-xl" />)}</div>
            <Skeleton className="h-64 w-full rounded-xl" />
          </>
        )}
      </div>
    );
  }

  const stale = error && <Alert variant="destructive">
    <AlertDescription>Could not refresh: {error.message}. Showing what was loaded last.</AlertDescription>
    <AlertAction>{retry}</AlertAction>
  </Alert>;

  if (!hasUse(report)) {
    return (
      <div className={cn("space-y-4 pb-10", className)}>
        {stale}
        <Empty className="border border-border bg-card">
          <EmptyHeader>
            <EmptyMedia variant="icon"><ChartColumnStacked aria-hidden /></EmptyMedia>
            <EmptyTitle>No token use yet</EmptyTitle>
            <EmptyDescription>
              Tokens show here once an agent has worked on this device or a linked one: today, the last 7 and 30 days, and the output per second while agents work.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
        {report.devices.length > 0 && <DevicesTable report={report} nowDate={nowDate} />}
      </div>
    );
  }

  const days = dailyStacks(report);
  const clients = STACK.filter((client) => days.some((d) => d.parts.some((p) => p.client === client)));
  return (
    <div className={cn("@container/tokens space-y-6 pb-10", className)}>
      {stale}
      <div className="grid gap-4 @xl/tokens:grid-cols-3">
        <UseTile title="Today" counts={report.totals.today} />
        <UseTile title="Last 7 days" counts={report.totals.week} />
        <RateTile report={report} />
      </div>
      <section aria-labelledby={chartId} className="space-y-3 rounded-xl bg-card px-4 py-4 ring-1 ring-foreground/10">
        <h2 id={chartId} className="text-sm font-semibold">Tokens per day <span className="font-normal text-muted-foreground">· last {days.length} days, by client</span></h2>
        <DailyChart days={days} clients={clients} labelledBy={chartId} />
      </section>
      <DevicesTable report={report} nowDate={nowDate} />
      <div className="grid gap-6 @3xl/tokens:grid-cols-2">
        <ClientsTable report={report} />
        <ModelsList report={report} />
      </div>
    </div>
  );
}

