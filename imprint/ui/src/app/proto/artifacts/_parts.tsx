"use client";

// Pieces the three Artifacts prototypes share (T-crd1q). Cards and thumbnails
// are the dashboard's own (artifact-card.tsx); the deck and canvas stages,
// Versions and Comments are faithful copies of deck.tsx, canvas.tsx,
// panels.tsx and comments.tsx, drawing invented contents from
// public/proto-artifacts instead of an Artifact origin.
import type { ReactNode } from "react";
import {
  ArchiveRestore, Bookmark, BookmarkCheck, CheckCheck, ChevronDown, ChevronLeft, ChevronRight, Crosshair, Download, GitCompare, Globe, Link2,
  Maximize2, Minus, NotebookText, PanelLeft, Pencil, Play, Plus, RotateCcw, Scan, Search, Share2, Tag, Trash2, Waypoints, X, type LucideIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Timestamp, useNow } from "@/components/timestamp";
import { ArtifactThumb, authorName, kindOf, ProjectDot } from "@/components/artifacts/artifact-card";
import { Pill } from "@/components/artifacts/stage";
import type { ArtifactCard } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  BOARD_NOTE, KIND_FILTERS, kindCount, PICKED_SCREEN, SCREEN_H, SCREEN_W, SCREENS, SHOWN_SLIDE, SLIDE_NOTE, SLIDES, type Comment, type Version,
} from "./_data";

export const ASSET = "/proto-artifacts/";

/** Kind filters as touch chips, with their counts. */
export function KindChips({ selected = "", className, counts = true }: { selected?: string; className?: string; counts?: boolean }) {
  return <div role="group" aria-label="Kind" className={cn("flex min-w-0 gap-2 overflow-x-auto [scrollbar-width:none]", className)}>
    {KIND_FILTERS.map(({ kind, label }) => {
      const on = kind === selected;
      return <button key={kind || "all"} type="button" aria-pressed={on}
        className={cn("inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-sm font-medium transition-colors",
          on ? "border-foreground bg-foreground text-background" : "border-border bg-card text-foreground hover:bg-muted")}>
        {kind && (() => { const Icon = kindOf(kind).icon; return <Icon className="size-4 opacity-70" aria-hidden />; })()}
        {label}
        {counts && <span className={cn("text-xs tabular-nums", on ? "text-background/70" : "text-muted-foreground")}>{kindCount(kind)}</span>}
      </button>;
    })}
  </div>;
}

/** The search box: the dashboard's input at touch height, or Material's search bar. */
export function SearchField({ className, variant = "input", placeholder = "Search Artifacts" }: {
  className?: string; variant?: "input" | "bar"; placeholder?: string;
}) {
  if (variant === "bar") {
    return <div className={cn("flex h-12 items-center gap-3 rounded-full bg-muted px-4 text-[15px] text-muted-foreground", className)}>
      <Search className="size-5 shrink-0" aria-hidden /><span className="truncate">{placeholder}</span>
    </div>;
  }
  return <div className={cn("relative", className)}>
    <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
    <div className="flex h-11 items-center rounded-lg border border-input bg-card pl-9 text-sm text-muted-foreground">{placeholder}</div>
  </div>;
}

/** The thumbnail of one card at any size: the dashboard's ArtifactThumb in its frame. */
export function Thumb({ card, className, compact, children }: { card: ArtifactCard; className?: string; compact?: boolean; children?: ReactNode }) {
  return <span className={cn("relative block aspect-[16/10] shrink-0 overflow-hidden rounded-lg border border-border bg-muted/40", className)}>
    <ArtifactThumb id={card.id} version={card.latest} kind={card.kind} has={card.thumbnail} description={card.description} compact={compact} />
    {children}
  </span>;
}

/** One slide of the invented deck, scaled into its box by the deck itself. */
export function Slide({ n = SHOWN_SLIDE, className }: { n?: number; className?: string }) {
  return <iframe title={`Slide ${n}: ${SLIDES[n - 1]}`} src={`${ASSET}deck-roadmap.html#${n}`} tabIndex={-1}
    className={cn("pointer-events-none block size-full bg-white", className)} />;
}

