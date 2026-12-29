"use client";

import { useState } from "react";
import { RefreshCw, Search, X } from "lucide-react";
import { toast } from "sonner";
import { ListSkeleton } from "@/components/loaders";
import { Facets, FromFilter } from "@/components/review/filters";
import { ReviewHeader } from "@/components/review/review-header";
import { dayLabel, useNow } from "@/components/timestamp";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "@/components/ui/input-group";
import { getDecisions, type Decision, type DecisionKind, type DecisionPage } from "@/lib/api";
import { useUiMode } from "@/lib/ui-mode";
import { useCached } from "@/lib/use-cached";
import { useDebounced } from "@/lib/use-debounced";
import { Entry, Routine, type EntryProps } from "./decision-entry";

const KINDS: { value: "all" | DecisionKind; label: string }[] = [
  { value: "all", label: "All" }, { value: "against", label: "Not as recommended" },
  { value: "why", label: "With why" }, { value: "learned", label: "Learned from" },
];

function Info() {
  const { simple } = useUiMode();
  return (
    <div className="space-y-2">
      <p>What you decided when an agent asked you: requests you allowed or denied, questions you answered, and what you changed after Mend had decided.</p>
      <p>A choice against the recommendation, an answer in your own words and a reason you give become recorded core memories. Alike ones become a proposed guideline, which agents follow only once you approve it{simple ? " under About you" : ""}.</p>
      <p>You can add why at any time, and it counts as if you had said it then. You never have to.</p>
    </div>
  );
}

/** The decisions of each day in the viewer's time zone, newest first. */
function byDay(decisions: Decision[]): [number, Decision[]][] {
  const days = new Map<number, Decision[]>();
  for (const d of decisions) {
    const day = new Date(d.at * 1000).setHours(0, 0, 0, 0);
    days.set(day, [...(days.get(day) ?? []), d]);
  }
  return [...days];
}

function dayName(day: number, now: Date): string {
  const ago = Math.round((new Date(now).setHours(0, 0, 0, 0) - day) / 86_400_000);
  return ago === 0 ? "Today" : ago === 1 ? "Yesterday" : new Date(day).toLocaleDateString(undefined, { weekday: "long" });
}

const kindsOf = (d: Decision): Record<"all" | DecisionKind, boolean> => ({ all: true, against: d.against, why: !!d.why, learned: !!d.learned });

/** A page's answer with one decision changed, or gone, and its counts with it. */
function patched(page: DecisionPage, id: string, next: ((d: Decision) => Decision) | null, held: Decision): DecisionPage {
  const counts = { ...page.counts };
  const [was, is] = [kindsOf(held), next && kindsOf(next(held))];
  for (const kind of Object.keys(counts) as (keyof typeof counts)[]) counts[kind] += Number(is?.[kind] ?? false) - Number(was[kind]);
  return { ...page, counts, total: page.total - (next ? 0 : 1),
    entries: next ? page.entries.map((d) => (d.id === id ? next(d) : d)) : page.entries.filter((d) => d.id !== id) };
}

/** The decisions that match, a page at a time. The first page is read again when the window is looked at, until older
 * ones are shown below it: what came meanwhile would push some of its last entries into neither. */
