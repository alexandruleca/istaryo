import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { ArrowLeft, ArrowUp, ChevronLeft, ChevronRight, Maximize, MessageSquarePlus, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Timestamp, useNow } from "@/components/timestamp";
import { authorName, KindChip, ProjectDot } from "@/components/artifacts/artifact-card";
import { CanvasStage, type CanvasPlace } from "@/components/artifacts/canvas";
import type { CanvasTools } from "@/components/artifacts/canvas-pins";
import { DeckStage } from "@/components/artifacts/deck";
import { FullscreenBar, fullscreenClass, useFullscreen } from "@/components/artifacts/fullscreen";
import { ArtifactTextReader, type ReadArtifactText } from "@/components/artifacts/reader";
import { VersionPicker } from "@/components/artifacts/stage";
import type { ArtifactDetail, ArtifactVersion } from "@/lib/api";
import { cn } from "@/lib/utils";
import { askHost } from "../host";
import { request, useLocal } from "../local";
import { useWidth } from "../shell";
import {
  AboutList, CodeView, CommentBox, CommentsList, DocumentView, Peek, StageNote, useEscape, VersionsList, type Opened,
} from "./details";
import { Sharing } from "./sharing";

// Ranyar's Artifact viewer (T-x3qvx), the mix the owner chose from T-crd1q's
// prototypes (A-zkqe5): the desktop's own deck and canvas stages (A) with a
// Full screen button; on a tablet in landscape, the Artifact above its
// Comments, Versions and About as tabs (B); in portrait and on a phone, a
// bar that peeks with the newest Comment and opens a bottom sheet (C). The
// Comment box stays pinned at the bottom in both.
//
// Its frames load the Version's files from the phone's own server
// (satellite_files.py, ADR 0553), in a sandbox with scripts and without the
// same origin: an Artifact cannot reach the page or its data.

/** The frames' sandbox: the page's scripts run, at an opaque origin, and nothing else. */
export const FRAME_SANDBOX = "allow-scripts";
/** The Kinds the phone frames through Imprint's viewer page (`?view`); it renders documents and code itself. */
const VIEWED = new Set(["svg", "image", "diagram"]);
/** The box the Artifact sits in above the tabs, on a tablet in landscape. */
const STAGE_HEIGHT = "h-[min(68dvh,640px)]";

type Tab = "comments" | "versions" | "about";
/** A tab as tall as a finger, its line on the list's own. */
const TAB = "h-11 flex-none px-3 text-sm group-data-horizontal/tabs:after:bottom-[-1px]";

/** The deck's and canvas's text files, read from the phone through `read/artifact`. */
const readLocal: ReadArtifactText = async (artifact, version, path) => {
  const file = await request("read/artifact", JSON.stringify({ id: artifact, version, path })) as Pick<Opened, "text">;
  return file.text;
};

/** No Comment pins on the phone yet: the canvas draws none and takes no spot. */
const NO_PINS: CanvasTools = { pins: [], commenting: false, focus: null, take: () => {}, open: () => {}, cancel: () => {} };

async function copy(text: string, what: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(`${what} copied`);
  } catch {
    toast.error(`Could not copy the ${what.toLowerCase()}`, { description: text });
  }
}

