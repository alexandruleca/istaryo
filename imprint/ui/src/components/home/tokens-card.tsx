"use client";

import Link from "next/link";
import { useId } from "react";
import { ArrowUpRight } from "lucide-react";
import { WeekColumns } from "@/components/agents/tokens/charts";
import { compact, dailyStacks, exact, hasUse, rate, total } from "@/components/agents/tokens/data";
import { useTokens } from "@/components/agents/tokens/view";

/**
 * Home's Tokens card (T-c4ew3): today's tokens on every device, the live
 * output rate and the last 7 days, opening the Agents page's Tokens tab.
 * Nothing shows until some use was counted, or when the server has no
 * token figures (an older release).
 */
export function TokensCard() {
  const { report } = useTokens(30_000);
  const id = useId();
  if (!report || !hasUse(report)) return null;
  const { today, rate: live } = report.totals;
  return (
    <section aria-labelledby={id} data-tour="home-tokens"
      className="group/tile relative flex flex-wrap items-end gap-x-8 gap-y-3 rounded-xl bg-card px-5 py-4 ring-1 ring-foreground/10 transition-[box-shadow,transform] hover:shadow-sm hover:ring-foreground/20 has-[a:focus-visible]:ring-2 has-[a:focus-visible]:ring-ring motion-safe:hover:-translate-y-px">
      <div className="min-w-0 space-y-1">
        <h2 id={id} className="text-sm text-muted-foreground">
          {/* The whole card opens the tab; the link's name is the heading. */}
          <Link href="/agents/#tokens" title={`${exact(total(today))} today`}
            className="outline-none after:absolute after:inset-0 after:rounded-xl">Tokens</Link>
        </h2>
        <p className="text-2xl font-semibold tracking-tight">
          {compact(total(today))} <span className="text-sm font-normal text-muted-foreground">today</span>
        </p>
      </div>
      <div className="min-w-0 space-y-1">
        <p className="text-sm text-muted-foreground">Live</p>
        <p className="text-2xl font-semibold tracking-tight">
          {rate(live.output_per_s)} <span className="text-sm font-normal text-muted-foreground">tokens/s{live.agents > 0 ? `, ${live.agents} working` : ""}</span>
        </p>
      </div>
      <div className="ml-auto w-40 min-w-0 space-y-1">
        <WeekColumns days={dailyStacks(report).slice(-7)} />
        <p className="text-right text-[11px] text-muted-foreground">Last 7 days</p>
      </div>
      <ArrowUpRight className="absolute top-3 right-3 size-3.5 text-muted-foreground opacity-0 transition-opacity group-hover/tile:opacity-100 group-has-[a:focus-visible]/tile:opacity-100" aria-hidden />
    </section>
  );
}
