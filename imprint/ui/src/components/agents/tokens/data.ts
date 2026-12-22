// Token use (T-c4ew3): the numbers the Agents page's Tokens tab, Home's card
// and Ranyar's Tokens page show, worked out from one /api/agents/tokens answer
// (T-xdpj8), or on Ranyar from its paired devices' live reports.
import type { TokenCounts, TokenDevice, TokenRate, TokensReport, TokenUse } from "@/lib/api";
import { clientName } from "@/components/agents/format";

export const ZERO: TokenCounts = { new_input: 0, cached_input: 0, output: 0 };
/** A device's report is late once it is older than this. */
export const LATE_S = 60;
/** The rate's window: one point a minute. */
export const RATE_MINUTES = 15;

const number = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : 0);

export function counts(value: unknown): TokenCounts {
  const c = (value ?? {}) as Partial<TokenCounts>;
  return { new_input: number(c.new_input), cached_input: number(c.cached_input), output: number(c.output) };
}
export const add = (a: TokenCounts, b: TokenCounts): TokenCounts => ({
  new_input: a.new_input + b.new_input, cached_input: a.cached_input + b.cached_input, output: a.output + b.output,
});
export const total = (c: TokenCounts) => c.new_input + c.cached_input + c.output;
/** The share of input read from the cache, or null without input. */
export function cachedShare(c: TokenCounts): number | null {
  const input = c.new_input + c.cached_input;
  return input > 0 ? c.cached_input / input : null;
}

// ── Clients ─────────────────────────────────────────────────────

/** Names one client gives itself in different places. */
const ALIASES: Record<string, string> = { "cursor-vscode": "cursor", "codex-mcp-client": "codex", "claude-ai": "claude-desktop" };
/** The client a count belongs to: a hosted session's tokens are its client's. */
export function tokenClient(client: string): string {
  const base = client.replace(/-hosted$/, "");
  return ALIASES[base] ?? base;
}

/** The clients the charts give a hue of their own, in the order they stack from the baseline (charts.tsx
 * holds the hues). Any other client is folded into Other. */
export const CHART_CLIENTS = ["claude-code", "codex", "cursor", "grok", "opencode"] as const;
export const OTHER = "other";
export type ChartClient = (typeof CHART_CLIENTS)[number] | typeof OTHER;
export const chartClient = (client: string): ChartClient =>
  (CHART_CLIENTS as readonly string[]).includes(client) ? client as ChartClient : OTHER;
export const STACK: readonly ChartClient[] = [...CHART_CLIENTS, OTHER];

// ── Reading an answer ───────────────────────────────────────────

function use(value: unknown): TokenUse {
  const u = (value ?? {}) as Partial<TokenUse>;
  const days: TokenUse["days"] = {};
  for (const [date, clients] of Object.entries(u.days ?? {})) {
    if (!clients || typeof clients !== "object") continue;
    days[date] = Object.fromEntries(Object.entries(clients).map(([client, c]) => [client, counts(c)]));
  }
  const models = Object.fromEntries(Object.entries(u.models ?? {}).map(([model, c]) => [model, counts(c)]));
  const r = (u.rate ?? {}) as Partial<TokenRate>;
  const series = (Array.isArray(r.series) ? r.series : [])
    .filter((p): p is [number, number] => Array.isArray(p) && typeof p[0] === "number" && typeof p[1] === "number");
  return { days, models, rate: { output_per_s: number(r.output_per_s), agents: number(r.agents), series } };
}

/** Sum of `devices`' use on `dates`. */
function usedOn(devices: TokenDevice[], dates: string[]): TokenCounts {
  let sum = ZERO;
  for (const device of devices) {
    for (const date of dates) for (const c of Object.values(device.days[date] ?? {})) sum = add(sum, c);
  }
  return sum;
}

function totalsOf(devices: TokenDevice[], dates: string[]): TokensReport["totals"] {
  return {
    today: usedOn(devices, dates.slice(-1)),
    week: usedOn(devices, dates.slice(-7)),
    rate: devices.reduce((r, d) => ({ output_per_s: r.output_per_s + d.rate.output_per_s, agents: r.agents + d.rate.agents }),
      { output_per_s: 0, agents: 0 }),
  };
}

