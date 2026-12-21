"use client";

// Layout C, "Compact list and bottom sheet": Android's own way. The library
// is a compact list with a thumbnail on the left of each row, like the
// desktop's List density, grouped by when it changed, under Material's
// search bar. An open Artifact fills the page edge to edge inside the shell:
// a deck plays on a dark stage, a canvas or page takes the whole page, and
// Comments, Versions and About wait in a bottom sheet that peeks with the
// newest Comment and opens over the Artifact.
import {
  ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, Ellipsis, Globe, History, LayoutGrid, Maximize, MessageSquarePlus, MessageSquareText, Minus,
  NotebookText, Play, Plus, Scan,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Timestamp, useNow } from "@/components/timestamp";
import { authorName, KindChip, kindOf, ProjectDot, Signals } from "@/components/artifacts/artifact-card";
import type { ArtifactCard } from "@/lib/api";
import { cn } from "@/lib/utils";
import { CANVAS, CANVAS_COMMENTS, CARDS, DECK, DECK_COMMENTS, DECK_VERSIONS, PAGE, PAGE_COMMENTS, SHOWN_SLIDE, SLIDE_NOTE, SLIDES } from "./_data";
import {
  AboutList, Avatar, Board, CommentBox, CommentsList, KindChips, PageFrame, Pins, SearchField, Slide, SlideStrip, Thumb, VersionChip, VersionsList,
} from "./_parts";
import { RanyarFrame, useDevice, type Device } from "./_shell";
import type { Screen } from "./page";

const GROUPS: { label: string; ids: string[] }[] = [
  { label: "Pinned", ids: ["A-w3e7r"] },
  { label: "Today", ids: ["A-r7k2m", "A-n9u2f", "A-c4n8p"] },
  { label: "This week", ids: ["A-p2q9w", "A-g5v1x", "A-d6t3h", "A-i8z4c"] },
  { label: "Earlier", ids: ["A-s1y6b"] },
];
const byId = (id: string) => CARDS.find((c) => c.id === id)!;

/** artifact-card.tsx's row (ArtifactRowLink) with a larger thumbnail, for a finger. */
function Row({ card, device }: { card: ArtifactCard; device: Device }) {
  const now = useNow();
  const { icon: Icon, label } = kindOf(card.kind);
  const phone = device === "phone";
  return <button type="button" className="group flex w-full min-w-0 items-center gap-3 rounded-xl px-2 py-2 text-left hover:bg-muted/60 active:bg-muted md:gap-4">
    <Thumb card={card} compact className={cn("rounded-md", phone ? "w-24" : device === "port" ? "w-32" : "w-36")} />
    <span className="flex min-w-0 flex-1 flex-col gap-0.5">
      <span className="flex min-w-0 items-center gap-1.5">
        <Icon className="size-3.5 shrink-0 text-muted-foreground" aria-label={label} />
        <span className={cn("min-w-0 font-medium", phone ? "line-clamp-2 text-sm leading-snug" : "truncate text-[15px]")}>{card.title}</span>
      </span>
      <span className="truncate text-xs text-muted-foreground">{card.latest_note ? `v${card.number} · ${card.latest_note}` : `v${card.number}`}</span>
      <span className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
        <ProjectDot name={card.project} /><span className="min-w-0 truncate">{card.project}</span>
        {!phone && <><span aria-hidden>·</span><span className="truncate">{authorName(card.by)}</span></>}
        {phone && <Signals card={card} className="ml-auto shrink-0" />}
      </span>
    </span>
    {!phone && <Signals card={card} className="shrink-0 text-muted-foreground" />}
    <Timestamp seconds={card.updated_at} now={now} className={cn("shrink-0 self-start pt-1 text-xs text-muted-foreground tabular-nums", phone ? "w-10 text-right" : "w-16 text-right")} />
  </button>;
}

