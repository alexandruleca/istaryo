"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import {
  ArrowLeft, FolderDown, GitFork, History, Package, Plus, Power, PowerOff, Puzzle, RefreshCw, RotateCcw, Save, Trash2,
  TriangleAlert, Undo2, UserRound,
} from "lucide-react";
import { LAPTOP_ONLY, ON_YOUR_LAPTOP } from "@/components/core/core-row";
import { ListSkeleton } from "@/components/loaders";
import { PageHeader, PaneHeading, PaneItem, SplitPage } from "@/components/split-page";
import { Timestamp, useNow } from "@/components/timestamp";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import type { FoundSkill, SkillItem, SkillKind, SkillReport, Skills, SkillState, SkillVersion } from "@/lib/api";
import { useApi, useLocalData, type Api } from "@/lib/data-source";
import { cn } from "@/lib/utils";

const DESCRIPTION = "Skills and personas you keep once. Istaryo writes them into the folders your coding clients read, takes back edits you make there, and keeps them the same on every paired device. Built-in skills come with each Istaryo release.";
const NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const NOUN: Record<SkillKind, string> = { skill: "skill", persona: "persona" };
const KIND_HELP: Record<SkillKind, string> = {
  skill: "A skill is instructions an agent loads when its description matches the task, for example how to cut a release.",
  persona: "A persona is a role Claude Code can hand work to as a subagent, for example a careful code reviewer.",
};

type Selection = { item: string } | { found: string } | null;
type Detail = SkillItem & { files: Record<string, string>; history: SkillVersion[]; difference: string };

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
function KindIcon({ kind, className }: { kind: SkillKind; className?: string }) {
  const classes = cn("size-4 shrink-0", className);
  return kind === "skill" ? <Puzzle className={classes} aria-hidden /> : <UserRound className={classes} aria-hidden />;
}
const stateLabel: Record<SkillState, string> = { active: "Active", disabled: "Disabled", retired: "Removed" };

/** Tell the user when a change was kept but did not reach the clients. */
function reportOutcome(report: SkillReport | undefined) {
  if (report?.error) toast.error(report.error);
  else if (report?.problems?.length) toast.warning(`${report.problems.length} folder${report.problems.length === 1 ? "" : "s"} left as they were: see Skills`);
}

// What another device that edits only an item's instructions (Ranyar) says of the rest.
const INSTRUCTIONS_ONLY_NOTE = "Here you can write a skill or persona and edit its instructions. Its other files, enabling, disabling, "
  + "removing and restoring it, its earlier versions, and forking or resetting a built-in change on your laptop, which syncs them here.";

/** Skills and personas that are another device's synced copy (Ranyar, ADR 0554). */
export type RemoteSkills = {
  /** That device's page frame: its header, with the `count` and the `actions`, around `body`. */
  frame: (actions: ReactNode, body: ReactNode, count?: number) => ReactNode;
  /** The list beside the open item, as on the desktop (a landscape tablet). Otherwise the list is the page,
   * and an item opens as a page of its own whose Back returns to the list. */
  beside: boolean;
};

/** The nearest ancestor that scrolls: the page's own scroller in another device's shell. */
function scrollerOf(element: HTMLElement | null) {
  for (let node = element?.parentElement; node; node = node.parentElement) {
    const { overflowY } = getComputedStyle(node);
    if (overflowY === "auto" || overflowY === "scroll") return node;
  }
  return null;
}

/**
 * The Skills page: the skills, personas, built-in skills, those found in the
 * clients' folders and the removed ones beside the selected one's details, its
 * files and earlier versions, and writing a new one. The desktop's /skills page
 * is this, as it is.
 *
 * With `remote` (Ranyar on a tablet) they are that device's synced copy:
 * - its frame gives the header, and the list sits beside the open item only
 *   when `remote.beside`; otherwise an item opens as a page with Back;
 * - it writes a new skill or persona and edits an item's instructions at the
 *   version the page showed, as that device did before;
 * - its other files, a state, an earlier version, a fork and a reset are shown
 *   disabled, and a note says they change on the laptop;
 * - it writes into no client's folders: no Refresh, no "In your clients".
 *
 * Inside a local source it reads again when the source reports changed data,
 * waiting while a file is being edited, so the draft keeps the version it
 * began at.
 */
