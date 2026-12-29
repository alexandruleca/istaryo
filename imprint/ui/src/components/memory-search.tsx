"use client";

import { useUiMode } from "@/lib/ui-mode";
import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { ArrowLeft, Network, SearchIcon } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button, buttonVariants } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Alert } from "@/components/ui/alert";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Kbd } from "@/components/ui/kbd";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useApi, type Api } from "@/lib/data-source";
import { CardGridSkeleton, Spinner } from "@/components/loaders";
import { ChunkDialog } from "@/components/chunk-dialog";
import { SourceReader, type ReaderTarget } from "@/components/source-reader";
import type { MemoryNode } from "@/lib/types";
import { cn } from "@/lib/utils";
import { searchHref } from "@/app/graph/_components/graph-search";

// "All types" is no type filter; Base UI keeps null for "nothing selected".
const TYPES = [
  { value: null, label: "All types" },
  ...["decision", "pattern", "finding", "bug", "architecture", "milestone"].map((value) => ({ value, label: value })),
];
const MODES = [
  { value: "hybrid", label: "Semantic + exact terms" },
  { value: "semantic", label: "Semantic only" },
];

/** What a search answered: memory nodes, and from a device's own data source whatever it says beside them. */
export type SearchAnswer = Awaited<ReturnType<Api["searchMemories"]>>;

/** What the page shows: the query, the filters and the last search's results. */
export type KeptSearch = {
  query: string; project: string; type: string; mode: "hybrid" | "semantic";
  submitted: string; results: MemoryNode[]; answer: SearchAnswer | null;
};

/** Searching a memory that is on another device: Ranyar's, a paired laptop's over the live link (ADRs 0549, 0551). */
export type RemoteSearch = {
  /** Renders an answer that is not memory nodes in place of the results (Ranyar's own exact matches without a
   * laptop, or an older laptop's text); null when the answer is memory nodes. */
  other: (answer: SearchAnswer) => ReactNode;
  /** What the page showed when the person left it, to show again: Ranyar's Back from an Artifact among the matches. */
  kept?: KeptSearch;
  /** Told what the page shows whenever that changes, so it can be given back as `kept`. */
  keep?: (search: KeptSearch) => void;
};

/** True from the desktop's lg breakpoint, where the details stand beside the results. */
const beside = () => window.matchMedia("(min-width: 64rem)").matches;

/**
 * The Search page's body: the query and filters, the results and the details
 * of the selected one. The desktop's /search page is this, as it is.
 *
 * With `remote` (Ranyar) the memory searched is another device's:
 * - the page frame around it gives the header and the width, and the query
 *   box waits for a tap, since a phone's keyboard would cover the page;
 * - a result carries a snippet, so selecting one reads the memory from the
 *   device that found it (`api.getMemory`) for the details;
 * - below lg a result opens its details as their own page, with Back;
 * - it offers none of that device's own pages: no graph, no source reader,
 *   nothing to index;
 * - it can start from what it showed before the person left it (`kept`);
 * - the full memory's dialog closes with a Close a finger can tap.
 */
