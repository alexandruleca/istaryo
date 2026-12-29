"use client";

/**
 * Stale-while-revalidate reads for the dashboard (ADR 0152).
 *
 *   const { data, error, loading, refreshing, updatedAt, refresh } = useCached("stats", getStats);
 *
 * - The last answer for a key shows at once: from memory while the tab lives,
 *   and from sessionStorage after a reload. It is then fetched again in the
 *   background, and `refreshing` says so; `loading` is true only while there
 *   is nothing to show yet.
 * - Keys are scoped to the active workspace. Nothing is shown until this tab
 *   has asked the API which workspace is active, so one workspace's answer
 *   never appears in another. `workspaceOf` lets an answer that names its
 *   workspace be checked as well.
 * - Requests for one key are shared: components that mount together, focus
 *   events and timers start at most one request at a time.
 * - It fetches again on mount (unless the answer is under `dedupeMs` old),
 *   when the window regains focus, when a queued job starts or ends, every
 *   `refreshInterval` while the page is visible, and, with
 *   `revalidateOnDataChange`, when the API reports a change (/api/stream).
 * - An answer `isStale` marks as stale is asked for again after `staleRetryMs`.
 * - A failed request keeps the last answer and sets `error`; a request that
 *   never reached the API is retried after `retryMs`.
 * - Inside a local source (lib/data-source, ADR 0556), such as Ranyar's phone
 *   pages, keys are scoped to that source and no request goes to /api: the
 *   workspace, the queue and /api/stream are not consulted. A change the source
 *   reports stands for both a data change and a job that ended. A failed local
 *   read is not retried by itself.
 */

import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";
import { ApiError, connectSSE, getWorkspaces } from "@/lib/api";
import { useLocalData } from "@/lib/data-source";
import { useQueue } from "@/lib/queue";

export type FetchContext = {
  /** The viewer asked for an up-to-date answer (`refresh()`), not a cached one. */
  fresh: boolean;
};

export type CachedOptions<T> = {
  /** Fetch again every so many milliseconds while the page is visible; 0 (default) never. */
  refreshInterval?: number;
  /** Fetch again when the window regains focus or becomes visible. Default true. */
  revalidateOnFocus?: boolean;
  /** Fetch again when a queued job starts or ends. Default true. */
  revalidateOnJobs?: boolean;
  /** Fetch again when an agent's prompt comes or goes: some wait 10 or 15 seconds only. Default false. */
  revalidateOnPrompts?: boolean;
  /** Fetch again (at most every `dataChangeMs`) when the API reports changed data. Default false. */
  revalidateOnDataChange?: boolean;
  dataChangeMs?: number;
  /** Mounting within this many milliseconds of the last answer does not fetch again. Default 2000. */
  dedupeMs?: number;
  /** Keep the last answer in sessionStorage so a reload shows it at once. Default true. */
  persist?: boolean;
  /** The same answer in every workspace (the version, say). Default false. */
  global?: boolean;
  /** The server says a newer answer is being prepared: ask again after `staleRetryMs` (default 2000). */
  isStale?: (data: T) => boolean;
  staleRetryMs?: number;
  /** The workspace an answer belongs to, when it says. */
  workspaceOf?: (data: T) => string | null | undefined;
  /** Retry a request that never reached the API after this many milliseconds. Default 3000; 0 never. */
  retryMs?: number;
};

export type Cached<T> = {
  data: T | undefined;
  error: Error | undefined;
  /** Nothing to show yet and a request is on its way. */
  loading: boolean;
  /** Something is shown and a newer answer is on its way. */
  refreshing: boolean;
  /** When the shown answer arrived (ms since epoch), from memory or storage. */
  updatedAt: number | null;
  /** Fetch now, asking the server for an up-to-date answer. Resolves with
   * the newest answer: this fetch's, or that of a newer request that
   * replaced it. Undefined when that one failed. */
  refresh: () => Promise<T | undefined>;
  /** Replace the shown answer, e.g. after a write whose result is known. */
  mutate: (data: T) => void;
};

type Snapshot<T> = Omit<Cached<T>, "refresh" | "mutate">;

type Entry = {
  key: string;
  data: unknown;
  error: Error | undefined;
  updatedAt: number | null;
  fetching: boolean;
  promise: Promise<unknown> | null;
  fetcher: ((ctx: FetchContext) => Promise<unknown>) | null;
  options: CachedOptions<unknown>;
  listeners: Set<() => void>;
  snapshot: Snapshot<unknown>;
  timer: ReturnType<typeof setTimeout> | undefined;
  lastDataChange: number;
  /** An answer arrived in this page's lifetime (a stored one is always checked again). */
  fetched: boolean;
};

