"use client";

import { Suspense, useSyncExternalStore } from "react";
import { useSearchParams } from "next/navigation";
import { Lock } from "lucide-react";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { NotesView, useNotesQuery } from "@/components/notes/notes-view";
import { canActForPerson, getNotes, PERSON_ACTING_CLOSED } from "@/lib/api";
import { DESKTOP_NOTES } from "@/lib/note-draft";
import { useActiveWorkspace, useCached } from "@/lib/use-cached";

/** The address names the open note, so a reload and a link open it. */
function setAddress(id: string | null) {
  const url = new URL(window.location.href);
  if (url.searchParams.get("note") === id) return;
  if (id) url.searchParams.set("note", id);
  else url.searchParams.delete("note");
  window.history.replaceState(null, "", url);
}

function Notes({ workspace }: { workspace: string }) {
  const wanted = useSearchParams().get("note");
  const filter = useNotesQuery();
  const { view, rows, project, searched } = filter;
  // Notes hold secrets in plain text: no copy of the list stays in the browser's storage.
  const list = useCached(`notes:${view}:${rows}:${project}:${searched}`, () => getNotes(workspace, { view, query: searched, project, count: rows }),
    // A restore in Trash also changes the inactive list. Recheck even on a quick return.
    { persist: false, refreshInterval: 15_000, revalidateOnJobs: false, dedupeMs: 0 });
  return <NotesView workspace={workspace} store={DESKTOP_NOTES} filter={filter} list={list} wanted={wanted} onAddress={setAddress} />;
}

/** A desktop service restart can replace the secret, but the page's access stays the same. */
const never = () => () => {};

function NotesOfWorkspace() {
  const workspace = useActiveWorkspace();
  const allowed = useSyncExternalStore(never, canActForPerson, () => true);
  if (!allowed) {
    return (
      <Empty className="h-full">
        <EmptyHeader>
          <EmptyMedia variant="icon"><Lock /></EmptyMedia>
          <EmptyTitle><h1>Your notes open in your own dashboard</h1></EmptyTitle>
          <EmptyDescription>Notes keep your exact words, so Istaryo shows them only to you. {PERSON_ACTING_CLOSED}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  return workspace === null ? null : <Notes key={workspace} workspace={workspace} />;
}

export default function NotesPage() {
  // The static page has no address to read: the browser fills it in.
  return <Suspense fallback={null}><NotesOfWorkspace /></Suspense>;
}
