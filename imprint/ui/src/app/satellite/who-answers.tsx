// Who answers Chat and Echo, and in which order: a server of the person's own (ADR 0670), a paired laptop (ADR 0512),
// the model on this device (ADR 0646) or a cloud provider (ADR 0525). Settings shows and changes it; Ask names it.
import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Cloud as CloudIcon, Laptop as LaptopIcon, Server, Smartphone, type LucideIcon } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { askHost } from "./host";
import { change, hint, request, Save, unlessSame } from "./local";
import { PageCard } from "./frame";
import { DownloadError, DownloadPart, RemovePart, type OptionalPart } from "./optional-download";

export function ask<T>(op: string, fields: object = {}): Promise<T> {
  return request("ask/" + op, JSON.stringify(fields));
}

export const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);

/** `first`: the person's own server answers before a laptop does, with their memory; `private`: it is on their own network. */
export type Cloud = { kind: string; title: string; model: string; host: string; key: boolean; first?: boolean; private?: boolean };
/** The model on this device (ADR 0646). `window` is the most tokens that fit in its memory now, 0 for none. */
export type Model = OptionalPart & { title: string; first: boolean; window: number };
export type Home = { device: string | null; cloud: Cloud | null; model?: Model | null; keeps?: boolean };
export type Laptop = { fingerprint: string; name: string };

/** ask/home: the laptop that would answer now, the person's own provider and this device's model. It is asked once,
 * and again every `every` ms: a laptop's link opens and closes, and a download ends, while the page stands. */
export function useHome(every = 0) {
  const [home, setHome] = useState<Home>();
  // An answer to an earlier question never replaces a later one's.
  const asked = useRef(0), shown = useRef(0);
  const put = useCallback((next: Home | undefined, at: number) => {
    if (at < shown.current) return;
    shown.current = at;
    setHome(now => unlessSame(now, next));
  }, []);
  const refresh = useCallback(() => {
    const at = ++asked.current;
    ask<Home>("home").then(next => put(next, at)).catch(() => put(undefined, at));
  }, [put]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (!every) return;
    // One failed look keeps what is shown, and with it what the person is typing beside it.
    const timer = setInterval(() => { const at = ++asked.current; ask<Home>("home").then(next => put(next, at)).catch(() => {}); }, every);
    return () => clearInterval(timer);
  }, [every, put]);
  const setModel = useCallback((model: Model) => {
    shown.current = ++asked.current;
    setHome(now => now && { ...now, model });
  }, []);
  return { home, refresh, setModel };
}

const onDevice = ({ cloud, model }: Home) => !!model?.installed && (!cloud || !!cloud.first || model.first);

/** Who answers without a laptop: this device's model, or the person's provider (satellite_local.answers). */
export function answerer(home: Home) {
  if (home.cloud?.first) return home.cloud.title;
  return onDevice(home) ? home.model!.title + " on this device" : home.cloud?.title;
}

/** `aside`: it takes only what the one before it cannot. */
type Step = { icon: LucideIcon; name: string; says: string; state?: string; ready?: boolean; aside?: boolean };

/** Who answers, the first one there first, as satellite_home picks it. */
export function order(home: Home, laptops: Laptop[], kept: string): Step[] {
  const { cloud, model, device } = home;
  const steps: Step[] = [];
  if (cloud?.first) steps.push({ icon: Server, name: cloud.title, says: cloud.model + (device ? ", with what a laptop finds in your memory"
    : laptops.length ? ", without your memory until a laptop is online" : ", without your memory") });
  if (device || laptops.length) steps.push({ icon: LaptopIcon,
    name: device ?? laptops.find(laptop => laptop.fingerprint === kept)?.name ?? (laptops.length > 1 ? "Your laptops" : laptops[0].name),
    says: cloud?.first ? "When the server is away, and for reminders and documents" : "With your memory",
    state: device ? "Online" : "Away", ready: !!device });
  if (onDevice(home)) steps.push({ icon: Smartphone, name: "This device", says: `${model!.title}, without a laptop, a network or your memory`,
    state: model!.window ? "Ready" : "Too little memory free", ready: !!model!.window });
  // The model on this device reads no pictures (satellite_local.answers): they go to the provider either way.
  if (cloud && !cloud.first) steps.push({ icon: cloud.kind === "server" ? Server : CloudIcon, name: cloud.title, aside: onDevice(home),
    says: `${cloud.model}, ${onDevice(home) ? "only for pictures, " : ""}when no laptop is reachable, without your memory` });
  return steps;
}

/** `able`: this device can run a model of its own. */
export function Order({ steps, able }: { steps: Step[]; able: boolean }) {
  if (!steps.length) return <PageCard><p>
    Nobody answers yet. Pair a laptop on Devices{able && ", download the model for this device"}, or connect a server or provider of your own.
  </p></PageCard>;
  return <PageCard className="gap-0 py-2">
    <ol aria-label="Who answers, in this order">
      {steps.map(({ icon: Icon, name, says, state, ready, aside }, i) => <li key={name} className={cn("flex min-h-14 items-center gap-3 py-2", i && "border-t border-border/70")}>
        <span aria-hidden className="w-4 shrink-0 text-center text-xs text-muted-foreground tabular-nums">{aside ? "" : i + 1}</span>
        <Icon className="size-5 shrink-0" aria-hidden />
        <span className="min-w-0 flex-1"><b className="block text-sm font-medium">{name}</b><span className={hint}>{says}</span></span>
        {state && <span className="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
          <span aria-hidden className={cn("size-2 rounded-full", ready ? "bg-success" : "bg-muted-foreground/50")} />{state}
        </span>}
      </li>)}
    </ol>
  </PageCard>;
}

