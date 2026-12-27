// Ranyar's Artifacts library (T-kmp10), after the mix the owner chose from the
// T-crd1q prototypes (Artifact A-zkqe5): the desktop's own cards in a grid
// (layout A), C's compact rows grouped by when they changed as the list
// option, and on a landscape tablet B's list pane on the left of the open
// Artifact. The open Artifact itself is
// satellite/library.tsx's Viewer, passed in as `viewer`.
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Archive, LayoutGrid, Rows3, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Timestamp, useNow } from "@/components/timestamp";
import { ArtifactCardLink, ArtifactThumb, cardName, kindOf, ProjectDot, Signals, signalsOf } from "@/components/artifacts/artifact-card";
import type { ArtifactCard } from "@/lib/api";
import { periodStarts } from "@/lib/time-groups";
import { useStoredString } from "@/lib/use-stored";
import { cn } from "@/lib/utils";
import { useLocal } from "../local";
import { useWidth } from "../shell";
import { readThumbnail } from "./thumbnails";

/** Large pictures, or C's compact rows; kept while the page stays open. */
type Density = "gallery" | "list";
const DENSITY_KEY = "imprint.satellite.artifacts.density";

/** Cards drawn at first and with each "Show more": the phone holds every card, but pictures and rows are what take time. */
const PAGE_SIZE = 24;

/** The Kind chips' names, in the order they show. */
const KIND_NAMES: Record<string, string> = {
  deck: "Decks", canvas: "Canvases", page: "Pages", document: "Documents", diagram: "Diagrams", image: "Images", svg: "SVGs",
  code: "Code", demo: "Demos",
};
const kindName = (kind: string) => KIND_NAMES[kind] ?? kindOf(kind).label;

/** Whether every word of the search is in the card's id, title, description, project, tags or Kind. */
function matches(card: ArtifactCard, words: string[]) {
  const text = [card.id, card.title, card.description, card.project ?? "", ...card.tags, kindOf(card.kind).label, kindName(card.kind)]
    .join(" ").toLowerCase();
  return words.every((word) => text.includes(word));
}

