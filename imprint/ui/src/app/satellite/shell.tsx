// The phone and tablet app's navigation (ADR 0537): layout B's ChatGPT
// sidebar from 1024 px, layout A's icon rail from 768 px with B's sidebar over
// the page from its menu, and layout C's bottom bar below 768 px, hidden
// inside an open chat. Markup after the T-f64vm prototypes (Artifact A-m44zz).
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type ReactNode, type RefObject } from "react";
import type { LucideIcon } from "lucide-react";
import {
  AlarmClock, ArrowLeft, Bot, ChartColumnStacked, Disc3, Ellipsis, House, Inbox, Library, Menu, MessageCircle, NotebookPen, PanelLeftClose,
  PanelLeftOpen, RefreshCw, Search, Settings as SettingsIcon, Shapes, Share2, Sparkles, SquareKanban, SquarePen, SquareTerminal, TabletSmartphone,
} from "lucide-react";
import { LogoMark } from "@/components/logo-mark";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { Area } from "@/lib/pages";
import { cn } from "@/lib/utils";
import { pageScale } from "./size";

/** The name the shell shows: the Android app is Istaryo Ranyar (T-236ps). */
export const APP_NAME = "Ranyar";

export const ICONS = {
  Home: House, Ask: MessageCircle, Search: Search, Agents: Bot, "Needs you": Inbox, Board: SquareKanban,
  Notes: NotebookPen, Recordings: Disc3, Reminders: AlarmClock, Artifacts: Shapes, "Core memories": Sparkles,
  "Skills and personas": Library, Devices: TabletSmartphone, More: Ellipsis, Shared: Share2, Tokens: ChartColumnStacked,
  Settings: SettingsIcon,
} satisfies Record<string, LucideIcon>;
export type Page = keyof typeof ICONS;

// The sidebar's short page list; New chat, Search, Devices and Settings have places of their own.
const LISTED: Page[] = ["Home", "Agents", "Needs you", "Board", "Tokens", "Notes", "Recordings", "Reminders", "Artifacts",
  "Core memories", "Skills and personas"];
// The rail's pages; its menu opens the sidebar for the rest.
const RAILED: Page[] = ["Home", "Ask", "Agents", "Needs you", "Board", "Notes"];
// The bottom bar's pages.
const BARRED: Page[] = ["Home", "Ask", "Agents", "Notes", "More"];
// What More lists, every page the bottom bar leaves out, by the desktop's
// areas in their order and each area's pages in the desktop's (lib/pages.ts).
const MORE_AREAS: [Area, Page[]][] = [
  ["Imprint", ["Search", "Core memories"]],
  ["Forge", ["Needs you", "Board", "Tokens", "Skills and personas"]],
  ["Artifacts", ["Artifacts"]],
  ["Echo", ["Reminders", "Recordings"]],
  ["Settings", ["Settings", "Devices"]],
];
export const MORE: Page[] = MORE_AREAS.flatMap(([, pages]) => pages);

/** A page that holds an open chat or session: the phone's bottom bar gives
 * it the space and a Back button returns. Ask is immersive only while a chat
 * is open, and Agents only while a session is open (ADR 0539): page.tsx
 * decides both; other pages may add themselves here. */
export const IMMERSIVE: Page[] = [];

export type Counts = { agents: number; needs: number };
export type Go = (page: Page) => void;

/** A running session in the sidebar; `active` while it is open. */
export type RunningRow = { key: string; title: string; device: string; waiting: boolean; active?: boolean; open: () => void };

/** Sync's state in a few words: the top bar's chip and the device row. */
export type SyncState = { text: string; spinning: boolean; sync: () => void };

// Navigation selects pages through `aria-current`: no links, so the
// exported page never leaves itself.
const current = (on: boolean) => (on ? "page" as const : undefined);

function Count({ n, warn }: { n: number; warn?: boolean }) {
  return <span className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-secondary px-1.5 text-[11px] font-medium tabular-nums text-secondary-foreground",
    warn && "bg-warning/15 text-warning")}>{n}</span>;
}

function SyncButton({ sync }: { sync: SyncState }) {
  return <Button variant="ghost" aria-label="Sync now" className="size-11" onClick={sync.sync}>
    <RefreshCw className={cn("size-5", sync.spinning && "animate-spin")} />
  </Button>;
}

