"use client";

// Ranyar's own shell around each prototype (satellite/shell.tsx): the sidebar
// from 1024 px (full or folded), the icon rail from 768 px and the bottom bar
// below, with the shell's top bar. Nothing in it does anything.
import type { ReactNode } from "react";
import { BottomBar, CollapsedSidebar, Rail, Sidebar, TopBar, useWidth, type SyncState } from "../../satellite/shell";
import { cn } from "@/lib/utils";
import { CHAT_TITLES, RUNNING } from "./_data";

const noop = () => {};
const SYNC: SyncState = { text: "Synced 2 min ago", spinning: false, sync: noop };
const COUNTS = { agents: 2, needs: 1 };

export type Device = "land" | "port" | "phone";
/** Which of the three screenshot sizes this is, from the shell's own breakpoints. */
export function useDevice(): Device | null {
  const tablet = useWidth(768), wide = useWidth(1024);
  if (tablet === null || wide === null) return null;
  return wide ? "land" : tablet ? "port" : "phone";
}

function History() {
  return <div>
    <section className="mt-2">
      <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">Today</h3>
      {CHAT_TITLES.map((title) => <button key={title} type="button"
        className="flex h-11 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-sm hover:bg-black/[0.04]">
        <span className="min-w-0 flex-1 truncate">{title}</span>
      </button>)}
    </section>
  </div>;
}

/** The page inside Ranyar's shell. `sidebar` folds it on a tablet in landscape;
 * `immersive` hides the shell; `topBar` false leaves the bar to the page. */
export function RanyarFrame({ children, title = "Artifacts", back, actions, sidebar = "full", immersive, topBar = true, bottomBar = true,
  className }: {
  children: ReactNode; title?: string; back?: boolean; actions?: ReactNode; sidebar?: "full" | "collapsed"; immersive?: boolean;
  topBar?: boolean; bottomBar?: boolean; className?: string;
}) {
  const device = useDevice();
  if (!device) return <div className="h-full bg-background" />;
  const running = RUNNING.map((r) => ({ ...r, open: noop }));
  return <div className="flex h-full min-w-0 bg-background">
    {!immersive && device === "land" && (sidebar === "collapsed"
      ? <CollapsedSidebar page="Artifacts" go={noop} counts={COUNTS} newSession={noop} expand={noop} />
      : <Sidebar page="Artifacts" go={noop} counts={COUNTS} running={running} history={<History />} sync={SYNC} newSession={noop}
        onCollapse={noop} />)}
    {!immersive && device === "port" && <Rail page="Artifacts" go={noop} counts={COUNTS} openMenu={noop} />}
    <div className="flex min-w-0 flex-1 flex-col">
      {topBar && !immersive && <TopBar title={title} back={back ? noop : undefined} sync={SYNC} go={noop} wideSync={sidebar === "collapsed"}
        actions={actions} />}
      <div className={cn("relative min-h-0 flex-1", className)}>{children}</div>
      {!immersive && device === "phone" && bottomBar && <BottomBar page="Artifacts" go={noop} counts={COUNTS} />}
    </div>
  </div>;
}
