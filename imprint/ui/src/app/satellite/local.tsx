import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { personHeaders } from "@/lib/api";
import { LocalSource, type LocalApi } from "@/lib/data-source";

export async function request(path: string, body: string, init?: Pick<RequestInit, "keepalive">) {
  const response = await fetch("/api/satellite/" + path, {
    method: "POST", headers: { ...personHeaders(), "Content-Type": "application/json" }, body, keepalive: init?.keepalive,
  });
  if (response.status === 403) throw Error("Lock and reopen Ranyar to continue.");
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Could not read this device.");
  return data;
}

export function change(action: string, fields: object = {}, init?: Pick<RequestInit, "keepalive">) {
  return request("change/" + action, JSON.stringify(fields), init);
}

/** One of the phone's read/* views, for a phone source's functions. */
export function readView<T>(view: string, fields: object = {}): Promise<T> {
  return request("read/" + view, JSON.stringify(fields));
}

// Only status and live reports have timers. Refresh the visible list after
// a completed exchange, leaving any editor and its original revision intact.
export const LastExchange = createContext("");

/** What to show for a new answer: `now` still when it says the same, so that it draws nothing. The page reads its
 * status every two seconds, and one new object would draw the open conversation again. */
export const unlessSame = <T,>(now: T, next: T): T => JSON.stringify(now) === JSON.stringify(next) ? now : next;

/** Polls never overlap and a late response from a previous view is ignored. */
export function useLocal<T>(view: string, fields: object = {}, refresh: number | "sync" = 0) {
  const last = useContext(LastExchange);
  const exchange = refresh === "sync" ? last : "";
  const every = refresh === "sync" ? 0 : refresh;
  const body = JSON.stringify(fields);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ body: string; data?: T; error?: string }>();
  useEffect(() => {
    let closed = false, timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const data = await request("read/" + view, body);
        if (!closed) setResult(now => unlessSame(now, { body, data }));
      } catch (e) {
        if (!closed) setResult({ body, error: String(e) });
      }
      if (!closed && every) timer = setTimeout(read, every);
    }
    void read();
    return () => { closed = true; clearTimeout(timer); };
  }, [body, view, every, revision, exchange]);
  // The same function on every render, so a memoized source may call it after a write.
  const reload = useCallback(() => setRevision(n => n + 1), []);
  const data = result?.body === body ? result.data : undefined;
  const notice = result?.error
    ? <div role="alert">{result.error} <Button variant="outline" onClick={reload}>Retry</Button></div>
    : data === undefined ? <p role="status">Loading…</p> : null;
  // Waiting for the first answer: neither data nor an error yet.
  const loading = data === undefined && !result?.error;
  return { data, notice, reload, loading };
}

export const hint = "text-xs leading-relaxed text-muted-foreground";

export function Save({ children, submit, label, done, success }: {
  children?: ReactNode; label: string; submit: (values: Record<string, string>) => Promise<unknown>;
  done?: () => void; success?: string;
}) {
  const [busy, setBusy] = useState(false);
  return <form className="grid min-w-0 gap-3" onSubmit={async e => {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    setBusy(true);
    try {
      await submit(Object.fromEntries(new FormData(form)) as Record<string, string>);
      form.reset();
      if (success) toast.success(success);
      done?.();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally { setBusy(false); }
  }}>
    {children}
    <Button className="min-h-11 whitespace-normal" disabled={busy} type="submit">{busy ? "Working…" : label}</Button>
  </form>;
}

export function Back({ close }: { close: () => void }) {
  return <Button data-back className="min-h-10 justify-self-start" variant="outline" onClick={close}>← Back</Button>;
}

const NOTHING: LocalApi = {};

/** Calls each listener when a sync exchange finishes, after the first. */
function useExchanges() {
  const exchange = useContext(LastExchange);
  const [listeners] = useState(() => new Set<() => void>());
  const seen = useRef(exchange);
  useEffect(() => {
    if (seen.current === exchange) return;
    seen.current = exchange;
    listeners.forEach(listener => listener());
  }, [exchange, listeners]);
  return useCallback((listener: () => void) => {
    listeners.add(listener);
    return () => { listeners.delete(listener); };
  }, [listeners]);
}

/**
 * The desktop's page components below read this phone's own views (ADR 0556).
 * `api` names the lib/api functions this part of Ranyar answers, each from a
 * read/*, ask/* or change/* view, in the shape the desktop function returns.
 * Every other function refuses without a request, so a desktop component here
 * never reaches a laptop's /api; only the phone's views use the live link.
 * Cached reads refresh after each finished sync exchange. A source inside
 * another adds its functions to the outer one's. Keep `api` a module constant.
 */
export function PhoneSource({ api = NOTHING, children }: { api?: LocalApi; children: ReactNode }) {
  const changes = useExchanges();
  const local = useMemo(() => ({ scope: "@phone" as const, workspace: "default", changes }), [changes]);
  return <LocalSource api={api} local={local}>{children}</LocalSource>;
}