function Library({ device }: { device: Device }) {
  return <RanyarFrame actions={<Button variant="ghost" className="size-11" aria-label="Gallery"><LayoutGrid className="size-5" /></Button>}>
    <div className="h-full overflow-hidden">
      <div className={cn("mx-auto w-full space-y-4", device === "phone" ? "p-3" : "max-w-4xl p-6")}>
        <SearchField variant="bar" placeholder="Search Artifacts" />
        <KindChips />
        {GROUPS.map((g) => <section key={g.label} aria-label={g.label}>
          <h3 className="px-2 pt-1 pb-1.5 text-sm font-medium text-muted-foreground">{g.label}</h3>
          <ul className="divide-y divide-border/70 rounded-2xl border border-border bg-card p-1">
            {g.ids.map((id) => <li key={id} className="py-0.5"><Row card={byId(id)} device={device} /></li>)}
          </ul>
        </section>)}
      </div>
    </div>
  </RanyarFrame>;
}

/** The viewer's own app bar: Back, what it is, its Version and its actions. */
function ViewerBar({ card, device }: { card: ArtifactCard; device: Device }) {
  const phone = device === "phone";
  return <header className="flex h-14 shrink-0 items-center gap-1.5 border-b border-border/70 bg-background px-2 md:px-3">
    <Button variant="ghost" className="size-11" aria-label="All Artifacts"><ArrowLeft className="size-5" /></Button>
    {!phone && <KindChip kind={card.kind} className="border-transparent bg-muted" />}
    <h1 className="min-w-0 truncate text-[15px] font-semibold tracking-tight md:text-base">{card.title}</h1>
    <VersionChip number={card.number} latest={!phone} />
    <span className="flex-1" />
    {!phone && <Button variant="ghost" className="h-11 rounded-full"><MessageSquarePlus /> Comment</Button>}
    <Button variant="ghost" className="size-11 rounded-full" aria-label="Share"><Globe className="size-5" /></Button>
    {!phone && <Button variant="ghost" className="size-11 rounded-full" aria-label="Full screen"><Maximize className="size-5" /></Button>}
    <Button variant="ghost" className="size-11 rounded-full" aria-label="More actions"><Ellipsis className="size-5" /></Button>
  </header>;
}

/** A deck on a dark stage: the slide as large as it fits, its controls and the slide strip. */
function Player({ device, pins }: { device: Device; pins: boolean }) {
  if (device !== "land") {
    return <div className="flex size-full flex-col bg-zinc-950 text-zinc-100">
      <div className="relative aspect-video w-full shrink-0"><Slide />{pins && <Pins comments={DECK_COMMENTS} />}</div>
      <div className="flex shrink-0 items-center justify-center gap-3 px-3 pt-3">
        <span className="flex-1" />
        <Button variant="ghost" className="size-12 rounded-full bg-white/10 text-white hover:bg-white/20" aria-label="Previous slide"><ChevronLeft className="size-6" /></Button>
        <span className="min-w-16 text-center text-sm text-zinc-400 tabular-nums"><strong className="text-white">{SHOWN_SLIDE}</strong> / {SLIDES.length}</span>
        <Button variant="ghost" className="size-12 rounded-full bg-white/10 text-white hover:bg-white/20" aria-label="Next slide"><ChevronRight className="size-6" /></Button>
        <span className="flex-1" />
        <Button variant="ghost" className="size-11 text-zinc-300 hover:bg-white/10 hover:text-white" aria-label="All slides"><LayoutGrid /></Button>
      </div>
      <section aria-label="Speaker notes" className="min-h-0 flex-1 overflow-hidden px-5 pt-4">
        <h2 className="flex items-center gap-2 text-xs font-medium tracking-wide text-zinc-400 uppercase"><NotebookText className="size-3.5" /> Speaker notes</h2>
        <p className="mt-2 text-[15px] leading-relaxed whitespace-pre-wrap text-zinc-200">{SLIDE_NOTE}</p>
      </section>
      <SlideStrip dark size={device === "phone" ? "w-24" : "w-36"} className="shrink-0 pb-24" />
    </div>;
  }
  return <div className="flex size-full flex-col bg-zinc-950 text-zinc-100">
    <div className="flex min-h-0 flex-1 items-center justify-center px-8 pt-6">
      <div className="flex size-full items-center justify-center [container-type:size]">
        <div className="relative aspect-video w-[min(100%,177.77778cqh)] overflow-hidden rounded-lg shadow-2xl">
          <Slide />{pins && <Pins comments={DECK_COMMENTS} />}
        </div>
      </div>
    </div>
    <div className="flex shrink-0 items-center justify-center gap-3 px-3 pt-3">
      <Button variant="ghost" className="h-11 text-zinc-300 hover:bg-white/10 hover:text-white"><NotebookText />Notes</Button>
      <span className="flex-1" />
      <Button variant="ghost" className="size-12 rounded-full bg-white/10 text-white hover:bg-white/20" aria-label="Previous slide"><ChevronLeft className="size-6" /></Button>
      <span className="min-w-16 text-center text-sm text-zinc-400 tabular-nums"><strong className="text-white">{SHOWN_SLIDE}</strong> / {SLIDES.length}</span>
      <Button variant="ghost" className="size-12 rounded-full bg-white/10 text-white hover:bg-white/20" aria-label="Next slide"><ChevronRight className="size-6" /></Button>
      <span className="flex-1" />
      <Button variant="ghost" className="h-11 text-zinc-300 hover:bg-white/10 hover:text-white"><LayoutGrid />All slides</Button>
    </div>
    <SlideStrip dark size="w-36" className="justify-center-safe pb-24" />
  </div>;
}

