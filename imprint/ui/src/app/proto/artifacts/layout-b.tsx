"use client";

// Layout B, "List and detail": a tablet in landscape keeps the library as a
// list of thumbnail cards on the left and the open Artifact on the right, the
// shell's sidebar folded to icons. The open Artifact is one scrolling page:
// the Artifact on top, its title, then Comments, Versions and About as tabs;
// reading Comments or Versions shrinks it to a mini player with a comment box
// below. Portrait and phones show one pane at a time, the library as a grid
// of small cards.
import type { ReactNode } from "react";
import { ArrowLeft, ChevronLeft, ChevronRight, Ellipsis, Globe, Maximize, Maximize2, MessageSquarePlus, NotebookText, Play, SlidersHorizontal } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Timestamp, useNow } from "@/components/timestamp";
import { authorName, KindChip, ProjectDot, Signals } from "@/components/artifacts/artifact-card";
import type { ArtifactCard } from "@/lib/api";
import { cn } from "@/lib/utils";
import { CANVAS, CANVAS_COMMENTS, CARDS, DECK, DECK_COMMENTS, DECK_VERSIONS, PAGE, PAGE_COMMENTS, SHOWN_SLIDE, SLIDES, type Comment } from "./_data";
import {
  AboutList, BoardControls, Board, CommentBox, CommentsList, KindChips, PageFrame, Pins, ScreenList, SearchField, Slide, SlideStrip, Thumb,
  VersionChip, VersionsList,
} from "./_parts";
import { RanyarFrame, useDevice, type Device } from "./_shell";
import type { Screen } from "./page";

type Tab = "comments" | "versions" | "about";

const GROUPS: { label: string; ids: string[] }[] = [
  { label: "Pinned", ids: ["A-w3e7r"] },
  { label: "This week", ids: ["A-r7k2m", "A-n9u2f", "A-c4n8p", "A-p2q9w", "A-g5v1x", "A-d6t3h", "A-i8z4c"] },
  { label: "Earlier", ids: ["A-s1y6b"] },
];
const byId = (id: string) => CARDS.find((c) => c.id === id)!;

/** A card of the list pane: the thumbnail on the left, what it is on the right. */
function ListCard({ card, selected }: { card: ArtifactCard; selected: boolean }) {
  const now = useNow();
  return <button type="button" aria-current={selected || undefined}
    className={cn("flex w-full min-w-0 gap-3 rounded-xl p-2 text-left transition-colors hover:bg-muted/60", selected && "bg-muted ring-1 ring-border")}>
    <Thumb card={card} compact className="w-32 rounded-lg" />
    <span className="flex min-w-0 flex-1 flex-col gap-0.5 py-0.5">
      <span className="line-clamp-2 text-sm leading-snug font-medium tracking-tight">{card.title}</span>
      <span className="truncate text-xs text-muted-foreground">{card.latest_note ? `v${card.number} · ${card.latest_note}` : `v${card.number}`}</span>
      <span className="mt-auto flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
        <ProjectDot name={card.project} /><span className="min-w-0 truncate">{card.project}</span>
        <Signals card={card} className="ml-auto shrink-0" />
        <Timestamp seconds={card.updated_at} now={now} className={cn("shrink-0 tabular-nums", !card.comments_open && !card.links_live && !card.pinned && "ml-auto")} />
      </span>
    </span>
  </button>;
}

function ListPane({ selected }: { selected: string }) {
  return <div className="flex h-full w-[400px] shrink-0 flex-col border-r border-border bg-card">
    <div className="space-y-2.5 border-b p-3">
      <div className="flex gap-2"><SearchField className="min-w-0 flex-1" />
        <Button variant="outline" className="size-11" aria-label="Sort and filter"><SlidersHorizontal /></Button></div>
      <KindChips counts={false} />
    </div>
    <div className="min-h-0 flex-1 overflow-hidden px-2 pb-3">
      {GROUPS.map((g) => <section key={g.label} aria-label={g.label}>
        <h3 className="px-2 pt-3 pb-1 text-xs font-medium text-muted-foreground">{g.label}</h3>
        <ul className="space-y-0.5">{g.ids.map((id) => <li key={id}><ListCard card={byId(id)} selected={id === selected} /></li>)}</ul>
      </section>)}
    </div>
  </div>;
}

/** A small card for the one-pane grid: thumbnail, title, project and time. */
function GridCard({ card }: { card: ArtifactCard }) {
  const now = useNow();
  const overlay = "border-black/5 bg-white/90 text-zinc-700 shadow-xs backdrop-blur";
  return <button type="button" className="flex min-w-0 flex-col gap-2 text-left">
    <Thumb card={card} compact className="w-full rounded-xl">
      <span className="pointer-events-none absolute inset-x-0 top-0 flex items-start justify-between gap-1 p-1.5">
        <KindChip kind={card.kind} className={overlay} />
        <Signals card={card} className={cn("rounded-md border px-1.5 py-0.5", overlay)} />
      </span>
    </Thumb>
    <span className="px-0.5">
      <span className="line-clamp-2 text-sm leading-snug font-medium tracking-tight">{card.title}</span>
      <span className="mt-1 flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
        <ProjectDot name={card.project} /><span className="min-w-0 truncate">{card.project}</span>
        <span aria-hidden>·</span><Timestamp seconds={card.updated_at} now={now} className="shrink-0" />
      </span>
    </span>
  </button>;
}