export function SkillsView({ remote }: { remote?: RemoteSkills }) {
  const api = useApi();
  const local = useLocalData();
  const now = useNow();
  const [data, setData] = useState<Skills | null>(null);
  const [found, setFound] = useState<FoundSkill[] | null>(null);
  const [report, setReport] = useState<SkillReport | null>(null);
  const [loadError, setLoadError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [selected, setSelected] = useState<Selection>(null);
  const [creating, setCreating] = useState<SkillKind | null>(null);
  const instructionsOnly = !!remote;
  const stacked = !!remote && !remote.beside;

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const applied = await api.applySkills();
      setData((prev) => (prev ? { ...prev, items: applied.items } : prev));
      setFound(applied.found);
      setReport(applied.report);
    } catch (e) {
      toast.error(`Could not update the clients' folders: ${message(e)}`);
    } finally { setRefreshing(false); }
  }, [api]);

  useEffect(() => {
    let live = true;
    api.getSkills().then((skills) => {
      if (!live) return;
      setData(skills);
      setReport(skills.report);
      // Another device's copy is in no client's folders: only the laptop writes them.
      if (!instructionsOnly) void refresh();
    }).catch((e) => { if (live) setLoadError(message(e)); });
    return () => { live = false; };
  }, [api, refresh, instructionsOnly]);

  const items = useMemo(() => data?.items ?? [], [data]);
  const groups = useMemo(() => {
    const mine = items.filter((i) => i.origin !== "builtin");
    return {
      skill: mine.filter((i) => i.kind === "skill" && i.state !== "retired"),
      persona: mine.filter((i) => i.kind === "persona" && i.state !== "retired"),
      builtin: items.filter((i) => i.origin === "builtin"),
      retired: mine.filter((i) => i.state === "retired"),
    };
  }, [items]);

  const changed = useCallback((item: SkillItem & { report?: SkillReport }) => {
    setData((prev) => (prev ? { ...prev, items: [...prev.items.filter((i) => i.id !== item.id), item] } : prev));
    if (item.report && !item.report.error) setReport(item.report);
    reportOutcome(item.report);
  }, []);

  /** Forking or resetting changes two items (the built-in and its fork): list them all again. */
  const reload = useCallback(async () => {
    try {
      const skills = await api.getSkills();
      setData((prev) => (prev ? { ...prev, items: skills.items } : skills));
    } catch (e) {
      toast.error(`Could not list skills: ${message(e)}`);
    }
  }, [api]);

  // A local source's changed data is read once no file is being edited, or
  // once a draft whose save was refused is reverted or left.
  const drafting = useRef(false);
  const unread = useRef(false);
  const onDraft = useCallback((dirty: boolean) => {
    drafting.current = dirty;
    if (dirty || !unread.current) return;
    unread.current = false;
    void reload();
  }, [reload]);
  const onRefused = useCallback(() => { unread.current = true; }, []);
  useEffect(() => local?.changes(() => {
    if (drafting.current) unread.current = true;
    else void reload();
  }), [local, reload]);

  // Stacked, an item opens at the top of the page with the focus on Back, and
  // Back returns to where the list was, on the item it opened. Turning the
  // tablet moves neither the page nor the focus.
  const top = useRef<HTMLDivElement>(null);
  const listed = useRef(0);
  const opened = useRef("");
  const select = (next: Selection) => {
    if (stacked && !selected) listed.current = scrollerOf(top.current)?.scrollTop ?? 0;
    if (next && "item" in next) opened.current = next.item;
    setSelected(next);
  };
  const shown = selected && "item" in selected ? selected.item : selected?.found;
  const wasShown = useRef(shown);
  useLayoutEffect(() => {
    if (wasShown.current === shown) return;
    wasShown.current = shown;
    if (!stacked) return;
    const scroller = scrollerOf(top.current);
    if (scroller) scroller.scrollTop = shown ? 0 : listed.current;
    const focus = shown ? top.current?.querySelector<HTMLElement>("[data-back]")
      : opened.current ? top.current?.querySelector<HTMLElement>(`[data-skill="${CSS.escape(opened.current)}"]`) : null;
    focus?.focus({ preventScroll: true });
  }, [stacked, shown]);

  const count = data ? groups.skill.length + groups.persona.length + groups.builtin.filter((i) => !i.fork).length : undefined;
  // Another device's frame makes every button a touch target.
  const size = remote ? "default" : "sm";
  const actions = <>
    {!remote && (
      <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={refreshing}>
        <RefreshCw className={cn(refreshing && "animate-spin")} /> Refresh
      </Button>
    )}
    <Button variant="outline" size={size} onClick={() => setCreating("persona")}><UserRound /> New persona</Button>
    <Button size={size} data-tour="skills-new" onClick={() => setCreating("skill")}><Plus /> New skill</Button>
  </>;
  const header = (
    <PageHeader title="Skills" count={count} updating={refreshing} description={DESCRIPTION} actions={actions} />
  );

  if (loadError) {
    const alert = (
      <Alert variant="destructive" className={cn(!remote && "mx-4 w-auto sm:mx-8")}>
        <TriangleAlert />
        <AlertTitle>Skills could not load</AlertTitle>
        <AlertDescription>{loadError}</AlertDescription>
      </Alert>
    );
    return remote ? remote.frame(actions, alert) : <div>{header}{alert}</div>;
  }
  if (!data) {
    const skeleton = <Skeleton className="h-64 w-full rounded-xl" />;
    if (!remote) return <SplitPage header={header} list={<ListSkeleton count={8} />} listWidth="16rem">{skeleton}</SplitPage>;
    return remote.frame(actions, (
      <div className={cn("grid min-w-0 gap-4", !stacked && BESIDE)}>
        <div className={cn(LIST_PANE, "p-1.5")}><ListSkeleton count={8} /></div>
        {!stacked && skeleton}
      </div>
    ));
  }

  const isItem = (id: string) => selected !== null && "item" in selected && selected.item === id;
  const isFound = (path: string) => selected !== null && "found" in selected && selected.found === path;
  const row = (item: SkillItem) => {
    return (
      <PaneItem key={item.id} data-skill={item.id} selected={isItem(item.id)} onClick={() => select({ item: item.id })}
        className={cn(item.state !== "active" && "text-muted-foreground")}>
        <KindIcon kind={item.kind} className="text-muted-foreground" />
        <span className="min-w-0 flex-1 truncate font-mono text-[13px]">{item.name}</span>
        {item.fork_of && <Badge variant="outline" className="h-4 px-1 text-[10px]">fork</Badge>}
        {item.origin === "builtin" && item.fork && <Badge variant="outline" className="h-4 px-1 text-[10px]">forked</Badge>}
        {item.state === "disabled" && <Badge variant="outline" className="h-4 px-1 text-[10px]">off</Badge>}
        {item.builtin_changed && <TriangleAlert className="size-3.5 shrink-0 text-amber-600" aria-label="The built-in changed since you forked it" />}
        {item.shadowed && item.origin !== "builtin" && <TriangleAlert className="size-3.5 shrink-0 text-amber-600" aria-label="Another item holds this name" />}
      </PaneItem>
    );
  };

  const list = (
    <nav aria-label="Skills and personas" data-tour="skills-list">
      <PaneHeading>Skills</PaneHeading>
      <div className="space-y-0.5">
        {groups.skill.length ? groups.skill.map(row) : <p className="px-2.5 py-1.5 text-xs text-muted-foreground">None yet</p>}
      </div>
      <PaneHeading>Personas</PaneHeading>
      <div className="space-y-0.5">
        {groups.persona.length ? groups.persona.map(row) : <p className="px-2.5 py-1.5 text-xs text-muted-foreground">None yet</p>}
      </div>
      {groups.builtin.length > 0 && (
        <>
          <PaneHeading>Built-in skills</PaneHeading>
          <div className="space-y-0.5">{groups.builtin.map(row)}</div>
        </>
      )}
      {found && found.length > 0 && (
        <>
          <PaneHeading>In your clients</PaneHeading>
          <div className="space-y-0.5">
            {found.map((f) => {
              return (
                <PaneItem key={f.path} selected={isFound(f.path)} onClick={() => select({ found: f.path })}
                  className="text-muted-foreground">
                  <KindIcon kind={f.kind} />
                  <span className="min-w-0 flex-1 truncate font-mono text-[13px]">{f.name}</span>
                  {f.problem
                    ? <TriangleAlert className="size-3.5 shrink-0 text-amber-600" aria-label="Cannot be adopted as it is" />
                    : <FolderDown className="size-3.5 shrink-0" aria-label="Can be adopted" />}
                </PaneItem>
              );
            })}
          </div>
        </>
      )}
      {groups.retired.length > 0 && (
        <>
          <PaneHeading>Removed</PaneHeading>
          <div className="space-y-0.5">{groups.retired.map(row)}</div>
        </>
      )}
    </nav>
  );

  const selectedItem = selected && "item" in selected ? items.find((i) => i.id === selected.item) : undefined;
  const selectedFound = selected && "found" in selected ? found?.find((f) => f.path === selected.found) : undefined;

  const details = selectedItem ? (
    <ItemDetails key={`${selectedItem.id}:${selectedItem.hash}:${selectedItem.state}:${selectedItem.fork ?? ""}`}
      item={selectedItem} now={now} main={data.main[selectedItem.kind]} instructionsOnly={instructionsOnly}
      problems={(report?.problems ?? []).filter((p) => pathNames(p.path, selectedItem))}
      onChanged={changed}
      onReplaced={(item) => {
        changed(item);
        select({ item: item.id });
        void reload();
      }}
      onSelect={(id) => select({ item: id })} onDraft={onDraft} onRefused={onRefused} />
  ) : selectedFound ? (
    <FoundDetails found={selectedFound} onAdopted={(item) => {
      setFound((prev) => prev?.filter((f) => f.path !== selectedFound.path) ?? prev);
      setData((prev) => (prev ? { ...prev, items: [...prev.items, item] } : prev));
      select({ item: item.id });
      void refresh();
    }} />
  ) : null;
  const overview = (
    <Overview report={report} empty={items.every((i) => i.origin === "builtin")} found={found?.length ?? 0} now={now}
      onCreate={setCreating} elsewhere={!!remote} />
  );
  const dialog = (
    <NewDialog kind={creating} onOpenChange={(open) => { if (!open) setCreating(null); }}
      maxName={data.max_name} maxDescription={data.max_description} touch={!!remote}
      onAdded={(item) => { changed(item); select({ item: item.id }); setCreating(null); }} />
  );

  if (!remote) {
    return (
      <SplitPage header={header} list={list} listWidth="16rem">
        {details ?? overview}
        {dialog}
      </SplitPage>
    );
  }
  return remote.frame(actions, (
    <>
      <p role="note" className="text-xs leading-relaxed text-muted-foreground">{INSTRUCTIONS_ONLY_NOTE}</p>
      {/* One tree in both layouts, the open item in the same place, so turning the tablet keeps its draft. */}
      <div ref={top} className={cn("grid min-w-0 gap-4", !stacked && BESIDE)}>
        {(!stacked || !details) && <div className={cn(LIST_PANE, "p-1.5")}>{list}</div>}
        <div className={cn("min-w-0 space-y-4", !stacked && "lg:min-h-0 lg:overflow-y-auto lg:pr-3")}>
          {stacked && details && (
            <Button data-back variant="ghost" className="-ml-2 text-muted-foreground" onClick={() => select(null)}>
              <ArrowLeft aria-hidden /> All skills and personas
            </Button>
          )}
          {details ?? overview}
        </div>
      </div>
      {dialog}
    </>
  ), count);
}

