"use client";

// Layout A, "Gallery and stage": the desktop's Artifacts page as it is. The
// library is a gallery of large thumbnail cards inside Ranyar's shell; an
// open Artifact leaves the shell for the desktop's full-screen stage, with
// its two pills on top and About, Versions, Comments and Share in a panel
// beside it, over it in portrait, and as a sheet from a dock on a phone.
import { ArrowLeft, Ellipsis, Globe, History, Info, LayoutGrid, Maximize, MessageSquarePlus, MessageSquareText, Rows3 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useNow } from "@/components/timestamp";
import { ArtifactCardLink, KindChip } from "@/components/artifacts/artifact-card";
import { Pill, SidePanel, type PanelKey } from "@/components/artifacts/stage";
import { cn } from "@/lib/utils";
import { CANVAS, CARDS, DECK, DECK_COMMENTS, DECK_VERSIONS, PAGE, PAGE_COMMENTS } from "./_data";
import {
  AboutList, CanvasStage, CommentsList, DeckStage, DockButton, KindChips, PageFrame, SearchField, ToolButton, VersionChip, VersionsList,
} from "./_parts";
import { RanyarFrame, useDevice, type Device } from "./_shell";
import type { Screen } from "./page";

const noop = () => {};

function Library() {
  const now = useNow();
  return <RanyarFrame>
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl space-y-5 p-4 md:p-6">
        <div className="flex flex-wrap items-center gap-2">
          <SearchField className="w-full lg:w-72" />
          <KindChips className="order-last w-full lg:order-none lg:w-auto lg:flex-1" />
          <ToggleGroup aria-label="Layout" variant="outline" spacing={0} value={["gallery"]} onValueChange={noop}
            className="ml-auto max-lg:hidden">
            <ToggleGroupItem value="gallery" aria-label="Gallery" className="h-9 text-muted-foreground aria-pressed:text-foreground"><LayoutGrid /></ToggleGroupItem>
            <ToggleGroupItem value="list" aria-label="List" className="h-9 text-muted-foreground aria-pressed:text-foreground"><Rows3 /></ToggleGroupItem>
          </ToggleGroup>
        </div>
        <ul className="grid grid-cols-1 gap-x-4 gap-y-5 min-[440px]:grid-cols-2 lg:grid-cols-3" aria-label="Artifacts">
          {CARDS.map((card) => <li key={card.id} className="flex min-w-0"><ArtifactCardLink card={card} now={now} className="w-full" /></li>)}
        </ul>
      </div>
    </div>
  </RanyarFrame>;
}

function Stage({ device, screen }: { device: Device; screen: Screen }) {
  const phone = device === "phone";
  const card = screen === "canvas" ? CANVAS : screen === "page" ? PAGE : DECK;
  const comments = screen === "page" ? PAGE_COMMENTS : DECK_COMMENTS;
  const panel: PanelKey | null = screen === "versions" ? "versions" : screen === "comments" ? "comments"
    : screen === "page" && device === "land" ? "comments" : null;
  const open = comments.filter((c) => c.state === "open").length;
  const tabs = [
    { key: "about" as const, label: "About", content: <AboutList card={card} /> },
    { key: "versions" as const, label: "Versions", count: card.number, content: <VersionsList card={card} versions={DECK_VERSIONS} dense={phone} /> },
    { key: "comments" as const, label: "Comments", count: open, content: <CommentsList comments={comments} selected={screen === "comments" ? "c1" : undefined} /> },
    { key: "share" as const, label: "Share", count: card.links_live, content: null },
  ];
  const content = card.kind === "deck"
    ? <DeckStage column={device !== "land"} grid={device === "port"} notes={device !== "land" || !panel} pins={screen === "comments" ? comments : undefined} />
    : card.kind === "canvas"
      ? <CanvasStage k={device === "land" ? 0.36 : 0.3} at={device === "land" ? { x: 150, y: 44 } : { x: 40, y: 40 }} list={device === "land"} pins />
      : <PageFrame src="pricing.html" pins={comments} />;
  return <div className="flex h-full flex-col gap-2 bg-muted/40 p-2 sm:gap-3 sm:p-3">
    <div className="flex min-w-0 shrink-0 flex-wrap items-center gap-2">
      <Pill className="max-w-[min(100%,34rem)] min-w-0 pr-2">
        <Button size="icon-sm" variant="ghost" className="shrink-0 rounded-full" aria-label="All Artifacts"><ArrowLeft /></Button>
        <span className="mx-1 h-5 w-px shrink-0 bg-border" aria-hidden />
        {!phone && <KindChip kind={card.kind} className="ml-1 border-transparent bg-muted" />}
        <h1 className="mx-1.5 min-w-0 truncate text-sm font-semibold tracking-tight">{card.title}</h1>
        <VersionChip number={card.number} />
      </Pill>
      {!phone && <Pill role="toolbar" aria-label="Artifact" className="ml-auto shrink-0">
        <ToolButton icon={MessageSquarePlus} label="Comment" labels={device === "land"} />
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <ToolButton icon={History} label="Versions" count={card.number} labels={device === "land"} pressed={panel === "versions"} />
        <ToolButton icon={MessageSquareText} label="Comments" count={open} tone="amber" labels={device === "land"} pressed={panel === "comments"} />
        <ToolButton icon={Globe} label="Share" count={card.links_live} tone="emerald" labels={device === "land"} />
        <ToolButton icon={Info} label="About" labels={false} />
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <Button size="icon-sm" variant="ghost" className="rounded-full" aria-label="Full screen"><Maximize /></Button>
        <Button size="icon-sm" variant="ghost" className="rounded-full" aria-label="More actions"><Ellipsis /></Button>
      </Pill>}
    </div>
    <div className="relative flex min-h-0 flex-1 gap-3">
      <div className="relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-border bg-muted/50 shadow-sm">
        <div className="relative flex min-h-0 flex-1 justify-center overflow-hidden">{content}</div>
      </div>
      {panel && !phone && <SidePanel layout={device === "land" ? "wide" : "medium"} value={panel} tabs={tabs} onChange={noop} onClose={noop} />}
    </div>
    {phone && <div className="flex shrink-0 justify-center">
      <Pill role="toolbar" aria-label="Artifact" className="max-w-full overflow-x-auto rounded-3xl">
        <DockButton icon={MessageSquarePlus} label="Comment" />
        <DockButton icon={Info} label="About" />
        <DockButton icon={History} label="Versions" count={card.number} pressed={panel === "versions"} />
        <DockButton icon={MessageSquareText} label="Comments" count={open} pressed={panel === "comments"} />
        <DockButton icon={Globe} label="Share" count={card.links_live} />
        <DockButton icon={Maximize} label="Full" />
      </Pill>
    </div>}
    {phone && panel && <SidePanel layout="phone" value={panel} tabs={tabs} onChange={noop} onClose={noop} />}
  </div>;
}

export function LayoutA({ screen }: { screen: Screen }) {
  const device = useDevice();
  if (!device) return null;
  if (screen === "library") return <Library />;
  return <div className={cn("h-full")}><Stage device={device} screen={screen} /></div>;
}
