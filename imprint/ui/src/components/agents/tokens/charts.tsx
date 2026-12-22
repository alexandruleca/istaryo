"use client";

// The Tokens view's charts (T-c4ew3), drawn as plain HTML and SVG. Each client
// keeps one hue on every chart, in light and dark: the dataviz palette's
// orange, blue, aqua, yellow and violet, stacked from the baseline in that
// order, which keeps each pair of neighbours, and the pairs one apart where a
// client is missing, distinct for colour-blind readers (checked with the
// palette validator against the card's surface in both themes). Other clients
// share a gray. Every chart has its numbers as a table too.
import { useId, useState, type KeyboardEvent, type PointerEvent } from "react";
import { clockTime } from "@/components/timestamp";
import { cn } from "@/lib/utils";
import { compact, exact, longDate, rate, shortDate, type ChartClient, type DayStack, type RatePoint } from "./data";
import { clientName } from "@/components/agents/format";

/** Each chart client's fill, in light and dark. */
export const CLIENT_FILL: Record<ChartClient, string> = {
  "claude-code": "bg-[#f47230] dark:bg-[#e76624]",
  codex: "bg-[#257de0] dark:bg-[#338ced]",
  cursor: "bg-[#00b894] dark:bg-[#00a888]",
  grok: "bg-[#f2a600] dark:bg-[#d28e05]",
  opencode: "bg-[#6a4ce2] dark:bg-[#9887ef]",
  other: "bg-[#737373] dark:bg-[#6b6b6b]",
};

export const chartName = (client: ChartClient) => (client === "other" ? "Other" : clientName(client));

/** A client's mark beside its name: a square as on the bars, or a short line as in a tooltip. */
export function ClientKey({ client, line = false, className }: { client: ChartClient; line?: boolean; className?: string }) {
  return <span aria-hidden className={cn("inline-block shrink-0", line ? "h-0.5 w-3 rounded-full" : "size-2.5 rounded-[3px]",
    CLIENT_FILL[client], className)} />;
}

