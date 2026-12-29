import { useEffect, useEffectEvent, useState } from "react";
import { Link2, ScanQrCode } from "lucide-react";
import { PairedDevices } from "@/components/paired-devices";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useApi, type LocalApi } from "@/lib/data-source";
import type { PairedDevice } from "@/lib/sync-api";
import { useCached } from "@/lib/use-cached";
import { change, hint, PhoneSource, readView, Save } from "./local";
import { PageCard, SatellitePage } from "./frame";
import { inSyncAt, type Pair } from "./home";
import { useWidth, type Page } from "./shell";

/** What a tapped notification opens (ADR 0513): an agent's prompt, a Task
 * or an Artifact. A search result or a card on Home opens an Artifact the
 * same way; `from`, the page whose card opened it, is where its Back returns.
 * A link opens a Note too, and an Artifact at the `version` it names; `behind`
 * is what was open where the link stood, null for nothing, and Back shows it again. */
export type Opened = { kind: "agent" | "task" | "artifact" | "note"; id: string; at: number; from?: Page;
  version?: string; behind?: Opened | null };

/** What the floating button over other apps opens, where Google's consent returns to (Orb.kt's QuickAction), and what the
 * lock screen's short line opens when several notifications wait (WebPush.kt's PushNotice). */
const QUICK_ACTIONS = ["ask", "talk", "record", "agents", "needs", "artifacts", "google-home", "echo"] as const;
export type QuickAction = (typeof QUICK_ACTIONS)[number];

/** The Android host adds `open=agent:<prompt>`, `open=task:<id>` or
 * `open=artifact:<id>` to the address's fragment, at unlock or later while the
 * page is open. The floating button's actions come the same way, as
 * `open=page:<action>`, and go to `quick`. */
export function useAddress(open: (item: Opened) => void, quick: (action: QuickAction) => void) {
  const show = useEffectEvent(open);
  const act = useEffectEvent(quick);
  useEffect(() => {
    function read() {
      const part = window.location.hash.replace(/^#/, "").split("&").find(p => p.startsWith("open="));
      if (!part) return;
      window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
      const target = decodeURIComponent(part.slice(5));
      const action = QUICK_ACTIONS.find(name => target === "page:" + name);
      if (action) return act(action);
      const found = /^(agent|task|artifact):([A-Za-z0-9._:-]{1,80})$/.exec(target);
      if (found) show({ kind: found[1] as Opened["kind"], id: found[2], at: Date.now() });
    }
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
}

const DEVICES = "The laptops this device is paired with and when each last synced. What they exchange is encrypted from end to end.";

/** The phone's pairings in the shape the desktop's /api/sync/peers answers, and its changes to one (ADR 0560). */
const PAIRINGS: LocalApi = {
  getPairedDevices: () => readView<PairedDevice[]>("peers"),
  controlPairedDevice: async (id, action, enabled) => {
    await change("peer", action === "enabled" ? { id, action, enabled } : { id, action, confirm: true });
  },
  renamePairedDevice: async (id, name) => { await change("peer", { id, action: "name", name }); },
};

/** A device card's Sync now: an exchange with that pairing at once. */
const syncPairing = (peer: PairedDevice) => change("peer", { id: peer.id, action: "sync" });

function lastSynced(at: number | null) {
  return at ? "Last synced " + new Date(at * 1000).toLocaleString() : "Waiting for first sync";
}

/** Scan a laptop's code, or type it. */
function PairCard({ done }: { done: () => void }) {
  return <>
    <PageCard role="article">
      <ScanQrCode className="size-9" />
      <h2 className="text-xl font-semibold tracking-tight">Pair with a laptop</h2>
      <p>Open Devices and sync on the laptop. Select both directions, enable automatic sync and show a code.</p>
      <Button className="h-12" onClick={() => window.prompt("scan", "")}>Scan QR code</Button>
      <details>
        <summary className="mb-3 cursor-pointer text-center">Enter a code instead</summary>
        <Save label="Connect" submit={fields => change("pair", fields)} done={done}>
          <Input name="code" type="password" autoComplete="off" placeholder="Share code" required aria-label="Share code" />
        </Save>
      </details>
    </PageCard>
    <p className={hint}>You can keep working offline. Changes sync when both devices reconnect.</p>
  </>;
}

/** A phone's short list: each laptop syncing with it and when it last did. */
function PairList({ pairs }: { pairs: Pair[] }) {
  return pairs.map(pair => <PageCard key={pair.name + pair.workspace} role="article">
    <strong>{pair.name} · {pair.workspace}</strong>
    <p>{lastSynced(inSyncAt(pair))}</p>
    {pair.error && <p role="alert">{pair.error}</p>}
  </PageCard>);
}

type DevicesProps = { pairs?: Pair[]; refresh: () => void };

/** Devices: pairing first while nothing is paired, behind Pair another device once something is. From 768 px each
 * pairing shows on the desktop's device card, read from the phone's own pairings; a phone keeps its short list. */
export function Devices(props: DevicesProps) {
  return <PhoneSource api={PAIRINGS}><DevicesPage {...props} /></PhoneSource>;
}

function DevicesPage({ pairs, refresh }: DevicesProps) {
  const tablet = useWidth(768) === true;
  const { getPairedDevices } = useApi();
  // The device cards' own list (the same cache entry): a paused pairing, or one being forgotten, counts as paired.
  const peers = useCached(tablet ? "paired-devices" : null, getPairedDevices, { global: true, revalidateOnJobs: false });
  const paired = !!pairs?.length || (tablet && !!peers.data?.length);
  const [adding, setAdding] = useState(false);
  const action = paired && <Button variant="outline" aria-expanded={adding} onClick={() => setAdding(open => !open)}>
    <Link2 /> Pair another device
  </Button>;
  // Nothing but the header until the status first answers.
  return <SatellitePage title="Devices" description={DEVICES} width="narrow" actions={action}>
    {pairs && <>
      {(!paired || adding) && <PairCard done={() => { setAdding(false); refresh(); }} />}
      {paired && (tablet ? <PairedDevices syncNow={syncPairing} platform grants={false} /> : <PairList pairs={pairs} />)}
    </>}
  </SatellitePage>;
}