// Beside the list in another device's frame (from lg, as the desktop's
// SplitPage), the list and the open item take the height its header and note
// leave, and each scrolls on its own.
const BESIDE = "lg:min-h-0 lg:flex-1 lg:grid-cols-[16rem_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)] lg:gap-6 lg:pb-6";
// The desktop SplitPage's list pane.
const LIST_PANE = "min-w-0 rounded-xl bg-card ring-1 ring-foreground/10 lg:min-h-0 lg:overflow-y-auto";

/** Whether a reported path is this item's folder or file in a client. */
function pathNames(path: string, item: SkillItem) {
  const last = path.split(/[\\/]/).filter(Boolean).pop() ?? "";
  return last === item.name || last === `${item.name}.md`;
}

/** What the page shows with nothing selected. `elsewhere`, on another device,
 * which writes into no client's folders: where it keeps them instead. */
function Overview({ report, empty, found, now, onCreate, elsewhere }: {
  report: SkillReport | null; empty: boolean; found: number; now: Date; onCreate: (kind: SkillKind) => void; elsewhere: boolean;
}) {
  return (
    <>
      {empty && (
        <Empty className="rounded-xl border border-dashed border-border">
          <EmptyHeader>
            <EmptyMedia variant="icon"><Puzzle /></EmptyMedia>
            <EmptyTitle>No skills or personas yet</EmptyTitle>
            <EmptyDescription>
              {elsewhere ? "Write one here, or adopt one your laptop's clients already have there"
                : <>Write one here, or adopt one your clients already have{found ? ` (${found} found, listed on the left)` : ""}</>}.
              Istaryo then keeps it in every connected client and on every paired device.
            </EmptyDescription>
          </EmptyHeader>
          <EmptyContent className="flex-row justify-center gap-2">
            <Button size="sm" onClick={() => onCreate("skill")}><Plus /> New skill</Button>
            <Button size="sm" variant="outline" onClick={() => onCreate("persona")}><UserRound /> New persona</Button>
          </EmptyContent>
        </Empty>
      )}
      {elsewhere ? (
        <Card>
          <CardHeader>
            <CardTitle>On this device</CardTitle>
            <CardDescription>
              Kept here and synced with your paired devices, never installed into a client on this device. Your laptop
              writes them into the folders its coding clients read. Choose one to read it.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : <Card>
        <CardHeader>
          <CardTitle>Where they go</CardTitle>
          <CardDescription>
            The fewest folders that reach every connected client. A client that already reads one of them gets nothing
            more, so each skill shows up once wherever it can.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          {!report ? (
            <p className="text-muted-foreground">Not written yet.</p>
          ) : report.error ? (
            <p className="text-destructive">{report.error}</p>
          ) : report.folders.length === 0 ? (
            <p className="text-muted-foreground">
              No connected client reads skills. Connect Claude Code, Codex, Cursor, Copilot, OpenCode or Grok in Settings.
            </p>
          ) : (
            <ul className="space-y-2">
              {report.folders.map((f) => (
                <li key={`${f.kind}:${f.folder}`} className="flex flex-wrap items-baseline gap-x-2">
                  <span className="w-20 shrink-0 text-muted-foreground">{f.kind === "skill" ? "Skills" : "Personas"}</span>
                  <code className="min-w-0 break-all font-mono text-xs">{f.folder}</code>
                  <span className="text-xs text-muted-foreground">{f.clients.join(", ")}</span>
                  {report.waiting?.some((w) => w.kind === f.kind && w.folder === f.folder) ? (
                    <span className="text-xs text-muted-foreground">· written once WSL {f.distribution} runs</span>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          {report?.at ? <p className="text-xs text-muted-foreground">Last written <Timestamp seconds={report.at} now={now} /></p> : null}
        </CardContent>
      </Card>}
      {report && report.problems.length > 0 && (
        <Alert>
          <TriangleAlert />
          <AlertTitle>Left as they were</AlertTitle>
          <AlertDescription>
            <ul className="mt-1 space-y-1.5">
              {report.problems.map((p) => (
                <li key={p.path}><code className="break-all font-mono text-xs">{p.path}</code>: {p.problem}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
    </>
  );
}

/** A unified diff, its added and removed lines coloured. */
function DiffView({ text, label }: { text: string; label: string }) {
  const tone = (line: string) => (
    line.startsWith("+++") || line.startsWith("---") ? "font-semibold text-foreground"
      : line.startsWith("@@") ? "text-muted-foreground"
        : line.startsWith("+") ? "bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
          : line.startsWith("-") ? "bg-red-500/10 text-red-800 dark:text-red-300" : "");
  return (
    <pre aria-label={label} className="max-h-96 overflow-auto rounded-md border border-border bg-muted/40 py-2 font-mono text-xs leading-relaxed">
      {text.replace(/\n$/, "").split("\n").map((line, index) => (
        <span key={index} className={cn("block whitespace-pre px-3", tone(line))}>{line || " "}</span>
      ))}
    </pre>
  );
}

function ItemDetails({ item, now, main, instructionsOnly, problems, onChanged, onReplaced, onSelect, onDraft, onRefused }: {
  item: SkillItem; now: Date; problems: { path: string; problem: string }[];
  /** Its instructions: SKILL.md or PERSONA.md. */
  main: string;
  /** Another device's copy (Ranyar): only `main` edits, saved at the version shown, and the rest is the laptop's. */
  instructionsOnly: boolean;
  onChanged: (item: SkillItem & { report?: SkillReport }) => void;
  /** After a fork or a reset: the item now holding the name, to select. */
  onReplaced: (item: SkillItem & { report?: SkillReport }) => void;
  onSelect: (id: string) => void;
  /** Whether a file has unsaved edits; false again once it is left. */
  onDraft: (dirty: boolean) => void;
  /** Another device refused an edit, as its copy changed since it was shown. */
  onRefused: () => void;
}) {
  const api = useApi();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [file, setFile] = useState("");
  const [busy, setBusy] = useState(false);
  const builtin = item.origin === "builtin";

  useEffect(() => {
    let live = true;
    api.getSkill(item.id).then((loaded) => {
      if (!live) return;
      setDetail(loaded);
      setDraft(loaded.files);
      setFile(Object.keys(loaded.files)[0] ?? "");
    }).catch((e) => { if (live) setError(message(e)); });
    return () => { live = false; };
  }, [api, item.id]);

  const dirty = detail !== null && Object.keys(draft).some((path) => draft[path] !== detail.files[path]);
  useEffect(() => onDraft(dirty), [dirty, onDraft]);
  useEffect(() => () => onDraft(false), [onDraft]);

  async function run(change: Parameters<Api["changeSkill"]>[1], done: string) {
    setBusy(true);
    try {
      const result = await api.changeSkill(item.id, change);
      onChanged(result);
      toast.success(done);
    } catch (e) {
      toast.error(message(e));
      // The draft stays; reverting or leaving it reads the newer copy.
      if (instructionsOnly) onRefused();
    } finally { setBusy(false); }
  }
  // Another device's copy is edited at the version the page showed, as Ranyar always did.
  const save = () => void run(instructionsOnly ? { files: draft, hash: item.hash } : { files: draft }, `Saved ${item.name}`);

  /** Fork or reset: the other item of the name holds it afterwards. */
  async function replace(action: Api["forkSkill"], done: string) {
    setBusy(true);
    try {
      const result = await action(item.id);
      onReplaced(result);
      toast.success(done);
    } catch (e) {
      toast.error(message(e));
    } finally { setBusy(false); }
  }

  // On another device what only the laptop changes is shown disabled, and says where it changes.
  const laptop = (className?: string) => (instructionsOnly
    ? { disabled: true, focusableWhenDisabled: true, title: ON_YOUR_LAPTOP, className: cn(className, LAPTOP_ONLY.className) }
    : { disabled: busy, className });
  const resetButton = (
    <Button size="sm" variant="outline" {...laptop()}
      onClick={() => void replace(api.resetSkill, `Reset ${item.name}: your clients get the built-in again`)}>
      <Undo2 /> Reset to built-in
    </Button>
  );
  // Another device edits only the instructions.
  const readOnly = builtin || (instructionsOnly && file !== main);
  const origin = builtin ? "Ships with this Istaryo release, read-only"
    : item.fork_of ? "Fork of the built-in skill"
      : item.origin === "adopted" ? "Adopted from a client's folder" : "Written in Istaryo";

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            <KindIcon kind={item.kind} className="text-muted-foreground" />
            <span className="font-mono">{item.name}</span>
            <Badge variant={item.state === "active" ? "secondary" : "outline"}>{stateLabel[item.state]}</Badge>
            <Badge variant="outline">{item.kind === "skill" ? "Skill" : "Persona"}</Badge>
            {builtin && <Badge variant="outline"><Package aria-hidden /> Built-in</Badge>}
            {item.fork_of && <Badge variant="outline"><GitFork aria-hidden /> Fork</Badge>}
          </CardTitle>
          <CardDescription>{item.description}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-muted-foreground">
            {origin}
            {!builtin && <> · changed <Timestamp seconds={item.updated_at} now={now} /></>}
            {" "}· {item.paths.length} file{item.paths.length === 1 ? "" : "s"}
          </p>
          {item.shadowed && !builtin && (
            <p className="text-sm text-amber-700 dark:text-amber-500">
              Another {NOUN[item.kind]} with this name was made on another device before they synced, and the older one is
              the one your clients get. Rename one of them in its front matter, or remove one.
            </p>
          )}
          {builtin && item.fork ? (
            <p className="text-sm text-muted-foreground">
              Your fork replaces it in every client and on every paired device.
            </p>
          ) : builtin ? (
            <p className="text-sm text-muted-foreground">
              To change it, fork it{instructionsOnly && " on your laptop"}: your own copy then replaces it in every client and on every paired device.
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {builtin && item.fork ? (
              <>
                <Button size="sm" variant="outline" onClick={() => onSelect(item.fork!)}><GitFork /> Open your fork</Button>
                {resetButton}
              </>
            ) : item.state === "retired" ? (
              <Button size="sm" variant="outline" {...laptop()} onClick={() => void run({ state: "active" }, `Restored ${item.name}`)}>
                <RotateCcw /> Restore
              </Button>
            ) : (
              <>
                {builtin && (
                  <Button size="sm" {...laptop()}
                    onClick={() => void replace(api.forkSkill, `Forked ${item.name}: your copy replaces the built-in everywhere`)}>
                    <GitFork /> Fork
                  </Button>
                )}
                {item.state === "active" ? (
                  <Button size="sm" variant="outline" {...laptop()} onClick={() => void run({ state: "disabled" }, `Disabled ${item.name}: the clients no longer have it`)}>
                    <PowerOff /> Disable
                  </Button>
                ) : (
                  <Button size="sm" variant="outline" {...laptop()} onClick={() => void run({ state: "active" }, `Enabled ${item.name}`)}>
                    <Power /> Enable
                  </Button>
                )}
                {item.fork_of ? resetButton : !builtin && (
                  <Button size="sm" variant="outline" {...laptop("text-destructive")}
                    onClick={() => void run({ state: "retired" }, `Removed ${item.name} here and on your paired devices`)}>
                    <Trash2 /> Remove
                  </Button>
                )}
              </>
            )}
          </div>
        </CardContent>
      </Card>

      {item.builtin_changed && (
        <Alert>
          <TriangleAlert />
          <AlertTitle>This release changed the built-in {item.name}</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              It changed since you forked it. Your fork stays as you wrote it: compare the two below, and reset to take the
              built-in, or keep your fork.
            </p>
            {resetButton}
          </AlertDescription>
        </Alert>
      )}

      {detail?.difference && (
        <Card>
          <CardHeader>
            <CardTitle>Difference from the built-in</CardTitle>
            <CardDescription>
              Lines marked − are your fork&apos;s, lines marked + the built-in&apos;s in this release. Reset to built-in takes
              the built-in&apos;s.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <DiffView text={detail.difference} label={`Difference between your fork of ${item.name} and the built-in`} />
          </CardContent>
        </Card>
      )}

      {problems.map((p) => (
        <Alert key={p.path}>
          <TriangleAlert />
          <AlertTitle className="break-all font-mono text-xs">{p.path}</AlertTitle>
          <AlertDescription>{p.problem}</AlertDescription>
        </Alert>
      ))}

      <Card>
        <CardHeader>
          <CardTitle>Files</CardTitle>
          <CardDescription>
            {builtin
              ? `Read-only: it ships with Istaryo and changes only with a release. Fork it${instructionsOnly ? " on your laptop" : ""} to edit your own copy.`
              : instructionsOnly ? `Edits to ${main} here reach every paired device. Its other files change on your laptop.`
                : "Edits here reach every client and paired device. Edits made in a client's folder come back here too."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {error ? <p className="text-sm text-destructive">{error}</p> : !detail ? <Skeleton className="h-64 w-full" /> : (
            <>
              {Object.keys(draft).length > 1 && (
                <div role="tablist" aria-label="Files" className="flex flex-wrap gap-1">
                  {Object.keys(draft).map((path) => (
                    <Button key={path} role="tab" aria-selected={path === file} size="xs" variant={path === file ? "secondary" : "ghost"}
                      className="font-mono" onClick={() => setFile(path)}>
                      {path}{draft[path] !== detail.files[path] ? " •" : ""}
                    </Button>
                  ))}
                </div>
              )}
              <Textarea aria-label={file} value={draft[file] ?? ""} spellCheck={false} rows={18} readOnly={readOnly}
                className={cn("font-mono text-xs leading-relaxed", readOnly && "bg-muted/40")}
                onChange={(e) => setDraft((prev) => ({ ...prev, [file]: e.target.value }))}
                onKeyDown={(e) => {
                  if (e.key === "s" && (e.metaKey || e.ctrlKey) && dirty) { e.preventDefault(); save(); }
                }} />
              {!builtin && (
                <div className="flex gap-2">
                  <Button size="sm" disabled={!dirty || busy} onClick={save}>
                    <Save /> Save
                  </Button>
                  <Button size="sm" variant="ghost" disabled={!dirty || busy} onClick={() => setDraft(detail.files)}>Revert</Button>
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {detail && detail.history.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><History className="size-4" aria-hidden /> Earlier versions</CardTitle>
            <CardDescription>Kept on this device only, newest first.</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-border text-sm">
              {detail.history.map((v) => (
                <li key={v.hash} className="flex items-center justify-between gap-3 py-2">
                  <span>
                    Replaced <Timestamp seconds={v.replaced_at} now={now} />
                    <span className="text-muted-foreground"> · {v.paths.length} file{v.paths.length === 1 ? "" : "s"}</span>
                  </span>
                  <Button size="sm" variant="ghost" {...laptop()}
                    onClick={() => void run({ restore: v.hash }, `Restored an earlier version of ${item.name}`)}>
                    <RotateCcw /> Restore
                  </Button>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </>
  );
}

function FoundDetails({ found, onAdopted }: { found: FoundSkill; onAdopted: (item: SkillItem) => void }) {
  const api = useApi();
  const [busy, setBusy] = useState(false);
  async function adopt() {
    setBusy(true);
    try {
      const item = await api.adoptSkill(found.path, found.kind);
      toast.success(`Adopted ${item.name}: every connected client and paired device gets it`);
      onAdopted(item);
    } catch (e) {
      toast.error(message(e));
    } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <KindIcon kind={found.kind} className="text-muted-foreground" />
          <span className="font-mono">{found.name}</span>
          <Badge variant="outline">In {found.clients.join(", ") || "a client"}</Badge>
        </CardTitle>
        <CardDescription>{found.description || "No description."}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p><code className="break-all font-mono text-xs">{found.path}</code></p>
        <p className="text-muted-foreground">
          Istaryo did not write this {NOUN[found.kind]}. Adopt it to keep it in every connected client and on your paired
          devices. It stays where it is, and Istaryo manages it from then on.
        </p>
        {found.problem && <p className="text-destructive">{found.problem}</p>}
        <Button size="sm" disabled={busy || !!found.problem} onClick={() => void adopt()}><FolderDown /> Adopt</Button>
      </CardContent>
    </Card>
  );
}

function NewDialog({ kind, onOpenChange, maxName, maxDescription, touch, onAdded }: {
  kind: SkillKind | null; onOpenChange: (open: boolean) => void; maxName: number; maxDescription: number;
  /** On another device's touch screen its buttons and fields are 44 px targets, as that device's page frame makes its own. */
  touch: boolean;
  onAdded: (item: SkillItem & { report?: SkillReport }) => void;
}) {
  const api = useApi();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const shown = kind ?? "skill";
  const nameOk = NAME.test(name) && name.length <= maxName;
  const ready = nameOk && description.trim() !== "" && instructions.trim() !== "";

  async function add() {
    if (!kind) return;
    setBusy(true);
    setError("");
    try {
      const item = await api.addSkill({ kind, name, description, instructions });
      toast.success(`Added ${item.name}`);
      setName(""); setDescription(""); setInstructions("");
      onAdded(item);
    } catch (e) {
      setError(message(e));
    } finally { setBusy(false); }
  }

  return (
    <Dialog open={kind !== null} onOpenChange={onOpenChange}>
      <DialogContent className={cn("sm:max-w-xl", touch && "[&_button]:min-h-11 [&_button]:min-w-11 [&_input]:min-h-11")}>
        <DialogHeader>
          <DialogTitle>New {NOUN[shown]}</DialogTitle>
          <DialogDescription>{KIND_HELP[shown]}</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (ready) void add(); }}>
          <div className="space-y-1.5">
            <Label htmlFor="skill-name">Name</Label>
            <Input id="skill-name" value={name} autoFocus placeholder={shown === "skill" ? "cut-a-release" : "code-reviewer"}
              className="font-mono" maxLength={maxName} onChange={(e) => setName(e.target.value.toLowerCase().replace(/[\s_]+/g, "-"))} />
            <p className={cn("text-xs", name && !nameOk ? "text-destructive" : "text-muted-foreground")}>
              Lower-case letters, digits and hyphens. It names the folder or file the clients read.
            </p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="skill-description">Description</Label>
            <Textarea id="skill-description" value={description} rows={2} maxLength={maxDescription}
              placeholder={shown === "skill" ? "Cut a release: bump the version, tag it and write the notes. Use when asked to release." : "Reviews a diff for correctness bugs before it is committed."}
              onChange={(e) => setDescription(e.target.value)} />
            <p className="text-xs text-muted-foreground">Agents read this to decide when to use it: say what it does and when.</p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="skill-instructions">{shown === "skill" ? "Instructions" : "Its prompt"}</Label>
            <Textarea id="skill-instructions" value={instructions} rows={8} className="font-mono text-xs"
              onChange={(e) => setInstructions(e.target.value)} />
          </div>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={!ready || busy}><Plus /> Add {NOUN[shown]}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
