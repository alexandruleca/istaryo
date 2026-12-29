// What Settings opens (settings.tsx): one card for each part of the device's own settings. The cards on what Android
// keeps get their state from the page, whose list shows it too; a part whose state is null is not there to set.
import { Check, Moon, Smartphone, Sun, Volume2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import type { ThemeChoice } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { change, hint } from "./local";
import { PageCard } from "./frame";
import { DownloadError, DownloadPart, RemovePart, type OptionalPart } from "./optional-download";
import type { SizeChoice } from "./size";
import type { Place } from "./talk";

/** A setting of the Android host with its state read, and what changes it (host.ts). */
type Setting<S, A extends string> = { state: S; act: (action: A) => void };

export const GATEWAY = "push.quentistaryo.com";

export function Notifications({ host }: { host?: string | null }) {
  return <PageCard role="article">
    {!host ? <p>
      No push service on this phone, so Istaryo checks with your laptops every 15 minutes or more.
      Install a UnifiedPush distributor such as ntfy to hear at once when something needs you.
    </p> : host === GATEWAY ? <p>Through Istaryo&apos;s push gateway, end-to-end encrypted.</p> : <>
      <p>Through {host}, end-to-end encrypted.</p>
      <p className={hint}>On each laptop, run <code>istaryo config set sync.push_hosts {GATEWAY},{host}</code></p>
    </>}
  </PageCard>;
}

export type UpdateState = { version: string; status: string; checked: number; ready: string | null };

export function Updates({ state, act, channel, refresh }: Setting<UpdateState, "install" | "check"> & { channel?: string; refresh: () => void }) {
  return <PageCard role="article">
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
      {state.ready && <Button className="min-h-11" onClick={() => act("install")}>Install {state.ready}</Button>}
      <Button className="min-h-11" variant="outline" onClick={() => act("check")}>Check for updates</Button>
    </div>
  </PageCard>;
}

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

export function Appearance({ theme, chooseTheme, size, chooseSize }: Look) {
  return <PageCard role="article">
    <Choices legend="Theme" name="satellite-theme" rows={THEMES} chosen={theme} choose={chooseTheme} />
    <p className={hint}>System follows Android&apos;s Dark theme setting. The status and navigation bars follow too.</p>
    <Choices legend="Size" name="satellite-size" rows={SIZES} chosen={size} choose={chooseSize} />
    <p className={hint}>
      Automatic goes by your screen&apos;s real pixels per inch. Compact is a tenth smaller, and Large is Android&apos;s own size.
      Android&apos;s Display size and Font size settings still apply.
    </p>
  </PageCard>;
}

/** How many minutes one entry of the PIN counts, 0 to ask every time, and what may be chosen. `asking`: Ranyar's keypad
 * is over the page, so a longer time may still come. */
export type PinState = { minutes: number; choices: number[]; asking: boolean };

/** "30 minutes", "1 hour", "4 hours". */
export const pinTime = (minutes: number) => minutes < 60 ? `${minutes} minutes` : minutes === 60 ? "1 hour" : `${minutes / 60} hours`;

/** How old a PIN a laptop still takes for the person's own words (ADR 0629), whatever they chose here. */
const OWN_WORDS = 30;

/** Ranyar's own PIN (ADR 0622) and how long one entry counts (ADR 0693). Android keeps both, and the page never sees the
 * PIN. "change" opens its keypad over the page, and a longer time does too before it counts. */
export function Unlocking({ state, act }: Setting<PinState, string>) {
  const { minutes } = state;
  return <PageCard role="article">
    <p>
      Ranyar asks for its PIN each time you open it or come back to it, and for each share. {minutes
        ? <>While it stays open, one PIN covers what you do on agents for {pinTime(minutes)}. It lets Echo answer over other apps for as long, until you lock the device.</>
        : <>It also asks for each thing you do on an agent, and for each question to Echo over other apps.</>}
    </p>
    <label className="grid gap-1">
      <span className={hint}>How long one PIN counts</span>
      <select className="h-11 rounded-lg border bg-background px-2" value={minutes} onChange={e => act(e.target.value)}>
        {state.choices.map(choice => <option key={choice} value={choice}>{choice ? pinTime(choice) : "Ask every time"}</option>)}
      </select>
    </label>
    <p className={hint}>
      A longer time takes your PIN first. A shorter one counts at once, also for the PIN you entered last.
      {minutes > OWN_WORDS && <> A message that is to count as your own words still takes a PIN from the last {pinTime(OWN_WORDS)}.</>}
    </p>
    <div><Button className="min-h-11" variant="outline" onClick={() => act("change")}>Change PIN</Button></div>
    <p className={hint}>If you forget it, tap <b>Forgot PIN?</b> on the lock screen. Android&apos;s own screen lock then lets you choose a new one.</p>
  </PageCard>;
}

export type FloatingState = { on: boolean; allowed: boolean };

/** The button over other apps, off until the person turns it on, as the desktop's floating orb is. "on" also opens
 * Android's setting while it does not allow the button, as "allow" does. */
export function FloatingButton({ state, act }: Setting<FloatingState, "on" | "off" | "allow">) {
  return <PageCard role="article">
    <h3 className="font-semibold">Floating button</h3>
    <label className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
      <span>Show it over other apps</span>
      <Switch checked={state.on} onCheckedChange={on => act(on ? "on" : "off")} />
    </label>
    {state.on && !state.allowed && <div role="status" className="grid gap-2">
      <p>Android does not let Ranyar show over other apps yet. In its <b>Display over other apps</b> list, choose Ranyar and allow it.</p>
      <div><Button className="min-h-11" variant="outline" onClick={() => act("allow")}>Open Android&apos;s setting</Button></div>
    </div>}
    <p className={hint}>
      It stays at the edge of the screen while you use other apps. Tap it to open Ranyar, talk to Echo, record a meeting or
      see your agents, and drag it to move it. Ranyar still asks for its PIN when it opens.
    </p>
  </PageCard>;
}

export type LightsState = { available: boolean; on: boolean; reading: boolean; problem: string; lights: { name: string; room: string }[] };

/** The lights and other devices of the person's Google home, for Echo; off until they connect it (ADR 0645, ADR 0671).
 * "connect" opens Google's own consent screen over Ranyar, which comes back to this group. */
export function GoogleHome({ state, act }: Setting<LightsState, "connect" | "off">) {
  const reading = state.reading;
  const rooms = [...new Set(state.lights.map(light => light.room))];
  return <PageCard role="article">
    {!state.on ? <>
      <p>Connect your Google Home, and Echo changes its lights and heating, asks a speaker for music and works plugs, fans, televisions, blinds and vacuums when you ask. No laptop is needed for it.</p>
      <div><Button className="min-h-11" onClick={() => act("connect")}>Connect Google Home</Button></div>
    </> : <>
      <p>Tap <b>Talk</b> and say, for example, <q>turn off the {rooms.find(Boolean)?.toLowerCase() ?? "kitchen"} lights</q>, <q>set the heating to 21 degrees</q>, <q>play some jazz</q> or <q>close the blinds</q>.</p>
      {rooms.map(room => <p key={room}>
        <strong>{room || "No room"}</strong> · {state.lights.filter(light => light.room === room).map(light => light.name).join(", ")}
      </p>)}
      {!state.lights.length && !state.problem && <p role="status">
        {reading ? "Reading your home…" : "Google Home shared no lights and no other devices with Ranyar."}
      </p>}
      <div className="flex flex-wrap gap-2">
        <Button className="min-h-11" variant="outline" onClick={() => act("connect")}>Change what Ranyar may use</Button>
        <Button className="min-h-11" variant="outline" onClick={() => act("off")}>Disconnect</Button>
      </div>
    </>}
    {state.problem && <p role="alert">{state.problem}</p>}
    <p className={hint}>
      Ranyar never asks Google for cameras, and never unlocks, opens or turns off a lock, a door or an alarm system. Your words are
      matched to a device here, on this phone or tablet, and Google Home gets only the change, or what to play. {state.on
        ? "Disconnect stops Ranyar at once. To take back Google's permission as well, remove Ranyar from your Google Account's connections."
        : "Until Google has approved Ranyar, only the accounts on its test list can connect."}
    </p>
  </PageCard>;
}

export type ListenEchoState = { available: boolean; on: boolean; assistant: boolean; microphone: boolean; charging: boolean; listening: boolean; problem: string };

/** "Listen Echo" while the device charges; off until the person turns it on and makes Ranyar Android's assistant
 * (ADR 0647). "on" also asks for the microphone, as "microphone" does; "assistant" opens Android's own list. */
export function ListenEcho({ state, act }: Setting<ListenEchoState, "on" | "off" | "microphone" | "assistant">) {
  const step = !state.on ? null
    : !state.microphone ? <>
      <p>Ranyar may not use the microphone yet.</p>
      <div><Button className="min-h-11" variant="outline" onClick={() => act("microphone")}>Allow the microphone</Button></div>
    </> : !state.assistant ? <>
      <p>
        Android lets only its default assistant listen while you use other apps. Choose Ranyar in the list Android opens. It
        takes the place of your assistant now, such as Google&apos;s: that one&apos;s own wake word and gestures stop until you
        choose it again in the same list. Android warns that an assistant can read your screen. Ranyar never asks for it.
      </p>
      <div><Button className="min-h-11" variant="outline" onClick={() => act("assistant")}>Choose the assistant</Button></div>
    </> : <p>{state.listening ? <>Listening. Say, for example, <q>Listen Echo, set a timer for ten minutes</q>.</>
      : state.charging ? "Starting…" : "It listens once this device charges."}</p>;
  return <PageCard role="article">
    <h3 className="font-semibold">Listen Echo</h3>
    <label className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
      <span>Listen for <q>Listen Echo</q> while this device charges</span>
      <Switch checked={state.on} onCheckedChange={on => act(on ? "on" : "off")} />
    </label>
    {state.problem ? <p role="alert">{state.problem}</p> : step && <div role="status" className="grid gap-2">{step}</div>}
    <p className={hint}>
      A notification shows while it listens. Android writes down the first words of what is said near this device, on this device,
      and Ranyar forgets them unless they begin with <q>Listen Echo</q>. Without your PIN, Echo only sets timers and changes your
      lights and heating, for anyone it hears. Any other question waits until you unlock Ranyar.
    </p>
  </PageCard>;
}

export type EchoPlaceState = { available: boolean; place: Place };
const PLACES: { value: Place; label: string; says: string }[] = [
  { value: "beside", label: "Beside", says: "in the corner, and the app stays in use" },
  { value: "card", label: "Card", says: "at the bottom, with the app visible above" },
  { value: "stage", label: "Stage", says: "on the whole screen, with large words" },
];

/** How Echo shows while another app is open (ADR 0652). */
export function EchoOverApps({ state, act, pin }: Setting<EchoPlaceState, Place> & { /** How many minutes a PIN counts. */ pin?: number }) {
  return <PageCard role="article">
    <h3 className="font-semibold">Echo over other apps</h3>
    <fieldset className="grid gap-1 rounded-xl bg-muted p-1">
      <legend className="sr-only">Where Echo shows</legend>
      {PLACES.map(({ value, label, says }) => <label key={value} className={cn("flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring",
        state.place === value ? "bg-card shadow-sm" : "text-muted-foreground")}>
        <input type="radio" name="echo-place" value={value} checked={state.place === value} className="sr-only" onChange={() => act(value)} />
        <span className="min-w-0 flex-1"><b className="font-medium">{label}</b> · {says}</span>
        {state.place === value && <Check aria-hidden className="size-4 shrink-0" />}
      </label>)}
    </fieldset>
    <p className={hint}>
      Echo comes when you hold the button of Android&apos;s assistant, once Ranyar is that assistant, or when it hears its phrase.
      It asks for your PIN before it answers from your memory{pin === undefined ? "." : pin
        ? `, and then not again for ${pinTime(pin)} unless you lock the device.` : ", each time."}
    </p>
  </PageCard>;
}

export type VoicesState = OptionalPart & { licence: string; look: string; looks: { id: string; title: string; says: string }[] };

/** Which of the three looks Echo has here, and its own voices, not there until the person downloads them (ADR 0653).
 * "look:<id>" chooses, "listen:<id>" speaks a sentence. */
export function Voices({ state, act }: Setting<VoicesState, string>) {
  return <PageCard role="article">
    <h3 className="font-semibold">Echo&apos;s voice</h3>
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