function Item({ icon: Icon, children, active, count, warn, onClick }: {
  icon: LucideIcon; children: string; active?: boolean; count?: number; warn?: boolean; onClick: () => void;
}) {
  return <button type="button" onClick={onClick} aria-current={current(!!active)} aria-label={count ? `${children}, ${count}` : undefined}
    className="flex h-11 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-sm hover:bg-black/[0.04] aria-[current=page]:bg-black/[0.06] aria-[current=page]:font-medium dark:hover:bg-white/5 dark:aria-[current=page]:bg-white/10">
    <Icon className="size-4.5 shrink-0" aria-hidden />
    <span className="min-w-0 flex-1 truncate">{children}</span>
    {!!count && <Count n={count} warn={warn} />}
  </button>;
}

/** Layout B's sidebar: New chat, New session on a device, Search, the pages
 * with counts, running sessions on every device, chats, the device row and the gear.
 * `onCollapse` gives its header the control that folds it to icons
 * (CollapsedSidebar); `onClose` the one that closes it over the page. New
 * chat shows as current only while no kept chat is open (`chatOpen`). */
export function Sidebar({ page, go, counts, running, history, chatOpen, sync, newSession, onClose, onCollapse, className }: {
  page: Page; go: Go; counts: Counts; running: RunningRow[]; history?: ReactNode; chatOpen?: boolean; sync: SyncState;
  newSession: () => void; onClose?: () => void; onCollapse?: () => void; className?: string;
}) {
  const count = (name: Page) => name === "Agents" ? counts.agents : name === "Needs you" ? counts.needs : 0;
  return <aside className={cn("flex w-[280px] shrink-0 flex-col bg-[oklch(0.975_0_0)] dark:bg-[oklch(0.17_0_0)]", className)}>
    <div className="flex h-14 shrink-0 items-center gap-2 px-3">
      <span className="flex size-10 items-center justify-center"><LogoMark className="size-6" /></span>
      <span className="text-[15px] font-semibold tracking-tight">{APP_NAME}</span>
      <span className="flex-1" />
      {onClose && <Button variant="ghost" className="size-11" aria-label="Close menu" data-drawer-focus onClick={onClose}>
        <PanelLeftClose className="size-5" />
      </Button>}
      {onCollapse && <Button variant="ghost" className="size-11" aria-label="Collapse sidebar" title="Collapse sidebar"
        data-sidebar-toggle onClick={onCollapse}>
        <PanelLeftClose className="size-5" />
      </Button>}
    </div>
    <nav aria-label="Pages" className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
      <div className="space-y-0.5">
        <Item icon={SquarePen} onClick={() => go("Ask")} active={page === "Ask" && !chatOpen}>New chat</Item>
        <Item icon={SquareTerminal} onClick={newSession}>New session on a device</Item>
        <Item icon={Search} onClick={() => go("Search")} active={page === "Search"}>Search</Item>
      </div>
      <div className="mt-3 space-y-0.5">
        {LISTED.map(name => <Item key={name} icon={ICONS[name]} active={page === name} onClick={() => go(name)}
          count={count(name)} warn={name === "Needs you"}>{name}</Item>)}
      </div>
      <section className="mt-4" aria-label="Running">
        <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">Running</h3>
        {!running.length && <p className="px-2.5 text-xs text-muted-foreground">No sessions on your devices.</p>}
        {running.map(row => <button key={row.key} type="button" onClick={row.open} aria-current={current(!!row.active)}
          className="flex h-11 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-sm hover:bg-black/[0.04] aria-[current=page]:bg-black/[0.06] aria-[current=page]:font-medium dark:hover:bg-white/5 dark:aria-[current=page]:bg-white/10">
          <span aria-hidden className={cn("size-2 shrink-0 rounded-full", row.waiting ? "bg-warning" : "bg-success")} />
          <span className="min-w-0 flex-1 truncate">{row.title}</span>
          <span className="max-w-24 shrink-0 truncate text-xs text-muted-foreground">{row.device}</span>
        </button>)}
      </section>
      <section className="mt-4" aria-label="Chats">
        <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">Chats</h3>
        {history ?? <p className="px-2.5 text-xs leading-relaxed text-muted-foreground">
          Chats aren&apos;t kept yet: a chat lasts while Ask is open.
        </p>}
      </section>
    </nav>
    <div className="flex shrink-0 items-center gap-1 border-t border-border/70 p-2">
      <button type="button" onClick={() => go("Devices")} aria-current={current(page === "Devices")}
        className="flex h-14 min-w-0 flex-1 items-center gap-3 rounded-lg px-2.5 text-left hover:bg-black/[0.04] aria-[current=page]:bg-black/[0.06] dark:hover:bg-white/5 dark:aria-[current=page]:bg-white/10">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-foreground text-background">
          <TabletSmartphone className="size-4.5" aria-hidden />
        </span>
        <span className="min-w-0 flex-1 text-sm">
          <span className="block leading-tight font-medium">Devices</span>
          <span className="block truncate text-xs text-muted-foreground">{sync.text}</span>
        </span>
      </button>
      <Button variant="ghost" aria-label="Settings" title="Settings" aria-current={current(page === "Settings")} onClick={() => go("Settings")}
        className="size-11 aria-[current=page]:bg-black/[0.06] dark:aria-[current=page]:bg-white/10"><SettingsIcon className="size-5" /></Button>
      <SyncButton sync={sync} />
    </div>
  </aside>;
}