function GridLibrary({ device }: { device: Device }) {
  return <div className="h-full overflow-hidden">
    <div className="space-y-4 p-4 md:p-6">
      <SearchField />
      <KindChips />
      {GROUPS.map((g) => <section key={g.label} aria-label={g.label} className="space-y-2">
        <h3 className="text-xs font-medium text-muted-foreground">{g.label}</h3>
        <ul className={cn("grid gap-x-3 gap-y-5", device === "phone" ? "grid-cols-2" : "grid-cols-3 gap-x-4")}>
          {g.ids.map((id) => <li key={id} className="min-w-0"><GridCard card={byId(id)} /></li>)}
        </ul>
      </section>)}
    </div>
  </div>;
}

/** What the open Artifact shows on top of its page. */
function ArtifactView({ card, device }: { card: ArtifactCard; device: Device }) {
  const phone = device === "phone";
  if (card.kind === "deck") {
    return <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
      <div className="relative aspect-video"><Slide /></div>
      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-1 border-t px-2 py-1.5">
        <Button variant="ghost" className="h-10 justify-self-start" aria-label="Speaker notes"><NotebookText />{!phone && "Notes"}</Button>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="icon-lg" aria-label="Previous slide"><ChevronLeft /></Button>
          <span className="text-sm text-muted-foreground tabular-nums"><strong className="text-foreground">{SHOWN_SLIDE}</strong> of {SLIDES.length}</span>
          <Button variant="outline" size="icon-lg" aria-label="Next slide"><ChevronRight /></Button>
        </div>
        <Button variant="ghost" className="h-10 justify-self-end" aria-label="Full screen"><Maximize />{!phone && "Full screen"}</Button>
      </div>
      <SlideStrip className="border-t bg-muted/30" size={phone ? "w-24" : "w-32"} />
    </div>;
  }
  if (card.kind === "canvas") {
    return <div className="flex h-[620px] flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
      <div className="relative min-h-0 flex-1">
        <div className="absolute top-2 right-2 z-20 flex gap-1 rounded-full border bg-background/90 p-1 shadow-lg backdrop-blur-md">
          <Button size="sm" className="rounded-full"><Play /> Play</Button>
        </div>
        <Board k={0.22} at={{ x: 250, y: 40 }} pins />
      </div>
      <ScreenList row />
      <BoardControls k={0.22} />
    </div>;
  }
  return <div className="relative h-[620px] overflow-hidden rounded-2xl border border-border shadow-sm">
    <PageFrame src={card.id === "A-w3e7r" ? "metrics.html" : "pricing.html"} />
    <Button variant="secondary" className="absolute right-3 bottom-3 h-10 rounded-full shadow-md"><Maximize2 /> Full screen</Button>
  </div>;
}

/** The open Artifact shrunk while Comments or Versions are read. */
function MiniPlayer({ comments, phone }: { comments: Comment[]; phone?: boolean }) {
  return <div className="flex items-center gap-3 rounded-2xl border border-border bg-card p-2 shadow-sm">
    <span className={cn("relative block aspect-video shrink-0 overflow-hidden rounded-lg", phone ? "w-28" : "w-44")}><Slide /><Pins comments={comments} small /></span>
    <span className="min-w-0 flex-1">
      <span className="block text-xs text-muted-foreground">Slide {SHOWN_SLIDE} of {SLIDES.length}</span>
      <span className="block truncate text-sm font-medium">{SLIDES[SHOWN_SLIDE - 1]}</span>
    </span>
    <Button variant="outline" size="icon-lg" aria-label="Previous slide"><ChevronLeft /></Button>
    <Button variant="outline" size="icon-lg" aria-label="Next slide"><ChevronRight /></Button>
    {!phone && <Button variant="ghost" size="icon-lg" aria-label="Show the Artifact"><Maximize2 /></Button>}
  </div>;
}

/** comments.tsx's composer, open at a spot the person picked. */
function Composer() {
  return <form aria-label="New Comment" className="space-y-2 rounded-lg border border-blue-500/40 bg-blue-500/5 p-3">
    <p className="text-xs text-muted-foreground">At the spot you picked on v4</p>
    <Textarea aria-label="Your Comment" rows={3} defaultValue="Make Paid the same teal as the others; orange should only mark the drop." />
    <div className="flex items-center gap-2">
      <Button size="sm" className="h-9">Save</Button><Button size="sm" variant="ghost" className="h-9">Cancel</Button>
      <span className="ml-auto text-xs tabular-nums text-muted-foreground">73 / 2000</span>
    </div>
  </form>;
}

