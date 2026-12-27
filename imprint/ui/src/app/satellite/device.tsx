import { useEffect, useEffectEvent, useState } from "react";
import { Check, Link2, Moon, ScanQrCode, Smartphone, Sun, Volume2 } from "lucide-react";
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
import { DownloadError, DownloadPart, RemovePart, type OptionalPart } from "./optional-download";
import { useWidth, type Page } from "./shell";
import type { SizeChoice } from "./size";
import type { Place } from "./talk";

/** What a tapped notification opens (ADR 0513): an agent's prompt, a Task
 * or an Artifact. A search result or a card on Home opens an Artifact the
 * same way; `from`, the page whose card opened it, is where its Back returns.
 * A link opens a Note too, and an Artifact at the `version` it names; `behind`
 * is what was open where the link stood, null for nothing, and Back shows it again. */
export type Opened = { kind: "agent" | "task" | "artifact" | "note"; id: string; at: number; from?: Page;
  version?: string; behind?: Opened | null };

/** What the floating button over other apps opens, and where Google's consent returns to (Orb.kt's QuickAction). */
const QUICK_ACTIONS = ["ask", "talk", "record", "agents", "needs", "devices"] as const;
export type QuickAction = (typeof QUICK_ACTIONS)[number];

/** The Android host adds `open=agent:<prompt>` or `open=task:<id>` to the
 * address's fragment, at unlock or later while the page is open. The page
 * also takes `open=artifact:<id>`, which no notification sends yet
 * (MainActivity passes only agent and task targets). The floating button's
 * actions come the same way, as `open=page:<action>`, and go to `quick`. */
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

const DEVICES = "The laptops this device is paired with and when each last synced, how notifications reach it, its floating button, the lights, thermostats and speakers Echo can change, whether it listens for “Listen Echo”, how it shows over other apps and sounds, its colours and size, how it unlocks and its updates. What they exchange is encrypted from end to end.";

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

