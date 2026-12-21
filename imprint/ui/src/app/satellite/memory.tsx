import { FileCode, FolderOpen, Tags } from "lucide-react";
import { MemoryHero, StatTile } from "@/components/home/overview";
import { useDashboardSummary } from "@/components/home/summary";
import type { DashboardSummary } from "@/lib/api";
import type { LocalApi } from "@/lib/data-source";
import { PhoneSource, readView } from "./local";

/** What read/summary answers: the paired laptop's memory summary, just received
 * or the last one this phone kept, or why there is none. */
type KeptSummary = {
  state: "live" | "kept" | "none";
  received_at?: number;
  reason?: string;
  summary?: {
    device: string; built_at: number | null; total: number; added_7d: number;
    project_count: number; source_count: number; topic_count: number; lang_count: number;
    timeline: DashboardSummary["timeline"];
    recent: { title: string; project: string; kind: string; time: number | null; memories: number }[];
  };
};

/** The phone's answer in the desktop's shape. Never stale: what the phone
 * kept does not get newer by asking again at once. */
export async function phoneSummary(): Promise<DashboardSummary> {
  const answer = await readView<KeptSummary>("summary");
  if (!answer.summary) throw Error(answer.reason || "No laptop has sent its memory summary to this phone yet.");
  const { recent, built_at, ...counts } = answer.summary;
  return {
    ...counts, workspace: "", built_at: built_at ?? 0, age: 0, stale: false, refreshing: false,
    projects: [], types: [], langs: [], domains: [], domain_count: 0, layers: [], topics: [], tag_pending: 0,
    recent: recent.map(r => ({ source: r.title, title: r.title, project: r.project, type: r.kind, timestamp: r.time, memories: r.memories })),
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