/** The laptop asked first, kept as the phone's sync.home_device; "" asks the one seen last (ADR 0614). */
export function DefaultDevice({ laptops, kept, changed }: { laptops: Laptop[]; kept: string; changed: () => void }) {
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
    <h3 className="font-semibold">Default device</h3>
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

/** The model on this device (ADR 0646): nothing until the person downloads it, and gone again with Remove. */
export function LocalModel({ state, cloud, changed }: { state: Model; cloud: Cloud | null; changed: (model: Model) => void }) {
  const act = useCallback((action = "") => {
    const answer = askHost<Model>("model", action);
    if (answer) changed(answer);
  }, [changed]);
  const loading = state.downloading !== null;
  useEffect(() => {
    if (!loading) return;
    const timer = setInterval(() => act(), 1000);
    return () => clearInterval(timer);
  }, [loading, act]);
  return <PageCard role="article">
    <h3 className="font-semibold">The model on this device</h3>
    <p className={hint}>
      {state.title} answers here when no laptop is reachable. What you ask stays on this device, and it works without
      a network. It reads text, not pictures, and knows less than a cloud model. Long chats stay whole: of their older
      messages it reads its own notes and the parts that fit your question.
    </p>
    <DownloadError part={state} />
    {state.installed ? <>
      <p className="text-sm">{state.window ? `It can hold about ${Math.round(state.window * .75 / 1000)},000 words at once with the memory free now.`
        : "Too little memory is free for it now. Close other apps to use it."}</p>
      {cloud && !cloud.first && <label className="flex min-h-10 flex-wrap items-center gap-2 text-sm">Who answers without a laptop
        <select className="h-11 rounded-lg border bg-card px-2" value={state.first ? "first" : "last"} onChange={e => act(e.target.value)}>
          <option value="first">This device</option>
          <option value="last">{cloud.title}</option>
        </select>
      </label>}
      <RemovePart what="model" part={state} remove={() => act("remove")} />
    </> : <DownloadPart part={state} act={act} />}
  </PageCard>;
}

const placeholders: Record<string, string> = {
  anthropic: "claude-opus-5-5", openai: "Model, such as the one your plan includes", gemini: "Model name",
  server: "Model, as the server calls it",
};

/** The person's own server, or their key for a cloud provider. */
export function Provider({ cloud, changed }: { cloud: Cloud | null; changed: () => void }) {
  const [kind, setKind] = useState(cloud?.kind || "anthropic");
  return <PageCard role="article">
    <h3 className="font-semibold">A server or provider of your own</h3>
    <p className={hint}>
      When no paired laptop is reachable, Chat can use a server of your own or your key for a cloud provider. The key
      stays on this phone, sealed by Android&apos;s Keystore. It never syncs and is never sent to your laptop. Those
      answers do not include your memory.
    </p>
    {cloud && <div className="flex flex-wrap items-center gap-2">
      <span>{cloud.title} · {cloud.model}{cloud.key ? " · key saved" : ""}</span>
      <Button variant="outline" className="min-h-10" onClick={async () => {
        try { await ask("cloud-clear"); changed(); toast.success("Cloud key removed"); }
        catch (e) { toast.error(errorText(e)); }
      }}>Remove</Button>
    </div>}
    {cloud?.first !== undefined && <div className="grid gap-1">
      <label className="flex min-h-11 items-center gap-3 text-sm font-medium">
        <input type="checkbox" className="size-5 shrink-0 accent-primary" checked={cloud.first} onChange={async e => {
          try { await ask("cloud-first", { on: e.target.checked }); } catch (error) { toast.error(errorText(error)); }
          changed();
        }} />
        Answer first, with my memory
      </label>
      <p className={hint}>
        Your server writes the answers in Chat and Echo, also while a laptop is there. The laptop only searches your
        memory, and what it finds goes to {cloud.host}. When the server is away, the laptop answers. Reminders,
        documents and whatever else has to be done stay with the laptop.
      </p>
      {!cloud.private && <p className="text-xs leading-relaxed text-amber-700 dark:text-warning">
        {cloud.host} is outside your own network. Turn this on only if your memories may go there.
      </p>}
    </div>}
    <Save label={cloud ? "Replace connection" : "Save connection"} success="Saved on this phone"
      submit={fields => ask("cloud-save", { ...fields, kind })} done={changed}>
      <select aria-label="Provider" className="h-11 rounded-lg border bg-card px-2" value={kind} onChange={e => setKind(e.target.value)}>
        <option value="anthropic">Anthropic (Claude)</option>
        <option value="openai">OpenAI</option>
        <option value="gemini">Google Gemini</option>
        <option value="server">Your own server</option>
      </select>
      {/* Phone keyboards capitalize a field's first letter: model names and addresses are lowercase. */}
      <Input name="model" required aria-label="Model" placeholder={placeholders[kind]} autoCapitalize="none"
        autoCorrect="off" spellCheck={false} defaultValue={kind === "anthropic" ? "claude-opus-5-5" : ""} key={kind} />
      {kind === "server" && <Input name="url" type="url" required aria-label="Address" autoCapitalize="none"
        autoCorrect="off" spellCheck={false} placeholder="https://models.example.org/v1" />}
      <Input name="key" type="password" autoComplete="off" aria-label="Key"
        placeholder={cloud?.key && cloud.kind === kind ? "Keep the saved key" : "Key"} />
    </Save>
  </PageCard>;
}
