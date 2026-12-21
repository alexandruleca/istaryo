import { FileCode, FolderOpen, Tags } from "lucide-react";
import { MemoryHero, StatTile } from "@/components/home/overview";
import { useDashboardSummary } from "@/components/home/summary";
import type { DashboardSummary } from "@/lib/api";
import type { LocalApi } from "@/lib/data-source";
import { PhoneSource, readView } from "./local";

/** The laptop's summary as the phone keeps it (satellite_home._laptop_summary):
 * flat counts, the monthly timeline and its newest sources without their paths. */
type LaptopSummary = {
  device: string; built_at: number | null; stale: boolean;
  total: number; added_7d: number; project_count: number; source_count: number; topic_count: number; lang_count: number;
  timeline: { month: string; count: number }[];
  recent: { title: string; project: string; kind: "conversation" | "document"; time: number | null; memories: number }[];
};

/** What read/summary answers: that summary just received ("live") or the last
 * one this phone kept ("kept"), with when it came, or why there is none. */
type SummaryView = { state: "live" | "kept" | "none"; received_at?: number; reason?: string; summary?: LaptopSummary };

/** The phone's answer in the fields the desktop's /api/dashboard uses. Never
 * stale: what the phone kept does not get newer by asking again at once. */
async function phoneSummary(): Promise<DashboardSummary> {
  const answer = await readView<SummaryView>("summary");
  const laptop = answer.summary;
  if (!laptop) throw Error(answer.reason || "No laptop has sent its memory summary to this phone yet.");
  return {
    workspace: "", total: laptop.total, added_7d: laptop.added_7d, project_count: laptop.project_count,
    source_count: laptop.source_count, topic_count: laptop.topic_count, lang_count: laptop.lang_count,
    timeline: laptop.timeline, built_at: laptop.built_at ?? 0, age: 0, stale: false, refreshing: false,
    // The largest groups and the upkeep counts stay on the laptop.
    projects: [], types: [], langs: [], domains: [], domain_count: 0, layers: [], topics: [], tag_pending: 0,
    // The desktop names a source by its path and gives only a conversation a title; the phone has the name alone.
    recent: laptop.recent.map(r => ({
      source: r.title, title: r.kind === "conversation" ? r.title : "", type: r.kind,
      project: r.project, timestamp: r.time, memories: r.memories,
    })),
  };
}

const SUMMARY: LocalApi = { getDashboard: phoneSummary };

function Overview() {
  const { data } = useDashboardSummary();
  if (!data?.total) return null;
  return <section aria-label="Memory" className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
    <MemoryHero summary={data} />
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-1">
      <StatTile label="Projects" value={data.project_count} icon={FolderOpen} />
      <StatTile label="Sources" value={data.source_count} icon={FileCode} detail="Files and conversations" />
      <StatTile label="Topics" value={data.topic_count} icon={Tags} />
    </div>
  </section>;
}

/** The paired laptop's memory, as the desktop Home shows it, from the summary
 * this phone keeps (ADR 0549). Nothing until a laptop has sent one. */
export function LaptopMemory() {
  return <PhoneSource api={SUMMARY}><Overview /></PhoneSource>;
}