export function MemorySearch({ remote }: { remote?: RemoteSearch }) {
  const api = useApi();
  const kept = remote?.kept;
  const [query, setQuery] = useState(kept?.query ?? "");
  const [project, setProject] = useState(kept?.project ?? "");
  const [workspace, setWorkspace] = useState("");
  const [type, setType] = useState(kept?.type ?? "");
  const [mode, setMode] = useState<"hybrid" | "semantic">(kept?.mode ?? "hybrid");
  const [results, setResults] = useState<MemoryNode[]>(kept?.results ?? []);
  const [answer, setAnswer] = useState<SearchAnswer | null>(kept?.answer ?? null);
  const [submitted, setSubmitted] = useState(kept?.submitted ?? "");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<MemoryNode | null>(null);
  const [chunk, setChunk] = useState<MemoryNode | null>(null);
  const [reading, setReading] = useState<ReaderTarget | null>(null);
  const [opening, setOpening] = useState(false);
  // Remote: the selected result's memory as its device sent it, and whether a tap opened it (below lg, its own page).
  const [memory, setMemory] = useState<{ node?: MemoryNode; error?: string } | null>(null);
  const [opened, setOpened] = useState(false);
  const request = useRef<AbortController | null>(null);
  const detailRequest = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const details = useRef<HTMLElement>(null);
  const { simple } = useUiMode();

  const keep = remote?.keep;
  useEffect(() => {
    keep?.({ query, project, type, mode, submitted, results, answer });
  }, [keep, query, project, type, mode, submitted, results, answer]);

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key === "k") {
        event.preventDefault();
        input.current?.focus();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => { window.removeEventListener("keydown", shortcut); request.current?.abort(); detailRequest.current?.abort(); };
  }, []);

  async function doSearch(event: React.FormEvent) {
    event.preventDefault();
    await run(query.trim(), { project: project.trim(), type, mode, workspace });
  }

  async function run(text: string, filters: { project: string; type: string; mode: "hybrid" | "semantic"; workspace: string }) {
    if (!text) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    detailRequest.current?.abort();
    setLoading(true);
    setOpening(false);
    setError("");
    setSelected(null);
    setOpened(false);
    setMemory(null);
    setResults([]);
    setAnswer(null);
    setSubmitted(text);
    try {
      const data = await api.searchMemories(text, { ...filters, signal: controller.signal });
      if (controller.signal.aborted) return;
      setResults(data.nodes);
      setAnswer(data);
      // Below lg a remote result's details are their own page, opened by a tap.
      if (!remote || beside()) select(data.nodes[0] ?? null);
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Search failed. Please retry.");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  // The graph's results link here with ?q= and its filters: search at once,
  // after the first render (the page is prerendered without an address).
  const runFromAddress = useEffectEvent(run);
  useEffect(() => {
    const handoff = new URLSearchParams(window.location.hash.slice(1));
    const params = handoff.has("q") ? handoff : new URLSearchParams(window.location.search);
    const q = params.get("q")?.trim();
    if (!q) return;
    const given = { project: params.get("project") ?? "", type: params.get("type") ?? "",
      mode: params.get("mode") === "semantic" ? "semantic" as const : "hybrid" as const,
      workspace: params.get("workspace") ?? "" };
    const timer = setTimeout(() => {
      setQuery(q); setProject(given.project); setType(given.type); setMode(given.mode); setWorkspace(given.workspace);
      void runFromAddress(q, given);
    }, 0);
    return () => clearTimeout(timer);
  }, []);

  function select(node: MemoryNode | null, tapped = false) {
    detailRequest.current?.abort();
    setOpening(false);
    setSelected(node);
    if (!remote) return;
    setOpened(tapped);
    if (node) void read(node);
    else setMemory(null);
  }

  // Remote: the memory itself, from the device that found it; the result has only a snippet.
  async function read(node: MemoryNode) {
    const controller = new AbortController();
    detailRequest.current = controller;
    setMemory({});
    try {
      const found = await api.getMemory(node.id, controller.signal);
      if (!controller.signal.aborted) setMemory({ node: found });
    } catch (cause) {
      if (!controller.signal.aborted) setMemory({ error: cause instanceof Error ? cause.message : "Could not open this memory." });
    }
  }

  // Below lg an opened result's details take the page, from their top; Back returns to the result.
  const isRemote = !!remote;
  useEffect(() => {
    if (!isRemote || beside()) return;
    if (opened) details.current?.scrollIntoView({ block: "start" });
    else details.current?.parentElement?.querySelector("[aria-pressed=true]")?.scrollIntoView({ block: "center" });
  }, [opened, isRemote]);

  async function openFull() {
    if (!selected || opening) return;
    if (remote) {
      if (memory?.node) setChunk(memory.node);
      return;
    }
    detailRequest.current?.abort();
    const controller = new AbortController();
    detailRequest.current = controller;
    setOpening(true);
    setError("");
    try {
      const memory = await api.getMemory(selected.id, controller.signal, workspace);
      if (!controller.signal.aborted) setChunk(memory);
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Could not open this memory.");
    } finally {
      if (!controller.signal.aborted) setOpening(false);
    }
  }

  // Remote, below lg: an opened result's details are the page.
  const away = remote && opened ? "max-lg:hidden" : "";
  const other = remote && answer && !loading ? remote.other(answer) : null;
  const content = remote ? memory?.node?.content : selected?.content;
  return (
    <div className={remote ? "space-y-5" : "p-4 sm:p-8 space-y-5 max-w-7xl mx-auto"}>
      {!remote && <header>
        <h1 className="text-2xl font-bold">Search your memory</h1>
        {workspace && <p className="mt-1 text-sm text-muted-foreground">Workspace <strong>{workspace}</strong></p>}
        <p className="text-sm text-muted-foreground mt-1">{simple ? "Find something you worked on or talked about. Type a few words, a name or a file name." : "Find decisions, code and prior work. Use a phrase, symbol or filename."} <Kbd>Ctrl / ⌘ K</Kbd></p>
      </header>}
      <form onSubmit={doSearch} className={cn("space-y-3", away)} aria-label="Search memories">
        <div className="flex gap-2" data-tour="search-box">
          <label className="sr-only" htmlFor="memory-query">Search query</label>
          <Input id="memory-query" ref={input} value={query} onChange={(event) => setQuery(event.target.value)} maxLength={4000}
            placeholder={simple ? "e.g. what we decided about the launch date" : "e.g. why we chose Qdrant, or replace_source"} autoFocus={!remote} className="flex-1" />
          <Button type="submit" disabled={!query.trim()}>{loading && <Spinner className="w-4 h-4" />} {loading ? "Search again" : "Search"}</Button>
        </div>
        <div className="flex flex-wrap gap-3 text-xs" data-tour="search-filters">
          <label className="flex flex-col gap-1">Project
            <Input aria-label="Filter by project" value={project} onChange={(event) => setProject(event.target.value)} placeholder="All projects" className="h-8 w-44" />
          </label>
          {/* The simple dashboard (ADR 0182) keeps the project filter only. */}
          {!simple && <><div className="flex flex-col gap-1">
            <span>Memory type</span>
            <Select items={TYPES} value={type || null} onValueChange={(value) => setType(value ?? "")}>
              <SelectTrigger aria-label="Memory type" className="w-44"><SelectValue /></SelectTrigger>
              <SelectContent>
                {TYPES.map((item) => <SelectItem key={item.label} value={item.value}>{item.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <span>Search method</span>
            <Select items={MODES} value={mode} onValueChange={(value) => setMode(value as typeof mode)}>
              <SelectTrigger aria-label="Search method" className="w-52"><SelectValue /></SelectTrigger>
              <SelectContent>
                {MODES.map((item) => <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </div></>}
        </div>
      </form>
      {error && <Alert variant="destructive" aria-label="Search error">{error} Submit the search to retry.</Alert>}
      {other ?? <>
      <div className={cn("flex flex-wrap items-center justify-between gap-2", away)}>
        <p role="status" aria-live="polite" className="text-sm text-muted-foreground">
          {loading ? `Searching for “${submitted}”…` : submitted && !error ? `${results.length} ${results.length === 1 ? "result" : "results"} for “${submitted}”` : remote ? "A paired laptop searches its memory and answers here." : simple ? "Searching happens on this computer." : "Your memories stay in the selected workspace."}
        </p>
        {!remote && !simple && submitted && !loading && !error && results.length > 0 && (
          <Link href={searchHref(submitted, { project: project.trim(), type, mode })} className={buttonVariants({ variant: "outline", size: "sm" })}>
            <Network aria-hidden /> Open in graph
          </Link>
        )}
      </div>
      {/* Results flow with the page; beside them the details stay in view. */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5" aria-busy={loading}>
        <section aria-label="Search results" data-tour="search-results" className={cn("space-y-2", away)}>
          {loading && <CardGridSkeleton count={3} />}
          {!loading && !error && results.length === 0 && <Empty className="border">
            <EmptyHeader>
              <EmptyMedia variant="icon"><SearchIcon aria-hidden /></EmptyMedia>
              <EmptyTitle>{submitted ? "No matching memories" : "What would you like to remember?"}</EmptyTitle>
              <EmptyDescription>{remote
                ? submitted ? "Try a shorter phrase, an exact identifier, or remove a filter." : "Search a decision, a feature, or a problem you solved in your laptop's memory."
                : simple
                ? submitted ? "Try fewer words, an exact name, or clear the project. If you only just added it, give Istaryo a moment to read it." : "Search for a decision, a plan or a problem you solved. What you add on Home can be found here."
                : submitted ? "Try a shorter phrase, an exact identifier, or remove a filter. If this source is new, index it first." : "Search a decision, a feature, or a debugging problem. Add sources to make them searchable here."}</EmptyDescription>
            </EmptyHeader>
            {!remote && <EmptyContent>{simple
              ? <Link className="text-sm text-primary underline" href="/">Add a folder or document</Link>
              : <Link className="text-sm text-primary underline" href="/commands/">Index a folder or document</Link>}</EmptyContent>}
          </Empty>}
          {results.map((node, index) => <Button key={node.id} variant="outline" onClick={() => select(node, true)}
            aria-pressed={selected?.id === node.id} className={`block h-auto w-full whitespace-normal p-4 text-left font-normal ${selected?.id === node.id ? "border-primary bg-primary/5 hover:bg-primary/5" : "hover:bg-muted/40"}`}>
            <div className="flex items-start justify-between gap-2"><h2 className="font-medium text-sm break-words">{index + 1}. {node.label || node.source || node.content.slice(0, 90)}</h2>{!simple && <Badge variant="outline">{node.match_type || "semantic"}</Badge>}</div>
            <p className="text-xs text-muted-foreground mt-2 break-all">{node.source || "Manual memory"}</p>
            <div className="flex flex-wrap gap-1 mt-2"><Badge variant="secondary">{node.project || "No project"}</Badge>{!simple && <Badge variant="outline">{node.type || "memory"}</Badge>}</div>
            <p className="text-sm text-muted-foreground mt-2 line-clamp-3">{node.content}</p>
          </Button>)}
        </section>
        <section ref={details} aria-label="Memory details" className={cn("min-w-0 lg:sticky lg:top-8 lg:self-start", remote && !opened && "max-lg:hidden")}>
          {selected && remote && <Button data-back variant="outline" className="mb-3 lg:hidden" onClick={() => setOpened(false)}><ArrowLeft aria-hidden /> Back to results</Button>}
          {selected && <Card><CardContent className="p-5 space-y-4">
            <h2 className="font-semibold break-words">{selected.label || "Memory details"}</h2>
            <p className="text-xs text-muted-foreground break-all">{selected.source || "Manual memory"}</p>
            <dl className="text-xs text-muted-foreground space-y-1">
              {selected.source_mtime ? <div><dt className="inline">{simple ? "Last changed: " : "Source modified: "}</dt><dd className="inline">{new Date(selected.source_mtime * 1000).toLocaleString()}</dd></div> : null}
              {!simple && selected.source_hash && <div><dt className="inline">Content fingerprint: </dt><dd className="inline font-mono">{selected.source_hash.slice(0, 12)}</dd></div>}
              {!simple && selected.similarity !== undefined && selected.match_type !== "lexical" && <div><dt className="inline">Semantic similarity: </dt><dd className="inline">{selected.similarity.toFixed(3)} · ranking signal</dd></div>}
            </dl>
            <p className="text-xs text-muted-foreground">{simple ? "This is what Istaryo remembered. The original may have changed since." : "Indexed context may be outdated. Verify current source files before making changes."}</p>
            {memory?.error
              ? <Alert variant="destructive" aria-label="Memory error">{memory.error} <Button variant="outline" size="sm" onClick={() => void read(selected)}>Try again</Button></Alert>
              : content === undefined
                ? <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> Opening this memory…</p>
                : <pre className="text-sm whitespace-pre-wrap break-words font-sans bg-muted/50 p-4 rounded-md max-h-80 overflow-auto">{content}</pre>}
            {content !== undefined && <Button variant="outline" size="sm" onClick={openFull} aria-busy={opening} aria-disabled={opening}>{opening && <Spinner />}{opening ? "Opening…" : "Open full memory"}</Button>}
          </CardContent></Card>}
        </section>
      </div>
      </>}
      <ChunkDialog chunk={chunk} onClose={() => setChunk(null)} touch={!!remote}
        onReadSource={remote ? undefined : (c) => { setChunk(null); setReading({ source: c.source!, project: c.project, chunk: c.chunk_index, workspace }); }} />
      <SourceReader target={reading} onClose={() => setReading(null)} />
    </div>
  );
}