/** Where a deck's frame is: its slide and how many there are, from deck.js's own messages (ADR 0457). */
function useSlide(frame: RefObject<HTMLIFrameElement | null>, on: boolean) {
  const [slide, setSlide] = useState<{ index: number; count: number; title: string } | null>(null);
  useEffect(() => {
    if (!on) return;
    let count = 0;
    const receive = (event: MessageEvent) => {
      const data = event.data;
      if (!frame.current?.contentWindow || event.source !== frame.current.contentWindow || data?.imprint !== "deck" || data.v !== 1) return;
      if (data.type === "ready" && Array.isArray(data.slides) && Number.isInteger(data.index) && data.slides[data.index]) {
        count = data.slides.length;
        setSlide({ index: data.index, count, title: String(data.slides[data.index].title ?? "").slice(0, 80) });
      } else if (data.type === "slide" && Number.isInteger(data.index) && count) {
        setSlide({ index: data.index, count, title: String(data.title ?? "").slice(0, 80) });
      }
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [frame, on]);
  const go = (index: number) => frame.current?.contentWindow?.postMessage({ imprint: "deck", v: 1, type: "go", index }, "*");
  return { slide, go };
}

/** The phone's server gives where a Version is shown as a path; the stages
 * build each screen's address from it as the desktop does, so it is made whole. */
function whole(opened: Opened | undefined): Opened | undefined {
  if (!opened?.versions) return opened;
  return { ...opened, versions: opened.versions.map((v) => v.view ? { ...v, view: new URL(v.view, window.location.href).href } : v) };
}

/** The open Artifact, at its latest Version or at the `initial` one a link named. `close` goes back to the library,
 * or to the page named by `back` ("Back to Home") when it was opened from there. */
export function ArtifactViewer({ id, initial, close, back = "All Artifacts" }: {
  id: string; initial?: string; close: () => void; back?: string;
}) {
  // The Version opened; the latest, as it changes, until the person opens another.
  const [version, setVersion] = useState(initial);
  const local = useLocal<Opened>("artifact", version ? { id, version } : { id }, "sync");
  // While another Version loads, the one shown stays.
  const [kept, setKept] = useState<Opened>();
  if (local.data && local.data !== kept) setKept(local.data);
  const opened = useMemo(() => whole(local.data ?? kept), [local.data, kept]);
  // Visitors' Comments are seen here, those that arrive while it is open too: Android takes their notification back (ADR 0700).
  useEffect(() => { if (local.data) askHost("looked-at", "artifact:" + local.data.id); }, [local.data]);
  const wide = useWidth(1024);
  const now = useNow();
  const root = useRef<HTMLElement>(null);
  const [tab, setTab] = useState<Tab>("comments");
  const [sheet, setSheet] = useState(false);
  const [playing, setPlaying] = useState(false);
  const fullscreen = useFullscreen(root, () => playing || sheet);
  const commentInput = useRef<HTMLTextAreaElement>(null);
  // What the stage keeps across Versions, as the desktop's viewer does: the slide, the deck's panels, the place on a canvas.
  const frame = useRef<HTMLIFrameElement>(null);
  const lastSlide = useRef<string | null>(null);
  // The speaker notes open beside the slide where there is room, as on the desktop; below the slide on a phone they would hide it.
  const [deckPanels, setDeckPanels] = useState(() => ({ list: true, notes: typeof window !== "undefined" && window.matchMedia("(min-width: 1024px)").matches }));
  const canvasPlace = useRef<CanvasPlace | null>(null);
  const shown = opened?.versions?.find((v) => v.id === opened.version);
  const deck = useSlide(frame, shown?.kind === "deck" && !!shown.view);
  const opener = useRef<HTMLElement | null>(null);
  const openTab = (next: Tab) => {
    setTab(next);
    if (wide || sheet) return;
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSheet(true);
  };
  const closeSheet = () => {
    setSheet(false);
    requestAnimationFrame(() => { if (opener.current?.isConnected) opener.current.focus({ preventScroll: true }); });
  };
  const comment = () => {
    openTab("comments");
    requestAnimationFrame(() => commentInput.current?.focus());
  };
  const openVersion = (next: ArtifactVersion | undefined) => {
    setVersion(next && next.id !== opened?.latest ? next.id : undefined);
    if (sheet) closeSheet();
  };
  useEscape(sheet, closeSheet);

  const header = (
    <header className="flex h-14 shrink-0 items-center gap-1.5 border-b border-border/70 bg-background px-2 md:px-3">
      <Button data-back variant="ghost" className="size-11" aria-label={back} onClick={close}><ArrowLeft className="size-5" /></Button>
      {opened && shown && <>
        <KindChip kind={shown.kind} className="border-transparent bg-muted max-md:hidden" />
        <h2 className="min-w-0 truncate text-[15px] font-semibold tracking-tight md:text-base" title={opened.title}>{opened.title}</h2>
        <VersionPicker artifact={{ ...opened, workspace: "", links: [] } satisfies ArtifactDetail} shown={shown} now={now} onOpen={openVersion} />
        <span className="flex-1" />
        <Button variant="ghost" className="h-11 rounded-full max-md:w-11 max-md:px-0" aria-label="Comment" onClick={comment}>
          <MessageSquarePlus className="size-5" /><span className="max-md:hidden">Comment</span>
        </Button>
        <Sharing opened={opened} shown={shown} now={now} reload={local.reload} />
        <Button variant="ghost" className="h-11 rounded-full max-lg:w-11 max-lg:px-0" aria-label="Full screen" onClick={fullscreen.enter}>
          <Maximize className="size-5" /><span className="max-lg:hidden">Full screen</span>
        </Button>
      </>}
    </header>
  );

  if (!opened || !shown) {
    return (
      <section data-artifact-viewer aria-label="Artifact" className="flex h-full min-h-0 flex-col bg-background">
        {header}
        <div className="p-4">{local.notice}</div>
      </section>
    );
  }

  const latest = shown.id === opened.latest;
  const stage = (
    <StageBox mode={fullscreen.mode} className={cn(!fullscreen.mode && (wide ? STAGE_HEIGHT : "min-h-0 flex-1"))}
      bar={fullscreen.mode && (
        <FullscreenBar title={opened.title} version={shown.number} mode={fullscreen.mode} open={opened.discussion.open}
          onComments={() => { fullscreen.exit(); openTab("comments"); }} onExit={fullscreen.exit} />
      )}>
      <ArtifactTextReader.Provider value={readLocal}>
        {shown.kind === "deck" && shown.view ? (
          <DeckStage key={shown.id} artifact={opened.id} version={shown} frame={frame} lastSlide={lastSlide} panels={deckPanels} onPanels={setDeckPanels}
            sandbox={FRAME_SANDBOX} full={!!fullscreen.mode} busy={false} onExit={fullscreen.exit} onCopy={(url) => void copy(url, "Slide link")}>
            <Frame frame={frame} src={shown.view} title={`${opened.title}, v${shown.number}`} />
          </DeckStage>
        ) : shown.kind === "canvas" && shown.view ? (
          <CanvasStage key={shown.id} tools={NO_PINS} artifact={opened.id} version={shown} sandbox={FRAME_SANDBOX} full={!!fullscreen.mode}
            placeRef={canvasPlace} onPlaying={setPlaying} />
        ) : <Shown key={shown.id} opened={opened} shown={shown} />}
      </ArtifactTextReader.Provider>
    </StageBox>
  );
  const notice = "flex shrink-0 flex-wrap items-center justify-center gap-x-2 gap-y-1 border-b border-amber-500/30 bg-amber-50 px-3 py-1 text-xs text-amber-950 dark:bg-amber-950/50 dark:text-amber-100";
  const older = opened.absent ? (
    <p role="status" className={cn(notice, "py-2")}>The Version this link names is not on this device yet. This is the latest here, v{shown.number}.</p>
  ) : !latest && (
    <div role="status" className={notice}>
      <span>You are looking at v{shown.number}. The latest is v{opened.number}.</span>
      <Button size="sm" variant="outline" className="h-11 rounded-full" onClick={() => openVersion(undefined)}>Open the latest</Button>
    </div>
  );
  const commentBox = <CommentBox artifact={opened.id} version={opened.version} number={shown.number} done={local.reload} inputRef={commentInput} />;
  const lists: Record<Tab, ReactNode> = {
    comments: <CommentsList discussion={opened.discussion} now={now} />,
    versions: <VersionsList opened={opened} now={now} onOpen={openVersion} />,
    about: <AboutList opened={opened} shown={shown} now={now} />,
  };
  const triggers = (
    <TabsList variant="line" className="h-auto w-full min-w-0 justify-start gap-0 border-b p-0">
      <TabsTrigger value="comments" className={TAB}>
        Comments{!!opened.discussion.open && <span className="text-xs tabular-nums text-muted-foreground">{opened.discussion.open}</span>}
      </TabsTrigger>
      <TabsTrigger value="versions" className={TAB}>
        Versions <span className="text-xs tabular-nums text-muted-foreground">{opened.versions.length}</span>
      </TabsTrigger>
      <TabsTrigger value="about" className={TAB}>About</TabsTrigger>
    </TabsList>
  );

  if (wide) {
    // B: the Artifact on top of one scrolling page, then what it is and its tabs; the Comment box under them.
    return (
      <section ref={root} data-artifact-viewer data-layout="tabs" aria-label="Artifact" className="flex h-full min-h-0 flex-col bg-background">
        {header}
        {older}
        <Detail opened={opened} shown={shown} stage={stage} deck={deck} now={now}>
          <Tabs value={tab} onValueChange={(next) => setTab(next as Tab)} className="gap-3">
            {triggers}
            {(Object.keys(lists) as Tab[]).map((key) => <TabsContent key={key} value={key}>{lists[key]}</TabsContent>)}
          </Tabs>
        </Detail>
        {tab === "comments" && commentBox}
      </section>
    );
  }
  // C: the Artifact fills the page above a bar that peeks with the newest Comment and opens the sheet.
  return (
    <section ref={root} data-artifact-viewer data-layout="sheet" aria-label="Artifact" className="flex h-full min-h-0 flex-col bg-background">
      {header}
      {older}
      <div className="relative flex min-h-0 flex-1 flex-col">
        <div inert={sheet} className="flex min-h-0 flex-1 flex-col">
          {stage}
          <Peek opened={opened} shown={shown} onOpen={openTab} />
        </div>
        {sheet && (
          <>
            <button type="button" aria-label="Close the details" tabIndex={-1} className="absolute inset-0 z-30 cursor-default bg-black/40" onClick={closeSheet} />
            <section role="dialog" aria-modal="true" aria-label="Artifact details" ref={(element) => {
              if (element && !element.contains(document.activeElement)) element.focus({ preventScroll: true });
            }} tabIndex={-1}
              className="absolute inset-x-0 bottom-0 z-40 mx-auto flex h-[80%] max-w-2xl flex-col rounded-t-3xl border border-b-0 border-border bg-popover text-popover-foreground shadow-[0_-12px_40px_-12px_rgb(0_0_0/0.35)] md:h-[62%]">
              <div className="flex shrink-0 items-center gap-1 px-3 pt-1">
                <span aria-hidden className="absolute top-2 left-1/2 h-1 w-10 -translate-x-1/2 rounded-full bg-muted-foreground/30" />
                <Tabs value={tab} onValueChange={(next) => setTab(next as Tab)} className="min-w-0 flex-1 gap-0 pt-2">{triggers}</Tabs>
                <Button variant="ghost" className="size-11 shrink-0" aria-label="Close the details" onClick={closeSheet}><X className="size-5" /></Button>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">{lists[tab]}</div>
              {tab === "comments" && commentBox}
            </section>
          </>
        )}
      </div>
    </section>
  );
}

/** The box the Artifact is shown in; while full, it covers the screen with the bar to leave. */
function StageBox({ mode, className, bar, children }: {
  mode: ReturnType<typeof useFullscreen>["mode"]; className?: string; bar: ReactNode; children: ReactNode;
}) {
  return (
    <div data-stage data-fullscreen={mode ?? undefined}
      className={cn("relative flex min-w-0 shrink-0 flex-col overflow-hidden bg-muted/50", mode && "bg-background", fullscreenClass(mode), className)}>
      <div className="relative flex min-h-0 flex-1 justify-center overflow-hidden">
        {children}
        {bar}
      </div>
    </div>
  );
}

/** B's detail: the stage in a rounded box, the description and who made it, then the tabs. A deck's slide stays in
 * reach in a bar at the top while the person reads further down. */
function Detail({ opened, shown, stage, deck, now, children }: {
  opened: Opened; shown: ArtifactVersion; stage: ReactNode; deck: ReturnType<typeof useSlide>; now: Date; children: ReactNode;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const top = useRef<HTMLDivElement>(null);
  const [away, setAway] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setAway(!entry.isIntersecting), { root: scroller.current, threshold: 0.15 });
    observer.observe(top.current!);
    return () => observer.disconnect();
  }, []);
  const back = () => scroller.current?.scrollTo({ top: 0, behavior: "smooth" });
  return (
    <div ref={scroller} data-artifact-detail className="relative min-h-0 flex-1 overflow-y-auto">
      {away && <MiniBar opened={opened} shown={shown} deck={deck} onBack={back} />}
      <div className="mx-auto max-w-5xl space-y-4 p-4">
        <div ref={top} className="overflow-hidden rounded-2xl border border-border shadow-sm">{stage}</div>
        <div className="space-y-1.5 px-1">
          <p className="text-sm leading-relaxed text-muted-foreground">{opened.description}</p>
          <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            <ProjectDot name={opened.project} /><span>{opened.project ?? "No project"}</span><span aria-hidden>·</span>
            <span>{authorName(shown.by)}</span><span aria-hidden>·</span><Timestamp seconds={shown.at} now={now} />
          </p>
        </div>
        {children}
      </div>
    </div>
  );
}