/** A canvas edge to edge: the page picker, the board, the zoom and Play. */
function CanvasView({ device }: { device: Device }) {
  const k = device === "land" ? 0.36 : device === "port" ? 0.3 : 0.15;
  const at = device === "land" ? { x: 260, y: 70 } : device === "port" ? { x: 70, y: 90 } : { x: 30, y: 80 };
  return <div className="relative size-full bg-muted/30">
    <Board k={k} at={at} pins />
    <div className="absolute top-3 left-3 z-20 flex items-center gap-1 rounded-full border bg-background/95 p-1 pr-3 shadow-lg backdrop-blur">
      <Button variant="ghost" className="h-9 rounded-full font-semibold">Checkout<ChevronDown /></Button>
      <span className="text-xs text-muted-foreground">6 screens</span>
    </div>
    <div className="absolute bottom-24 left-3 z-20 flex items-center rounded-full border bg-background/95 p-1 shadow-lg backdrop-blur">
      <Button variant="ghost" className="size-11 rounded-full" aria-label="Zoom out"><Minus /></Button>
      <span className="w-12 text-center text-sm text-muted-foreground tabular-nums">{Math.round(k * 100)}%</span>
      <Button variant="ghost" className="size-11 rounded-full" aria-label="Zoom in"><Plus /></Button>
      <Button variant="ghost" className="h-11 rounded-full"><Scan /> Fit</Button>
    </div>
    <Button className="absolute right-4 bottom-24 z-20 h-14 rounded-2xl px-5 text-base shadow-xl"><Play className="size-5" /> Play</Button>
  </div>;
}

/** The bottom sheet, peeking: its handle, the newest open Comment and the counts. */
function Peek({ card }: { card: ArtifactCard }) {
  const comments = card.id === PAGE.id ? PAGE_COMMENTS : card.id === CANVAS.id ? CANVAS_COMMENTS : DECK_COMMENTS;
  const newest = [...comments].filter((c) => c.state === "open").sort((a, b) => b.at - a.at)[0];
  const open = comments.filter((c) => c.state === "open").length;
  return <div className="absolute inset-x-0 bottom-0 z-30 mx-auto max-w-2xl rounded-t-3xl border border-b-0 border-border bg-popover text-popover-foreground shadow-[0_-12px_40px_-12px_rgb(0_0_0/0.35)]">
    <span aria-hidden className="mx-auto mt-2 block h-1 w-10 rounded-full bg-muted-foreground/30" />
    <div className="flex items-center gap-3 px-4 pt-2 pb-3">
      {newest ? <>
        <Avatar comment={newest} />
        <p className="min-w-0 flex-1 truncate text-sm">
          <span className="font-medium">{newest.author.kind === "visitor" ? newest.author.name : "You"}</span>{" "}
          <span className="text-muted-foreground">{newest.text}</span>
        </p>
      </> : <p className="min-w-0 flex-1 truncate text-sm text-muted-foreground">No Comments yet.</p>}
      <span className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-amber-500/15 px-2.5 text-xs font-medium text-amber-700"><MessageSquareText className="size-3.5" />{open}</span>
      <span className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-muted px-2.5 text-xs font-medium"><History className="size-3.5" />v{card.number}</span>
    </div>
  </div>;
}

