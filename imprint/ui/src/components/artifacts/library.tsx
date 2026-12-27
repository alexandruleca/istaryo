"use client";

import { useEffect, useRef, useState } from "react";
import { LayoutGrid, Rows3, Search, X } from "lucide-react";
import { Pager } from "@/components/review/pager";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { SearchSelect } from "@/components/ui/search-select";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useNow } from "@/components/timestamp";
import { getArtifacts, type ArtifactCard, type ArtifactFilters, type ArtifactLibrary } from "@/lib/api";
import { useCached } from "@/lib/use-cached";
import { useStoredString } from "@/lib/use-stored";
import { ArtifactCardLink, ArtifactRowLink, kindOf } from "./artifact-card";

/** How the library lays its Artifacts out, kept per browser: large pictures, or dense rows. */
export type LibraryDensity = "gallery" | "list";
export const DENSITY_KEY = "imprint.artifacts.density";

type Filter = "project" | "kind" | "agent" | "device" | "tag";
const ALL = "";
const NO_FILTERS: Record<Filter, string> = { project: ALL, kind: ALL, agent: ALL, device: ALL, tag: ALL };

/** Cards on one page: the gallery's rows of two, three and four all fill. */
export const PAGE_SIZE = 24;

/** What the library shows: its words and filters, the Archive or the rest, and which page. */
export type LibraryView = { query: string; filters: Record<Filter, string>; archive: boolean; page: number };
export const FIRST_VIEW: LibraryView = { query: "", filters: NO_FILTERS, archive: false, page: 0 };

