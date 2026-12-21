"use client";

import type { DashboardSummary } from "@/lib/api";
import { useApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";

const list = (value: unknown): [string, number][] =>
  Array.isArray(value) ? value.filter((row): row is [string, number] => Array.isArray(row) && typeof row[1] === "number") : [];
const num = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : 0);
/** Where a copied summary came from, when it says so in full (ADR 0550); the laptop's own never does. */
const copied = (from: DashboardSummary["from"]) =>
  from && typeof from.device === "string" && typeof from.received_at === "number"
    ? { device: from.device, received_at: from.received_at, kept: from.kept === true } : undefined;

/** The summary with every field present, whatever the server sent. */
export function normalize(raw: Partial<DashboardSummary>): DashboardSummary {
  return {
    workspace: typeof raw.workspace === "string" ? raw.workspace : "",
    total: num(raw.total), project_count: num(raw.project_count), projects: list(raw.projects),
    types: list(raw.types), langs: list(raw.langs), lang_count: num(raw.lang_count),
    domains: list(raw.domains), domain_count: num(raw.domain_count), layers: list(raw.layers),
    topics: list(raw.topics), topic_count: num(raw.topic_count), source_count: num(raw.source_count),
    tag_pending: num(raw.tag_pending), added_7d: num(raw.added_7d),
    timeline: Array.isArray(raw.timeline) ? raw.timeline.filter((m) => m && typeof m.month === "string") : [],
    recent: Array.isArray(raw.recent) ? raw.recent.filter((r) => r && typeof r.source === "string") : [],
    built_at: num(raw.built_at), age: num(raw.age), stale: raw.stale === true, refreshing: raw.refreshing === true,
    refresh_error: raw.refresh_error, from: copied(raw.from),
  };
}

/** The memory summary Home shows, from its data source (ADR 0549): the
 * laptop's /api on the desktop, the phone's kept summary in Ranyar. */
export function useDashboardSummary() {
  const { getDashboard } = useApi();
  return useCached("dashboard", async ({ fresh }) => normalize(await getDashboard({ fresh })), {
    revalidateOnDataChange: true,
    refreshInterval: 60_000,
    isStale: (d) => d.stale,
    workspaceOf: (d) => d.workspace || null,
  });
}