const STORAGE_PREFIX = "imprint.cache.v1:";
const MAX_STORED = 512 * 1024;
const entries = new Map<string, Entry>();
const EMPTY: Snapshot<never> = { data: undefined, error: undefined, loading: false, refreshing: false, updatedAt: null };
const subscribeNothing = () => () => {};

/** A key of a local source: its scope starts with "@", which no workspace name can. */
function isLocal(key: string) {
  return key.startsWith("@");
}

// ── The active workspace ─────────────────────────────────────────

type WorkspaceState = { name: string | null; error: Error | undefined };
let workspace: WorkspaceState = { name: null, error: undefined };
let workspaceRequest: Promise<void> | null = null;
let workspaceRetry: ReturnType<typeof setTimeout> | undefined;
const workspaceListeners = new Set<() => void>();

function setWorkspace(next: WorkspaceState) {
  if (next.name === workspace.name && next.error === workspace.error) return;
  workspace = next;
  workspaceListeners.forEach((listener) => listener());
}

/** Ask the API which workspace is active; shared by every caller. */
export function resolveWorkspace(): Promise<void> {
  if (workspaceRequest) return workspaceRequest;
  clearTimeout(workspaceRetry);
  workspaceRequest = getWorkspaces()
    .then((answer) => {
      // An answer without a name (an older or mocked API) still scopes keys.
      setWorkspace({ name: typeof answer?.active === "string" ? answer.active : "", error: undefined });
    })
    .catch((cause: unknown) => {
      const error = cause instanceof Error ? cause : new Error(String(cause));
      // Keep the known workspace through a hiccup; only an unknown one is an error.
      if (workspace.name === null) setWorkspace({ name: null, error });
      if (!(cause instanceof ApiError)) workspaceRetry = setTimeout(() => void resolveWorkspace(), 3000);
    })
    .finally(() => { workspaceRequest = null; });
  return workspaceRequest;
}

/** This page has shown a workspace's answers: a page inside a local source never does. */
let workspaceUsed = false;

function subscribeWorkspace(listener: () => void) {
  workspaceUsed = true;
  workspaceListeners.add(listener);
  if (workspace.name === null && !workspaceRequest) void resolveWorkspace();
  return () => { workspaceListeners.delete(listener); };
}

/** The active workspace's name, or null until this tab has asked; a local source's own name inside one. */
export function useActiveWorkspace(): string | null {
  const local = useLocalData();
  return useSyncExternalStore(local ? subscribeNothing : subscribeWorkspace,
    () => (local ? local.workspace : workspace.name), () => local?.workspace ?? null);
}

// ── Entries ──────────────────────────────────────────────────────

function storageKey(key: string) {
  return STORAGE_PREFIX + key;
}

function readStored(key: string): { data: unknown; updatedAt: number } | null {
  try {
    const raw = sessionStorage.getItem(storageKey(key));
    if (!raw) return null;
    const stored = JSON.parse(raw);
    return stored && typeof stored.updatedAt === "number" ? stored : null;
  } catch {
    return null;
  }
}

function writeStored(key: string, data: unknown, updatedAt: number) {
  try {
    const raw = JSON.stringify({ data, updatedAt });
    if (raw.length <= MAX_STORED) sessionStorage.setItem(storageKey(key), raw);
    else sessionStorage.removeItem(storageKey(key));
  } catch {
    // Storage full or blocked: the answer stays in memory.
  }
}

function entryFor(key: string, options: CachedOptions<unknown>): Entry {
  let entry = entries.get(key);
  if (!entry) {
    const stored = options.persist === false ? null : readStored(key);
    entry = {
      key, data: stored?.data, error: undefined, updatedAt: stored?.updatedAt ?? null,
      fetching: false, promise: null, fetcher: null, options, listeners: new Set(),
      snapshot: EMPTY, timer: undefined, lastDataChange: 0, fetched: false,
    };
    entries.set(key, entry);
    publish(entry, false);
  }
  return entry;
}

function publish(entry: Entry, notify = true) {
  const has = entry.data !== undefined;
  entry.snapshot = {
    data: entry.data,
    error: entry.error,
    loading: !has && (entry.fetching || entry.error === undefined),
    refreshing: has && entry.fetching,
    updatedAt: entry.updatedAt,
  };
  if (notify) entry.listeners.forEach((listener) => listener());
}

