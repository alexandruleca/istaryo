// Ranyar's Settings (ADR 0672): a list that says what each part is set to now. A tablet opens a part beside the list,
// a phone in its place, as Android's own settings do. Devices keeps only the paired laptops.
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Bell, ChevronRight, CircleDot, Ear, Home as HomeIcon, Lock, MessageCircle, Palette, RefreshCw, Search, TabletSmartphone, Volume2,
  type LucideIcon,
} from "lucide-react";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { useHost } from "./host";
import { hint } from "./local";
import { SatellitePage } from "./frame";
import {
  Appearance, EchoOverApps, FloatingButton, GATEWAY, GoogleHome, ListenEcho, Notifications, pinTime, Unlocking, Updates, Voices,
  type EchoPlaceState, type FloatingState, type LightsState, type ListenEchoState, type Look, type PinState, type UpdateState,
  type VoicesState,
} from "./settings-cards";
import { useWidth, type Go } from "./shell";
import type { Place } from "./talk";
import { DefaultDevice, LocalModel, Order, order, Provider, useHome, type Laptop } from "./who-answers";

/** The parts of Settings and what each is called, also in a phone's top bar. */
export const SETTINGS = {
  answers: "Who answers", echo: "Echo", home: "Google Home", notifications: "Notifications", appearance: "Appearance", pin: "PIN",
  updates: "Updates",
} as const;
export type SettingsPart = keyof typeof SETTINGS;

/** What Settings shows of the phone's read/status. */
type SettingsStatus = { push?: string | null; channel?: string; laptops?: Laptop[]; home_device?: string };

type Part = {
  id: SettingsPart; icon: LucideIcon; /** What it is set to. */ now: string;
  /** What else the search finds it by. */ words: string; body: ReactNode;
};
/** A switch in the list itself, below Echo, whose part has the rest of it. */
type Quick = { title: string; icon: LucideIcon; now: string; words: string; on: boolean; set: (on: boolean) => void };

const HEAD = "What Ranyar does on this device. Your laptops keep their own settings.";
const THEME = { light: "Light theme", dark: "Dark theme", system: "System theme" };
const SIZE = { auto: "automatic size", compact: "compact", large: "large" };
const PLACE: Record<Place, string> = { beside: "beside other apps", card: "as a card over other apps", stage: "on the whole screen" };

const listenNow = (state: ListenEchoState) => !state.on ? "Off" : state.problem ? "Has a problem"
  : !state.microphone ? "Needs the microphone" : !state.assistant ? "Needs to be Android's assistant"
  : state.listening ? "Listening" : state.charging ? "Starting…" : "Waits for the charger";
const lightsNow = (state: LightsState) => !state.on ? "Not connected" : state.problem ? "Has a problem"
  : state.lights.length ? `Connected · ${state.lights.length} ${state.lights.length === 1 ? "device" : "devices"}`
  : state.reading ? "Reading your home…" : "Connected · no devices";
const sentence = (words: string) => words.charAt(0).toUpperCase() + words.slice(1);