/** The mini player: what is shown, and for a deck its slide with Previous and Next, while the stage is scrolled away. */
function MiniBar({ opened, shown, deck, onBack }: {
  opened: Opened; shown: ArtifactVersion; deck: ReturnType<typeof useSlide>; onBack: () => void;
}) {
  const slide = shown.kind === "deck" ? deck.slide : null;
  return (
    <div className="sticky top-0 z-20 border-b border-border bg-background/95 backdrop-blur" data-mini-player>
      <div className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-2">
        <KindChip kind={shown.kind} className="border-transparent bg-muted" />
        <span className="min-w-0 flex-1">
          {slide ? <>
            <span className="block text-xs text-muted-foreground">Slide {slide.index + 1} of {slide.count}</span>
            <span className="block truncate text-sm font-medium">{slide.title}</span>
          </> : <span className="block truncate text-sm font-medium">{opened.title}</span>}
        </span>
        {slide && <>
          <Button variant="outline" size="icon-lg" className="size-11" aria-label="Previous slide" disabled={!slide.index} onClick={() => deck.go(slide.index - 1)}><ChevronLeft /></Button>
          <Button variant="outline" size="icon-lg" className="size-11" aria-label="Next slide" disabled={slide.index === slide.count - 1} onClick={() => deck.go(slide.index + 1)}><ChevronRight /></Button>
        </>}
        <Button variant="ghost" className="h-11" onClick={onBack}><ArrowUp /> Show the Artifact</Button>
      </div>
    </div>
  );
}

