"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { NoteEditor, type NoteDictation } from "./editor";
import { NotesList } from "./list";
import { NOTE_TEXT, OPEN_ROW, attempt, focusNote, focusOn, isWide } from "./shared";
import { useNow } from "@/components/timestamp";
import type { NoteList, NoteView } from "@/lib/api";
import { guardDrafts, leaveDraft, newDraft, openDraft, unsavedDrafts, watchUnsaved, type NoteDraft, type NoteStore } from "@/lib/note-draft";
import { cn } from "@/lib/utils";

const NONE: readonly NoteDraft[] = [];
/** Rows read at first, and more with each "Show more". */
const ROWS = 50;

function useDebounced(value: string, ms: number) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** Which notes the list shows: the view, the search (settled after 200 ms), the project and how many rows. */
export function useNotesQuery() {
  const [view, setView] = useState<NoteView>("active");
  const [query, setQuery] = useState("");
  const [project, setProject] = useState("");
  const [rows, setRows] = useState(ROWS);
  const searched = useDebounced(query.trim(), 200);
  return { view, setView, query, setQuery, project, setProject, rows, setRows, searched };
}

export type NotesQuery = ReturnType<typeof useNotesQuery>;

/** The Notes page: the list, and the open note beside it from 1024 px or instead of it below, over `store`.
 * The desktop's /notes and the phone and tablet app's Notes both show it (ADR 0538). */