export function Settings({ status, open, setOpen, go, look, refresh, homeChanged }: {
  status: SettingsStatus; open?: SettingsPart; setOpen: (part?: SettingsPart) => void; go: Go; look: Look;
  refresh: () => void; homeChanged: () => void;
}) {
  const wide = useWidth(768) === true;
  const { home, refresh: askHome, setModel } = useHome(3000);
  const changed = () => { askHome(); homeChanged(); };
  const voices = useHost<VoicesState, string>("voices", { wait: state => state.downloading === null ? 0 : 1000 });
  const place = useHost<EchoPlaceState, Place>("echo-place");
  // The charger, Android's own questions and its notification change it from outside.
  const listen = useHost<ListenEchoState, "on" | "off" | "microphone" | "assistant">("listen-echo", { first: "status", again: "status", wait: state => state.on ? 2000 : 0 });
  const floating = useHost<FloatingState, "on" | "off" | "allow">("floating-button", { first: "status", again: "status" });
  // Google's answer comes after its consent screen closed, and so after this page is back.
  const lights = useHost<LightsState, "connect" | "off">("lights", { first: "read", again: "status",
    wait: state => state.reading ? 500 : state.available && !state.on ? 2000 : 0 });
  const updates = useHost<UpdateState, "install" | "check">("update", { first: "status", again: "status", wait: () => 3000 });
  // A longer time counts once the PIN is entered, over the open page.
  const pin = useHost<PinState, string>("pin", { wait: state => state.asking ? 500 : 0 });
  // The floating button's notification turns it off too, over the open page.
  const readFloating = floating.read;
  useEffect(() => {
    window.addEventListener("focus", readFloating);
    return () => window.removeEventListener("focus", readFloating);
  }, [readFloating]);

  const laptops = status.laptops ?? [];
  const steps = home && order(home, laptops, status.home_device ?? "");
  const speaks = voices.state?.looks.find(({ id }) => id === voices.state?.look)?.title;
  const echo = [speaks, place.state?.available && PLACE[place.state.place]].filter(Boolean).join(" · ");
  const parts: Part[] = [{
    id: "answers", icon: MessageCircle, words: "chat ask default device laptop server cloud provider key model memory anthropic openai gemini",
    now: !steps ? "" : steps.length ? sentence(steps.filter(step => !step.aside).map((step, i) => i ? step.name.replace(/^(This|Your)\b/, word => word.toLowerCase()) : step.name).join(", then "))
      : "Nobody yet",
    body: <>
      {steps && <Order steps={steps} able={!!home.model} />}
      {/* With one laptop there is nothing to choose. */}
      {laptops.length > 1 && <DefaultDevice laptops={laptops} kept={status.home_device ?? ""} changed={changed} />}
      {home?.model && <LocalModel state={home.model} cloud={home.cloud} changed={setModel} />}
      {home && <Provider cloud={home.cloud} changed={askHome} />}
    </>,
  }];
  if (voices.state || place.state?.available || listen.state?.available || floating.state) parts.push({
    id: "echo", icon: Volume2, now: sentence(echo), words: "voice assistant talk speak listen floating button beside card stage",
    body: <>
      {voices.state && <Voices state={voices.state} act={voices.act} />}
      {place.state?.available && <EchoOverApps state={place.state} act={place.act} pin={pin.state?.minutes} />}
      {listen.state?.available && <ListenEcho state={listen.state} act={listen.act} />}
      {floating.state && <FloatingButton state={floating.state} act={floating.act} />}
    </>,
  });
  if (lights.state?.available) parts.push({
    id: "home", icon: HomeIcon, now: lightsNow(lights.state), words: "lights heating thermostat speaker music plug blinds television vacuum",
    body: <GoogleHome state={lights.state} act={lights.act} />,
  });
  parts.push({
    id: "notifications", icon: Bell, words: "push ntfy unifiedpush",
    now: !status.push ? "Every 15 minutes or more" : status.push === GATEWAY ? "At once" : `At once, through ${status.push}`,
    body: <Notifications host={status.push} />,
  }, {
    id: "appearance", icon: Palette, now: `${THEME[look.theme]} · ${SIZE[look.size]}`, words: "colours colors font zoom", body: <Appearance {...look} />,
  });
  if (pin.state) parts.push({
    id: "pin", icon: Lock, now: pin.state.minutes ? `Counts for ${pinTime(pin.state.minutes)}` : "Asks every time",
    words: "unlock lock password security time", body: <Unlocking state={pin.state} act={pin.act} />,
  });
  if (updates.state) parts.push({
    id: "updates", icon: RefreshCw, words: "version release channel stable dev install",
    now: updates.state.ready ? `${updates.state.ready} is ready to install` : `Ranyar ${updates.state.version}`,
    body: <Updates state={updates.state} act={updates.act} channel={status.channel} refresh={refresh} />,
  });
  const quick: Quick[] = [];
  if (listen.state?.available) quick.push({
    title: "Listen Echo", icon: Ear, now: listenNow(listen.state), words: "echo wake word phrase microphone charge", on: listen.state.on,
    // What it still needs is said, with its buttons, in Echo's part.
    set: on => { const now = listen.act(on ? "on" : "off"); if (now?.on && !(now.microphone && now.assistant && !now.problem)) setOpen("echo"); },
  });
  if (floating.state) quick.push({
    title: "Floating button", icon: CircleDot, words: "echo orb other apps", on: floating.state.on,
    now: !floating.state.on ? "Off" : floating.state.allowed ? "Over other apps" : "Android does not allow it yet",
    set: on => { const now = floating.act(on ? "on" : "off"); if (now?.on && !now.allowed) setOpen("echo"); },
  });

  const shown = parts.find(({ id }) => id === open) ?? (wide ? parts[0] : undefined);
  // On a phone the part takes the list's place and the list the part's: from the top, with the focus on what opened it.
  const last = useRef(open);
  useEffect(() => {
    const from = last.current;
    last.current = open;
    if (from === open || wide) return;
    document.getElementById("satellite-page")?.scrollTo(0, 0);
    document.getElementById(open ? "settings-part" : "settings-" + from)?.focus({ preventScroll: true });
  }, [open, wide]);

  // What a tablet shows by itself stays open once it is used, also when the device is turned and the list has no room.
  const part = shown && <section id="settings-part" tabIndex={-1} aria-label={SETTINGS[shown.id]} onFocus={() => { if (!open) setOpen(shown.id); }}
    className="grid min-w-0 max-w-2xl content-start gap-3 outline-none md:gap-4">
    {wide && <h2 className="pt-1 text-xl font-semibold tracking-tight">{SETTINGS[shown.id]}</h2>}
    {/* Each part's fields start anew. */}
    <div key={shown.id} className="contents">{shown.body}</div>
  </section>;
  const list = <PartList parts={parts} quick={quick} shown={wide ? shown?.id : undefined} open={setOpen} devices={() => go("Devices")} />;
  return <SatellitePage title="Settings" description={HEAD} width="wide">
    {/* One shape at every width, so turning the device keeps what the person is typing in a part. */}
    <div className={cn("grid items-start", wide && "grid-cols-[280px_minmax(0,1fr)] gap-6 lg:grid-cols-[340px_minmax(0,1fr)]")}>
      {(wide || !part) && <div className={cn("min-w-0", wide && "sticky top-0 max-h-[calc(100dvh-5rem)] overflow-y-auto")}>{list}</div>}
      {part}
    </div>
  </SatellitePage>;
}

