import { useCallback, useEffect, useRef, useState } from "react";
import { Mic, Search, VolumeX } from "lucide-react";
import { toast } from "sonner";
import { Composer, ConversationView, type ConversationViewHandle, type Turn as Shown } from "@/components/conversation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { personHeaders } from "@/lib/api";
import { hint, panel, request, Save } from "./local";

// Search, Chat, Echo and shares go to the home device: the paired laptop
// that answers for this phone (ADR 0512). Without one, search looks at this
// phone's own data and Chat may use the phone's own cloud key (ADR 0525).

function ask<T>(op: string, fields: object = {}): Promise<T> {
  return request("ask/" + op, JSON.stringify(fields));
}

const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);

type Cloud = { kind: string; title: string; model: string; host: string; key: boolean };
type Home = { device: string | null; cloud: Cloud | null };
type Turn = { role: "user" | "assistant"; content: string; source?: string; notes: string[]; error?: string; stopped?: boolean };
type ChatEvent = { type: "source"; device?: string; cloud?: string } | { type: "status" | "notice" | "token"; text: string }
  | { type: "error"; error: string };

/** What text-to-speech should read: the words, without Markdown marks. */
export function spoken(text: string) {
  return text.replace(/```[\s\S]*?```/g, " ").replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_`#>|~]+/g, "").replace(/\s+/g, " ").trim();
}

/** Ask the native host. Only the Android app answers these prompts. */
function native(message: string, value = ""): string | null {
  return window.prompt(message, value);
}

const placeholders: Record<string, string> = {
  anthropic: "claude-opus-5-5", openai: "Model, such as the one your plan includes", gemini: "Model name",
  server: "Model, as the server calls it",
};

function CloudKey({ cloud, changed }: { cloud: Cloud | null; changed: () => void }) {
  const [kind, setKind] = useState(cloud?.kind || "anthropic");
  return <details className={panel}>
    <summary className="cursor-pointer font-medium">Chat without a laptop</summary>
    <p className={hint}>
      When no paired laptop is reachable, Chat can use your own key for a cloud provider. The key stays on this
      phone, sealed by Android&apos;s Keystore. It never syncs and is never sent to your laptop. Those answers
      do not include your memory.
    </p>
    {cloud && <div className="flex flex-wrap items-center gap-2">
      <span>{cloud.title} · {cloud.model}{cloud.key ? " · key saved" : ""}</span>
      <Button variant="outline" className="min-h-10" onClick={async () => {
        try { await ask("cloud-clear"); changed(); toast.success("Cloud key removed"); }
        catch (e) { toast.error(errorText(e)); }
      }}>Remove</Button>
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
  </details>;
}

function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [home, setHome] = useState<Home>();
  const [draft, setDraft] = useState("");
  const stop = useRef<AbortController | null>(null);
  const view = useRef<ConversationViewHandle>(null);
  const refresh = useCallback(() => { ask<Home>("home").then(setHome).catch(() => setHome(undefined)); }, []);
  useEffect(() => { refresh(); return () => stop.current?.abort(); }, [refresh]);

  const update = (change: (turn: Turn) => Turn) =>
    setTurns(all => [...all.slice(0, -1), change(all[all.length - 1])]);

  async function send(message: string, speak = false) {
    if (busy || !message.trim()) return;
    // What the person asks, typed or spoken, goes to the latest turn.
    view.current?.follow();
    const history = turns.filter(t => !t.error && t.content).map(t => ({ role: t.role, content: t.content }));
    setTurns(all => [...all, { role: "user", content: message, notes: [] }, { role: "assistant", content: "", notes: [] }]);
    setDraft("");
    setBusy(true);
    setStatus("Asking…");
    const controller = stop.current = new AbortController();
    let reply = "";
    try {
      const response = await fetch("/api/satellite/chat", {
        method: "POST", signal: controller.signal,
        headers: { ...personHeaders(), "Content-Type": "application/json" }, body: JSON.stringify({ message, history }),
      });
      if (response.status === 403) throw Error("Lock and reopen Ranyar to continue.");
      if (!response.ok || !response.body) throw Error((await response.json()).error || "Chat could not start.");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines.filter(Boolean)) {
          const event = JSON.parse(line) as ChatEvent;
          if (event.type === "source") {
            const source = event.device ? "From " + event.device : "From " + event.cloud + ", without your memory";
            update(t => ({ ...t, source }));
          } else if (event.type === "status") setStatus(event.text);
          else if (event.type === "notice") update(t => ({ ...t, notes: [...t.notes, event.text] }));
          else if (event.type === "token") {
            reply += event.text;
            setStatus("");
            update(t => ({ ...t, content: t.content + event.text }));
          } else if (event.type === "error") update(t => ({ ...t, error: event.error }));
        }
        if (done) break;
      }
    } catch (error) {
      if (!controller.signal.aborted) update(t => ({ ...t, error: errorText(error) }));
      else update(t => ({ ...t, stopped: true }));
    } finally {
      stop.current = null;
      setBusy(false);
      setStatus("");
    }
    if (speak && reply.trim()) native("speak", spoken(reply));
  }

  async function talk() {
    if (busy) return;
    setStatus("Listening… Ask your question, then pause.");
    // Let the page show it: the prompt holds this page until Echo has heard.
    await new Promise(resolve => setTimeout(resolve, 50));
    const answer = native("listen");
    setStatus("");
    if (!answer) return toast.error("Echo needs Istaryo Ranyar, the Android app.");
    const heard = JSON.parse(answer) as { text?: string; error?: string };
    if (heard.error || !heard.text) return toast.error(heard.error || "Echo heard nothing. Try again.");
    await send(heard.text, true);
  }

  // The chat as the shared conversation view shows it: replies as Markdown,
  // where each came from, and a cursor while one is written.
  const shown: Shown[] = turns.map((turn, i) => turn.role === "user" ? { role: "user", text: turn.content } : {
    role: "assistant", steps: turn.content ? [{ kind: "text", text: turn.content }] : [], streaming: busy && i === turns.length - 1,
    source: turn.source, note: turn.notes.join(" ") || undefined, error: turn.error, stopped: turn.stopped,
    analysis: busy && i === turns.length - 1 && !turn.content ? status || "Writing…" : undefined,
  });
  const where = !home ? "Checking for your laptop…" : home.device ? `Answers come from ${home.device}.`
    : home.cloud ? `No laptop is reachable. Chat uses ${home.cloud.title} without your memory.`
      : "No laptop is reachable. Open Istaryo on your laptop, or add a cloud key below.";

  return <>
    <ConversationView ref={view} turns={shown} scroll="page"
      before={home && <CloudKey cloud={home.cloud} changed={refresh} />}
      composer={<Composer value={draft} onValueChange={setDraft} onSend={text => void send(text)} running={busy}
        onStop={() => stop.current?.abort()} stopLabel="Stop" placeholder="Ask anything"
        actions={[{ label: "Stop reading aloud", icon: VolumeX, onSelect: () => native("hush") }]}
        voice={<Button type="button" variant="ghost" className="size-9 rounded-full pointer-coarse:size-11" aria-label="Talk"
          title="Talk: ask aloud, and hear the answer" disabled={busy} onClick={() => void talk()}><Mic className="size-5" /></Button>}
        footnote={status && !busy ? <p role="status">{status}</p> : <p>{where}</p>} />} />
  </>;
}

type Result = { kind: string; id: string; title: string; excerpt: string };
type Found = { source: "home"; device: string; text: string } | { source: "local"; reason: string; results: Result[] };

export function Find() {
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Found>();
  const [busy, setBusy] = useState(false);
  async function run(mode: "search" | "recall") {
    if (!query.trim() || busy) return;
    setBusy(true);
    try { setFound(await ask<Found>("search", { query, mode })); }
    catch (e) { toast.error(errorText(e)); }
    finally { setBusy(false); }
  }
  return <>
    <form className="grid gap-2" onSubmit={e => { e.preventDefault(); void run("search"); }}>
      <Input type="search" aria-label="Search your memory" placeholder="Search your memory" value={query}
        onChange={e => setQuery(e.target.value)} />
      <div className="grid grid-cols-2 gap-2">
        <Button type="submit" className="min-h-11" disabled={busy || !query.trim()}><Search />{busy ? "Searching…" : "Search"}</Button>
        <Button type="button" variant="outline" className="min-h-11" disabled={busy || !query.trim()}
          onClick={() => void run("recall")}>Recall facts</Button>
      </div>
    </form>
    {found?.source === "home" && <article className={panel}>
      <p className={hint}>From {found.device}</p>
      <pre className="overflow-x-auto text-xs whitespace-pre-wrap">{found.text}</pre>
    </article>}
    {found?.source === "local" && <>
      <p role="alert" className="text-sm">{found.reason}</p>
      <p className={hint}>Exact matches in this phone&apos;s Notes, Board and Artifacts</p>
      {!found.results.length && <p>No exact matches on this phone.</p>}
      {found.results.map(r => <article key={r.kind + r.id} className={panel + " gap-1"}>
        <span className={hint}>{r.kind} · {r.id}</span>
        <strong>{r.title}</strong>
        {r.excerpt && <span className="line-clamp-3 text-muted-foreground">{r.excerpt}</span>}
      </article>)}
    </>}
  </>;
}

type Shared = { id: string; at: number; state: string; error: string; device: string; kind: string; preview: string };
const stateText = (s: Shared) => s.state === "sent" ? "Saved to " + s.device
  : s.state === "waiting" ? "Waiting for your laptop" : s.state === "failed" ? "Not stored: " + s.error
    : `${s.device || "Your laptop"} did not confirm it: ${s.error}. It may be stored already.`;

function Shares() {
  const [items, setItems] = useState<Shared[]>();
  const waiting = items?.some(s => s.state === "waiting");
  const act = useCallback(async (op: string, fields: object = {}) => {
    try { setItems(await ask<Shared[]>(op, fields)); } catch (e) { toast.error(errorText(e)); }
  }, []);
  useEffect(() => {
    let closed = false;
    async function read() {
      try {
        const listed = await ask<Shared[]>("shares");
        if (!closed) setItems(listed);
      } catch (e) {
        if (!closed) toast.error(errorText(e));
      }
    }
    void read();
    const timer = waiting ? setInterval(() => void read(), 3000) : undefined;
    return () => { closed = true; clearInterval(timer); };
  }, [waiting]);
  return <>
    <p className={hint}>Share a link or text to Istaryo from any app, or add it here. It goes into your memory on your laptop.</p>
    <div className={panel}>
      <Save label="Send to memory" submit={fields => act("share", fields)}>
        <Textarea required name="text" aria-label="URL or text" placeholder="A URL or some text" />
      </Save>
    </div>
    {items?.length === 0 && <p>Nothing shared yet.</p>}
    {items?.map(s => <article key={s.id} className={panel + " gap-1"}>
      <span className={hint}>{s.kind} · {new Date(s.at * 1000).toLocaleString()}</span>
      <span className="line-clamp-3">{s.preview}</span>
      <span role={s.state === "failed" || s.state === "unconfirmed" ? "alert" : undefined}>{stateText(s)}</span>
      <div className="flex gap-2">
        {(s.state === "failed" || s.state === "unconfirmed") &&
          <Button variant="outline" className="min-h-10" onClick={() => void act("share-retry", { id: s.id })}>Send again</Button>}
        <Button variant="ghost" className="min-h-10" onClick={() => void act("share-remove", { id: s.id })}>Remove</Button>
      </div>
    </article>)}
  </>;
}

const modes = ["Chat", "Search", "Shared"] as const;

export function Ask() {
  const [mode, setMode] = useState<typeof modes[number]>("Chat");
  return <>
    <div role="tablist" aria-label="Ask" className="grid grid-cols-3 gap-1 rounded-xl bg-muted p-1">
      {modes.map(name => <button key={name} role="tab" aria-selected={mode === name} onClick={() => setMode(name)}
        className="min-h-10 rounded-lg text-sm font-medium text-muted-foreground aria-selected:bg-card aria-selected:text-foreground">
        {name}
      </button>)}
    </div>
    {mode === "Chat" && <Chat />}
    {mode === "Search" && <Find />}
    {mode === "Shared" && <Shares />}
  </>;
}