/** Comment pins over a slide or page, as comments.tsx draws them. */
export function Pins({ comments, small }: { comments: Comment[]; small?: boolean }) {
  return <>
    {comments.filter((c) => c.pin && c.state === "open").map((c) => (
      <span key={c.id} style={{ left: `${c.pin!.x}%`, top: `${c.pin!.y}%` }}
        className={cn("absolute z-10 inline-flex -translate-y-full items-center justify-center rounded-full rounded-bl-sm font-semibold text-white shadow-md ring-2 ring-white",
          small ? "h-5 min-w-5 px-1 text-[10px]" : "h-7 min-w-7 px-2 text-xs",
          c.author.kind === "visitor" ? "bg-violet-600" : "bg-amber-600")}>{c.label}</span>
    ))}
  </>;
}

/** A row of slide previews, the current one ringed. */
export function SlideStrip({ className, dark, size = "w-28" }: { className?: string; dark?: boolean; size?: string }) {
  return <ol aria-label="Slides" className={cn("flex min-w-0 gap-2.5 overflow-x-auto p-3 [scrollbar-width:none]", className)}>
    {SLIDES.map((title, i) => {
      const on = i + 1 === SHOWN_SLIDE;
      return <li key={title} className={cn("shrink-0", size)}>
        <span className={cn("relative block aspect-video overflow-hidden rounded-md",
          on ? (dark ? "ring-2 ring-white ring-offset-2 ring-offset-zinc-950" : "ring-2 ring-foreground ring-offset-2 ring-offset-background")
            : dark ? "opacity-70" : "")}>
          <Slide n={i + 1} />
        </span>
        <span className={cn("mt-1.5 block truncate text-[11px]", on ? "font-semibold" : dark ? "text-zinc-400" : "text-muted-foreground")}>
          {i + 1}. {title}
        </span>
      </li>;
    })}
  </ol>;
}

/** deck.tsx's stage: the slide list, the slide, its controls and the speaker
 * notes; `column` stacks them as the desktop does below 768 px. */
