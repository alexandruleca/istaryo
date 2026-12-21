import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { change, hint } from "./local";
import { PageCard } from "./frame";
import type { Page } from "./shell";

/** What a tapped notification opens (ADR 0513): an agent's prompt, a Task
 * or an Artifact. A search result or a card on Home opens an Artifact the
 * same way; `from`, the page whose card opened it, is where its Back returns. */
export type Opened = { kind: "agent" | "task" | "artifact"; id: string; at: number; from?: Page };

/** The Android host adds `open=agent:<prompt>` or `open=task:<id>` to the
 * address's fragment, at unlock or later while the page is open. The page
 * also takes `open=artifact:<id>`, which no notification sends yet
 * (MainActivity passes only agent and task targets). */
export function useOpened() {
  const [opened, setOpened] = useState<Opened>();
  useEffect(() => {
    function read() {
      const part = window.location.hash.replace(/^#/, "").split("&").find(p => p.startsWith("open="));
      if (!part) return;
      window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
      const found = /^(agent|task|artifact):([A-Za-z0-9._:-]{1,80})$/.exec(decodeURIComponent(part.slice(5)));
      if (found) setOpened({ kind: found[1] as Opened["kind"], id: found[2], at: Date.now() });
    }
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  return [opened, setOpened] as const;
}

const GATEWAY = "push.quentistaryo.com";

export function Notifications({ host }: { host?: string | null }) {
  return <PageCard role="article">
    <h2 className="font-semibold">Notifications</h2>
    {!host ? <p>
      No push service on this phone, so Istaryo checks with your laptops every 15 minutes or more.
      Install a UnifiedPush distributor such as ntfy to hear at once when something needs you.
    </p> : host === GATEWAY ? <p>Through Istaryo&apos;s push gateway, end-to-end encrypted.</p> : <>
      <p>Through {host}, end-to-end encrypted.</p>
      <p className={hint}>On each laptop, run <code>istaryo config set sync.push_hosts {GATEWAY},{host}</code></p>
    </>}
  </PageCard>;
}

type UpdateState = { version: string; status: string; checked: number; ready: string | null };

/** Only the Android host answers; any other browser leaves the section out. */
function native(action: string): UpdateState | null {
  try {
    const reply = window.prompt("update", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

export function Updates({ channel, refresh }: { channel?: string; refresh: () => void }) {
  // Rendered only once the status read answered, so never while the page is exported.
  const [state, setState] = useState(() => native("status"));
  const hosted = state !== null;
  useEffect(() => {
    if (!hosted) return;
    const timer = setInterval(() => setState(native("status")), 3000);
    return () => clearInterval(timer);
  }, [hosted]);
  if (!state) return null;
  return <PageCard role="article">
    <h2 className="font-semibold">Updates</h2>
    <p>Istaryo Ranyar {state.version}</p>
    <label className="grid gap-1">
      <span className={hint}>Update channel</span>
      <select className="h-11 rounded-lg border bg-background px-2" aria-label="Update channel" value={channel ?? "stable"}
        onChange={async e => {
          try { await change("update-channel", { channel: e.target.value }); refresh(); }
          catch (error) { toast.error(String(error)); }
        }}>
        <option value="stable">Stable releases</option>
        <option value="dev">Dev builds as well</option>
      </select>
    </label>
    {state.status && <p role="status" className={hint}>{state.status}</p>}
    <div className="flex flex-wrap gap-2">
      {state.ready && <Button className="min-h-11" onClick={() => setState(native("install"))}>Install {state.ready}</Button>}
      <Button className="min-h-11" variant="outline" onClick={() => setState(native("check"))}>Check for updates</Button>
    </div>
  </PageCard>;
}
