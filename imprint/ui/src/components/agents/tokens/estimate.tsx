"use client";

// What tokens would cost at the providers' API prices (ADR 0662): how much of them has a price first, then the
// estimate, and always that it is no bill.
import type { UsageEstimate, UsagePlan } from "@/lib/api";
import { clientName } from "@/components/agents/format";
import { compact } from "./data";

const WHY: Record<UsageEstimate["unpriced"][number]["why"], string> = {
  model: "no confirmed price", tier: "not served the standard way", size: "several requests in one record",
  cache_write: "cache writes of an unknown kind", thinking: "thinking its client counts apart",
};

export function dollars(usd: number): string {
  if (usd > 0 && usd < 0.01) return "under $0.01";
  return usd.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: usd < 1000 ? 2 : 0 });
}

/** The share that has a price; whole only when nothing is missing. */
export const coverage = (e: UsageEstimate) => `${Math.floor((e.coverage ?? 0) * 100)}%`;
const whole = (e: UsageEstimate) => e.unpriced.length === 0;

/** An amount for a table's cell: "from" when a part of the tokens has no price, a dash when none has. */
export function Amount({ estimate }: { estimate: UsageEstimate | null | undefined }) {
  if (!estimate || estimate.usd === null) return <span className="text-muted-foreground" title="No price for these tokens">—</span>;
  return <span title={`Estimated at API prices, for ${coverage(estimate)} of the tokens`}>{whole(estimate) ? "" : "from "}{dollars(estimate.usd)}</span>;
}

/** The estimate in words under a report: coverage, amount, what has no price, and what it is not. */
export function EstimateNote({ estimate, plans }: { estimate: UsageEstimate | null | undefined; plans: UsagePlan[] | undefined }) {
  if (!estimate || estimate.coverage === null) return null;
  const listed = estimate.unpriced.slice(0, 4);
  return (
    <div className="grid gap-0.5 text-xs text-muted-foreground" data-testid="estimate">
      <p>
        {whole(estimate) ? "All of these tokens have a price" : `${coverage(estimate)} of these tokens have a price`}
        {estimate.usd !== null && <>: about <span className="font-medium text-foreground tabular-nums">{dollars(estimate.usd)}</span> at API prices</>}.
      </p>
      {listed.length > 0 && <p>
        Without a price: {listed.map((item) => `${compact(item.tokens)} of ${item.model ?? "an unnamed model"} (${WHY[item.why] ?? "no price"})`).join(", ")}
        {estimate.unpriced.length > listed.length && ` and ${estimate.unpriced.length - listed.length} more`}.
      </p>}
      <p>
        An estimate from the providers&apos; prices as of {new Date(`${estimate.checked}T12:00:00`).toLocaleDateString(undefined, { dateStyle: "medium" })}, not a bill.
        {plans?.length ? <> {plans.map((p) => `${clientName(p.client)} uses the ${p.plan} subscription`).join(" and ")}, which is not paid by the token.</>
          : " A subscription is not paid by the token."}
      </p>
    </div>
  );
}
