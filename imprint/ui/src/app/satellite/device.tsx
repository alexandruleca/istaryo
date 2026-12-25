import { useEffect, useState } from "react";
import { Check, Link2, Moon, ScanQrCode, Smartphone, Sun } from "lucide-react";
import { toast } from "sonner";
import { PairedDevices } from "@/components/paired-devices";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { useApi, type LocalApi } from "@/lib/data-source";
import type { PairedDevice } from "@/lib/sync-api";
import type { ThemeChoice } from "@/lib/theme";
import { useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";
import { change, hint, PhoneSource, readView, Save } from "./local";
import { PageCard, SatellitePage } from "./frame";
import { inSyncAt, type Pair } from "./home";
import { useWidth, type Page } from "./shell";
import type { SizeChoice } from "./size";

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

const DEVICES = "The laptops this device is paired with and when each last synced, how notifications reach it, its colours and size, how it unlocks and its updates. What they exchange is encrypted from end to end.";

const THEMES: { value: ThemeChoice; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Smartphone },
];

const SIZES: { value: SizeChoice; label: string }[] = [
  { value: "auto", label: "Automatic" },
  { value: "compact", label: "Compact" },
  { value: "large", label: "Large" },
];

/** One of three, side by side. */
function Choices<T extends string>({ legend, name, rows, chosen, choose }: {
  legend: string; name: string; rows: { value: T; label: string; icon?: typeof Sun }[]; chosen: T; choose: (value: T) => void;
}) {
  return <fieldset className="grid gap-1.5">
    <legend className={cn(hint, "mb-1.5")}>{legend}</legend>
    <div className="grid grid-cols-3 gap-1 rounded-xl bg-muted p-1">
      {rows.map(({ value, label, icon: Icon }) => <label key={value} className={cn(
        "flex min-h-11 cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring",
        chosen === value ? "bg-card font-medium shadow-sm" : "text-muted-foreground")}>
        <input type="radio" name={name} value={value} checked={chosen === value} className="sr-only"
          onChange={() => choose(value)} />
        {Icon && <Icon aria-hidden className="size-4" />}
        {label}
      </label>)}
    </div>
  </fieldset>;
}

/** The phone's own look: ui.satellite_theme (ADR 0573) and ui.satellite_size (ADR 0617). */
export type Look = { theme: ThemeChoice; chooseTheme: (theme: ThemeChoice) => void; size: SizeChoice; chooseSize: (size: SizeChoice) => void };

function Appearance({ theme, chooseTheme, size, chooseSize }: Look) {
  return <PageCard role="article">
    <h2 className="font-semibold">Appearance</h2>
    <Choices legend="Theme" name="satellite-theme" rows={THEMES} chosen={theme} choose={chooseTheme} />
    <p className={hint}>System follows Android&apos;s Dark theme setting. The status and navigation bars follow too.</p>
    <Choices legend="Size" name="satellite-size" rows={SIZES} chosen={size} choose={chooseSize} />
    <p className={hint}>
      Automatic goes by your screen&apos;s real pixels per inch. Compact is a tenth smaller, and Large is Android&apos;s own size.
      Android&apos;s Display size and Font size settings still apply.
    </p>
  </PageCard>;
}

type FaceState = { offered: boolean; on: boolean };

