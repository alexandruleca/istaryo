"use client";

import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { Mic } from "lucide-react";
import { insertAtCaret } from "@/components/dictate";
import { NotesView, useNotesQuery, type NotesQuery } from "@/components/notes/notes-view";
import { Button } from "@/components/ui/button";
import { ApiError, personHeaders, readNotePages, SENT_ON, type NoteList, type NoteVersion } from "@/lib/api";
import { saveDrafts, type NoteStore } from "@/lib/note-draft";
import { LastExchange } from "./local";

declare global {
  interface Window {
    /** Ranyar calls it as it leaves the screen, and waits for it up to a second before it removes the page (PageClose.kt). */
    ranyarSaveNotes?: () => Promise<void>;
  }
}

/** One request to the phone's Notes store; a refusal is the ApiError, with its code, that note-draft knows. */
async function post<T>(op: string, fields: object): Promise<T> {
  const body = JSON.stringify(fields);
  const response = await fetch("/api/satellite/note/" + op, {
    method: "POST", headers: { ...personHeaders(), "Content-Type": "application/json" }, body,
    keepalive: (op === "create" || op === "save") && new Blob([body]).size < SENT_ON,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status === 403 ? "Lock and reopen Ranyar to continue." : data.error || "Could not read this device.",
      data, response.status);
  }
  return response.json();
}

/** The phone's own Notes store, as its loopback server answers /api/satellite/note/<op> (ADR 0538).
 * The workspace only tells this tab's drafts apart: the phone has one. */
const SATELLITE_NOTES: NoteStore = {
  list: (_, { view = "active", query = "", project = "", count = 50 } = {}) =>
    readNotePages(count, (offset, limit) => post("list", { view, query, project, offset, limit })),
  get: (_, id) => post("get", { id }),
  create: (_, note) => post("create", note),
  save: (_, id, change) => post("save", { id, ...change }),
  pick: (_, id, project) => post("pick", { id, project }),
  decide: (_, id, accept, project) => post("decide", { id, accept, project }),
  trash: (_, id) => post("trash", { id }),
  restore: (_, id) => post("restore", { id }),
  remove: (_, id) => post("remove", { id }),
  summarize: (_, id) => post("summarize", { id }),
  tidy: (_, id, revision) => post("tidy", { id, revision }),
  stopTidying: (_, id) => post("stop-tidy", { id }),
  versions: async (_, id) => {
    const answer = await post<{ versions?: NoteVersion[]; kept?: number }>("versions", { id });
    return { versions: answer.versions ?? [], kept: answer.kept ?? 10 };
  },
  restoreVersion: (_, id, number, revision) => post("restore-version", { id, number, revision }),
};

type Answer = { key: string; data?: NoteList; error?: Error };

/** The list while Notes is open: read when the filter changes, every 15 s and after each exchange.
 * An answer for an earlier filter, or overtaken by a later read, is dropped. */
function useLocalNotes({ view, searched, project, rows }: NotesQuery) {
  const exchange = useContext(LastExchange);
  const key = JSON.stringify([view, searched, project, rows]);
  const [answer, setAnswer] = useState<Answer>();
  const reader = useRef<() => Promise<void>>(() => Promise.resolve());
  useEffect(() => {
    let closed = false, asked = 0;
    let timer: ReturnType<typeof setTimeout>;
    function read() {
      clearTimeout(timer);
      const mine = ++asked;
      const current = () => !closed && mine === asked;
      return SATELLITE_NOTES.list("satellite", { view, query: searched, project, count: rows }).then(
        data => { if (current()) setAnswer({ key, data }); },
        cause => {
          const error = cause instanceof Error ? cause : Error(String(cause));
          if (current()) setAnswer(old => ({ key, data: old?.key === key ? old.data : undefined, error }));
        },
      ).finally(() => { if (current()) timer = setTimeout(read, 15_000); });
    }
    reader.current = read;
    void read();
    return () => {
      closed = true;
      clearTimeout(timer);
      reader.current = () => Promise.resolve();
    };
  }, [exchange, key, view, searched, project, rows]);
  const refresh = useCallback(() => reader.current(), []);
  const shown = answer?.key === key ? answer : undefined;
  return { data: shown?.data, error: shown?.error, refresh };
}

/** Dictate through Android's speech recognizer: one phrase per tap, written at the cursor. Only the Android
 * host answers the `listen` prompt, and it holds the page until it has heard (as Ask's Talk does). */
function AndroidDictate({ field, onActive }: {
  field: React.RefObject<HTMLTextAreaElement | null>; onActive: (active: boolean) => void;
}) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (pending.current !== null) clearTimeout(pending.current);
    onActive(false);
  }, [onActive]);

  function listen() {
    if (pending.current !== null) return;
    setError("");
    setListening(true);
    onActive(true);
    // Let the status paint before the Android prompt holds the page.
    pending.current = setTimeout(() => {
      try {
        if (!field.current?.getClientRects().length) return;
        const answer = window.prompt("listen", "");
        if (answer === null) return setError("Dictation needs Istaryo Ranyar, the Android app.");
        const heard: { text?: string; error?: string } = JSON.parse(answer);
        if (heard.error) setError(heard.error);
        else if (heard.text?.trim()) insertAtCaret(field, heard.text.trim());
        else setError("Nothing was heard. Try again.");
      } catch {
        setError("Nothing was heard. Try again.");
      } finally {
        pending.current = null;
        setListening(false);
        onActive(false);
      }
    }, 50);
  }

  return <div className="flex min-w-0 flex-wrap items-center justify-center gap-1.5 text-xs text-muted-foreground">
    {listening && <span role="status">Listening…</span>}
    {error && <span role="alert" className="text-balance">{error}</span>}
    <Button type="button" aria-label="Start dictation" size="icon-lg" className="size-12 rounded-full shadow-sm"
      disabled={listening} onClick={listen}><Mic className="size-5" /></Button>
  </div>;
}

/** `open` names the Note a link opened. */
export function Notes({ open }: { open?: string }) {
  const filter = useNotesQuery();
  const list = useLocalNotes(filter);
  // It stays while another page is shown, where words of a Note that was left may still wait.
  useEffect(() => { window.ranyarSaveNotes = () => saveDrafts(true); }, []);
  return <NotesView workspace="satellite" store={SATELLITE_NOTES} filter={filter} list={list} wanted={open}
    projects={Object.keys(list.data?.projects ?? {})} dictation={AndroidDictate} headingLevel={2} />;
}