const badge = (counts: Counts, name: Page) => name === "Needs you" ? counts.needs : name === "Agents" ? counts.agents : 0;

/** A rail cell: the icon in a pill, its count, and its name below unless
 * `named` is off, as in the collapsed sidebar; the name and count are the
 * button's label either way. 44 px tall. */
function RailCell({ name, label = name, icon, count = 0, active, named = true, onClick }: {
  name: Page; label?: string; icon?: LucideIcon; count?: number; active: boolean; named?: boolean; onClick: () => void;
}) {
  const Icon = icon ?? ICONS[name];
  return <button type="button" onClick={onClick} aria-current={current(active)}
    aria-label={count ? `${label}, ${count}` : label} title={named ? undefined : label}
    className="group flex w-full flex-col items-center gap-1 py-1 text-[11px] text-muted-foreground aria-[current=page]:font-semibold aria-[current=page]:text-foreground">
    <span className="relative flex h-9 w-14 items-center justify-center rounded-full group-aria-[current=page]:bg-accent group-aria-[current=page]:ring-1 group-aria-[current=page]:ring-border">
      <Icon className="size-5" aria-hidden />
      {!!count && <span className={cn("absolute -top-1 right-1 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[10px] font-semibold",
        name === "Needs you" ? "bg-warning text-white dark:text-black" : "bg-foreground/70 text-background")}>{count}</span>}
    </span>
    {named && <span className="max-w-full truncate px-1">{label}</span>}
  </button>;
}

/** The sidebar folded to icons from 1024 px (T-6yd9w): the rail's cells
 * without their names, for New chat, New session, Search and every page the sidebar
 * lists, with Settings and Devices at the bottom and Expand at the top. Running sessions
 * and chats wait for the full sidebar; the top bar takes over the sync state
 * and Sync now. */
export function CollapsedSidebar({ page, go, counts, newSession, expand, className }: {
  page: Page; go: Go; counts: Counts; newSession: () => void; expand: () => void; className?: string;
}) {
  return <aside className={cn("flex w-[72px] shrink-0 flex-col items-center bg-[oklch(0.975_0_0)] dark:bg-[oklch(0.17_0_0)]", className)}>
    <div className="flex h-14 shrink-0 items-center">
      <Button variant="ghost" className="size-11" aria-label="Expand sidebar" title="Expand sidebar" data-sidebar-toggle onClick={expand}>
        <PanelLeftOpen className="size-5" />
      </Button>
    </div>
    <div className="flex min-h-0 w-full flex-1 flex-col items-center gap-1 overflow-y-auto pb-3">
      <nav aria-label="Pages" className="flex w-full flex-col items-center gap-1">
        <RailCell name="Ask" label="New chat" icon={SquarePen} named={false} active={page === "Ask"} onClick={() => go("Ask")} />
        <RailCell name="Home" label="New session on a device" icon={SquareTerminal} named={false} active={false}
          onClick={newSession} />
        <RailCell name="Search" named={false} active={page === "Search"} onClick={() => go("Search")} />
        <span aria-hidden className="my-1 h-px w-8 shrink-0 bg-border" />
        {LISTED.map(name => <RailCell key={name} name={name} named={false} count={badge(counts, name)} active={page === name}
          onClick={() => go(name)} />)}
      </nav>
      <div className="mt-auto w-full space-y-1 pt-1">
        <RailCell name="Settings" named={false} active={page === "Settings"} onClick={() => go("Settings")} />
        <RailCell name="Devices" named={false} active={page === "Devices"} onClick={() => go("Devices")} />
      </div>
    </div>
  </aside>;
}