export function DeckStage({ list = true, notes = true, column = false, grid = false, pins }: {
  list?: boolean; notes?: boolean; column?: boolean; grid?: boolean; pins?: Comment[];
}) {
  const listNav = list && (
    grid ? <nav aria-label="Slides" className="order-last min-h-0 flex-1 overflow-hidden border-t bg-background">
      <h2 className="flex h-11 items-center gap-2 px-4 text-sm font-semibold"><PanelLeft className="size-4" aria-hidden /> Slides</h2>
      <ol className="grid grid-cols-4 gap-x-3 gap-y-4 px-4 pb-4">
        {SLIDES.map((title, i) => <li key={title} className="min-w-0">
          <span className={cn("relative block aspect-video overflow-hidden rounded-md bg-muted",
            i + 1 === SHOWN_SLIDE && "ring-2 ring-foreground ring-offset-2 ring-offset-background")}><Slide n={i + 1} /></span>
          <span className={cn("mt-1.5 block truncate text-xs", i + 1 === SHOWN_SLIDE ? "font-semibold" : "text-muted-foreground")}>{i + 1}. {title}</span>
        </li>)}
      </ol>
    </nav> : <nav aria-label="Slides" className={cn("flex min-h-0 shrink-0 flex-col bg-background", column ? "order-last border-t" : "w-[11.5rem] border-r")}>
      {!column && <h2 className="flex h-[3.25rem] shrink-0 items-center gap-2 border-b px-4 text-sm font-semibold"><PanelLeft className="size-4" aria-hidden /> Slides</h2>}
      <ol className={cn("flex min-h-0 gap-3 overflow-hidden p-3", column ? "" : "flex-col pr-6 pl-10")}>
        {SLIDES.map((title, i) => (
          <li key={title} className={cn("relative shrink-0", column ? "w-24" : "w-full")}>
            <span className={cn("relative block aspect-video overflow-hidden rounded-md bg-muted",
              i + 1 === SHOWN_SLIDE && "ring-2 ring-foreground ring-offset-2 ring-offset-background")}><Slide n={i + 1} /></span>
            {!column && <span className={cn("absolute top-[22%] right-full mr-3 text-xs tabular-nums", i + 1 === SHOWN_SLIDE ? "font-semibold" : "text-muted-foreground")}>{i + 1}</span>}
            {!column && <span className={cn("mt-1.5 block truncate text-xs", i + 1 === SHOWN_SLIDE ? "font-semibold" : "text-muted-foreground")}>{title}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
  return <div className={cn("flex size-full", column ? "flex-col" : "flex-row")}>
    {listNav}
    <div className={cn("flex min-h-0 min-w-0 flex-col", column && notes ? "shrink" : "flex-1")}>
      <div className={cn("flex min-h-0 items-center justify-center", column ? (notes ? "aspect-video" : "flex-1") : "flex-1 p-5")}>
        <div className="flex size-full items-center justify-center [container-type:size]">
          <div className={cn("relative aspect-video w-[min(100%,177.77778cqh)] shadow-lg", !column && "overflow-hidden rounded-md")}>
            <Slide />
            {pins && <Pins comments={pins} />}
          </div>
        </div>
      </div>
      <div role="group" aria-label="Slide controls" className={cn("grid shrink-0 grid-cols-[1fr_auto_1fr] items-center gap-1 border-t bg-background", column ? "p-1.5" : "px-4 py-3")}>
        <Button variant={list ? "secondary" : "ghost"} className={cn("justify-self-start", column ? "size-10" : "h-9")} aria-label="Slides" aria-pressed={list}>
          <PanelLeft />{!column && <span>Slides</span>}
        </Button>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="icon-lg" aria-label="Previous slide"><ChevronLeft /></Button>
          <span className="text-sm text-muted-foreground tabular-nums"><strong className="text-foreground">{SHOWN_SLIDE}</strong> of {SLIDES.length}</span>
          <Button variant="outline" size="icon-lg" aria-label="Next slide"><ChevronRight /></Button>
        </div>
        <div className="flex justify-self-end">
          <Button variant="ghost" size="icon-lg" aria-label="Copy slide link"><Link2 /></Button>
          <Button variant={notes ? "secondary" : "ghost"} className={column ? "size-10" : "h-9"} aria-label="Speaker notes" aria-pressed={notes}>
            <NotebookText />{!column && <span>Notes</span>}
          </Button>
        </div>
      </div>
    </div>
    {notes && <aside aria-label="Speaker notes" className={cn("flex min-h-0 flex-col bg-background", column ? (grid ? "flex-none border-t" : "flex-1 border-t") : "w-[17rem] flex-none border-l")}>
      <div className={cn("flex shrink-0 items-center gap-2 border-b pr-2 pl-4", column ? "h-11" : "h-[3.25rem]")}>
        <NotebookText className="size-4" aria-hidden /><h2 className="flex-1 text-sm font-semibold">Speaker notes</h2>
        <Button size="icon" variant="ghost" aria-label="Hide speaker notes"><X /></Button>
      </div>
      <div className="min-h-0 overflow-hidden p-4">
        <h3 className="mb-2 text-base font-semibold tracking-tight">{SLIDES[SHOWN_SLIDE - 1]}</h3>
        <p className="text-sm leading-relaxed whitespace-pre-wrap">{SLIDE_NOTE}</p>
      </div>
    </aside>}
  </div>;
}

/** The invented canvas's board at zoom `k`, offset by `at`, with its screens,
 * the picked one outlined with Open below it, and the board note. */
export function Board({ k, at, pins, className }: { k: number; at: { x: number; y: number }; pins?: boolean; className?: string }) {
  return <div className={cn("relative size-full overflow-hidden bg-[radial-gradient(circle,var(--border)_1px,transparent_1px)] bg-size-[24px_24px]", className)}
    style={{ backgroundPosition: `${at.x}px ${at.y}px` }}>
    <div className="absolute top-0 left-0 origin-top-left" style={{ transform: `translate(${at.x}px, ${at.y}px) scale(${k})` }}>
      {SCREENS.map((s) => {
        const picked = s.id === PICKED_SCREEN;
        return <div key={s.id} className="absolute" style={{ left: s.x, top: s.y, width: SCREEN_W, height: SCREEN_H }}>
          <p className={cn("absolute bottom-full left-0 origin-bottom-left truncate pb-1.5 text-xs font-medium", picked ? "text-sky-600" : "text-muted-foreground")}
            style={{ transform: `scale(${1 / k})`, maxWidth: SCREEN_W * k }}>{s.title}</p>
          <div className="size-full overflow-hidden bg-white" style={{
            borderRadius: 8 / k, boxShadow: `0 0 0 ${1 / k}px var(--border), 0 ${6 / k}px ${22 / k}px ${-6 / k}px rgb(0 0 0 / .25)`,
            outline: picked ? `${2.5 / k}px solid #0284c7` : undefined, outlineOffset: 4 / k,
          }}>
            <iframe title={s.title} src={`${ASSET}checkout.html#${s.id}`} width={SCREEN_W} height={SCREEN_H} tabIndex={-1} className="pointer-events-none block" />
          </div>
          {picked && <div className="absolute top-full left-1/2 z-10 origin-top" style={{ transform: `translateX(-50%) scale(${1 / k}) translateY(12px)` }}>
            <Pill className="whitespace-nowrap"><Button size="xs" className="rounded-full"><Maximize2 /> Open</Button></Pill>
          </div>}
        </div>;
      })}
      {pins && <span className="absolute z-20 flex size-7 origin-top-left items-center justify-center rounded-full bg-amber-700 text-sm text-white shadow"
        style={{ left: 1410 + 300, top: 560, transform: `scale(${1 / k}) translate(-50%, -50%)` }}>1</span>}
      <p className="absolute rounded-lg border border-amber-300/70 bg-amber-100 p-4 leading-snug text-amber-950 shadow-sm"
        style={{ left: BOARD_NOTE.x, top: BOARD_NOTE.y, width: 300, fontSize: Math.min(24, Math.max(15, 11 / k)) }}>{BOARD_NOTE.text}</p>
    </div>
  </div>;
}

/** canvas.tsx's screen list: the page and its screens with small previews. */
export function ScreenList({ className, row }: { className?: string; row?: boolean }) {
  return <nav aria-label="Screens" className={cn("flex min-h-0 shrink-0 flex-col bg-background", row ? "border-t" : "w-60 border-r", className)}>
    {!row && <h2 className="flex h-12 shrink-0 items-center gap-2 border-b px-4 text-sm font-semibold"><PanelLeft className="size-4" aria-hidden /> Screens</h2>}
    <div className={cn("flex min-h-0 gap-1 overflow-hidden p-3", row ? "flex-row items-center" : "flex-col")}>
      <Button size="xs" variant="ghost" aria-current="page" className="mb-1 shrink-0 justify-start font-semibold">Checkout</Button>
      {SCREENS.map((s) => (
        <span key={s.id} aria-current={s.id === PICKED_SCREEN || undefined}
          className="flex shrink-0 items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] aria-[current]:bg-muted aria-[current]:font-semibold">
          <span className="relative h-11 w-14 shrink-0 overflow-hidden rounded-md bg-muted ring-1 ring-border">
            <iframe title={s.title} tabIndex={-1} src={`${ASSET}checkout.html#${s.id}`} width={SCREEN_W} height={SCREEN_H}
              className="pointer-events-none absolute top-0 left-1/2 max-w-none origin-top bg-white"
              style={{ transform: `translateX(-50%) scale(${Math.min(56 / SCREEN_W, 44 / SCREEN_H)})` }} />
          </span>
          <span className="min-w-0 truncate">{s.title}</span>
        </span>
      ))}
    </div>
  </nav>;
}

/** canvas.tsx's stage: the screen list beside the board, Play on top and the zoom below. */
export function CanvasStage({ k, at, list = true, listRow = false, pins }: { k: number; at: { x: number; y: number }; list?: boolean; listRow?: boolean; pins?: boolean }) {
  return <div className={cn("flex size-full", listRow ? "flex-col" : "flex-row")}>
    {list && !listRow && <ScreenList />}
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="relative min-h-0 flex-1">
        <div className="absolute top-2 right-2 z-20"><Pill>
          <Button size="icon-sm" variant="secondary" aria-label="Link arrows" className="rounded-full"><Waypoints /></Button>
          <Button size="sm" className="rounded-full"><Play /> Play</Button>
        </Pill></div>
        <Board k={k} at={at} pins={pins} />
      </div>
      <BoardControls k={k} />
    </div>
    {list && listRow && <ScreenList row className="order-last" />}
  </div>;
}

export function BoardControls({ k, className }: { k: number; className?: string }) {
  return <div role="group" aria-label="Board controls" className={cn("grid shrink-0 grid-cols-[1fr_auto_1fr] items-center gap-1 border-t bg-background px-4 py-2", className)}>
    <Button variant="secondary" className="h-9 justify-self-start" aria-label="Screens"><PanelLeft /><span>Screens</span></Button>
    <div className="flex items-center">
      <Button variant="ghost" size="icon-lg" aria-label="Zoom out"><Minus /></Button>
      <Button variant="ghost" className="w-14 px-0 font-normal text-muted-foreground tabular-nums">{Math.round(k * 100)}%</Button>
      <Button variant="ghost" size="icon-lg" aria-label="Zoom in"><Plus /></Button>
      <Button variant="ghost"><Scan /> Fit</Button>
    </div>
    <Button variant="ghost" className="h-9 justify-self-end"><Maximize2 /><span>Open screen</span></Button>
  </div>;
}

/** A page Artifact in its frame, at the frame's width. */
export function PageFrame({ src, pins, className }: { src: string; pins?: Comment[]; className?: string }) {
  return <div className={cn("relative size-full bg-white", className)}>
    <iframe title={src} src={ASSET + src} tabIndex={-1} className="pointer-events-none block size-full" />
    {pins && <Pins comments={pins} />}
  </div>;
}

/** VersionPicker's button (stage.tsx), closed. */
export function VersionChip({ number = 4, latest = true, className }: { number?: number; latest?: boolean; className?: string }) {
  return <Button size="xs" variant="secondary" className={cn("shrink-0 rounded-full font-mono", className)}>
    v{number}{latest && <span className="font-sans font-normal text-muted-foreground">· latest</span>}<ChevronDown />
  </Button>;
}

/** viewer.tsx's toolbar button: its label beside the icon when there is room. */
export function ToolButton({ icon: Icon, label, count, tone, labels = true, pressed }: {
  icon: LucideIcon; label: string; count?: number; tone?: "amber" | "emerald"; labels?: boolean; pressed?: boolean;
}) {
  return <Button size="sm" variant={pressed ? "secondary" : "ghost"} aria-pressed={pressed} className={cn("rounded-full", !labels && "px-2")}
    aria-label={count ? `${label} ${count}` : label}>
    <Icon aria-hidden />{labels && <span>{label}</span>}
    {!!count && <span aria-hidden className={cn("min-w-4 rounded-full px-1.5 text-[11px] leading-4 tabular-nums",
      tone === "amber" ? "bg-amber-500/15 text-amber-700" : tone === "emerald" ? "bg-emerald-500/15 text-emerald-700" : "bg-muted text-muted-foreground")}>{count}</span>}
  </Button>;
}

/** viewer.tsx's phone dock button: its icon over a short label. */
export function DockButton({ icon: Icon, label, count, pressed }: { icon: LucideIcon; label: string; count?: number; pressed?: boolean }) {
  return <Button size="sm" variant={pressed ? "secondary" : "ghost"} aria-pressed={pressed}
    className="relative h-12 min-w-12 flex-col gap-0.5 rounded-2xl px-2 text-[10px] font-medium" aria-label={count ? `${label} ${count}` : label}>
    <Icon className="size-4" aria-hidden /><span aria-hidden>{label}</span>
    {!!count && <span aria-hidden className="absolute top-1 right-1 min-w-4 rounded-full bg-foreground px-1 text-[9px] leading-4 tabular-nums text-background">{count}</span>}
  </Button>;
}

/** panels.tsx's Versions: every Version with its thumbnail, note, maker and actions. */
export function VersionsList({ card, versions, shown = versions[0].id, dense }: { card: ArtifactCard; versions: Version[]; shown?: string; dense?: boolean }) {
  const now = useNow();
  return <section aria-label="Versions" className="space-y-3">
    <div className="flex min-h-7 items-center justify-between gap-2">
      <h3 className="text-sm font-medium">Versions <span className="font-normal text-muted-foreground">· {versions.length}</span></h3>
      <Button size="sm" variant="outline"><GitCompare /> Compare</Button>
    </div>
    {versions.map((v) => {
      const isShown = v.id === shown;
      return <div key={v.id} aria-current={isShown || undefined}
        className={cn("flex min-w-0 gap-3 rounded-xl border p-2.5", isShown ? "border-foreground/30 bg-muted/60" : "border-border")}>
        <span className={cn("relative aspect-[16/10] shrink-0 self-start overflow-hidden rounded-md border border-border bg-muted/40", dense ? "w-20" : "w-28")}>
          <ArtifactThumb id={card.id} version={v.id} kind={card.kind} has={card.thumbnail} compact />
        </span>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-mono text-sm font-semibold">v{v.number}</span>
            {v.latest && <Badge variant="secondary">Latest</Badge>}
            {v.kept && <Badge variant="outline">Kept</Badge>}
            {v.shared && <Badge variant="outline" className="text-emerald-700"><Globe /> Shared</Badge>}
            {isShown && <span className="ml-auto text-[11px] text-muted-foreground">Showing</span>}
          </div>
          <p className="line-clamp-2 text-[13px] leading-snug">{v.note}</p>
          <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
            <span>{authorName(v.by)}</span><span aria-hidden>·</span><Timestamp seconds={v.at} now={now} />
            {v.by.device_name && <><span aria-hidden>·</span><span>{v.by.device_name}</span></>}
            {v.task && <><span aria-hidden>·</span><span>{v.task}</span></>}
            <span aria-hidden>·</span><span>{v.files} files, {v.size}</span>
          </p>
          <div className="-ml-2 flex flex-wrap gap-0.5">
            {!isShown && <Button size="xs" variant="ghost">Open</Button>}
            {!v.latest && <Button size="xs" variant="ghost"><ArchiveRestore /> Restore</Button>}
            <Button size="xs" variant="ghost">{v.kept ? <BookmarkCheck /> : <Bookmark />} {v.kept ? "Kept" : "Keep"}</Button>
            {!dense && <Button size="xs" variant="ghost"><Download /> Download</Button>}
            <Button size="xs" variant="ghost"><Share2 /> Share</Button>
          </div>
        </div>
      </div>;
    })}
  </section>;
}

function Author({ comment }: { comment: Comment }) {
  if (comment.author.kind !== "visitor") return <span className="font-medium text-foreground">You</span>;
  return <span className="flex min-w-0 flex-wrap items-center gap-1">
    <Badge variant="outline" className="border-violet-500/50 text-violet-700">Visitor via a Public link</Badge>
    <span className="truncate">“{comment.author.name}” (unverified)</span>
  </span>;
}

/** An avatar for a Comment's author: the person's initial, or the visitor's. */
export function Avatar({ comment, className }: { comment: Comment; className?: string }) {
  const visitor = comment.author.kind === "visitor";
  const name = comment.author.kind === "visitor" ? comment.author.name : "Alex";
  return <span aria-hidden className={cn("flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
    visitor ? "bg-violet-100 text-violet-700" : "bg-foreground text-background", className)}>
    {name.split(" ").map((w) => w[0]).join("").slice(0, 2)}
  </span>;
}

/** comments.tsx's list item: the pin's number, who wrote it, on which Version, when, and what to do with it. */
export function CommentItem({ comment, selected, avatar }: { comment: Comment; selected?: boolean; avatar?: boolean }) {
  const now = useNow();
  const resolved = comment.state === "resolved";
  return <li aria-label={`Comment ${comment.label}`} className={cn("flex gap-3 rounded-xl border bg-card px-3 py-2.5 shadow-xs",
    selected ? "border-foreground/40 bg-muted/60" : "border-border", resolved && "opacity-75")}>
    {avatar && <Avatar comment={comment} />}
    <div className="min-w-0 flex-1 space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        {comment.pin && !resolved
          ? <span className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded-full rounded-bl-sm px-1.5 text-[11px] font-semibold text-white",
            comment.author.kind === "visitor" ? "bg-violet-600" : "bg-amber-600")}>{comment.label}</span>
          : <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full border border-border px-1.5 text-[11px] font-semibold">{comment.label}</span>}
        <Author comment={comment} />
        <span aria-hidden>·</span><span>v{comment.number}</span>
        <span aria-hidden>·</span><Timestamp seconds={comment.at} now={now} />
      </div>
      {comment.where && <p className="text-xs text-muted-foreground">{comment.where}</p>}
      <p className="text-sm break-words whitespace-pre-wrap">{comment.text}</p>
      {(resolved || comment.addressed) && <div className="flex flex-wrap gap-1">
        {resolved && comment.resolvedAt && <Badge variant="secondary">Resolved <Timestamp seconds={comment.resolvedAt} now={now} /></Badge>}
        {comment.addressed && <Badge variant="outline">Addressed in v{comment.addressed}</Badge>}
      </div>}
      <div className="flex flex-wrap gap-1">
        {resolved ? <Button size="xs" variant="outline"><RotateCcw /> Reopen</Button> : <Button size="xs" variant="outline"><CheckCheck /> Resolve</Button>}
        <Button size="xs" variant="ghost"><Trash2 /> Delete</Button>
      </div>
    </div>
  </li>;
}

/** comments.tsx's panel: the counts, the two ways to comment, and the list. */
export function CommentsList({ comments, selected, avatar, buttons = true }: { comments: Comment[]; selected?: string; avatar?: boolean; buttons?: boolean }) {
  const open = comments.filter((c) => c.state === "open").length;
  return <section aria-label="Comments" className="space-y-3">
    <p className="text-xs text-muted-foreground">{open} open · {comments.length - open} resolved · the agent that made it reads the open ones</p>
    {buttons && <div className="grid grid-cols-2 gap-2">
      <Button size="sm" variant="outline" className="h-9"><Crosshair /> On a spot</Button>
      <Button size="sm" variant="outline" className="h-9">On the whole Artifact</Button>
    </div>}
    <ol className="space-y-2">{comments.map((c) => <CommentItem key={c.id} comment={c} selected={c.id === selected} avatar={avatar} />)}</ol>
  </section>;
}

/** A message box pinned under the Comments, as a phone would want it. */
export function CommentBox({ className, version = 4 }: { className?: string; version?: number }) {
  return <div className={cn("flex items-center gap-2 border-t bg-background p-3", className)}>
    <div className="flex h-11 min-w-0 flex-1 items-center rounded-full border border-input bg-card px-4 text-sm text-muted-foreground">
      <span className="truncate">Comment on v{version}…</span>
    </div>
    <Button variant="outline" className="size-11 rounded-full" aria-label="On a spot"><Crosshair className="size-5" /></Button>
  </div>;
}

/** panels.tsx's About, short. */
export function AboutList({ card }: { card: ArtifactCard }) {
  const now = useNow();
  return <section aria-label="About" className="space-y-4 text-sm">
    <p className="leading-relaxed text-muted-foreground">{card.description}</p>
    <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-[13px]">
      <dt className="text-muted-foreground">Kind</dt><dd>{kindOf(card.kind).label}</dd>
      <dt className="text-muted-foreground">Project</dt><dd className="flex items-center gap-1.5"><ProjectDot name={card.project} />{card.project}</dd>
      <dt className="text-muted-foreground">Made by</dt><dd>{authorName(card.created_by)}, <Timestamp seconds={card.created_at} now={now} /></dd>
      <dt className="text-muted-foreground">ID</dt><dd className="font-mono text-xs">{card.id}</dd>
    </dl>
    <div className="flex flex-wrap gap-1.5">
      <Button size="xs" variant="outline"><Pencil /> Rename</Button><Button size="xs" variant="outline"><Tag /> Tags</Button>
    </div>
  </section>;
}