function FilterSelect({ label, value, options, onChange, search }: {
  label: string; value: string; options: { value: string; label: string }[]; onChange: (value: string) => void;
  /** The search box's placeholder, for options that come from data; a fixed few stay a plain select. */
  search?: string;
}) {
  const items = [{ value: ALL, label: `Any ${label.toLowerCase()}` }, ...options];
  const trigger = "w-[calc(50%-0.25rem)] sm:w-40";
  if (search) {
    return (
      <SearchSelect aria-label={label} size="sm" className={trigger} searchPlaceholder={search}
        pinned={[items[0]]} items={options} value={value} onValueChange={onChange} />
    );
  }
  return (
    <Select items={items} value={value} onValueChange={(next) => onChange((next as string | null) ?? ALL)}>
      <SelectTrigger aria-label={label} size="sm" className={trigger}><SelectValue /></SelectTrigger>
      <SelectContent>
        {items.map((item) => <SelectItem key={item.value || "all"} value={item.value}>{item.label}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}

/** An agent filter value: `client:<client>` or `agent:<name>`. */
function agentFilter(value: string): ArtifactFilters {
  const [kind, ...rest] = value.split(":");
  const name = rest.join(":");
  return kind === "client" ? { client: name } : kind === "agent" ? { agent: name } : {};
}

function useDebounced(value: string, ms: number) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** The library, or its Archive: what nothing changed for 30 days (ADR 0644). */
function ArchiveSwitch({ archive, kept, onChange }: { archive: boolean; kept?: number; onChange: (archive: boolean) => void }) {
  const look = "px-3 text-muted-foreground aria-pressed:text-foreground";
  return (
    <ToggleGroup aria-label="Show" variant="outline" size="sm" spacing={0} value={[archive ? "archive" : "library"]}
      onValueChange={(next) => { if (next[0]) onChange(next[0] === "archive"); }}>
      <ToggleGroupItem value="library" className={look}>Library</ToggleGroupItem>
      <ToggleGroupItem value="archive" className={look} title="Artifacts with no change for 30 days">
        Archive{!!kept && <span className="tabular-nums">{kept.toLocaleString()}</span>}
      </ToggleGroupItem>
    </ToggleGroup>
  );
}

/** The density switch: Gallery or List, remembered in this browser. */
function DensitySwitch({ value, onChange }: { value: LibraryDensity; onChange: (value: LibraryDensity) => void }) {
  return (
    <ToggleGroup aria-label="Layout" variant="outline" size="sm" spacing={0} value={[value]}
      onValueChange={(next) => { if (next[0]) onChange(next[0] as LibraryDensity); }}>
      <ToggleGroupItem value="gallery" aria-label="Gallery" title="Gallery: large pictures"
        className="text-muted-foreground aria-pressed:text-foreground"><LayoutGrid /></ToggleGroupItem>
      <ToggleGroupItem value="list" aria-label="List" title="List: dense rows"
        className="text-muted-foreground aria-pressed:text-foreground"><Rows3 /></ToggleGroupItem>
    </ToggleGroup>
  );
}

/** The library: the workspace's Artifacts a page at a time, pinned first and
 * then the newest (or as the search ranks them), narrowed by the filters and
 * the search box, as a gallery of large pictures or as dense rows; and its
 * Archive. The page that holds it keeps the `view`, so coming back from an
 * Artifact returns to the same place. */
export function ArtifactLibraryView({ view, onView, onCount }: {
  view: LibraryView; onView: (view: LibraryView) => void; onCount?: (count: number | undefined, updating: boolean) => void;
}) {
  const { query, filters, archive } = view;
  const [stored, setDensity] = useStoredString(DENSITY_KEY);
  const density: LibraryDensity = stored === "list" ? "list" : "gallery";
  const q = useDebounced(query.trim(), 250);
  const asked: ArtifactFilters = {
    q, project: filters.project, kind: filters.kind, device: filters.device, tag: filters.tag, ...agentFilter(filters.agent),
    archived: archive, offset: view.page * PAGE_SIZE, limit: PAGE_SIZE,
  };
  const key = `artifacts:${JSON.stringify(asked)}`;
  const list = useCached<ArtifactLibrary>(key, () => getArtifacts(asked), { revalidateOnDataChange: true, workspaceOf: (d) => d.workspace || null });
  // The answer shown stays, with its filters and pager, until the next page or filter's own arrives.
  const [last, setLast] = useState(list.data);
  if (list.data && list.data !== last) setLast(list.data);
  const data = list.data ?? (list.error ? undefined : last);
  const waiting = !list.data && !!data;
  const now = useNow();
  const top = useRef<HTMLDivElement>(null);
  // Other words, filters or the Archive start at their first page.
  const show = (next: Partial<LibraryView>) => onView({ ...view, page: 0, ...next });
  const set = (name: Filter) => (value: string) => show({ filters: { ...filters, [name]: value } });
  const turn = (page: number) => { show({ page }); top.current?.scrollIntoView({ block: "nearest" }); };
  const filtered = !!q || Object.values(filters).some(Boolean);

  useEffect(() => { onCount?.(data?.total, list.refreshing); }, [data?.total, list.refreshing, onCount]);

  const options = data?.options;
  const agents = options ? [
    ...options.agents.map((name) => ({ value: `agent:${name}`, label: name })),
    ...options.clients.map((client) => ({ value: `client:${client}`, label: `Any ${client} agent` })),
  ] : [];
  const workspace = data?.workspace;
  const grid = (cards: ArtifactCard[]) => density === "gallery" ? (
    <ul className="grid grid-cols-1 gap-x-4 gap-y-5 min-[440px]:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4" aria-label="Artifacts" data-density="gallery">
      {cards.map((card) => (
        <li key={card.id} className="flex min-w-0"><ArtifactCardLink card={card} now={now} workspace={workspace} className="w-full" /></li>
      ))}
    </ul>
  ) : (
    <ul className="divide-y divide-border/70 rounded-2xl border border-border bg-card p-1" aria-label="Artifacts" data-density="list">
      {cards.map((card) => <li key={card.id} className="min-w-0 py-0.5"><ArtifactRowLink card={card} now={now} workspace={workspace} /></li>)}
    </ul>
  );

  return (
    <div className="@container/page space-y-5">
      <div ref={top} className="flex scroll-mt-4 flex-wrap items-center gap-2" data-tour="artifacts-filters">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input aria-label="Search Artifacts" placeholder="Search titles, descriptions and contents" value={query}
            onChange={(e) => show({ query: e.target.value })} className="h-8 pl-8" />
        </div>
        {options && (
          <>
            {options.projects.length > 0 && <FilterSelect label="Project" search="Find a project" value={filters.project} onChange={set("project")}
              options={options.projects.map((p) => ({ value: p, label: p }))} />}
            {options.kinds.length > 1 && <FilterSelect label="Kind" value={filters.kind} onChange={set("kind")}
              options={options.kinds.map((k) => ({ value: k, label: kindOf(k).label }))} />}
            {agents.length > 1 && <FilterSelect label="Made by" search="Find an agent" value={filters.agent} onChange={set("agent")} options={agents} />}
            {options.devices.length > 1 && <FilterSelect label="Device" search="Find a device" value={filters.device} onChange={set("device")}
              options={options.devices.map((d) => ({ value: d.id, label: d.name || d.id.slice(0, 8) }))} />}
            {options.tags.length > 0 && <FilterSelect label="Tag" search="Find a tag" value={filters.tag} onChange={set("tag")}
              options={options.tags.map((t) => ({ value: t, label: t }))} />}
          </>
        )}
        {filtered && (
          <Button variant="ghost" size="sm" onClick={() => show({ query: "", filters: NO_FILTERS })}>
            <X /> Clear
          </Button>
        )}
        <div className="ml-auto flex items-center gap-2">
          {data && filtered && <span className="text-xs text-muted-foreground tabular-nums" role="status">{data.matched} of {data.total}</span>}
          {!!data?.total && <ArchiveSwitch archive={archive} kept={data.in_archive} onChange={(next) => show({ archive: next })} />}
          <DensitySwitch value={density} onChange={setDensity} />
        </div>
      </div>

      {data?.origin?.error && (
        <p role="alert" className="text-sm text-destructive">Artifacts cannot be shown on this device: {data.origin.error}</p>
      )}
      {list.error && !data && <p role="alert" className="text-sm text-destructive">Could not load Artifacts: {list.error.message}</p>}
      {data?.search === "text" && q && (
        <p className="text-xs text-muted-foreground">Matched by title, description, project and tags: searching their contents needs the memory search, which is not ready on this device yet.</p>
      )}

      {!data && !list.error && (density === "gallery" ? (
        <div className="grid grid-cols-1 gap-x-4 gap-y-5 min-[440px]:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
          {Array.from({ length: 8 }, (_, i) => (
            <div key={i} className="space-y-3 p-1.5"><Skeleton className="aspect-[16/10] rounded-xl" /><Skeleton className="h-4 w-3/4" /><Skeleton className="h-3 w-1/2" /></div>
          ))}
        </div>
      ) : (
        <div className="space-y-2">{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-14 rounded-xl" />)}</div>
      ))}
      {data && (data.artifacts.length ? (
        <div data-tour="artifacts-list" aria-busy={waiting} className={waiting ? "opacity-60 transition-opacity delay-200" : undefined}>
          {grid(data.artifacts)}
          {data.matched > data.artifacts.length && (
            <div className="pt-4">
              <Pager page={Math.floor(data.offset / PAGE_SIZE)} pages={Math.ceil(data.matched / PAGE_SIZE)} size={PAGE_SIZE}
                shown={data.artifacts.length} total={data.matched} onPage={turn} />
            </div>
          )}
        </div>
      ) : (
        <Empty className="border border-dashed border-border" data-tour="artifacts-list">
          <EmptyHeader>
            <EmptyTitle>{filtered ? "No Artifact matches" : archive ? "The Archive is empty" : data.total ? "Everything is in the Archive" : "No Artifacts yet"}</EmptyTitle>
            <EmptyDescription>
              {filtered
                ? "Try other words, or clear the filters."
                : archive ? "An Artifact moves here 30 days after its last change, unless it is pinned, has an open Comment or a live Public link. A change brings it back."
                : data.total ? "No Artifact changed in the last 30 days."
                : "When an agent makes something for you to look at, such as a page, a report, a diagram or a mockup, it appears here. Ask one: “Make it an Artifact.”"}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ))}
    </div>
  );
}