/** Layout A's icon rail for tablet portrait, keeping the Needs-you count;
 * Menu opens the sidebar over the page. Below Menu the cells scroll, so a
 * short screen at least 768 px wide (a phone in landscape, split screen)
 * still reaches every one. */
export function Rail({ page, go, counts, openMenu, menuRef, inert, className }: {
  page: Page; go: Go; counts: Counts; openMenu: () => void; menuRef?: RefObject<HTMLButtonElement | null>;
  inert?: boolean; className?: string;
}) {
  const cell = (name: Page) => <RailCell key={name} name={name} count={badge(counts, name)} active={page === name}
    onClick={() => go(name)} />;
  return <aside inert={inert} className={cn("flex w-[84px] shrink-0 flex-col items-center border-r border-border bg-card", className)}>
    <div className="flex shrink-0 flex-col items-center gap-2 pt-3 pb-2">
      <Button ref={menuRef} variant="ghost" className="size-12 rounded-full" aria-label="Menu" onClick={openMenu}><Menu className="size-5" /></Button>
      <LogoMark className="size-6" />
    </div>
    {/* Settings and Devices sit at the bottom while there is room, and scroll with the pages when there is not. */}
    <div className="flex min-h-0 w-full flex-1 flex-col items-center gap-2 overflow-y-auto pt-2 pb-3">
      <nav aria-label="Pages" className="flex w-full flex-col items-center gap-2">{RAILED.map(name => cell(name))}</nav>
      <div className="mt-auto grid w-full gap-2">{cell("Settings")}{cell("Devices")}</div>
    </div>
  </aside>;
}

/** Layout C's bottom bar for phones, with the Needs-you badge on Home, whose
 * cards it counts. */
export function BottomBar({ page, go, counts, className }: { page: Page; go: Go; counts: Counts; className?: string }) {
  const inMore = MORE.includes(page);
  return <nav aria-label="Satellite" className={cn("grid h-16 shrink-0 grid-cols-5 border-t border-border bg-card", className)}>
    {BARRED.map(name => {
      const Icon = ICONS[name];
      const on = page === name || (name === "More" && inMore);
      const n = name === "Home" ? counts.needs : 0;
      return <button key={name} type="button" onClick={() => go(name)} aria-current={current(on)}
        aria-label={n ? `${name}, ${n} need you` : name}
        className="group flex min-w-0 flex-col items-center justify-center gap-1 text-xs text-muted-foreground aria-[current=page]:font-semibold aria-[current=page]:text-foreground">
        <span className="relative flex h-8 w-16 items-center justify-center rounded-full group-aria-[current=page]:bg-accent group-aria-[current=page]:ring-1 group-aria-[current=page]:ring-border">
          <Icon className="size-5" aria-hidden />
          {!!n && <span className="absolute -top-1 right-3 flex h-4 min-w-4 items-center justify-center rounded-full bg-warning px-1 text-[10px] font-semibold text-white dark:text-black">{n}</span>}
        </span>
        {name}
      </button>;
    })}
  </nav>;
}

/** The page's own bar: Back inside an open chat on a phone, the title, an
 * open session's `chip` (from md) and `actions`, and the sync chip and Sync
 * now wherever no full sidebar holds them: below its width, and beside it
 * collapsed (`wideSync`). On a phone the actions take the sync chip's room,
 * and Sync now stays.
 *
 * A `headed` page shows its title in its own header from 768 px (ADR 0559):
 * the bar keeps it only on phones, and beside the full sidebar, where nothing
 * else is left to show, the bar steps aside.
 *
 * The title wins over both chips (T-7jtxn): each shows only while the whole
 * title still fits beside it, and the sync chip gives way first. Devices
 * shows the sync state and Session details the session's device, so neither
 * is lost. */