function schedule(entry: Entry, ms: number) {
  clearTimeout(entry.timer);
  entry.timer = setTimeout(() => { if (entry.listeners.size) void revalidate(entry); }, ms);
}

function revalidate(entry: Entry, ctx: FetchContext = { fresh: false }): Promise<unknown> {
  if (entry.promise && !ctx.fresh) return entry.promise;
  const fetcher = entry.fetcher;
  if (!fetcher) return Promise.resolve();
  clearTimeout(entry.timer);
  entry.fetching = true;
  publish(entry);
  // What a request that was replaced resolves with: the newer one's answer.
  const newer = () => entry.promise ?? (entry.error ? undefined : entry.data);
  const request: Promise<unknown> = fetcher(ctx)
    .then((data) => {
      if (entry.promise !== request) return newer();
      const options = entry.options;
      const owner = options.workspaceOf?.(data);
      const scope = options.global || isLocal(entry.key) ? null : entry.key.slice(0, entry.key.indexOf("\u0000"));
      if (scope !== null && owner != null && owner !== scope) {
        // The workspace changed under this tab: the answer is another
        // workspace's. Learn the new one; its own key fetches afresh.
        void resolveWorkspace();
        return undefined;
      }
      entry.data = data;
      entry.error = undefined;
      entry.updatedAt = Date.now();
      entry.fetched = true;
      if (options.persist !== false) writeStored(entry.key, data, entry.updatedAt);
      if (options.isStale?.(data)) schedule(entry, options.staleRetryMs ?? 2000);
      return data;
    })
    .catch((cause: unknown) => {
      if (entry.promise !== request) return newer();
      entry.error = cause instanceof Error ? cause : new Error(String(cause));
      const retry = entry.options.retryMs ?? 3000;
      if (retry > 0 && !isLocal(entry.key) && !(cause instanceof ApiError)) schedule(entry, retry);
    })
    .finally(() => {
      if (entry.promise !== request) return;
      entry.promise = null;
      entry.fetching = false;
      publish(entry);
    });
  entry.promise = request;
  return request;
}

function mounted() {
  return [...entries.values()].filter((entry) => entry.listeners.size > 0);
}

/** Fetch again every mounted key that starts with `prefix` (every key without one),
 * e.g. after a write whose effects the page cannot compute itself. */
export function revalidateCached(prefix = ""): Promise<void> {
  return Promise.all(mounted()
    .filter((entry) => entry.key.slice(entry.key.indexOf("\u0000") + 1).startsWith(prefix))
    .map((entry) => revalidate(entry))).then(() => undefined);
}

// ── Shared triggers: focus and data changes ─────────────────────

let focusBound = false;
function bindFocus() {
  if (focusBound || typeof window === "undefined") return;
  focusBound = true;
  const onFocus = () => {
    if (document.visibilityState !== "visible") return;
    // Only a page that shows a workspace's answers asks which one is active.
    if (workspaceUsed) void resolveWorkspace();
    for (const entry of mounted()) {
      if (entry.options.revalidateOnFocus !== false) void revalidate(entry);
    }
  };
  window.addEventListener("focus", onFocus);
  document.addEventListener("visibilitychange", onFocus);
}

let stream: EventSource | null = null;
let streamUsers = 0;
function subscribeDataChanges() {
  streamUsers += 1;
  if (!stream && typeof EventSource !== "undefined") {
    stream = connectSSE(() => {
      const now = Date.now();
      for (const entry of mounted()) {
        if (!entry.options.revalidateOnDataChange) continue;
        const wait = entry.options.dataChangeMs ?? 5000;
        if (now - entry.lastDataChange < wait) continue;
        entry.lastDataChange = now;
        void revalidate(entry);
      }
    });
  }
  return () => {
    streamUsers -= 1;
    if (streamUsers === 0) { stream?.close(); stream = null; }
  };
}

// ── The hook ────────────────────────────────────────────────────

/**
 * The cached answer for `key`, fetched with `fetcher`; `null` as the key
 * waits (for a selection, say). The fetcher may change between renders;
 * the latest one rendered for this key is used.
 */