/** The bottom sheet, open over the Artifact: Comments, Versions and About. */
function Sheet({ card, tab, device }: { card: ArtifactCard; tab: "comments" | "versions"; device: Device }) {
  const comments = card.id === PAGE.id ? PAGE_COMMENTS : DECK_COMMENTS;
  const open = comments.filter((c) => c.state === "open").length;
  return <>
    <div aria-hidden className="absolute inset-0 z-30 bg-black/40" />
    <section aria-label="Artifact details" className={cn("absolute inset-x-0 bottom-0 z-40 mx-auto flex max-w-2xl flex-col rounded-t-3xl border border-b-0 border-border bg-popover text-popover-foreground shadow-[0_-12px_40px_-12px_rgb(0_0_0/0.35)]",
      device === "land" ? "h-[86%]" : device === "port" ? "h-[62%]" : "h-[80%]")}>
      <span aria-hidden className="mx-auto mt-2 block h-1 w-10 shrink-0 rounded-full bg-muted-foreground/30" />
      <Tabs value={tab} className="min-h-0 flex-1 gap-0">
        <div className="flex shrink-0 items-center gap-1 border-b border-border px-3 pt-1">
          <TabsList variant="line" className="h-11 min-w-0 flex-1 justify-start">
            <TabsTrigger value="comments" className="flex-none px-3 text-sm">Comments <span className="text-xs tabular-nums text-muted-foreground">{open}</span></TabsTrigger>
            <TabsTrigger value="versions" className="flex-none px-3 text-sm">Versions <span className="text-xs tabular-nums text-muted-foreground">{card.number}</span></TabsTrigger>
            <TabsTrigger value="about" className="flex-none px-3 text-sm">About</TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="comments" className="min-h-0 overflow-hidden p-4"><CommentsList comments={comments} avatar buttons={false} /></TabsContent>
        <TabsContent value="versions" className="min-h-0 overflow-hidden p-4"><VersionsList card={card} versions={DECK_VERSIONS} dense={device === "phone"} /></TabsContent>
        <TabsContent value="about" className="p-4"><AboutList card={card} /></TabsContent>
      </Tabs>
      {tab === "comments" && <CommentBox />}
    </section>
  </>;
}

function Viewer({ device, screen }: { device: Device; screen: Screen }) {
  const card = screen === "canvas" ? CANVAS : screen === "page" ? PAGE : DECK;
  const sheet = screen === "versions" ? "versions" : screen === "comments" ? "comments" : null;
  return <RanyarFrame sidebar="collapsed" topBar={false} bottomBar={false}>
    <div className="flex h-full flex-col">
      <ViewerBar card={card} device={device} />
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {card.kind === "deck" ? <Player device={device} pins={screen === "comments"} />
          : card.kind === "canvas" ? <CanvasView device={device} />
            : <div className="size-full pb-16"><PageFrame src="pricing.html" pins={PAGE_COMMENTS} /></div>}
        {sheet ? <Sheet card={card} tab={sheet} device={device} /> : <Peek card={card} />}
      </div>
    </div>
  </RanyarFrame>;
}

export function LayoutC({ screen }: { screen: Screen }) {
  const device = useDevice();
  if (!device) return null;
  if (screen === "library") return <Library device={device} />;
  return <Viewer device={device} screen={screen} />;
}