export function TopBar({ title, headed, back, sync, go, wideSync, chip, actions }: {
  title: string; headed?: boolean; back?: () => void; sync: SyncState; go: Go; wideSync?: boolean; chip?: ReactNode;
  actions?: ReactNode;
}) {
  const bar = useRef<HTMLElement>(null);
  useLayoutEffect(() => { if (bar.current) giveWay(bar.current); });
  useEffect(() => {
    const header = bar.current;
    if (!header) return;
    const sizes = new ResizeObserver(() => giveWay(header));
    sizes.observe(header);
    void document.fonts?.ready.then(() => giveWay(header));
    return () => sizes.disconnect();
  }, []);
  return <header ref={bar} className={cn("relative flex h-14 shrink-0 items-center gap-1 border-b border-border/70 px-2 md:px-4 lg:border-transparent",
    headed && !wideSync && !chip && !actions && "lg:hidden")}>
    {back ? <Button data-back variant="ghost" className="size-11 md:hidden" aria-label="Back" onClick={back}><ArrowLeft className="size-5" /></Button>
      : <span className="flex size-11 shrink-0 items-center justify-center md:hidden"><LogoMark className="size-6" /></span>}
    {/* Unseen from 768 px on a headed page, it still holds the room that puts the chips at the end. */}
    <h1 className={cn("min-w-0 flex-1 truncate px-1 text-lg font-semibold tracking-tight", headed && "md:invisible")}><span data-title>{title}</span></h1>
    {chip && <Beside className="hidden md:flex">{chip}</Beside>}
    {actions && <div className="flex min-w-0 shrink items-center gap-1">{actions}</div>}
    <div className={cn("flex min-w-0 items-center gap-1", !wideSync && "lg:hidden")}>
      <Beside className={actions ? "hidden md:flex" : "flex"}>
        <button type="button" onClick={() => go("Devices")}
          className="flex h-11 items-center gap-1.5 rounded-lg px-2 text-xs text-muted-foreground hover:bg-muted">
          <TabletSmartphone className="size-4 shrink-0" aria-hidden /><span className="max-w-36 truncate">{sync.text}</span>
        </button>
      </Beside>
      <SyncButton sync={sync} />
    </div>
  </header>;
}

/** Something in the top bar that gives way to the title. `giveWay` folds it
 * with `data-folded`: it leaves the row, unseen and out of the focus order,
 * but keeps its own width there to be measured. */
function Beside({ className, children }: { className: string; children: ReactNode }) {
  return <div data-beside className={cn("shrink-0 items-center data-folded:invisible data-folded:absolute data-folded:top-0 data-folded:left-0",
    className)}>{children}</div>;
}

/** Folds the `header`'s `Beside`s that, in their order, no longer fit beside
 * its whole title, or in the bar at all where the title is unseen. The
 * outcome does not depend on which of them show: the room the title would
 * have with all folded is its width now plus that of those showing, so a
 * fold never makes one come back. */
function giveWay(header: HTMLElement) {
  const text = header.querySelector<HTMLElement>("[data-title]"), title = text?.parentElement;
  if (!text || !title) return;
  const pad = getComputedStyle(title);
  let room = title.getBoundingClientRect().width - parseFloat(pad.paddingLeft) - parseFloat(pad.paddingRight);
  const besides = [...header.querySelectorAll<HTMLElement>("[data-beside]")].map(beside => {
    const width = beside.getBoundingClientRect().width;
    // One in the row takes its row's gap as well; one hidden at this size takes nothing.
    const need = width && width + (parseFloat(getComputedStyle(beside.parentElement!).columnGap) || 0);
    if (!beside.hasAttribute("data-folded")) room += need;
    return { beside, need };
  });
  // A pixel spare, so rounding never cuts the title's last letter.
  const want = pad.visibility === "hidden" ? 0 : text.getBoundingClientRect().width + 1;
  let fits = true;
  for (const { beside, need } of besides) {
    fits = fits && room - need >= want;
    if (fits) room -= need;
    beside.toggleAttribute("data-folded", !fits);
  }
}

/** The phone's More page: every page the bottom bar leaves out, grouped by
 * the desktop's areas. */
export function MoreList({ go, counts }: { go: Go; counts: Counts }) {
  return <nav aria-label="More pages">
    <Card className="gap-1 p-1.5">
      {MORE_AREAS.map(([area, pages]) => <div key={area} role="group" aria-labelledby={"more-" + area} className="grid gap-1">
        <h2 id={"more-" + area} className="px-3 pt-3 pb-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">{area}</h2>
        {pages.map(name => {
          const Icon = ICONS[name];
          const n = name === "Needs you" ? counts.needs : 0;
          return <button key={name} type="button" onClick={() => go(name)} aria-label={n ? `${name}, ${n}` : undefined}
            className="flex h-12 items-center gap-3 rounded-xl px-3 text-left text-sm font-medium active:bg-muted">
            <Icon className="size-5 text-muted-foreground" aria-hidden /><span className="flex-1">{name}</span>
            {!!n && <Count n={n} warn />}
          </button>;
        })}
      </div>)}
    </Card>
  </nav>;
}