export function useCached<T>(
  key: string | null,
  fetcher: (ctx: FetchContext) => Promise<T>,
  options: CachedOptions<T> = {},
): Cached<T> {
  const local = useLocalData();
  const ws = useActiveWorkspace();
  const workspaceError = useSyncExternalStore(local ? subscribeNothing : subscribeWorkspace,
    () => (local ? undefined : workspace.error), () => undefined);
  const scoped = key === null ? null : local ? `${local.scope}\u0000${key}`
    : options.global ? `\u0000${key}` : ws === null ? null : `${ws}\u0000${key}`;
  const latestOptions = useRef(options);
  useEffect(() => {
    latestOptions.current = options;
    if (!scoped) return;
    // A refresh retained by an async action still belongs to the old entry.
    // Replace only this key's request, without restarting its interval.
    const entry = entryFor(scoped, options as CachedOptions<unknown>);
    entry.fetcher = fetcher;
    entry.options = options as CachedOptions<unknown>;
  });

  const subscribe = useCallback((listener: () => void) => {
    if (!scoped) return () => {};
    const entry = entryFor(scoped, latestOptions.current as CachedOptions<unknown>);
    entry.listeners.add(listener);
    return () => { entry.listeners.delete(listener); if (!entry.listeners.size) clearTimeout(entry.timer); };
  }, [scoped]);
  const snapshot = useSyncExternalStore(
    subscribe,
    () => (scoped ? entryFor(scoped, latestOptions.current as CachedOptions<unknown>).snapshot : EMPTY),
    () => EMPTY,
  ) as Snapshot<T>;

  // Mount, key change and interval.
  useEffect(() => {
    if (!scoped) return;
    bindFocus();
    const entry = entryFor(scoped, latestOptions.current as CachedOptions<unknown>);
    const dedupe = entry.options.dedupeMs ?? 2000;
    const recent = entry.fetched && entry.updatedAt !== null && Date.now() - entry.updatedAt < dedupe && !entry.error;
    if (!recent || entry.options.isStale?.(entry.data)) void revalidate(entry);
    const every = entry.options.refreshInterval ?? 0;
    if (!every) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void revalidate(entry);
    }, every);
    return () => clearInterval(timer);
  }, [scoped]);

  // Data changes reported by the API.
  const onData = options.revalidateOnDataChange === true && scoped !== null && !local;
  useEffect(() => (onData ? subscribeDataChanges() : undefined), [onData]);

  // A local source's one change signal stands for both the API's changes and a job that ended.
  const onLocalChange = local !== null && scoped !== null
    && (options.revalidateOnDataChange === true || options.revalidateOnJobs !== false);
  useEffect(() => {
    if (!onLocalChange || !local || !scoped) return;
    return local.changes(() => {
      const entry = entries.get(scoped);
      if (entry) void revalidate(entry);
    });
  }, [onLocalChange, local, scoped]);

  // A job that starts or ends usually changes what pages show; the same poll says when a prompt came or went.
  const queue = useQueue(!local);
  const jobMark = options.revalidateOnJobs === false || !queue
    ? null
    : `${queue.active?.id ?? ""}|${queue.recent?.[0]?.id ?? ""}|${queue.recent?.[0]?.status ?? ""}|${options.revalidateOnPrompts ? queue.prompts : ""}`;
  const lastMark = useRef<string | null>(null);
  useEffect(() => {
    if (jobMark === null) return;
    const previous = lastMark.current;
    lastMark.current = jobMark;
    if (previous === null || previous === jobMark || !scoped) return;
    const entry = entries.get(scoped);
    if (entry) void revalidate(entry);
  }, [jobMark, scoped]);

  const refresh = useCallback(async (): Promise<T | undefined> => {
    if (!scoped) { await resolveWorkspace(); return undefined; }
    return await revalidate(entryFor(scoped, latestOptions.current as CachedOptions<unknown>), { fresh: true }) as T | undefined;
  }, [scoped]);
  const mutate = useCallback((data: T) => {
    if (!scoped) return;
    const entry = entryFor(scoped, latestOptions.current as CachedOptions<unknown>);
    entry.data = data;
    entry.error = undefined;
    entry.updatedAt = Date.now();
    if (entry.options.persist !== false) writeStored(scoped, data, entry.updatedAt);
    publish(entry);
  }, [scoped]);

  if (!scoped && key !== null && workspaceError) {
    return { ...EMPTY, error: workspaceError, refresh, mutate };
  }
  if (!scoped && key !== null) return { ...EMPTY, loading: true, refresh, mutate };
  return { ...snapshot, refresh, mutate };
}