/** The list: a search, each part with what it is set to, the two switches below Echo, and the way to Devices. */
function PartList({ parts, quick, shown, open, devices }: {
  parts: Part[]; quick: Quick[]; shown?: SettingsPart; open: (part: SettingsPart) => void; devices: () => void;
}) {
  const [query, setQuery] = useState("");
  const wanted = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = (...texts: string[]) => wanted.every(word => texts.join(" ").toLowerCase().includes(word));
  const found = parts.filter(({ id, now, words }) => matches(SETTINGS[id], now, words));
  const switches = quick.filter(({ title, now, words }) => matches(title, now, words));
  const rows = found.map(({ id, icon, now }) => <Row key={id} id={"settings-" + id} icon={icon} title={SETTINGS[id]} now={now} on={shown === id} open={() => open(id)} />);
  // Below Echo, or where it would be when only a switch is found.
  const at = found.findIndex(({ id }) => id === "echo") + 1;
  rows.splice(at, 0, ...switches.map(({ title, icon: Icon, now, on, set }) => <div key={title} className="flex min-h-14 items-center gap-3 rounded-xl px-3">
    <span className="flex size-10 shrink-0 items-center justify-center"><Icon className="size-4.5 text-muted-foreground" aria-hidden /></span>
    <span className="min-w-0 flex-1 text-sm"><span className="block font-medium">{title}</span><span className={cn(hint, "block")}>{now}</span></span>
    <Switch checked={on} onCheckedChange={set} aria-label={title} />
  </div>));
  const device = matches("Devices", "paired laptops pair sync");
  return <Card className="gap-0 p-1.5">
    <label className="relative mb-1 block px-1 pt-1">
      <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input type="search" aria-label="Search settings" placeholder="Search settings" className="h-11 pl-10" value={query} onChange={e => setQuery(e.target.value)} />
    </label>
    <nav aria-label="Settings" className="grid">
      {rows}
      {device && <div className={cn(rows.length && "mt-1 border-t border-border/70 pt-1")}>
        <Row icon={TabletSmartphone} title="Devices" now="Your paired laptops" open={devices} />
      </div>}
    </nav>
    {!rows.length && !device && <p role="status" className="px-3 py-4 text-sm text-muted-foreground">No setting matches.</p>}
  </Card>;
}

function Row({ id, icon: Icon, title, now, on, open }: { id?: string; icon: LucideIcon; title: string; now: string; on?: boolean; open: () => void }) {
  return <button id={id} type="button" onClick={open} aria-current={on ? "true" : undefined}
    className="flex min-h-16 w-full items-center gap-3 rounded-xl px-3 text-left outline-none hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 aria-[current=true]:bg-muted">
    <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-muted"><Icon className="size-5" aria-hidden /></span>
    <span className="min-w-0 flex-1 py-2 text-sm"><b className="block font-medium">{title}</b>{now && <span className={cn(hint, "line-clamp-2")}>{now}</span>}</span>
    <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
  </button>;
}