function useDecisions(filters: { q: string; project: string; show: DecisionKind | "" }) {
  const key = JSON.stringify(filters);
  const [older, setOlder] = useState<{ key: string; entries: Decision[]; next: string | null } | null>(null);
  const more = older?.key === key ? older : null;
  const first = useCached(`decisions:${key}`, () => getDecisions(filters), {
    // The person's own words: no copy of them stays in the browser's storage.
    persist: false, global: true, dedupeMs: 0, revalidateOnFocus: !more, revalidateOnJobs: !more,
  });
  // What was listed last stays while a search is read.
  const [last, setLast] = useState<DecisionPage>();
  if (first.data && first.data !== last) setLast(first.data);
  const [loadingMore, setLoadingMore] = useState(false);
  const page = first.data ?? last;
  const next = more ? more.next : page?.next ?? null;

  async function showOlder() {
    if (!next || loadingMore) return;
    setLoadingMore(true);
    try {
      const read = await getDecisions({ ...filters, before: next });
      setOlder((held) => ({ key, next: read.next, entries: [...(held?.key === key ? held.entries : []), ...read.entries] }));
    } catch (e) {
      toast.error("Older decisions were not read", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setLoadingMore(false);
    }
  }
  function patch(id: string, change: ((d: Decision) => Decision) | null) {
    const held = [...(page?.entries ?? []), ...(more?.entries ?? [])].find((d) => d.id === id);
    if (!held || !first.data) return;
    first.mutate(patched(first.data, id, change, held));
    setOlder((below) => below && { ...below, entries: change ? below.entries.map((d) => (d.id === id ? change(d) : d)) : below.entries.filter((d) => d.id !== id) });
  }
  return { page, entries: page ? [...page.entries, ...(more?.entries ?? [])] : [], error: first.error, retry: first.refresh,
    searching: !first.data && !!last, next, showOlder, loadingMore, patch };
}

/** Focus goes on to the decision after the deleted one, or the one before it. */
function focusBeside(id: string) {
  const rows = [...document.querySelectorAll<HTMLElement>("[data-decision]")];
  const at = rows.findIndex((row) => row.dataset.decision === id);
  const beside = (rows[at + 1] ?? rows[at - 1])?.dataset.decision;
  requestAnimationFrame(() => {
    const row = rows.find((candidate) => candidate.isConnected && candidate.dataset.decision === beside);
    (row?.querySelector<HTMLElement>("[data-open-decision]") ?? document.getElementById("find-decision"))?.focus();
  });
}

/**
 * The Decisions page (ADR 0703): what the person decided, day by day. Each
 * reads as a sentence with the reason under it, which can be given or
 * changed at any time, and what was learned from it. A day's routine allows
 * are one line, but in a search. `explain` is the decision whose reason the
 * address asks for; `onExplained` clears it there.
 */
export function DecisionsView({ explain, onExplained }: { explain: string | null; onExplained: () => void }) {
  const now = useNow();
  const [query, setQuery] = useState("");
  const [project, setProject] = useState("");
  const [show, setShow] = useState<"all" | DecisionKind>("all");
  const q = useDebounced(query.trim(), 250);
  const { page, entries, error, retry, searching, next, showOlder, loadingMore, patch } = useDecisions({ q, project, show: show === "all" ? "" : show });
  const [editing, setEditing] = useState<string | null>(null);
  const [asked, setAsked] = useState<string | null>(null);
  if (explain !== asked) { setAsked(explain); if (explain) setEditing(explain); }

  const props: EntryProps = {
    now, editing,
    onEditing: (id) => { setEditing(id); if (explain) onExplained(); },
    onExplained: (id, reason) => patch(id, (d) => ({ ...d, why: reason.why, why_at: reason.why_at, routine: d.routine && !reason.why })),
    onDeleted: (d) => { focusBeside(d.id); patch(d.id, null); },
  };
  const filtered = !!q || !!project || show !== "all";
  const clear = () => { setQuery(""); setProject(""); setShow("all"); };
  const nothing = page?.total === 0;

  return (
    <div className="@container/page mx-auto max-w-5xl">
      <ReviewHeader title="Decisions" count={page?.total} info={<Info />} infoLabel="About decisions" />
      <div className="space-y-5 px-4 pb-10 sm:px-8">
        {error && (
          <Alert variant="destructive">
            <AlertTitle>Could not load your decisions: {error.message}</AlertTitle>
            <AlertDescription><Button variant="outline" size="sm" className="mt-1" onClick={() => void retry()}><RefreshCw /> Try again</Button></AlertDescription>
          </Alert>
        )}
        {!page && !error && <div role="status" aria-label="Loading your decisions"><ListSkeleton count={6} /></div>}
        {page && !nothing && (
          <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Filters" data-tour="decisions-filters">
            <Facets label="Show" value={show} onChange={(value) => setShow(value as typeof show)}
              facets={KINDS.map((kind) => ({ ...kind, count: page.counts[kind.value] }))} />
            {(page.projects.length > 1 || project) && (
              <FromFilter label="Project" anyLabel="Any project" search="Find a project" value={project} onChange={setProject}
                options={page.projects.map((name) => ({ value: name, label: name }))} />
            )}
            <InputGroup className="h-8 bg-card sm:ml-auto sm:w-56">
              <InputGroupAddon><Search aria-hidden /></InputGroupAddon>
              <InputGroupInput id="find-decision" aria-label="Find a decision" placeholder="Find a decision" value={query} onChange={(e) => setQuery(e.target.value)} />
              {query && <InputGroupAddon align="inline-end"><InputGroupButton size="icon-xs" aria-label="Clear the search" onClick={() => setQuery("")}><X aria-hidden /></InputGroupButton></InputGroupAddon>}
            </InputGroup>
          </div>
        )}
        {page && (
          <div data-tour={entries.length ? "decisions-list" : undefined} aria-busy={searching} className="space-y-5 aria-busy:opacity-60">
            {byDay(entries).map(([day, items]) => {
              const routine = show === "all" && !q ? items.filter((d) => d.routine) : [];
              const name = dayName(day, now);
              const date = dayLabel(day / 1000, now);
              return (
                <section key={day} aria-label={`${name}, ${date}`} className="grid gap-x-6 gap-y-2 md:grid-cols-[6.5rem_minmax(0,1fr)]">
                  <h2 className="flex items-baseline gap-2 text-sm font-medium md:sticky md:top-4 md:flex-col md:gap-0 md:self-start md:pt-2">
                    {name}<span className="text-xs font-normal text-muted-foreground">{date}</span>
                  </h2>
                  <ul className="divide-y divide-border self-start overflow-hidden rounded-xl border bg-card">
                    {items.filter((d) => !routine.includes(d)).map((d) => <Entry key={d.id} d={d} {...props} />)}
                    {routine.length > 0 && <Routine items={routine} {...props} />}
                  </ul>
                </section>
              );
            })}
            {next && (
              <div className="md:pl-32">
                <Button variant="outline" size="sm" disabled={loadingMore || searching} onClick={() => void showOlder()}>{loadingMore ? "Reading…" : "Show older"}</Button>
              </div>
            )}
          </div>
        )}
        {nothing && (
          <Empty className="border py-12">
            <EmptyHeader>
              <EmptyTitle>No decisions yet</EmptyTitle>
              <EmptyDescription>When an agent asks for your permission or an answer, what you decide is kept here, and you can say why.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
        {page && !nothing && !entries.length && (
          <div role="status" className="grid justify-items-center gap-2 rounded-xl border border-dashed py-10 text-center text-sm text-muted-foreground">
            No decision matches.
            {filtered && <Button variant="outline" size="sm" onClick={clear}>Clear the filters</Button>}
          </div>
        )}
        {page && <p className="text-xs text-muted-foreground md:pl-32">Kept on this device; what is learned from them reaches your paired devices. Nothing here allows an agent anything.</p>}
      </div>
    </div>
  );
}