/** An answer in full: what a partial one (an older or mocked API) leaves out is empty. */
export function readReport(value: unknown): TokensReport {
  const r = (value ?? {}) as Partial<TokensReport>;
  const days = Array.isArray(r.days) ? r.days.filter((d): d is string => typeof d === "string") : [];
  const devices = (Array.isArray(r.devices) ? r.devices : []).filter((d) => d && typeof d === "object").map((d): TokenDevice => ({
    ...use(d), fingerprint: typeof d.fingerprint === "string" ? d.fingerprint : null, name: d.name || "This device",
    here: !!d.here, online: d.online !== false, report_at: typeof d.report_at === "number" ? d.report_at : null,
    unreported: d.unreported === true || undefined,
  }));
  const fallback = totalsOf(devices, days);
  const t = (r.totals ?? {}) as Partial<TokensReport["totals"]>;
  const totals = r.totals ? {
    today: counts(t.today), week: counts(t.week),
    rate: { output_per_s: number(t.rate?.output_per_s), agents: number(t.rate?.agents) },
  } : fallback;
  return { now: number(r.now) || Date.now() / 1000, days, devices, totals };
}

/** Whether anything was ever counted: a day, a model or a rate. */
export function hasUse(report: TokensReport): boolean {
  return total(report.totals.week) > 0 || report.totals.rate.output_per_s > 0
    || report.devices.some((d) => d.rate.output_per_s > 0 || Object.keys(d.models).length > 0
      || Object.values(d.days).some((clients) => Object.values(clients).some((c) => total(c) > 0)));
}

/** The last 7 of the answer's dates, today included. */
export const weekDates = (report: TokensReport) => report.days.slice(-7);

// ── Views of an answer ──────────────────────────────────────────

export type DayStack = { date: string; total: number; parts: { client: ChartClient; value: number }[] };

/** Each date's total and its parts by chart client, in stack order. */
export function dailyStacks(report: TokensReport): DayStack[] {
  return report.days.map((date) => {
    const byClient = new Map<ChartClient, number>();
    for (const device of report.devices) {
      for (const [client, c] of Object.entries(device.days[date] ?? {})) {
        const key = chartClient(tokenClient(client));
        byClient.set(key, (byClient.get(key) ?? 0) + total(c));
      }
    }
    const parts = STACK.filter((client) => (byClient.get(client) ?? 0) > 0).map((client) => ({ client, value: byClient.get(client)! }));
    return { date, total: parts.reduce((sum, p) => sum + p.value, 0), parts };
  });
}

export type ClientWeek = { client: string; name: string; chart: ChartClient; counts: TokenCounts };

/** Each client's use over the last 7 days, the most first. */
export function clientWeeks(report: TokensReport): ClientWeek[] {
  const dates = weekDates(report);
  const byClient = new Map<string, TokenCounts>();
  for (const device of report.devices) {
    for (const date of dates) {
      for (const [client, c] of Object.entries(device.days[date] ?? {})) {
        const key = tokenClient(client);
        byClient.set(key, add(byClient.get(key) ?? ZERO, c));
      }
    }
  }
  return [...byClient].map(([client, c]) => ({ client, name: clientName(client), chart: chartClient(client), counts: c }))
    .filter((row) => total(row.counts) > 0).sort((a, b) => total(b.counts) - total(a.counts));
}

/** A device's use over the last 7 days. */
export const deviceWeek = (report: TokensReport, device: TokenDevice) => usedOn([device], weekDates(report));

export type ModelWeek = { model: string; counts: TokenCounts };

/** Each model's use over the last 7 days on every device, the most first. */
export function modelWeeks(report: TokensReport): ModelWeek[] {
  const byModel = new Map<string, TokenCounts>();
  for (const device of report.devices) {
    for (const [model, c] of Object.entries(device.models)) byModel.set(model, add(byModel.get(model) ?? ZERO, c));
  }
  return [...byModel].map(([model, c]) => ({ model, counts: c })).filter((row) => total(row.counts) > 0)
    .sort((a, b) => total(b.counts) - total(a.counts));
}

export type RatePoint = { at: number; value: number };

/** How long a device's last rate point stands for the minutes after it, as its rate now does (token_days.Rates). */
const RATE_HOLD_S = 120;

/** Output per second summed over the online devices, one point for each of the last 15 minutes up to `now`'s.
 * A device samples about once a minute, so its last point also stands for the minutes after it, for two minutes. */
export function rateSeries(report: TokensReport): RatePoint[] {
  const last = Math.floor(report.now / 60);
  const minutes = Array.from({ length: RATE_MINUTES }, (_, i) => last - RATE_MINUTES + 1 + i);
  const sums = minutes.map(() => 0);
  for (const device of report.devices) {
    if (!device.online || !device.rate.series.length) continue;
    const perMinute = new Map<number, number>();
    const points = [...device.rate.series].sort((a, b) => a[0] - b[0]);
    for (const [at, value] of points) perMinute.set(Math.floor(at / 60), value);
    const [lastAt, lastValue] = points[points.length - 1];
    minutes.forEach((minute, i) => {
      const held = minute > Math.floor(lastAt / 60) && minute * 60 - lastAt < RATE_HOLD_S;
      sums[i] += perMinute.get(minute) ?? (held ? lastValue : 0);
    });
  }
  return minutes.map((minute, i) => ({ at: minute * 60, value: sums[i] }));
}

