"use client";

/**
 * Where a page component's data comes from (ADR 0554).
 *
 *   const api = useApi();
 *   const list = useCached("recordings", api.getRecordings);
 *   await api.deleteRecording(id);
 *
 * - On the desktop `useApi()` is lib/api itself, with lib/sync-api and lib/schedule: every call
 *   reads or writes the laptop's /api exactly as an import of that function
 *   would.
 * - Ranyar, the Android satellite, renders the same components inside a local
 *   source (app/satellite/local.tsx `PhoneSource`). The functions it names
 *   answer from the phone's own views (read/*, ask/*, change/*). Any other
 *   function rejects with `NotOnThisDevice` without making a request, so a
 *   desktop component on the phone never reaches a laptop's /api.
 * - useCached follows the same source. Inside a local source it keeps its
 *   answers apart from every workspace's, never asks /api which workspace is
 *   active, does not poll the queue or open /api/stream, and reads again when
 *   the source reports changed data.
 *
 * Only the functions of lib/api, lib/sync-api and lib/schedule that return a
 * promise are in the seam (lib/sync-api's since ADR 0558, lib/schedule's since
 * ADR 0562). URL builders and streams
 * (recordingAudioUrl, connectSSE) are not: a component that needs one on the
 * phone takes the phone's URL or stream as a prop.
 */

import { createContext, useContext, useMemo, type ReactNode } from "react";
import * as api from "@/lib/api";
import * as schedule from "@/lib/schedule";
import * as sync from "@/lib/sync-api";

/** The desktop's readers and writers: lib/api, lib/sync-api's for pairings (ADR 0558) and lib/schedule's for
 * reminders (ADR 0562). */
const desktop = { ...api, ...sync, ...schedule };

type Readers<M> = { [K in keyof M as M[K] extends (...args: never[]) => Promise<unknown> ? K : never]: M[K] };

/** Every lib/api, lib/sync-api and lib/schedule function that reads or writes through a request, by name. */
export type Api = Readers<typeof desktop>;

/** The functions a local source answers itself; every other one refuses. */
export type LocalApi = Partial<Api>;

/** What a local source tells useCached in place of the laptop's workspace, queue and change stream. */
export type LocalData = {
  /** Keeps cached answers apart from any workspace's; starts with "@", which no workspace name can. */
  scope: `@${string}`;
  /** The workspace name `useActiveWorkspace` reports. */
  workspace: string;
  /** Calls `listener` when the device's data changed (on Ranyar: a finished sync exchange). */
  changes: (listener: () => void) => () => void;
};

type Source = {
  api: Api;
  /** null on the desktop. */
  local: LocalData | null;
  /** The functions the local sources around this point answer. */
  answers: LocalApi;
};

const DESKTOP: Source = { api: desktop as unknown as Api, local: null, answers: {} };
const Context = createContext<Source>(DESKTOP);

/** A lib/api function a local source does not answer was called. No request was made. */
export class NotOnThisDevice extends Error {
  constructor(readonly reader: string) {
    super(`This device does not answer ${reader}; only a laptop's dashboard does.`);
    this.name = "NotOnThisDevice";
  }
}

/** The readers and writers of the components below: lib/api, lib/sync-api and lib/schedule on the desktop. */
export function useApi(): Api {
  return useContext(Context).api;
}

/** The local source around this point, or null on the desktop. */
export function useLocalData(): LocalData | null {
  return useContext(Context).local;
}

/** `answers`, with every other lib/api function refusing. Each name keeps one
 * function, so a component may list it among a hook's dependencies. */
function refusing(answers: LocalApi): Api {
  const refusals = new Map<string, () => Promise<never>>();
  return new Proxy(answers, {
    get(target, name) {
      if (typeof name !== "string") return undefined;
      const answer = (target as Record<string, unknown>)[name];
      if (answer !== undefined) return answer;
      // Only the desktop's names refuse; anything else (`then`, `toJSON`) is absent.
      if (typeof (desktop as Record<string, unknown>)[name] !== "function") return undefined;
      let refusal = refusals.get(name);
      if (!refusal) {
        refusal = () => Promise.reject(new NotOnThisDevice(name));
        refusals.set(name, refusal);
      }
      return refusal;
    },
  }) as Api;
}

/**
 * Renders `children` on a device's own data. `api` names the functions this
 * part of the page answers; a source inside another adds its functions to the
 * outer one's and keeps the outer `local`. Keep `api` a module constant (or
 * memoized), so the components below see the same functions on every render.
 */
export function LocalSource({ api, local, children }: { api: LocalApi; local: LocalData; children: ReactNode }) {
  const outer = useContext(Context);
  const kept = outer.local ?? local;
  const value = useMemo<Source>(() => {
    const answers = { ...outer.answers, ...api };
    return { api: refusing(answers), local: kept, answers };
  }, [outer.answers, api, kept]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