/** The axis's top: the largest day rounded up to a round number whose half is round too. */
function niceMax(value: number) {
  if (value <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  return ([1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10].find((step) => step * power >= value) ?? 10) * power;
}

/** Where a label at `index` of `count` sits under a column: the ends keep inside the plot. */
function along(index: number, count: number) {
  const left = `${((index + 0.5) / count) * 100}%`;
  if (index === 0) return { left: 0 };
  if (index === count - 1) return { right: 0 };
  return { left, transform: "translateX(-50%)" };
}

/**
 * Tokens per day for the answer's dates, a column a day stacked by client.
 * Hover, a tap or the arrow keys on the focused plot show a day's figures;
 * "Show the numbers" opens them all as a table.
 */
export function DailyChart({ days, clients, labelledBy }: { days: DayStack[]; clients: ChartClient[]; labelledBy: string }) {
  const [active, setActive] = useState<number | null>(null);
  const tableId = useId();
  const max = niceMax(Math.max(0, ...days.map((d) => d.total)));
  const last = days.length - 1;
  const shown = active ?? last;
  const day = days[shown];
  if (!day) return null;
  const labels = [...new Set([0, Math.round(last / 4), Math.round(last / 2), Math.round((3 * last) / 4), last])];
  const move = (e: KeyboardEvent) => {
    const next = { ArrowLeft: shown - 1, ArrowRight: shown + 1, Home: 0, End: last }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    setActive(Math.min(last, Math.max(0, next)));
  };
  // A finger lifted leaves the plot too: a tapped day stays until the plot loses the focus.
  const leave = (e: PointerEvent) => { if (e.pointerType === "mouse") setActive(null); };
  const at = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setActive(Math.min(last, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * days.length))));
  };
  // The day's figures sit at the plot's top, beside its column on the side with more room.
  const side = shown < days.length / 2 ? { left: `calc(${((shown + 1) / days.length) * 100}% + 4px)` }
    : { right: `calc(${((days.length - shown) / days.length) * 100}% + 4px)` };
  return (
    <figure className="space-y-3" aria-labelledby={labelledBy}>
      {clients.length > 1 && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Clients">
          {clients.map((client) => <li key={client} className="flex items-center gap-1.5"><ClientKey client={client} />{chartName(client)}</li>)}
        </ul>
      )}
      <div className="flex gap-2">
        {/* The axis: its top, its middle and the baseline, compact. */}
        <div className="relative h-44 w-10 shrink-0 text-right text-[11px] text-muted-foreground tabular-nums" aria-hidden>
          {[max, max / 2, 0].map((tick, i) => (
            <span key={i} className="absolute right-0 -translate-y-1/2 leading-none" style={{ top: `${i * 50}%` }}>{compact(tick)}</span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1">
          {/* The plot answers the pointer and the arrow keys; the table below has every value. */}
          <div tabIndex={0} role="group" aria-describedby={tableId}
            aria-label={`Tokens per day, ${days.length} days by client. The arrow keys read each day.`}
            onKeyDown={move} onPointerMove={at} onPointerDown={at} onPointerLeave={leave}
            onFocus={() => setActive((a) => a ?? last)} onBlur={() => setActive(null)}
            className="relative flex h-44 touch-pan-y items-end gap-0.5 rounded-sm border-b border-[#c2c2c2] outline-none focus-visible:ring-3 focus-visible:ring-ring/50 dark:border-[#474747]">
            {[0, 50].map((top) => (
              <span key={top} aria-hidden className="pointer-events-none absolute inset-x-0 h-px bg-[#e7e7e7] dark:bg-[#303030]" style={{ top: `${top}%` }} />
            ))}
            {days.map((d, i) => (
              <div key={d.date} className="relative flex h-full flex-1 items-end justify-center" data-day={d.date}>
                <div aria-hidden
                  className={cn("flex w-full max-w-6 flex-col-reverse gap-[2px] overflow-hidden rounded-t-[4px] transition-opacity motion-safe:duration-150",
                    active !== null && i !== active && "opacity-60")}
                  style={{ height: d.total ? `max(2px, ${(d.total / max) * 100}%)` : 0 }}>
                  {d.parts.map((p) => <div key={p.client} data-client={p.client} className={cn("min-h-px", CLIENT_FILL[p.client])}
                    style={{ flexGrow: p.value, flexBasis: 0 }} />)}
                </div>
              </div>
            ))}
          </div>
          {active !== null && (
            <div role="status" data-testid="tokens-day-tooltip"
              className="pointer-events-none absolute top-0 z-10 min-w-40 rounded-lg bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md ring-1 ring-foreground/10"
              style={side}>
              <p className="text-muted-foreground">{longDate(day.date)}{shown === last ? " (today)" : ""}</p>
              <p className="text-sm font-semibold tabular-nums" title={exact(day.total)}>{compact(day.total)} <span className="font-normal text-muted-foreground">tokens</span></p>
              {day.parts.length > 0 && (
                <ul className="mt-1 space-y-0.5">
                  {[...day.parts].reverse().map((p) => (
                    <li key={p.client} className="flex items-center gap-2">
                      <ClientKey client={p.client} line />
                      <span className="font-medium tabular-nums">{compact(p.value)}</span>
                      <span className="text-muted-foreground">{chartName(p.client)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <div className="relative mt-1 h-4 text-[11px] text-muted-foreground" aria-hidden>
            {labels.map((i) => (
              <span key={i} className="absolute whitespace-nowrap" style={along(i, days.length)}>
                {i === last ? "Today" : shortDate(days[i].date)}
              </span>
            ))}
          </div>
        </div>
      </div>
      <details className="group text-xs">
        <summary className="w-fit cursor-pointer rounded text-muted-foreground underline-offset-2 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring/50">
          Show the numbers
        </summary>
        <div className="mt-2 max-h-80 overflow-auto rounded-lg ring-1 ring-foreground/10">
          <table id={tableId} className="w-full text-left tabular-nums">
            <caption className="sr-only">Tokens per day by client</caption>
            <thead className="sticky top-0 bg-card">
              <tr className="border-b border-border text-muted-foreground">
                <th scope="col" className="px-3 py-1.5 font-medium">Day</th>
                <th scope="col" className="px-3 py-1.5 text-right font-medium">Total</th>
                {clients.map((client) => <th key={client} scope="col" className="px-3 py-1.5 text-right font-medium">{chartName(client)}</th>)}
              </tr>
            </thead>
            <tbody>
              {[...days].reverse().map((d) => (
                <tr key={d.date} className="border-b border-border/60 last:border-0">
                  <th scope="row" className="px-3 py-1 font-normal whitespace-nowrap">{d.date === days[last].date ? "Today" : shortDate(d.date)}</th>
                  <td className="px-3 py-1 text-right font-medium">{d.total.toLocaleString()}</td>
                  {clients.map((client) => <td key={client} className="px-3 py-1 text-right">
                    {(d.parts.find((p) => p.client === client)?.value ?? 0).toLocaleString()}
                  </td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

/**
 * Output tokens per second over the last 15 minutes: one line, a wash under
 * it and a dot at now. The pointer reads any minute; a screen reader gets the
 * table.
 */
export function RateSparkline({ points, className }: { points: RatePoint[]; className?: string }) {
  const [active, setActive] = useState<number | null>(null);
  if (points.length < 2) return null;
  const max = Math.max(...points.map((p) => p.value)) || 1;
  const n = points.length - 1;
  const x = (i: number) => (i / n) * 100;
  const y = (v: number) => 30 - (v / max) * 28;
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join(" ");
  const shown = active ?? n;
  const point = points[shown];
  const at = (e: PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    setActive(Math.round(Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)) * n));
  };
  return (
    <div className={cn("space-y-1", className)}>
      <div className="relative h-10 touch-pan-y text-foreground" onPointerMove={at} onPointerDown={at}
        onPointerLeave={(e) => { if (e.pointerType === "mouse") setActive(null); }} aria-hidden>
        <svg viewBox="0 0 100 32" preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
          <path d={`${line} L100,32 L0,32 Z`} fill="currentColor" opacity={0.1} />
          <path d={line} fill="none" stroke="currentColor" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </svg>
        {active !== null && <span className="absolute inset-y-0 w-px bg-foreground/30" style={{ left: `${x(shown)}%` }} />}
        {/* The dot is drawn in HTML so the stretched plot keeps it round; its ring is the card's surface. */}
        <span className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-foreground ring-2 ring-card"
          style={{ left: `${x(shown)}%`, top: `${(y(point.value) / 32) * 100}%` }} />
      </div>
      <p className="flex justify-between gap-2 text-[11px] text-muted-foreground tabular-nums">
        <span>{active === null ? "15 min ago" : clockTime(point.at)}</span>
        <span>{active === null ? "now" : `${rate(point.value)} tokens/s`}</span>
      </p>
      <table className="sr-only">
        <caption>Output tokens per second, a minute at a time</caption>
        <thead><tr><th scope="col">Minute</th><th scope="col">Tokens per second</th></tr></thead>
        <tbody>{points.map((p) => <tr key={p.at}><th scope="row">{clockTime(p.at)}</th><td>{rate(p.value)}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

/** Home's last 7 days: one column a day, today's in full ink. */
export function WeekColumns({ days }: { days: DayStack[] }) {
  if (!days.length) return null;
  const max = Math.max(1, ...days.map((d) => d.total));
  const last = days.length - 1;
  return (
    <div className="w-full">
      <div className="flex h-12 items-end gap-0.5 border-b border-border" aria-hidden>
        {days.map((d, i) => (
          <div key={d.date} className="flex h-full flex-1 items-end justify-center">
            <div className={cn("w-full max-w-6 rounded-t-[4px]", i === last ? "bg-foreground" : "bg-foreground/25")}
              style={{ height: d.total ? `max(2px, ${(d.total / max) * 100}%)` : 0 }} />
          </div>
        ))}
      </div>
      <table className="sr-only">
        <caption>Tokens per day, the last 7 days</caption>
        <thead><tr><th scope="col">Day</th><th scope="col">Tokens</th></tr></thead>
        <tbody>{days.map((d, i) => <tr key={d.date}><th scope="row">{i === last ? "Today" : shortDate(d.date)}</th><td>{d.total.toLocaleString()}</td></tr>)}</tbody>
      </table>
    </div>
  );
}