/** The Kinds among `cards`, in the chips' order, with how many of each. */
function kindCounts(cards: ArtifactCard[]) {
  const counts = new Map<string, number>();
  for (const card of cards) counts.set(card.kind, (counts.get(card.kind) ?? 0) + 1);
  const order = Object.keys(KIND_NAMES);
  const rank = (kind: string) => (order.includes(kind) ? order.indexOf(kind) : order.length);
  return [...counts].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

type Group = { label: string; cards: ArtifactCard[] };

/** Pinned, This week and Earlier, in the order the phone lists them (pinned
 * first, then the newest); empty groups left out. */
function grouped(cards: ArtifactCard[], now: Date): Group[] {
  const week = periodStarts(now)[2];
  return [
    { label: "Pinned", cards: cards.filter((c) => c.pinned) },
    { label: "This week", cards: cards.filter((c) => !c.pinned && c.updated_at >= week) },
    { label: "Earlier", cards: cards.filter((c) => !c.pinned && c.updated_at < week) },
  ].filter((group) => group.cards.length);
}

function SearchBox({ value, onChange, className }: { value: string; onChange: (value: string) => void; className?: string }) {
  return <div className={cn("relative", className)}>
    <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
    <Input type="search" aria-label="Search Artifacts" placeholder="Search Artifacts" value={value} onChange={(e) => onChange(e.target.value)}
      className="h-11 bg-card pl-9" />
  </div>;
}

/** The Kind filter as touch chips: All, then each Kind present, with counts unless `counts` is off. */
function KindChips({ kinds, total, value, onChange, counts = true, className }: {
  kinds: [string, number][]; total: number; value: string; onChange: (kind: string) => void; counts?: boolean; className?: string;
}) {
  const chips: [string, string, number][] = [["", "All", total], ...kinds.map(([kind, n]): [string, string, number] => [kind, kindName(kind), n])];
  return <div role="group" aria-label="Kind" className={cn("flex min-w-0 gap-2 overflow-x-auto [scrollbar-width:none]", className)}>
    {chips.map(([kind, label, n]) => {
      const on = kind === value;
      const Icon = kind ? kindOf(kind).icon : null;
      return <button key={kind || "all"} type="button" aria-pressed={on} onClick={() => onChange(on ? "" : kind)}
        className={cn("inline-flex h-11 shrink-0 items-center gap-1.5 rounded-full border px-4 text-sm font-medium transition-colors",
          on ? "border-foreground bg-foreground text-background" : "border-border bg-card text-foreground hover:bg-muted")}>
        {Icon && <Icon className="size-4 opacity-70" aria-hidden />}
        {label}
        {counts && <span className={cn("text-xs tabular-nums", on ? "text-background/70" : "text-muted-foreground")}>{n}</span>}
      </button>;
    })}
  </div>;
}

/** Shows the Archive, what nothing changed for 30 days (ADR 0644), or goes back to the library. */
function ArchiveToggle({ on, kept, onChange }: { on: boolean; kept: number; onChange: (on: boolean) => void }) {
  return <button type="button" aria-pressed={on} onClick={() => onChange(!on)} title="Artifacts with no change for 30 days"
    className={cn("inline-flex h-11 shrink-0 items-center gap-1.5 rounded-lg border px-3.5 text-sm font-medium transition-colors",
      on ? "border-foreground bg-foreground text-background" : "border-border bg-card text-foreground hover:bg-muted")}>
    <Archive className="size-4 opacity-70" aria-hidden /> Archive
    {kept > 0 && <span className={cn("text-xs tabular-nums", on ? "text-background/70" : "text-muted-foreground")}>{kept}</span>}
  </button>;
}

function DensitySwitch({ value, onChange }: { value: Density; onChange: (value: Density) => void }) {
  const option = (density: Density, label: string, title: string, Icon: typeof LayoutGrid) =>
    <button type="button" aria-pressed={value === density} aria-label={label} title={title} onClick={() => onChange(density)}
      className={cn("inline-flex size-11 items-center justify-center transition-colors first:rounded-l-lg last:rounded-r-lg",
        value === density ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted/60")}>
      <Icon className="size-4" aria-hidden />
    </button>;
  return <div role="group" aria-label="Layout" className="flex shrink-0 divide-x rounded-lg border bg-card max-sm:ml-auto">
    {option("gallery", "Gallery", "Gallery: large pictures", LayoutGrid)}
    {option("list", "List", "List: compact rows", Rows3)}
  </div>;
}

/** C's compact row, which is also B's list pane: the thumbnail on the left,
 * the Kind and title, the description, then project, Version, what waits
 * on it and when it changed. */
function Row({ card, now, open, selected = false }: { card: ArtifactCard; now: Date; open: (id: string) => void; selected?: boolean }) {
  const { icon: Icon } = kindOf(card.kind);
  const waiting = card.pinned || card.archived || signalsOf(card).length > 0;
  return <button type="button" aria-label={cardName(card)} aria-current={selected || undefined} onClick={() => open(card.id)}
    className={cn("group flex w-full min-w-0 items-start gap-3 rounded-xl p-2 text-left transition-colors hover:bg-muted/60 active:bg-muted md:gap-4",
      selected && "bg-muted ring-1 ring-border")}>
    <span className="relative block aspect-[16/10] w-24 shrink-0 overflow-hidden rounded-md border border-border bg-muted/40 md:w-32">
      <ArtifactThumb id={card.id} version={card.latest} kind={card.kind} has={card.thumbnail} compact source={readThumbnail} />
    </span>
    <span className="flex min-w-0 flex-1 flex-col gap-0.5">
      <span className="flex min-w-0 items-start gap-1.5">
        <Icon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
        <span className="line-clamp-2 text-sm leading-snug font-medium tracking-tight">{card.title}</span>
      </span>
      {card.description && <span className="line-clamp-1 text-xs text-muted-foreground">{card.description}</span>}
      <span className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
        <ProjectDot name={card.project} />
        <span className="min-w-0 truncate">{card.project ?? "No project"}</span>
        <span aria-hidden>·</span>
        <span className="shrink-0">v{card.number}</span>
        <Signals card={card} className="ml-auto shrink-0" />
        <Timestamp seconds={card.updated_at} now={now} className={cn("shrink-0 tabular-nums", !waiting && "ml-auto")} />
      </span>
    </span>
  </button>;
}

/** One group's heading and its rows; the rows alone when there is one group. */
function Section({ label, heading, children }: { label: string; heading: boolean; children: ReactNode }) {
  const id = useId();
  if (!heading) return children;
  return <section aria-labelledby={id} className="space-y-2">
    <h2 id={id} className="px-1 text-xs font-medium text-muted-foreground">{label}</h2>
    {children}
  </section>;
}

/** The page an Artifact was opened from, by its name, and how to go back to it. */
export type OpenedFrom = { page: string; go: () => void };

/** The library and the open Artifact: a full-width grid or list, and on a
 * landscape tablet the list pane beside the open Artifact; elsewhere the open
 * Artifact takes the page. `initial` opens one at once (a notification, a
 * search result or a card on Home). Opened `from` another page, its Back
 * returns to that page until the person opens another Artifact here; `viewer`
 * gets the Back button's name then. */
export function ArtifactLibrary({ initial, from, viewer }: {
  initial?: string; from?: OpenedFrom; viewer: (id: string, close: () => void, back?: string) => ReactNode;
}) {
  const [open, setOpen] = useState(initial ?? "");
  const [returning, setReturning] = useState(!!initial && !!from);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [archive, setArchive] = useState(false);
  const [drawn, setDrawn] = useState(PAGE_SIZE);
  const [stored, setDensity] = useStoredString(DENSITY_KEY);
  const density: Density = stored === "list" ? "list" : "gallery";
  const { data, notice } = useLocal<ArtifactCard[]>("artifacts", {}, "sync");
  const wide = useWidth(1024);
  const now = useNow();
  // Back from an Artifact returns to where the library was scrolled.
  const scroller = useRef<HTMLDivElement>(null);
  const scrolled = useRef(0);
  const show = (id: string) => {
    if (!open) scrolled.current = scroller.current?.scrollTop ?? 0;
    if (id !== open) setReturning(false);
    setOpen(id);
  };
  const close = () => { if (returning && from) from.go(); else setOpen(""); };
  useLayoutEffect(() => {
    if (!open && scroller.current) scroller.current.scrollTop = scrolled.current;
  }, [open]);

  // Other words, another Kind or the Archive start at their first cards.
  const narrow = <T,>(set: (value: T) => void) => (value: T) => { set(value); setDrawn(PAGE_SIZE); };

  const all = data ?? [];
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  // A search in the library looks through the Archive too, as on the desktop.
  const pool = archive ? all.filter((card) => card.archived) : words.length ? all : all.filter((card) => !card.archived);
  const found = words.length ? pool.filter((card) => matches(card, words)) : pool;
  const kept = all.filter((card) => card.archived && matches(card, words)).length;
  const kinds = kindCounts(found);
  // The chosen Kind keeps its chip when the search leaves none of it, so it can be cleared.
  if (kind && !kinds.some(([k]) => k === kind)) kinds.push([kind, 0]);
  const matched = kind ? found.filter((card) => card.kind === kind) : found;
  const shown = matched.slice(0, drawn);
  const groups = grouped(shown, now);
  const heading = groups.length > 1;
  const chips = (counts: boolean, className?: string) => (kinds.length > 1 || !!kind) &&
    <KindChips kinds={kinds} total={found.length} value={kind} onChange={narrow(setKind)} counts={counts} className={className} />;
  const toggle = <ArchiveToggle on={archive} kept={kept} onChange={narrow(setArchive)} />;
  const none = words.length || kind ? "No Artifact matches. Try other words or another Kind."
    : archive ? "The Archive is empty. An Artifact moves here 30 days after its last change, unless it is pinned, has an open Comment or a live Public link."
    : "No Artifact changed in the last 30 days. The Archive has the older ones.";
  const empty = data && (all.length ? !shown.length && <p role="status" className="px-1 text-sm text-muted-foreground">{none}</p>
    : <p>No Artifacts on this phone yet.</p>);
  const left = matched.length - shown.length;
  const more = left > 0 && <div className="flex flex-col items-center gap-1.5 pt-2">
    <Button variant="outline" className="h-11 px-5" onClick={() => setDrawn(drawn + PAGE_SIZE)}>Show {Math.min(left, PAGE_SIZE)} more</Button>
    <span className="text-xs text-muted-foreground tabular-nums">{shown.length} of {matched.length}</span>
  </div>;
  // Rows come in groups, as in B's list pane and C's list; the gallery is one grid, as on the desktop.
  const rows = (className: string) => groups.map((group) => <Section key={group.label} label={group.label} heading={heading}>
    <ul aria-label={heading ? undefined : "Artifacts"} data-density="list" className={className}>
      {group.cards.map((card) => <li key={card.id} className="min-w-0"><Row card={card} now={now} open={show} selected={card.id === open} /></li>)}
    </ul>
  </Section>);
  // The open Artifact fills its box edge to edge and scrolls its own parts (artifacts/viewer.tsx).
  const viewed = (className: string) => <div key={open} className={cn("flex min-h-0 min-w-0 flex-col", className)}>
    {viewer(open, close, returning && from ? `Back to ${from.page}` : undefined)}
  </div>;

  if (open && wide) {
    return <div className="flex h-full min-w-0" data-layout="split">
      <aside aria-label="Library" className="flex w-[400px] shrink-0 flex-col border-r border-border bg-card">
        <div className="space-y-2.5 border-b border-border p-3">
          <div className="flex items-center gap-2">
            <SearchBox value={query} onChange={narrow(setQuery)} className="min-w-0 flex-1" />
            {toggle}
          </div>
          {chips(false)}
        </div>
        <div className="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pt-2 pb-3">
          {notice}
          {empty}
          {rows("space-y-0.5")}
          {more}
        </div>
      </aside>
      {viewed("flex-1")}
    </div>;
  }
  if (open) return viewed("h-full");
  return <div ref={scroller} className="h-full overflow-y-auto" data-layout={density}>
    <div className={cn("mx-auto w-full min-w-0 space-y-4 p-4 pb-8 md:px-6", density === "list" ? "max-w-4xl" : "max-w-6xl")}>
      {notice}
      {all.length > 0 && <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={query} onChange={narrow(setQuery)} className="min-w-0 flex-1 max-sm:basis-full lg:w-72 lg:flex-none" />
        {chips(true, "order-last w-full lg:order-none lg:w-auto lg:flex-1")}
        {toggle}
        <DensitySwitch value={density} onChange={setDensity} />
      </div>}
      {empty}
      {density === "list" ? rows("divide-y divide-border/70 rounded-2xl border border-border bg-card p-1")
        : shown.length > 0 && <ul aria-label="Artifacts" data-density="gallery"
          className="grid grid-cols-1 gap-x-4 gap-y-5 min-[440px]:grid-cols-2 lg:grid-cols-3">
          {shown.map((card) => <li key={card.id} className="flex min-w-0">
            <ArtifactCardLink card={card} now={now} className="w-full" onOpen={show} thumbs={readThumbnail} describe />
          </li>)}
        </ul>}
      {more}
    </div>
  </div>;
}