export function NotesView({ workspace, store, filter, list, wanted, onAddress, projects, dictation, headingLevel }: {
  workspace: string;
  store: NoteStore;
  filter: NotesQuery;
  /** The list `filter` asks for, as its page reads it. */
  list: { data?: NoteList; error?: Error | null; refresh: () => Promise<unknown> };
  /** The note the address names. */
  wanted?: string | null;
  /** The open note changed: the page can name it in its address. */
  onAddress?: (id: string | null) => void;
  projects?: readonly string[];
  dictation?: NoteDictation;
  headingLevel?: 1 | 2;
}) {
  const now = useNow();
  const { view, setView, query, setQuery, project, setProject, rows, setRows } = filter;
  // What was listed last stays while a search, or the next rows, are read.
  const [shown, setShown] = useState<{ view: NoteView; list: NoteList } | null>(null);
  if (list.data && (shown?.list !== list.data || shown.view !== view)) setShown({ view, list: list.data });
  const current = shown?.view === view ? shown.list : undefined;

  const [draft, setDraft] = useState<NoteDraft | null>(null);
  // A narrow window shows the list or the note, one at a time.
  const [onNote, setOnNote] = useState(!!wanted);
  const firstUse = view === "active" && !!current && !current.trashed && !Object.keys(current.projects).length;
  const unsaved = useSyncExternalStore(watchUnsaved, unsavedDrafts, () => NONE).filter((note) => note.workspace === workspace);
  const { refresh } = list;

  /** Put another note on the page; the one that was open is saved and named. */
  const show = (next: NoteDraft | null) => {
    if (next) next.open = true;
    if (next === draft) return;
    if (draft) void leaveDraft(draft).then(() => latest.current.refresh()); // The list on the page by then.
    setDraft(next);
    onAddress?.(next?.id ?? null);
  };
  // For effects that only start something: they must not run again when these change.
  const latest = useRef({ show, draft, workspace, unsaved, refresh });
  useEffect(() => { latest.current = { show, draft, workspace, unsaved, refresh }; });

  useEffect(() => {
    guardDrafts();
    return () => {
      if (latest.current.draft) void leaveDraft(latest.current.draft);
    };
  }, []);
  // A link to a note, from here or from another page.
  useEffect(() => {
    const { show, draft, workspace } = latest.current;
    if (wanted && wanted !== draft?.id) show(openDraft(workspace, wanted, store));
  }, [wanted, store]);
  // Nothing chosen yet: a note whose words are not saved, else the last edited one beside the list, or a first one to write.
  useEffect(() => {
    const { show, draft, workspace, unsaved } = latest.current;
    if (!current || draft || wanted) return;
    if (view === "active" && unsaved.length && (firstUse || isWide())) show(unsaved[0]);
    else if (firstUse) show(newDraft(workspace, store));
    else if (current.notes.length && isWide()) show(openDraft(workspace, current.notes[0].id, store));
  }, [current, firstUse, view, wanted, store]);
  // Words that waited are saved: the list can have their note now.
  const waiting = useRef(0);
  useEffect(() => {
    if (unsaved.length < waiting.current) void refresh();
    waiting.current = unsaved.length;
  }, [unsaved.length, refresh]);

  // Once the open note is saved, named, moved or trashed, the list and the address follow.
  useEffect(() => {
    if (!draft) return;
    const facts = () => {
      const { note } = draft.snapshot();
      return note ? [note.id, note.revision, note.title, note.project, note.trashed_at, note.move?.state].join("|") : "";
    };
    let seen = facts();
    return draft.subscribe(() => {
      const now = facts();
      if (now === seen) return;
      // The first reading of a note says what the list says already.
      const read = !seen && !draft.made;
      seen = now;
      onAddress?.(draft.id);
      if (!read) void refresh();
    });
  }, [draft, refresh, onAddress]);

  const open = (note: string | NoteDraft, byKey: boolean) => {
    const next = typeof note === "string" ? openDraft(workspace, note, store) : note;
    show(next);
    setOnNote(true);
    // With the keyboard, Enter goes on to the note once it is read; a click leaves the list as it is.
    if (byKey || !isWide()) void next.load().then(() => requestAnimationFrame(() => { if (latest.current.draft === next) focusNote(); }));
  };
  const create = () => {
    if (!draft?.blank) show(newDraft(workspace, store));
    setQuery("");
    setProject("");
    setOnNote(true);
    focusOn(NOTE_TEXT);
  };
  const turnTo = (next: NoteView) => {
    show(null);
    setView(next);
    setRows(ROWS);
    setQuery("");
    setProject("");
    focusOn(next === "trash" ? "#notes-all" : "#notes-trash");
  };
  /** The open note left this list: the next one takes its place, or on a phone the list does. */
  const next = async (left: NoteDraft) => {
    await refresh();
    const row = isWide() ? current?.notes.find((note) => note.id !== left.id) : undefined;
    show(row ? openDraft(workspace, row.id, store) : null);
    setOnNote(false);
    focusOn(OPEN_ROW, "#notes-all", "#notes-trash");
  };
  const trash = async (note: NoteDraft) => {
    const { id } = note;
    if (!id || (await attempt(async () => { await note.trash(); return true; }, "The note was not moved to the Trash")) === undefined) return;
    toast("Moved to Trash", { action: { label: "Undo", onClick: () => {
      void attempt(async () => {
        await store.restore(workspace, id);
        await latest.current.refresh();
        setView("active");
        latest.current.show(openDraft(workspace, id, store));
      }, "The note was not restored");
    } } });
    await next(note);
  };

  return (
    <div className="flex h-full min-h-0">
      <div className={cn("w-full shrink-0 border-r border-border lg:block lg:w-72 xl:w-80", onNote && "hidden")}>
        <NotesList headingLevel={headingLevel} view={view} list={current} failed={list.error?.message} draft={draft} unsaved={unsaved} query={query} project={project} firstUse={firstUse} now={now}
          onQuery={(value) => { setQuery(value); setRows(ROWS); }} onProject={(value) => { setProject(value); setRows(ROWS); }}
          onView={turnTo} onOpen={open} onNew={create} onMore={() => setRows(rows + ROWS)} onRetry={() => void refresh()} />
      </div>
      <div className={cn("min-w-0 flex-1 lg:flex", onNote ? "flex" : "hidden")}>
        {draft ? (
          <NoteEditor key={draft.key} projects={projects} dictation={dictation}
            draft={draft} model={!!current?.model} firstUse={firstUse} now={now} backToTrash={view === "trash"}
            onBack={() => { setOnNote(false); focusOn(OPEN_ROW, "#notes-all", "#notes-trash"); }}
            onTrash={() => void trash(draft)} onRestored={() => { setView("active"); void refresh(); }} onRemoved={() => void next(draft)} />
        ) : current && <p className="m-auto p-6 text-sm text-muted-foreground">{view === "trash" ? "Choose a note to read or restore it." : "Choose a note, or start a new one."}</p>}
      </div>
    </div>
  );
}