/** A Version in its sandboxed frame, from the phone's own server. */
function Frame({ frame, src, title }: { frame?: RefObject<HTMLIFrameElement | null>; src: string; title: string }) {
  return <iframe ref={frame} src={src} title={title} sandbox={FRAME_SANDBOX} referrerPolicy="no-referrer" className="block size-full bg-white" />;
}

/** Any other Kind: a page in its frame, a drawing, picture or diagram in Imprint's viewer page, a document or code
 * rendered here. */
function Shown({ opened, shown }: { opened: Opened; shown: ArtifactVersion }) {
  const title = `${opened.title}, v${shown.number}`;
  if (shown.pruned || !shown.view) return <StageNote>v{shown.number} was pruned: only its line in the history is left.</StageNote>;
  if (shown.kind === "demo") return <StageNote>A Demo plays on your laptop, in Istaryo&apos;s Artifacts.</StageNote>;
  if (shown.kind === "document" || shown.kind === "code") {
    if (opened.text === null) return <StageNote>This file has no text to show.</StageNote>;
    return shown.kind === "document" ? <DocumentView text={opened.text} /> : <CodeView text={opened.text} path={opened.path} />;
  }
  return <Frame src={VIEWED.has(shown.kind) ? `${shown.view}?view` : shown.view} title={title} />;
}