/** The sidebar over the page, from the rail's menu, until a page is chosen.
 * Opening moves the focus to its `data-drawer-focus` element (the sidebar's
 * Close menu); closing, by Escape, Close or a choice, gives it back to
 * `opener`. The page behind is made inert by its owner. */
export function Drawer({ children, close, opener }: {
  children: ReactNode; close: () => void; opener: RefObject<HTMLElement | null>;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [close]);
  useEffect(() => {
    dialog.current?.querySelector<HTMLElement>("[data-drawer-focus]")?.focus();
    const back = opener.current;
    return () => back?.focus();
  }, [opener]);
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Menu" className="fixed inset-0 z-40 flex lg:hidden">
    {children}
    {/* The scrim closes on a tap; keyboards and screen readers use Close menu or Escape. */}
    <button type="button" aria-hidden tabIndex={-1} className="flex-1 bg-black/40" onClick={close} />
  </div>;
}

/** Whether the page is at least `width` CSS px wide, or null while it is
 * exported: the HTML has every layout, each shown by its CSS breakpoint, and
 * once running the page keeps only the one that fits, so a phone holds no
 * hidden sidebar. */
export function useWidth(width: number): boolean | null {
  const query = `(min-width: ${width}px)`;
  return useSyncExternalStore(changed => {
    const media = window.matchMedia(query);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, () => window.matchMedia(query).matches, () => null);
}

const EDITABLE = "textarea, [contenteditable=true], input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=file])";

/** Whether a text field inside `ref` has the focus. */
export function useTyping(ref: RefObject<HTMLElement | null>) {
  const [typing, setTyping] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const editable = (target: EventTarget | null) => target instanceof HTMLElement && target.matches(EDITABLE);
    const focus = (e: FocusEvent) => setTyping(editable(e.target));
    const blur = (e: FocusEvent) => setTyping(editable(e.relatedTarget));
    element.addEventListener("focusin", focus);
    element.addEventListener("focusout", blur);
    return () => { element.removeEventListener("focusin", focus); element.removeEventListener("focusout", blur); };
  }, [ref]);
  return typing;
}

/** Keeps the shell inside what the person sees while the keyboard is open,
 * and says whether it is. Android's host pads the WebView by the keyboard's
 * inset, so the window shrinks with it; where only the visual viewport
 * shrinks, the shell takes its height and offset. Either way the focused
 * field scrolls back into view. The keyboard counts as open while the
 * visible height is under 80% of the tallest seen at this width: Android's
 * back key closes it and leaves the field focused. */
export function useKeyboard() {
  const [state, setState] = useState<{ open: boolean; height?: number; top?: number }>({ open: false });
  useEffect(() => {
    const view = window.visualViewport;
    const tallest = new Map([[window.innerWidth, window.innerHeight]]);
    let frame = 0;
    function update() {
      const zoomed = !!view && Math.abs(view.scale - pageScale()) >= 0.01;
      const tall = Math.max(tallest.get(window.innerWidth) ?? 0, window.innerHeight);
      tallest.set(window.innerWidth, tall);
      const shown = view && !zoomed ? view.height : window.innerHeight;
      const covered = !!view && !zoomed && window.innerHeight - view.height > 1;
      setState(covered && view ? { open: shown < tall * 0.8, height: Math.round(view.height), top: Math.round(view.offsetTop) }
        : { open: shown < tall * 0.8 });
      const active = document.activeElement;
      if (active instanceof HTMLElement && active.matches(EDITABLE)) {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(() => active.scrollIntoView({ block: "nearest" }));
      }
    }
    view?.addEventListener("resize", update);
    view?.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    return () => {
      cancelAnimationFrame(frame);
      view?.removeEventListener("resize", update);
      view?.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);
  const style = state.height === undefined ? undefined : { height: state.height, transform: `translateY(${state.top}px)` };
  return { open: state.open, style };
}