/** Only the Android host answers, with how long one entry of the PIN counts; "change" opens its keypad over the page. */
function pin(action: string): { minutes: number } | null {
  try {
    const reply = window.prompt("pin", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** Ranyar's own PIN (ADR 0622). Android keeps it, and the page never sees it. */
function Unlocking() {
  // Rendered only once the status read answered, so never while the page is exported.
  const [state] = useState(() => pin(""));
  if (!state) return null;
  return <PageCard role="article">
    <h2 className="font-semibold">Unlocking</h2>
    <p>
      Ranyar asks for its PIN each time you open it or come back to it, and for each share. While it stays open, what
      you do on an agent asks at most once every {state.minutes} minutes. Echo may answer over other apps
      for {state.minutes} minutes after a PIN, until you lock the device.
    </p>
    <div><Button className="min-h-11" variant="outline" onClick={() => { pin("change"); }}>Change PIN</Button></div>
    <p className={hint}>If you forget it, tap <b>Forgot PIN?</b> on the lock screen. Android&apos;s own screen lock then lets you choose a new one.</p>
  </PageCard>;
}

type FloatingState = { on: boolean; allowed: boolean };

/** Only the Android host answers. "on" also opens Android's setting while it does not allow the button, as "allow" does. */
function floating(action: "status" | "on" | "off" | "allow"): FloatingState | null {
  try {
    const reply = window.prompt("floating-button", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** The button over other apps, off until the person turns it on, as the desktop's floating orb is. */
function FloatingButton() {
  // Rendered only once the status read answered, so never while the page is exported.
  const [state, setState] = useState(() => floating("status"));
  const hosted = state !== null;
  useEffect(() => {
    if (!hosted) return;
    // Its notification turns it off too, over the open page.
    const read = () => setState(floating("status"));
    window.addEventListener("focus", read);
    return () => window.removeEventListener("focus", read);
  }, [hosted]);
  if (!state) return null;
  return <PageCard role="article">
    <h2 className="font-semibold">Floating button</h2>
    <label className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
      <span>Show it over other apps</span>
      <Switch checked={state.on} onCheckedChange={on => setState(floating(on ? "on" : "off"))} />
    </label>
    {state.on && !state.allowed && <div role="status" className="grid gap-2">
      <p>Android does not let Ranyar show over other apps yet. In its <b>Display over other apps</b> list, choose Ranyar and allow it.</p>
      <div><Button className="min-h-11" variant="outline" onClick={() => setState(floating("allow"))}>Open Android&apos;s setting</Button></div>
    </div>}
    <p className={hint}>
      It stays at the edge of the screen while you use other apps. Tap it to open Ranyar, talk to Echo, record a meeting or
      see your agents, and drag it to move it. Ranyar still asks for its PIN when it opens.
    </p>
  </PageCard>;
}

type LightsState = { available: boolean; on: boolean; reading: boolean; problem: string; lights: { name: string; room: string }[] };

/** Only the Android host answers. "connect" opens Google's own consent screen over Ranyar, which comes back to this page. */
function lights(action: "status" | "read" | "connect" | "off"): LightsState | null {
  try {
    const reply = window.prompt("lights", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** The lights, thermostats and speakers of the person's Google home, for Echo; off until they connect it (ADR 0645, ADR 0654, ADR 0655). */
function Lights() {
  // Rendered only once the read answered, so never while the page is exported.
  const [state, setState] = useState(() => lights("read"));
  const reading = state?.reading === true;
  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(() => setState(lights("status")), 500);
    return () => clearInterval(timer);
  }, [reading]);
  if (!state?.available) return null;
  const rooms = [...new Set(state.lights.map(light => light.room))];
  return <PageCard role="article">
    <h2 className="font-semibold">Lights</h2>
    {!state.on ? <>
      <p>Connect your Google Home, and Echo turns its lights on and off, dims them, sets the heating and asks a speaker for music when you ask. No laptop is needed for it.</p>
      <div><Button className="min-h-11" onClick={() => setState(lights("connect"))}>Connect Google Home</Button></div>
    </> : <>
      <p>Tap <b>Talk</b> and say, for example, <q>turn off the {rooms.find(Boolean)?.toLowerCase() ?? "kitchen"} lights</q>, <q>set the heating to 21 degrees</q> or <q>play some jazz</q>.</p>
      {rooms.map(room => <p key={room}>
        <strong>{room || "No room"}</strong> · {state.lights.filter(light => light.room === room).map(light => light.name).join(", ")}
      </p>)}
      {!state.lights.length && !state.problem && <p role="status">
        {reading ? "Reading your home…" : "Google Home shared no lights, thermostats or speakers with Ranyar."}
      </p>}
      <div className="flex flex-wrap gap-2">
        <Button className="min-h-11" variant="outline" onClick={() => setState(lights("connect"))}>Change what Ranyar may use</Button>
        <Button className="min-h-11" variant="outline" onClick={() => setState(lights("off"))}>Disconnect</Button>
      </div>
    </>}
    {state.problem && <p role="alert">{state.problem}</p>}
    <p className={hint}>
      Ranyar asks Google for lights, light switches, thermostats, temperature sensors and speakers only, never for locks, doors or cameras. Your words are
      matched to one of them on this device, and Google Home gets only the change, or what to play. {state.on
        ? "Disconnect stops Ranyar at once. To take back Google's permission as well, remove Ranyar from your Google Account's connections."
        : "Until Google has approved Ranyar, only the accounts on its test list can connect."}
    </p>
  </PageCard>;
}

type ListenEchoState = { available: boolean; on: boolean; assistant: boolean; microphone: boolean; charging: boolean; listening: boolean; problem: string };

/** Only the Android host answers. "on" also asks for the microphone, as "microphone" does; "assistant" opens Android's own list. */
function listenEcho(action: "status" | "on" | "off" | "microphone" | "assistant"): ListenEchoState | null {
  try {
    const reply = window.prompt("listen-echo", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

type EchoPlaceState = { available: boolean; place: Place };
const PLACES: { value: Place; label: string; says: string }[] = [
  { value: "beside", label: "Beside", says: "in the corner, and the app stays in use" },
  { value: "card", label: "Card", says: "at the bottom, with the app visible above" },
  { value: "stage", label: "Stage", says: "on the whole screen, with large words" },
];

/** Only the Android host answers: "" reads, a place chooses it. */
function echoPlace(action: Place | ""): EchoPlaceState | null {
  try {
    const reply = window.prompt("echo-place", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** How Echo shows while another app is open (ADR 0652). */
function EchoOverApps() {
  // Rendered only once the status read answered, so never while the page is exported.
  const [state, setState] = useState(() => echoPlace(""));
  if (!state?.available) return null;
  return <PageCard role="article">
    <h2 className="font-semibold">Echo over other apps</h2>
    <fieldset className="grid gap-1 rounded-xl bg-muted p-1">
      <legend className="sr-only">Where Echo shows</legend>
      {PLACES.map(({ value, label, says }) => <label key={value} className={cn("flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring",
        state.place === value ? "bg-card shadow-sm" : "text-muted-foreground")}>
        <input type="radio" name="echo-place" value={value} checked={state.place === value} className="sr-only" onChange={() => setState(echoPlace(value))} />
        <span className="min-w-0 flex-1"><b className="font-medium">{label}</b> · {says}</span>
        {state.place === value && <Check aria-hidden className="size-4 shrink-0" />}
      </label>)}
    </fieldset>
    <p className={hint}>
      Echo comes when you hold the button of Android&apos;s assistant, once Ranyar is that assistant, or when it hears its phrase.
      It asks for your PIN before it answers from your memory, and then not again for 30 minutes unless you lock the device.
    </p>
  </PageCard>;
}

/** "Listen Echo" while the device charges; off until the person turns it on and makes Ranyar Android's assistant (ADR 0647). */
function ListenEcho() {
  // Rendered only once the status read answered, so never while the page is exported.
  const [state, setState] = useState(() => listenEcho("status"));
  const on = state?.on === true;
  useEffect(() => {
    if (!on) return;
    // The charger, Android's own questions and its notification change it from outside.
    const timer = setInterval(() => setState(listenEcho("status")), 2000);
    return () => clearInterval(timer);
  }, [on]);
  if (!state?.available) return null;
  const step = !state.on ? null
    : !state.microphone ? <>
      <p>Ranyar may not use the microphone yet.</p>
      <div><Button className="min-h-11" variant="outline" onClick={() => setState(listenEcho("microphone"))}>Allow the microphone</Button></div>
    </> : !state.assistant ? <>
      <p>
        Android lets only its default assistant listen while you use other apps. Choose Ranyar in the list Android opens. It
        takes the place of your assistant now, such as Google&apos;s: that one&apos;s own wake word and gestures stop until you
        choose it again in the same list. Android warns that an assistant can read your screen. Ranyar never asks for it.
      </p>
      <div><Button className="min-h-11" variant="outline" onClick={() => setState(listenEcho("assistant"))}>Choose the assistant</Button></div>
    </> : <p>{state.listening ? <>Listening. Say, for example, <q>Listen Echo, set a timer for ten minutes</q>.</>
      : state.charging ? "Starting…" : "It listens once this device charges."}</p>;
  return <PageCard role="article">
    <h2 className="font-semibold">Listen Echo</h2>
    <label className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
      <span>Listen for <q>Listen Echo</q> while this device charges</span>
      <Switch checked={state.on} onCheckedChange={on => setState(listenEcho(on ? "on" : "off"))} />
    </label>
    {state.problem ? <p role="alert">{state.problem}</p> : step && <div role="status" className="grid gap-2">{step}</div>}
    <p className={hint}>
      A notification shows while it listens. Android writes down the first words of what is said near this device, on this device,
      and Ranyar forgets them unless they begin with <q>Listen Echo</q>. Without your PIN, Echo only sets timers and changes your
      lights and heating, for anyone it hears. Any other question waits until you unlock Ranyar.
    </p>
  </PageCard>;
}

type VoicesState = OptionalPart & { licence: string; look: string; looks: { id: string; title: string; says: string }[] };

/** Only the Android host answers: "" reads, "look:<id>" chooses, "listen:<id>" speaks a sentence. */
function voices(action = ""): VoicesState | null {
  try {
    const reply = window.prompt("voices", action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** Which of the three looks Echo has here, and its own voices, not there until the person downloads them (ADR 0653). */
function Voices() {
  // Rendered only once the read answered, so never while the page is exported.
  const [state, setState] = useState(() => voices());
  const loading = state != null && state.downloading !== null;
  useEffect(() => {
    if (!loading) return;
    const timer = setInterval(() => setState(voices()), 1000);
    return () => clearInterval(timer);
  }, [loading]);
  if (!state) return null;
  const act = (action: string) => setState(voices(action));
  return <PageCard role="article">
    <h2 className="font-semibold">Echo&apos;s voice</h2>
    <fieldset className="grid gap-1 rounded-xl bg-muted p-1">
      <legend className="sr-only">Who speaks</legend>
      {state.looks.map(({ id, title, says }) => <div key={id} className={cn("flex items-center gap-1 rounded-lg pr-1",
        state.look === id ? "bg-card shadow-sm" : "text-muted-foreground")}>
        <label className="flex min-h-11 min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring">
          <input type="radio" name="satellite-look" value={id} checked={state.look === id} className="sr-only" onChange={() => act("look:" + id)} />
          <span className="min-w-0 flex-1"><b className="font-medium">{title}</b> · {says}</span>
          {state.look === id && <Check aria-hidden className="size-4 shrink-0" />}
        </label>
        {state.installed && <Button variant="ghost" className="size-11" aria-label={"Listen to " + title} onClick={() => act("listen:" + id)}>
          <Volume2 />
        </Button>}
      </div>)}
    </fieldset>
    <DownloadError part={state} />
    {state.installed ? <>
      <p className={hint}>The voices are made on this device, in English and Romanian. Android&apos;s voice reads the other languages.</p>
      <RemovePart what="voices" part={state} remove={() => act("remove")} />
    </> : <>
      <p>Until you download these voices, Android&apos;s own voice reads for all three.</p>
      <DownloadPart part={state} act={act} />
      <p className={hint}>
        They come from Hugging Face and then need no network and no laptop. They are Supertonic 3 by Supertone, under
        the <a href={state.licence} className="underline">OpenRAIL-M licence</a>. It forbids some uses, such as impersonating
        someone without their consent, and by downloading you agree to it.
      </p>
    </>}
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
      <FloatingButton />
      <Lights />
      <ListenEcho />
      <EchoOverApps />
      <Voices />
      <Appearance {...look} />
      <Unlocking />
      <Updates channel={status.channel} refresh={refresh} />
    </>}
  </SatellitePage>;
}
