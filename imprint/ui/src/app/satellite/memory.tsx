import type { ReactNode } from "react";
import { Code, FileCode, FolderOpen, Tags } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Freshness, RecentSources } from "@/components/home/activity";
import { ArtifactsRow } from "@/components/home/artifacts-row";
import { MemoryHero, StatTile } from "@/components/home/overview";
import { normalize, useDashboardSummary } from "@/components/home/summary";
import type { ArtifactCard, ArtifactFilters, ArtifactLibrary, DashboardSummary } from "@/lib/api";
import type { LocalApi } from "@/lib/data-source";
import { cn } from "@/lib/utils";
import { readThumbnail } from "./artifacts/thumbnails";
import { hint, PhoneSource, readView } from "./local";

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

/** The phone's own words for "none" (satellite_home.NO_SUMMARY), which end its reason. */
const NONE = "No laptop has sent its memory summary to this phone yet.";

/** The phone's answer in the fields the desktop's /api/dashboard uses, with
 * the laptop it came from and when. Never stale: what the phone kept does not
 * get newer by asking again at once.
 *
 * "none" (no laptop has sent this phone a summary, or the one kept went with
 * its laptop's pair) is an answer too, not a failure: a summary that names no
 * laptop, counts nothing and gives the phone's reason as its `refresh_error`.
 * The cache then keeps it in place of the summary it replaces, through later
 * failed reads and a reload, until the phone answers otherwise. */
async function phoneSummary(): Promise<DashboardSummary> {
  const answer = await readView<SummaryView>("summary");
  const laptop = answer.summary;
  if (!laptop || typeof answer.received_at !== "number") return normalize({ refresh_error: answer.reason || NONE });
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
    from: { device: laptop.device, received_at: answer.received_at, kept: answer.state === "kept" },
  };
}

/** This phone's own Artifacts (read/artifacts, the desktop's cards) in the
 * fields the desktop's /api/artifacts uses. The phone has no memory search,
 * filters or Artifact origin to name. */
async function phoneArtifacts({ limit = Infinity }: ArtifactFilters = {}): Promise<ArtifactLibrary> {
  const cards = await readView<ArtifactCard[]>("artifacts");
  const all = Array.isArray(cards) ? cards : [];
  const shown = all.filter(card => !card.archived);
  return {
    workspace: "", artifacts: [...shown].sort((a, b) => b.updated_at - a.updated_at).slice(0, limit),
    total: all.length, matched: shown.length, in_archive: all.length - shown.length, offset: 0, search: "",
    options: { projects: [], kinds: [], tags: [], clients: [], agents: [], devices: [] },
    origin: { port: 0, url: null, error: null },
  };
}

/** What the column reads: the laptop's summary as the phone keeps it, and the phone's own Artifacts. */
const COLUMN_READS: LocalApi = { getDashboard: phoneSummary, getArtifacts: phoneArtifacts };

/** The Newest Artifacts' grid by the column's width, as the stat tiles above it: two, then four from 768 px. */
const ARTIFACT_COLUMNS = "@sm/memory:grid-cols-2 @3xl/memory:grid-cols-4";

/** The desktop Home's overview, without the details the laptop keeps to
 * itself: the largest project, the most common topic and the languages' names. */
function Overview({ summary }: { summary: DashboardSummary }) {
  return <section aria-label="Memory" className="grid min-w-0 gap-4">
    <MemoryHero summary={summary} fit />
    <div className="grid grid-cols-2 gap-4 @3xl/memory:grid-cols-4">
      <StatTile label="Projects" value={summary.project_count} icon={FolderOpen} />
      <StatTile label="Sources" value={summary.source_count} icon={FileCode} detail="Files and conversations" />
      <StatTile label="Topics" value={summary.topic_count} icon={Tags} />
      <StatTile label="Languages" value={summary.lang_count} icon={Code} />
    </div>
  </section>;
}

/** Where a card of the Newest Artifacts goes: `openArtifact` opens one, `artifacts` the whole library. */
type ArtifactLinks = { openArtifact: (id: string) => void; artifacts: () => void };

/** What the phone knows of the laptop's memory: its summary, which laptop
 * sent it and when, or why there is none. Read on opening, every 60 s while
 * Home is open and after each finished sync exchange, as the desktop Home
 * reads its own. Between the overview and Recently added, or under the reason
 * there is none, the desktop's Newest Artifacts from this phone's own. */
function Memory({ className, openArtifact, artifacts }: { className?: string } & ArtifactLinks) {
  const { data, error, refreshing, refresh } = useDashboardSummary();
  // The phone's last answer stands until it answers again; a failed read since only marks it not refreshed.
  // Every summary the phone sends names its laptop, so one that names none is its "none", with the reason.
  const summary = data?.from ? data : undefined;
  const none = data && !data.from ? data.refresh_error || NONE : undefined;
  const from = summary?.from;
  // The Artifacts are this phone's, so they show whether or not a laptop has answered.
  const newest = <ArtifactsRow onOpen={openArtifact} onAll={artifacts} thumbs={readThumbnail} columns={ARTIFACT_COLUMNS} />;
  // The row keeps one place among the column's parts, so a change of state does not mount it again.
  let body: ReactNode;
  if (summary?.total) body = <Overview summary={summary} />;
  else if (summary) body = <p className={hint}>{from?.device ?? "Your laptop"} has no memories yet.</p>;
  else if (none) body = <div className="grid gap-1 rounded-3xl bg-muted/70 p-4 text-sm">
    <p>{NONE}</p>
    {none !== NONE && <p className={hint}>{none.replace(NONE, "").trim()}</p>}
  </div>;
  else if (error) body = <div role="alert" className="grid justify-items-start gap-3 rounded-3xl bg-muted/70 p-4 text-sm">
    <p>{error.message}</p>
    <Button variant="outline" className="h-11 rounded-full bg-card px-5" onClick={() => void refresh()}>Try again</Button>
  </div>;
  else body = <p role="status" className={hint}>Asking your laptop for its memory…</p>;
  body = <>{body}{newest}{summary?.total ? <RecentSources recent={summary.recent} links={false} /> : null}</>;
  return <section aria-labelledby="satellite-memory-title"
    className={cn("@container/memory grid min-w-0 content-start gap-4", className)}>
    <div className="flex min-h-11 min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <h2 id="satellite-memory-title" className="text-base font-medium">Your memory</h2>
      {summary && <div className="min-w-0 max-w-full">
        <Freshness builtAt={summary.built_at || null} updating={refreshing} failed={!!error} onRefresh={() => void refresh()}
          device={from?.device} asOf={from?.kept ? from.received_at : undefined} />
      </div>}
    </div>
    {body}
  </section>;
}

/** The paired laptop's memory, as the desktop Home shows it, from the summary
 * this phone keeps (ADRs 0556, 0557), with this phone's Newest Artifacts. */
export function LaptopMemory(props: { className?: string } & ArtifactLinks) {
  return <PhoneSource api={COLUMN_READS}><Memory {...props} /></PhoneSource>;
}