function Detail({ card, device, tab, mini, composing, back }: {
  card: ArtifactCard; device: Device; tab: Tab; mini: boolean; composing?: boolean; back?: boolean;
}) {
  const now = useNow();
  const comments = card.id === PAGE.id ? PAGE_COMMENTS : card.id === DECK.id ? DECK_COMMENTS : card.id === CANVAS.id ? CANVAS_COMMENTS : [];
  const open = comments.filter((c) => c.state === "open").length;
  const phone = device === "phone";
  const tabs: { key: Tab; label: string; count?: number; content: ReactNode }[] = [
    { key: "comments", label: "Comments", count: open, content: comments.length
      ? <div className="space-y-3">{composing && <Composer />}<CommentsList comments={comments} avatar buttons={!composing} selected={mini && !composing ? "c2" : undefined} /></div>
      : <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">No Comments yet. Press Comment, tap a spot and write what should change: the agent that made it reads them.</p> },
    { key: "versions", label: "Versions", count: card.number, content: <VersionsList card={card} versions={DECK_VERSIONS} dense={phone} /> },
    { key: "about", label: "About", content: <AboutList card={card} /> },
  ];
  return <div className="flex h-full min-w-0 flex-1 flex-col bg-background">
    {!phone && <header className="flex h-14 shrink-0 items-center gap-2 border-b px-3">
      {back && <Button variant="ghost" className="size-11" aria-label="All Artifacts"><ArrowLeft className="size-5" /></Button>}
      <KindChip kind={card.kind} className="border-transparent bg-muted" />
      <h2 className="min-w-0 truncate text-[15px] font-semibold tracking-tight">{card.title}</h2>
      <VersionChip number={card.number} />
      <span className="flex-1" />
      <Button variant="ghost" className="h-11 rounded-full"><MessageSquarePlus /> Comment</Button>
      <Button variant="ghost" className="h-11 rounded-full"><Globe /> Share{!!card.links_live && <span className="rounded-full bg-emerald-500/15 px-1.5 text-[11px] text-emerald-700">{card.links_live}</span>}</Button>
      <Button variant="ghost" className="size-11 rounded-full" aria-label="More actions"><Ellipsis /></Button>
    </header>}
    <div className="min-h-0 flex-1 overflow-hidden">
      <div className={cn("mx-auto space-y-4", phone ? "p-3" : "p-4", device === "land" ? "max-w-5xl" : "")}>
        {mini ? <MiniPlayer comments={comments} phone={phone} /> : <ArtifactView card={card} device={device} />}
        {!mini && <div className="space-y-1.5 px-1">
          {phone && <div className="flex items-center gap-2"><KindChip kind={card.kind} className="border-transparent bg-muted" /><VersionChip number={card.number} /></div>}
                    <p className="text-sm leading-relaxed text-muted-foreground">{card.description}</p>
          <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            <ProjectDot name={card.project} /><span>{card.project}</span><span aria-hidden>·</span><span>{authorName(card.by)}</span>
            <span aria-hidden>·</span><Timestamp seconds={card.updated_at} now={now} />
          </p>
        </div>}
        <Tabs value={tab} className="gap-3">
          <TabsList variant="line" className="h-11 w-full justify-start border-b">
            {tabs.map((t) => <TabsTrigger key={t.key} value={t.key} className="flex-none px-3 text-sm">
              {t.label}{!!t.count && <span className="text-xs tabular-nums text-muted-foreground">{t.count}</span>}
            </TabsTrigger>)}
          </TabsList>
          {tabs.map((t) => <TabsContent key={t.key} value={t.key}>{t.content}</TabsContent>)}
        </Tabs>
      </div>
    </div>
    {mini && tab === "comments" && !composing && <CommentBox />}
  </div>;
}

export function LayoutB({ screen }: { screen: Screen }) {
  const device = useDevice();
  if (!device) return null;
  const card = screen === "canvas" ? CANVAS : screen === "page" ? PAGE : screen === "library" ? CARDS[0] : DECK;
  const tab: Tab = screen === "versions" ? "versions" : "comments";
  const mini = screen === "versions" || screen === "comments";
  if (device === "land") {
    return <RanyarFrame sidebar="collapsed">
      <div className="flex h-full min-w-0">
        <ListPane selected={card.id} />
        <Detail card={card} device={device} tab={tab} mini={mini} />
      </div>
    </RanyarFrame>;
  }
  if (screen === "library") return <RanyarFrame><GridLibrary device={device} /></RanyarFrame>;
  const composing = screen === "comments" && device === "port";
  if (device === "port") {
    return <RanyarFrame title="Artifacts"><Detail card={card} device={device} tab={tab} mini={mini} composing={composing} back /></RanyarFrame>;
  }
  return <RanyarFrame title={card.title} back bottomBar={false}
    actions={<Button variant="ghost" className="size-11" aria-label="More actions"><Ellipsis className="size-5" /></Button>}>
    <Detail card={card} device={device} tab={tab} mini={mini} />
  </RanyarFrame>;
}