/** When a device's numbers are not current: offline, or its last report is more than a minute old. This device
 * reports to itself. */
export function lateSince(device: TokenDevice, now: number): number | null | false {
  if (device.here) return false;
  if (!device.online) return device.report_at;
  return device.report_at !== null && now - device.report_at > LATE_S ? device.report_at : false;
}

// ── Ranyar: the same view from the paired devices' live reports ─

/** A paired device as Ranyar's read/live reports it (live_link.peers): its report while online, else the last
 * token use it sent; `last_tokens` stands in while an online link has no report yet. */
export type TokenPeer = {
  fingerprint: string; name: string; online: boolean; report_at: number | null;
  report?: { tokens?: TokenUse | null } | null; last_tokens?: TokenUse | null;
};

/** How long a paired device's report counts as current, as for the desktop's view (agents_live.REPORT_FRESH). */
export const REPORT_FRESH_S = 30;

/** The 30 local dates up to `now`'s, oldest first, as `YYYY-MM-DD`. */
export function localDates(now: number, count = 30): string[] {
  const today = new Date(now * 1000);
  return Array.from({ length: count }, (_, i) => {
    const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (count - 1 - i));
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
  });
}

/** Ranyar runs no agents: its view is its paired devices', folded as the desktop's server folds its own and its
 * peers' (token_days.dashboard, ADR 0569). A device counts as online while its report is under 30 s old; only
 * those add to the live rate, and every device adds the days it last sent. An online device whose report has no
 * token use sends none yet (an older release). */
export function tokensFromPeers(peers: TokenPeer[], now: number): TokensReport {
  const days = localDates(now);
  const devices = peers.map((peer): TokenDevice => {
    const report = peer.report && typeof peer.report === "object" ? peer.report : null;
    const tokens = report?.tokens ?? peer.last_tokens ?? null;
    const at = typeof peer.report_at === "number" ? peer.report_at : null;
    const age = at === null ? null : now - at;
    const online = !!peer.online && !!report && age !== null && age >= 0 && age < REPORT_FRESH_S;
    const counted = use(tokens);
    return {
      ...counted, rate: online ? counted.rate : { output_per_s: 0, agents: 0, series: [] },
      fingerprint: peer.fingerprint, name: peer.name || peer.fingerprint, here: false, online, report_at: at,
      unreported: (online && !tokens) || undefined,
    };
  });
  return { now, days, devices, totals: totalsOf(devices, days) };
}

// ── Numbers in words ────────────────────────────────────────────

const UNITS = ["k", "M", "B", "T"];

/** A count in a few characters: 999, 12.3k, 456k, 4.1M. */
export function compact(value: number): string {
  const n = Math.round(value);
  if (Math.abs(n) < 1000) return n.toLocaleString();
  let scaled = n / 1000;
  for (let unit = 0; ; unit++) {
    const rounded = Math.abs(scaled) >= 100 ? Math.round(scaled) : Math.round(scaled * 10) / 10;
    if (Math.abs(rounded) < 1000 || unit === UNITS.length - 1) {
      return `${rounded.toLocaleString(undefined, { maximumFractionDigits: 1 })}${UNITS[unit]}`;
    }
    scaled /= 1000;
  }
}

/** The exact count, for a title or a table: "1,234,567 tokens". */
export const exact = (value: number) => `${Math.round(value).toLocaleString()} ${Math.round(value) === 1 ? "token" : "tokens"}`;

/** A rate without its unit: 0.4, 12, 312, 1.2k. */
export function rate(value: number): string {
  if (value <= 0) return "0";
  if (value < 10) return (Math.round(value * 10) / 10).toLocaleString();
  return value < 1000 ? Math.round(value).toLocaleString() : compact(value);
}

/** A share as a whole percent, "<1%" for a sliver. */
export function percent(share: number): string {
  const p = share * 100;
  return p > 0 && p < 1 ? "<1%" : `${Math.round(p)}%`;
}

function dateOf(date: string) {
  const [year, month, day] = date.split("-").map(Number);
  return new Date(year, (month || 1) - 1, day || 1);
}
/** "Dec 21". */
export const shortDate = (date: string) => dateOf(date).toLocaleDateString(undefined, { month: "short", day: "numeric" });
/** "Monday, December 21". */
export const longDate = (date: string) => dateOf(date).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
