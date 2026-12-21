// The page frame every Ranyar page renders through (ADR 0557): layout B's
// shell (shell.tsx) around layout A's page frame from the T-akyn0 prototypes
// (Artifact A-dbdje). From 768 px a page has the desktop's PageHeader, the
// desktop's page width and the desktop Card; on a phone it keeps the compact
// column it had, with its title in the top bar.
import { createContext, useContext, type ComponentProps, type ReactNode } from "react";
import { PageHeader } from "@/components/split-page";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { hint } from "./local";
import { useWidth } from "./shell";

// Every interactive element in a page is at least 44 px tall and wide, whatever
// the page's own classes say (checkboxes take their label's size).
const TARGETS = "[&_button]:min-h-11 [&_button]:min-w-11 [&_select]:min-h-11 [&_summary]:min-h-11 [&_summary]:content-center "
  + "[&_input:not([type=checkbox]):not([type=radio])]:min-h-11";

/** The desktop's page widths, named for the desktop pages that use them. */
const WIDTHS = {
  /** Recordings, Reminders, Devices and sync. */
  narrow: "max-w-4xl",
  /** Agents' Needs you. */
  medium: "max-w-5xl",
  /** Search, Agents' Live. */
  wide: "max-w-7xl",
  /** Home, the Board, Core memories, Skills, Notes, Artifacts. */
  full: "max-w-none",
  /** Chat's conversation column. */
  reading: "max-w-3xl",
} as const;
export type PageWidth = keyof typeof WIDTHS;

/** How a page uses the height:
 * - `page`, sections in a column that scrolls with the page;
 * - `conversation`, at least the page's height, so a message box at its end
 *   sits at the bottom (Ask, an open chat or agent session);
 * - `editor`, exactly the page's height, with panes that scroll on their own
 *   (Notes); the shell's scroller must not scroll it;
 * - `split`, a `page` below 1024 px; from there exactly the page's height,
 *   its body a column in which a child can take what the header and notices
 *   leave (`lg:min-h-0 lg:flex-1`) for columns that scroll on their own
 *   (Home), as the desktop's SplitPage does. */
export type PageLayout = "page" | "conversation" | "editor" | "split";

/** What the shell shows at the top of whatever page is open: a failed status
 * read, a pairing in progress. */
export const ShellNotices = createContext<ReactNode>(null);

/** A Ranyar page. With a `title`, from 768 px it opens with the desktop's
 * PageHeader: the title, its `count`, the `description` and the `actions`;
 * the top bar then keeps the title only on phones. Without one it is a
 * conversation, named in the top bar at every width. On a phone the
 * description is left out and the actions head the page. */
export function SatellitePage({ title, count, description, actions, width = "medium", layout = "page", children }: {
  title?: string; count?: number; description?: ReactNode; actions?: ReactNode;
  width?: PageWidth; layout?: PageLayout; children?: ReactNode;
}) {
  // Null while the page is exported: both headers are in the HTML, each shown by its breakpoint.
  const tablet = useWidth(768);
  const notices = useContext(ShellNotices);
  const header = !!title && tablet !== false;
  return <div className={cn(TARGETS, "mx-auto flex w-full min-w-0 flex-col", WIDTHS[width],
    layout === "conversation" && "min-h-full", layout === "editor" && "h-full", layout === "split" && "lg:h-full")}>
    {header && <PageHeader title={title} count={count} description={description} actions={actions}
      className="shrink-0 max-md:hidden" />}
    <div className={cn("min-w-0", layout === "editor" ? "flex min-h-0 flex-1 flex-col [&_textarea]:min-h-11" : cn(
      "gap-3 p-4", title ? "md:gap-4 md:px-8" : "md:px-6", header && "md:pt-0",
      layout === "conversation" ? cn("flex flex-1 flex-col", title ? "pb-8" : "pb-2") : "grid grid-cols-1 pb-8 md:pb-10",
      layout === "split" && "lg:flex lg:min-h-0 lg:flex-1 lg:flex-col lg:pb-0"))}>
      {notices}
      {actions && tablet !== true && <div className="grid gap-2 md:hidden">{actions}</div>}
      {children}
    </div>
  </div>;
}

/** A section of a page on the desktop Card, where Ranyar had its `panel`. */
export function PageCard({ className, ...props }: ComponentProps<typeof Card>) {
  return <Card {...props} className={cn("min-w-0 gap-3 px-4", className)} />;
}

/** One item of a list that opens on a tap, on the desktop Card, where Ranyar
 * had its `Row`. */
export function ItemCard({ title, meta, detail, open }: {
  title: string; meta?: string; detail?: string; open: () => void;
}) {
  return <Card className="gap-0 py-0">
    <button type="button" onClick={open}
      className="grid w-full min-w-0 gap-1 p-4 text-left outline-none hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset active:bg-muted">
      {meta && <span className={hint}>{meta}</span>}
      <strong className="font-semibold">{title}</strong>
      {detail && <span className="line-clamp-3 text-muted-foreground">{detail}</span>}
    </button>
  </Card>;
}