/** Only the Android host answers; "on" and "off" ask it for a change, which `ranyar-face` tells once made. */
function face(choice: string): FaceState | null {
  try {
    const reply = window.prompt("face", choice);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** Whether a face counts for opening Ranyar, sharing and agent actions (ADR 0616). Android keeps the choice. */
function Unlocking() {
  // Rendered only once the status read answered, so never while the page is exported.
  const [state, setState] = useState(() => face(""));
  useEffect(() => {
    const read = () => setState(face(""));
    addEventListener("ranyar-face", read);
    return () => removeEventListener("ranyar-face", read);
  }, []);
  if (!state) return null;
  return <PageCard role="article">
    <h2 className="font-semibold">Unlocking</h2>
    <label className="flex min-h-11 items-center justify-between gap-3">
      <span>Use your face</span>
      <Switch checked={state.offered && state.on} disabled={!state.offered} onCheckedChange={on => { face(on ? "on" : "off"); }} />
    </label>
    <p className={hint}>
      {!state.offered
        ? "Android offers apps no face recognition on this device, even if your face opens its lock screen. Ranyar asks for your fingerprint or screen lock."
        : "It opens Ranyar, sends what you share and confirms what you do on an agent. With it off, Ranyar asks for your fingerprint or screen lock."}
    </p>
  </PageCard>;
}

export type Laptop = { fingerprint: string; name: string };

/** The laptop asked first, kept as the phone's sync.home_device; "" asks the one seen last (ADR 0614). */
function DefaultDevice({ laptops, kept, changed }: { laptops: Laptop[]; kept: string; changed: () => void }) {
  // This choice until the phone's status, read every two seconds, carries it.
  const [picked, setPicked] = useState<string>();
  const chosen = picked ?? kept;
  const choose = async (fingerprint: string) => {
    setPicked(fingerprint);
    try { await change("home-device", { fingerprint }); changed(); }
    catch (e) { setPicked(undefined); toast.error("This device could not keep the default device: " + String(e)); }
  };
  const alike = (name: string) => laptops.filter(laptop => laptop.name === name).length > 1;
  const rows = [{ value: "", label: "Automatic", note: "the laptop seen last" },
    ...laptops.map(({ fingerprint, name }) => ({ value: fingerprint, label: name, note: alike(name) ? fingerprint : "" }))];
  return <PageCard role="article">
    <h2 className="font-semibold">Default device</h2>
    <fieldset className="grid gap-1 rounded-xl bg-muted p-1">
      <legend className="sr-only">Default device</legend>
      {rows.map(({ value, label, note }) => <label key={value} className={cn(
        "flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring",
        chosen === value ? "bg-card font-medium shadow-sm" : "text-muted-foreground")}>
        <input type="radio" name="satellite-home-device" value={value} checked={chosen === value} className="sr-only"
          onChange={() => choose(value)} />
        <span className="min-w-0 flex-1">{label}{note && <span className="font-normal text-muted-foreground"> · {note}</span>}</span>
        {chosen === value && <Check aria-hidden className="size-4 shrink-0" />}
      </label>)}
    </fieldset>
    <p className={hint}>
      It answers Ask and Search, takes what you share, and shows its memory on Home. While it is offline, the laptop seen last does.
      New sessions open on it, and it transcribes your new recordings.
    </p>
  </PageCard>;
}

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

/** What Devices shows of the phone's read/status. */
type DeviceStatus = { pairs: Pair[]; push?: string | null; channel?: string; laptops?: Laptop[]; home_device?: string };

type DevicesProps = {
  status?: DeviceStatus; refresh: () => void; homeChanged: () => void; look: Look;
};

/** Devices: pairing first while nothing is paired, behind Pair another device once something is. From 768 px each
 * pairing shows on the desktop's device card, read from the phone's own pairings; a phone keeps its short list. */
export function Devices(props: DevicesProps) {
  return <PhoneSource api={PAIRINGS}><DevicesPage {...props} /></PhoneSource>;
}

function DevicesPage({ status, refresh, homeChanged, look }: DevicesProps) {
  const pairs = status?.pairs ?? [];
  const laptops = status?.laptops ?? [];
  const tablet = useWidth(768) === true;
  const { getPairedDevices } = useApi();
  // The device cards' own list (the same cache entry): a paused pairing, or one being forgotten, counts as paired.
  const peers = useCached(tablet ? "paired-devices" : null, getPairedDevices, { global: true, revalidateOnJobs: false });
  const paired = pairs.length > 0 || (tablet && !!peers.data?.length);
  const [adding, setAdding] = useState(false);
  const action = paired && <Button variant="outline" aria-expanded={adding} onClick={() => setAdding(open => !open)}>
    <Link2 /> Pair another device
  </Button>;
  // Nothing but the header until the status first answers.
  return <SatellitePage title="Devices" description={DEVICES} width="narrow" actions={action}>
    {status && <>
      {(!paired || adding) && <PairCard done={() => { setAdding(false); refresh(); }} />}
      {paired && (tablet ? <PairedDevices syncNow={syncPairing} platform grants={false} /> : <PairList pairs={pairs} />)}
      {/* With one laptop there is nothing to choose. */}
      {laptops.length > 1 && <DefaultDevice laptops={laptops} kept={status.home_device ?? ""} changed={homeChanged} />}
      <Notifications host={status.push} />
      <Appearance {...look} />
      <Unlocking />
      <Updates channel={status.channel} refresh={refresh} />
    </>}
  </SatellitePage>;
}
