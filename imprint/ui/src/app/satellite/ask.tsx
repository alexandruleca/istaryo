import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState, type ReactNode } from "react";
import { AudioLines, Search, Share2, Type } from "lucide-react";
import { toast } from "sonner";
import {
  Composer, ConversationView, DEFAULT_LIMITS, type Attachment, type ConversationViewHandle, type OutgoingAttachment,
  type Turn as Shown,
} from "@/components/conversation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MemorySearch, type KeptSearch, type SearchAnswer } from "@/components/memory-search";
import { INGEST_ACTIONS, QuickIngest, type IngestAction } from "@/components/quick-ingest";
import { personHeaders } from "@/lib/api";
import type { LocalApi } from "@/lib/data-source";
import type { MemoryNode, Tags } from "@/lib/types";
import { groupByTime } from "@/lib/time-groups";
import { ended, openedTurns, reply as newReply, settled, toolStep, withText, type HomeTool, type OpenedRow, type Turn } from "./ask-turns";
import { AndroidDictate } from "./dictate";
import { hint, PhoneSource, request, Save } from "./local";
import { ItemCard, PageCard, SatellitePage } from "./frame";
import { useWidth } from "./shell";
import { wholeSentences } from "./sentences";
import { TalkPanel, useTalk, type Say } from "./talk";

// Search, Chat, Echo and shares go to the home device: the paired laptop
// that answers for this phone (ADR 0512). Without one, search looks at this
// phone's own data and Chat may use the phone's own cloud key (ADR 0525).

function ask<T>(op: string, fields: object = {}): Promise<T> {
  return request("ask/" + op, JSON.stringify(fields));
}

const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);

type Cloud = { kind: string; title: string; model: string; host: string; key: boolean };
/** The model on this device (ADR 0646). `window` is the most tokens that fit in its memory now, 0 for none. */
type Model = { title: string; bytes: number; installed: boolean; downloading: number | null; kept: number; first: boolean; window: number; error: string | null };
type Home = { device: string | null; cloud: Cloud | null; model?: Model | null; keeps?: boolean };
type ChatEvent = { type: "source"; device?: string; cloud?: string; here?: string; older?: string } | { type: "status" | "notice" | "token"; text: string }
  | { type: "error"; error: string } | ({ type: "tool" } & HomeTool) | { type: "tool_done"; name: string; failed?: boolean }
  | { type: "chat"; where: "home" | "phone"; id: string; device?: string; device_name?: string; title?: string };
export type ChatRef = { where: "home" | "phone"; id: string; device?: string; deviceName?: string; title?: string };
type ChatRow = { id: string; title: string; updated_at: number; kind?: string; device?: string };
export type ChatList = { device: string | null; home: ChatRow[]; phone: ChatRow[]; note?: string };
type Opened = { where: string; id: string; title: string; messages: OpenedRow[] };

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

function CloudKey({ cloud, model, changed }: { cloud: Cloud | null; model?: Model | null; changed: () => void }) {
  const [kind, setKind] = useState(cloud?.kind || "anthropic");
  return <PageCard><details className="grid min-w-0 gap-3">
    <summary className="cursor-pointer font-medium">Chat without a laptop</summary>
    {model && <LocalModel model={model} cloud={cloud} changed={changed} />}
    {model && <h3 className="font-medium">A provider of your own</h3>}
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
  </details></PageCard>;
}

const gigabytes = (bytes: number) => (bytes / 1e9).toFixed(1) + " GB";

/** The model on this device (ADR 0646): nothing until the person downloads it, and gone again with Remove. */
function LocalModel({ model, cloud, changed }: { model: Model; cloud: Cloud | null; changed: () => void }) {
  const [state, setState] = useState(model);
  const act = useCallback((action = "") => {
    const answer = native("model", action);
    if (answer) setState(JSON.parse(answer) as Model);
  }, []);
  const loading = state.downloading !== null;
  useEffect(() => {
    if (!loading) return;
    const timer = setInterval(() => act(), 1000);
    return () => { clearInterval(timer); changed(); };
  }, [loading, act, changed]);
  const [asked, setAsked] = useState(false);
  const percent = Math.floor(100 * (state.downloading ?? 0) / state.bytes);
  return <section aria-label="Model on this device" className="grid min-w-0 gap-3 border-b pb-4">
    <h3 className="font-medium">On this device</h3>
    <p className={hint}>
      {state.title} answers here when no laptop is reachable. What you ask stays on this device, and it works without
      a network. It reads text, not pictures, and knows less than a cloud model. Long chats stay whole: of their older
      messages it reads its own notes and the parts that fit your question.
    </p>
    {state.error && <p role="alert" className="text-sm text-destructive">{state.error}</p>}
    {loading ? <>
      <div role="progressbar" aria-label="Download" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}
        className="h-2 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: percent + "%" }} /></div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm">{state.downloading ? `${percent} % of ${gigabytes(state.bytes)}` : "Waiting for Wi-Fi…"}</span>
        <Button variant="outline" className="min-h-10" onClick={() => act("cancel")}>Pause</Button>
      </div>
    </> : state.installed ? <>
      <p className="text-sm">{state.window ? `It can hold about ${Math.round(state.window * .75 / 1000)},000 words at once with the memory free now.`
        : "Too little memory is free for it now. Close other apps to use it."}</p>
      {cloud && <label className="flex min-h-10 flex-wrap items-center gap-2 text-sm">Who answers without a laptop
        <select className="h-11 rounded-lg border bg-card px-2" value={state.first ? "first" : "last"} onChange={e => { act(e.target.value); changed(); }}>
          <option value="first">This device</option>
          <option value="last">{cloud.title}</option>
        </select>
      </label>}
      {asked ? <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm">Remove the model and free {gigabytes(state.bytes)}?</span>
        <Button variant="destructive" className="min-h-10" onClick={() => { act("remove"); setAsked(false); changed(); }}>Remove model</Button>
        <Button variant="outline" className="min-h-10" onClick={() => setAsked(false)}>Keep</Button>
      </div> : <div><Button variant="outline" className="min-h-10" onClick={() => setAsked(true)}>Remove</Button></div>}
    </> : <div className="grid gap-1.5">
      <div><Button className="min-h-10" onClick={() => act("download")}>{state.kept
        ? `Go on, ${Math.floor(100 * state.kept / state.bytes)} % of ${gigabytes(state.bytes)} done` : `Download, ${gigabytes(state.bytes)}`}</Button></div>
      <p className={hint}>Over Wi-Fi only. It goes on in the background, and where it stopped after a break.</p>
    </div>}
  </section>;
}

/** The chats Ask lists (ADR 0541): the home device's, when it keeps them, and this phone's own. */
export function useChats() {
  const [list, setList] = useState<ChatList>();
  const reload = useCallback(() => {
    ask<Partial<ChatList> | null>("chats").then(answer => setList({
      device: answer?.device ?? null,
      home: Array.isArray(answer?.home) ? answer.home : [],
      phone: Array.isArray(answer?.phone) ? answer.phone : [],
      note: answer?.note,
    })).catch(() => setList({ device: null, home: [], phone: [] }));
  }, []);
  useEffect(() => { reload(); }, [reload]);
  return { list, reload };
}

const ROW = "flex h-11 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-sm hover:bg-black/[0.04] "
  + "aria-[current=page]:bg-black/[0.06] aria-[current=page]:font-medium dark:hover:bg-white/5 dark:aria-[current=page]:bg-white/10";

/** The chats by day, newest first, then the phone's own: the tablet's sidebar and the phone's Ask page. */
export function ChatHistory({ list, current, open }: {
  list?: ChatList; current: ChatRef | null; open: (chat: ChatRef) => void;
}) {
  if (!list) return null;
  const empty = !list.home.length && !list.phone.length;
  const row = (item: ChatRow, where: "home" | "phone") => {
    const on = current?.where === where && current.id === item.id && (where !== "home" || current.device === item.device);
    return <button key={where + item.id + (item.device || "")} type="button" aria-current={on ? "page" : undefined} className={ROW}
      onClick={() => open({ where, id: item.id, device: item.device, deviceName: list.device ?? undefined, title: item.title })}>
      <span className="min-w-0 flex-1 truncate">{item.title}</span>
    </button>;
  };
  return <div>
    {groupByTime(list.home, r => r.updated_at * 1000, { older: "single" }).map(group =>
      <section key={group.key} aria-label={group.label} className="mt-2">
        <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">{group.label}</h3>
        {group.items.map(item => row(item, "home"))}
      </section>)}
    {!!list.phone.length && <section aria-label="On this phone" className="mt-2">
      <h3 className="px-2.5 pb-1 text-xs font-medium text-muted-foreground">On this phone</h3>
      <p className="px-2.5 pb-1 text-xs text-muted-foreground">Started without a laptop that keeps chats</p>
      {list.phone.map(item => row(item, "phone"))}
    </section>}
    {empty && <p className="px-2.5 text-xs text-muted-foreground">No chats yet.</p>}
    {list.note && <p className="px-2.5 text-xs text-muted-foreground">{list.note}</p>}
  </div>;
}

/** Files a question can carry. The laptop may not say what it takes, so the
 * box allows what a laptop's Chat does by default, and a laptop that refuses one says so in the reply. */
const ATTACH = { limits: DEFAULT_LIMITS };

/** Who answers without a laptop: this device's model, or the person's provider (satellite_local.answers). */
function answerer(home: Home) {
  if (home.model?.installed && (!home.cloud || home.model.first)) return home.model.title + " on this device";
  return home.cloud?.title;
}

function footnote(home: Home | undefined, chat: ChatRef | null) {
  if (!home) return "Checking for your laptop…";
  const alone = answerer(home);
  if (chat?.where === "home") return `Answers come from ${chat.deviceName ?? "your laptop"}, which keeps this chat.`;
  if (chat?.where === "phone") return home.device ? `Answers come from ${home.device}. This chat is kept on this phone.`
    : alone ? `No laptop is reachable. ${alone} answers without your memory. This chat is kept on this phone.`
      : "No laptop is reachable. Open Istaryo on your laptop to continue this chat.";
  return home.device ? (home.keeps ? `Answers come from ${home.device}, which keeps your chats.`
    : `Answers come from ${home.device}. Chats are kept on this phone until it is updated.`)
    : alone ? `No laptop is reachable. ${alone} answers without your memory, and the chat is kept on this phone.`
      : home.model ? "No laptop is reachable. Open Istaryo on your laptop, or download the model below."
      : "No laptop is reachable. Open Istaryo on your laptop, or add a cloud key below.";
}

/** Deletes a chat this phone keeps, once the person says so twice; a laptop's chats are deleted there. */
function DeleteChat({ id, disabled, deleted }: { id: string; disabled: boolean; deleted: () => void }) {
  const [asked, setAsked] = useState(false);
  if (!asked) return <button type="button" disabled={disabled} className="min-h-8 underline underline-offset-2 disabled:opacity-50"
    onClick={() => setAsked(true)}>Delete chat</button>;
  return <span className="inline-flex flex-wrap items-center gap-2">
    <span>Delete this chat and its files from this phone?</span>
    <Button size="sm" variant="destructive" className="min-h-10" disabled={disabled} onClick={async () => {
      try { await ask("chat-delete", { id }); deleted(); toast.success("Chat deleted"); }
      catch (e) { setAsked(false); toast.error(errorText(e)); }
    }}>Delete</Button>
    <Button size="sm" variant="outline" className="min-h-10" onClick={() => setAsked(false)}>Keep</Button>
  </span>;
}

export function Chat({ chat, open, onOpen, onKept, onChanged, go, history, talking, onTalking, conversing, setConversing }: {
  chat: ChatRef | null; open: boolean; onOpen: (chat: ChatRef | null) => void; onKept: (chat: ChatRef) => void;
  onChanged: () => void; go: (page: "Search" | "Shared") => void; history?: ReactNode;
  /** The person already asked to talk, on the floating button: listen at once, and tell `onTalking`. */
  talking: boolean; onTalking: () => void;
  /** A spoken conversation takes the whole page's height, with Echo beside or above the turns. */
  conversing: boolean; setConversing: (on: boolean) => void;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [home, setHome] = useState<Home>();
  const [loading, setLoading] = useState(false);
  const stop = useRef<AbortController | null>(null);
  const view = useRef<ConversationViewHandle>(null);
  // Counts the questions Talk sent: each empties the Composer's typed draft.
  const [talked, setTalked] = useState(0);
  // The chat whose turns show, and where the next turn goes: the parent's
  // `chat` can lag behind a new chat's first reply, which names it.
  const shownId = useRef<string | undefined>(undefined);
  const kept = useRef<ChatRef | null>(chat);
  const [attempt, setAttempt] = useState(0);
  const reading = useRef(0);
  const refresh = useCallback(() => { ask<Home>("home").then(setHome).catch(() => setHome(undefined)); }, []);
  useEffect(() => { refresh(); return () => stop.current?.abort(); }, [refresh]);
  const phone = useWidth(768) !== true;
  const listing = !open && phone;

  // Opening another chat stops a reply being written and reads that chat;
  // the chat a reply just started is already shown.
  useEffect(() => {
    if (chat?.id === shownId.current) { kept.current = chat; return; }
    stop.current?.abort();
    stop.current = null;  // the stopped reply no longer writes into these turns
    shownId.current = chat?.id;
    kept.current = chat;
    const mine = ++reading.current;  // only the latest chat opened fills the turns
    // eslint-disable-next-line react-hooks/set-state-in-effect -- another chat replaces the turns shown
    if (!chat) { setTurns([]); setLoading(false); return; }
    setLoading(true);
    ask<Opened>("chat-open", { where: chat.where, id: chat.id, device: chat.device }).then(opened => {
      if (reading.current !== mine) return;
      setTurns(openedTurns(opened.messages));
    }).catch(error => {
      if (reading.current === mine) setTurns([{ ...newReply(), error: errorText(error) }]);
    }).finally(() => { if (reading.current === mine) setLoading(false); });
  }, [chat, attempt]);

  // `again` asks once more a question whose reply failed: the chat keeps it once.
  // `files` go with it, and `shown` is how its turn shows them. A spoken question has `say`, which reads the answer aloud.
  async function send(message: string, say?: Say, again = false, files: OutgoingAttachment[] = [], shown: Attachment[] = []) {
    // While a chat opens, its turns are not here yet: a send now would be overwritten by them.
    // A spoken question waits for the reply it interrupted (`talked` below), and only an open chat starts Talk.
    if ((!say && (busy || loading)) || (!message.trim() && !files.length)) return;
    // Asking from the phone's list starts a chat and opens it.
    if (listing) onOpen(null);
    // What the person asks, typed or spoken, goes to the latest turn.
    view.current?.follow();
    const hold = kept.current;
    const question: Turn = { role: "user", content: message, steps: [], notes: [],
      ...(files.length ? { attachments: shown, files } : {}) };
    setTurns(all => [...all, question, newReply()]);
    setBusy(true);
    setStatus("Asking…");
    const controller = stop.current = new AbortController();
    // Only while this reply is the chat's own: opening another chat lets it go.
    const update = (change: (turn: Turn) => Turn) => {
      if (stop.current === controller) setTurns(all => [...all.slice(0, -1), change(all[all.length - 1])]);
    };
    let reply = "", read = 0, trouble = "";
    try {
      const response = await fetch("/api/satellite/chat", {
        method: "POST", signal: controller.signal,
        headers: { ...personHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          ...(hold ? { chat: { where: hold.where, id: hold.id, device: hold.device }, ...(again ? { retry: true } : {}) } : {}),
          ...(files.length ? { attachments: files } : {}),
        }),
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
          if (event.type === "chat" && stop.current === controller) {
            const next = { where: event.where, id: event.id, device: event.device, deviceName: event.device_name, title: event.title };
            shownId.current = event.id;
            kept.current = next;
            onKept(next);
          } else if (event.type === "source") {
            const source = event.device ? "From " + event.device
              : "From " + (event.here ? event.here + " on this device" : event.cloud) + ", without your memory"
                + (event.older ? `. ${event.older}.` : "");
            update(t => ({ ...t, source }));
          } else if (event.type === "status") setStatus(event.text);
          else if (event.type === "notice") update(t => ({ ...t, notes: [...t.notes, event.text] }));
          else if (event.type === "token") {
            reply += event.text;
            const whole = wholeSentences(reply, read);
            if (say && whole > read) say(spoken(reply.slice(read, whole)), false);
            read = whole;
            setStatus("");
            update(t => ({ ...t, steps: withText(t.steps, event.text) }));
          } else if (event.type === "tool") {
            setStatus("");
            update(t => ({ ...t, steps: [...t.steps, toolStep(event, "running")] }));
          } else if (event.type === "tool_done") update(t => ({ ...t, steps: ended(t.steps, event.name, event.failed === true) }));
          else if (event.type === "error") {
            trouble = event.error;
            update(t => ({ ...t, error: event.error }));
          }
        }
        if (done) break;
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        trouble = errorText(error);
        update(t => ({ ...t, error: trouble }));
      } else update(t => ({ ...t, stopped: true }));
    } finally {
      update(t => ({ ...t, steps: settled(t.steps) }));
      if (stop.current === controller) stop.current = null;
      setBusy(false);
      setStatus("");
      refresh();
      onChanged();
    }
    if (!controller.signal.aborted) say?.([spoken(reply.slice(read)), trouble].filter(Boolean).join(" "), true);
  }

  // Retry asks the last question again, as desktop Chat does, or reads again a chat that did not open.
  function retry() {
    if (busy || loading) return;
    const lastUser = turns.findLast(turn => turn.role === "user");
    if (!lastUser) {
      shownId.current = undefined;
      return setAttempt(n => n + 1);
    }
    setTurns(all => all.slice(0, -2));
    void send(lastUser.content, undefined, true, lastUser.files, lastUser.attachments);
  }

  // What Echo did itself (ADRs 0645, 0649): shown here and read aloud, and no chat keeps it.
  function answerHere(message: string, said: string, say: Say) {
    view.current?.follow();
    setTurns(all => [...all, { role: "user", content: message, steps: [], notes: [] },
      { ...newReply(), steps: withText([], said), source: "Done on this device, not kept in the chat" }]);
    say(said, true);
  }

  // One spoken question at a time: an interrupted reply settles before the next is asked.
  const answering = useRef(Promise.resolve());
  const latest = useRef(0);
  const { talk, start } = useTalk({
    interrupted: () => { latest.current++; stop.current?.abort(); },
    answer: (question, said, say) => {
      const mine = ++latest.current;
      setTalked(n => n + 1);
      answering.current = answering.current.then(async () => {
        if (said) return answerHere(question, said, say);
        // Agents, the Board and what is due are looked up on this device, and Notes, reminders and Tasks are added
        // here (ADR 0649). A lookup that fails is one more question for Chat.
        const own = await ask<{ said: string | null } | null>("echo", { text: question }).catch(() => null);
        if (latest.current !== mine) return;
        if (own?.said) return answerHere(question, own.said, say);
        await send(question, say);
      });
    },
  });
  const on = !!talk;
  useEffect(() => setConversing(on), [on, setConversing]);
  // Back to the list, or another chat opened from it, ends the conversation; the chat that its first reply starts does not.
  const leave = useEffectEvent(() => talk?.end());
  useEffect(() => { if (listing) leave(); }, [listing]);
  const read = useRef(0);
  useEffect(() => {
    if (reading.current === read.current) return;
    read.current = reading.current;
    leave();
  }, [chat]);

  function converse() {
    if (busy || loading || on) return;
    if (listing) onOpen(null);
    start();
  }
  const startTalking = useEffectEvent(() => { onTalking(); converse(); });
  useEffect(() => { if (talking) startTalking(); }, [talking]);
  // The box to type in comes back once the conversation has left the page.
  const typing = useRef(false);
  const typeInstead = () => {
    typing.current = true;
    talk?.end();
  };
  useEffect(() => {
    if (conversing || !typing.current) return;
    typing.current = false;
    document.querySelector<HTMLTextAreaElement>("#satellite-page textarea")?.focus();
  }, [conversing]);

  // The chat as the shared conversation view shows it: replies as Markdown
  // with their tool calls as rows (three or more in a row fold into one),
  // where each came from, and a cursor while one is written.
  const shown: Shown[] = turns.map((turn, i) => turn.role === "user" ? { role: "user", text: turn.content, attachments: turn.attachments, copy: true } : {
    role: "assistant", steps: turn.steps, streaming: busy && i === turns.length - 1,
    source: turn.source, note: turn.notes.join(" ") || undefined, error: turn.error, stopped: turn.stopped,
    analysis: busy && i === turns.length - 1 && !turn.steps.length ? status || "Writing…" : undefined,
  });
  // What is being said, until it is a question.
  if (talk?.words) shown.push({ role: "user", text: talk.words });
  const fresh = !chat && !turns.length;
  const before = listing ? <>{history}<CloudKey key={home ? "known" : "asked"} cloud={home?.cloud ?? null} model={home?.model} changed={refresh} /></>
    : fresh && home ? <CloudKey cloud={home.cloud} model={home.model} changed={refresh} /> : undefined;

  // While Echo and the person talk, the box to type in only hides: it keeps a draft for "Type instead".
  return <div className={talk ? "flex min-h-0 flex-1 flex-col-reverse gap-3 p-4 md:flex-row md:p-6" : "contents"}>
    <ConversationView ref={view} turns={listing ? [] : shown} scroll={talk ? "own" : "page"} loading={!listing && loading}
      scrollKey={chat?.id ?? "new"} onRetry={talk ? undefined : retry} before={talk ? undefined : before}
      composer={<div className={talk ? "hidden" : "contents"}>
        {/* The draft stays in the Composer: typing re-renders the box alone, not every turn (T-w81en).
            It empties when Send is on, which is when send() goes ahead. */}
        <Composer onSend={(text, files, shown) => void send(text, undefined, false, files, shown)} attach={ATTACH} clearKey={talked}
          running={busy} busy={loading} onStop={() => stop.current?.abort()} stopLabel="Stop" placeholder="Ask anything"
          actions={[{ label: "Search your memory", icon: Search, onSelect: () => go("Search") },
            { label: "Shared", icon: Share2, onSelect: () => go("Shared") }]}
          voice={<Button type="button" variant="ghost" className="size-9 rounded-full pointer-coarse:size-11" aria-label="Talk"
            title="Talk: speak with Echo" disabled={busy || loading} onClick={converse}><AudioLines className="size-5" /></Button>}
          dictation={AndroidDictate}
          footnote={status && !busy ? <p role="status">{status}</p> : <div>
            {footnote(home, listing ? null : chat)}{" "}
            {!listing && chat?.where === "phone" && <DeleteChat key={chat.id} id={chat.id} disabled={busy || loading}
              deleted={() => { onOpen(null); onChanged(); }} />}
          </div>} />
      </div>} />
    {talk && <TalkPanel talk={talk} type={typeInstead} />}
  </div>;
}

const SEARCH = "Find something you worked on or talked about in a paired laptop's memory. With no laptop reachable, it finds exact matches in this device's Notes, Board and Artifacts.";
const SHARED = "Share a link or text to Istaryo from any app, or add it here. It goes into your memory on your laptop.";

// ask/search with nodes: true and ask/memory (ADR 0558).
type Found = { id: string; title: string; project: string; type: string; source: string; tags: Tags; time: number | null };
type FoundNode = Found & { snippet: string; score: number; match: "semantic" | "lexical" | "hybrid" };
type FoundMemory = Found & { content: string; length: number; truncated: boolean; device: string };
type Result = { kind: string; id: string; title: string; excerpt: string };
/** What the laptop or this phone answered other than memory nodes: an older laptop's text, or this phone's own matches. */
type Elsewhere = { source: "home"; device: string; text: string } | { source: "local"; reason: string; results: Result[] };
type Searched = { source: "home"; device: string; fingerprint: string; nodes: FoundNode[]; notes: string[] } | Elsewhere;
/** The desktop page's search answer, with what is not memory nodes beside it. */
type PhoneAnswer = SearchAnswer & { elsewhere?: Elsewhere };

/** The laptop that found each result, which alone is asked to open it. */
const foundOn = new Map<string, string>();

const memoryNode = (found: Found, content: string): MemoryNode => ({
  id: found.id, label: found.title, project: found.project, type: found.type, source: found.source, chunk_index: 0,
  tags: found.tags, content, timestamp: found.time ?? undefined,
});

/** The desktop Search page's readers, answered by the phone's ask/search and ask/memory. */
const SEARCH_API: LocalApi = {
  async searchMemories(query, { project = "", type = "", mode = "hybrid" } = {}) {
    const found = await ask<Searched>("search", { query, mode: "search", nodes: true, filters: { project, type, method: mode } });
    if (!("nodes" in found)) {
      const answer: PhoneAnswer = { nodes: [], elsewhere: found };
      return answer;
    }
    for (const node of found.nodes) foundOn.set(node.id, found.fingerprint);
    return { nodes: found.nodes.map(node => ({ ...memoryNode(node, node.snippet), similarity: node.score, match_type: node.match })) };
  },
  async getMemory(id) {
    const memory = await ask<FoundMemory>("memory", { id, device: foundOn.get(id) });
    const cut = memory.truncated
      ? `\n\n[The first ${memory.content.length.toLocaleString()} of ${memory.length.toLocaleString()} characters. The whole memory is on ${memory.device}.]` : "";
    return memoryNode(memory, memory.content + cut);
  },
};

/** An older laptop's text, or this phone's own exact matches and why; an Artifact among them opens. */
function Other({ found, openArtifact }: { found: Elsewhere; openArtifact?: (id: string) => void }) {
  if (found.source === "home") return <PageCard role="article">
    <p className={hint}>From {found.device}</p>
    <pre className="overflow-x-auto text-xs whitespace-pre-wrap">{found.text}</pre>
  </PageCard>;
  return <section aria-label="Matches on this device" className="grid gap-3">
    <p role="alert" className="text-sm">{found.reason}</p>
    <p role="status" className={hint}>Searched this phone&apos;s own Notes, Board and Artifacts instead, for exact matches.</p>
    {!found.results.length && <p>No exact matches on this phone.</p>}
    {found.results.map(r => r.kind === "Artifact" && openArtifact
      ? <ItemCard key={r.kind + r.id} meta={`${r.kind} · ${r.id}`} title={r.title} detail={r.excerpt} open={() => openArtifact(r.id)} />
      : <PageCard key={r.kind + r.id} role="article" className="gap-1">
        <span className={hint}>{r.kind} · {r.id}</span>
        <strong>{r.title}</strong>
        {r.excerpt && <span className="line-clamp-3 text-muted-foreground">{r.excerpt}</span>}
      </PageCard>)}
  </section>;
}

/** Search: the desktop Search page's body over the laptop's memory nodes, from
 * the home device or, without one, this phone; a local Artifact result opens the Artifact.
 * It tells `keep` what it shows, and starts from `kept` when given it (the Artifact's Back). */
export function Find({ openArtifact, kept, keep }: {
  openArtifact?: (id: string) => void; kept?: KeptSearch; keep?: (search: KeptSearch) => void;
}) {
  const remote = useMemo(() => ({
    other: (answer: SearchAnswer) => {
      const found = (answer as PhoneAnswer).elsewhere;
      return found ? <Other found={found} openArtifact={openArtifact} /> : null;
    },
    kept, keep,
  }), [openArtifact, kept, keep]);
  return <SatellitePage title="Search" description={SEARCH} width="wide">
    <PhoneSource api={SEARCH_API}><MemorySearch remote={remote} /></PhoneSource>
  </SatellitePage>;
}

type Shared = { id: string; at: number; state: string; error: string; device: string; kind: string; preview: string };
const stateText = (s: Shared) => s.state === "sent" ? "Saved to " + s.device
  : s.state === "waiting" ? "Waiting for your laptop" : s.state === "failed" ? "Not stored: " + s.error
    : `${s.device || "Your laptop"} did not confirm it: ${s.error}. It may be stored already.`;

const WEB_PAGE = INGEST_ACTIONS.find(action => action.id === "ingest-url")!;
/** The desktop's Add to memory ways the share outbox can carry: a web page's address, or some text. */
const ADD: IngestAction[] = [
  { ...WEB_PAGE, fields: WEB_PAGE.fields.filter(field => field.key === "url") },
  { id: "share-text", command: "share-text", label: "Text", desc: "A note, a quote or a message", icon: Type,
    fields: [{ key: "text", label: "Text", type: "textarea", placeholder: "Something to remember" }], required: ["text"] },
];
const OUTBOX = {
  description: "A web page or some text for your laptop's memory. What you share to Istaryo from another app arrives here too.",
  kept: "Kept on this phone for your laptop. It is sent while the laptop is reachable; below you see when it is saved.",
};
const ADDRESS = /^https?:\/\/\S+$/i;

/** The Add to memory card's queue, answered by the phone's share outbox (ADR 0512). */
const SHARE_API: LocalApi = {
  async enqueueCommand(command, body) {
    const text = String((command === "ingest-url" ? body.url : body.text) ?? "").trim();
    if (command === "ingest-url" && !ADDRESS.test(text)) throw Error("Enter a web address that starts with https:// or http://.");
    const [kept] = await ask<Shared[]>("share", { text });
    return { job_id: kept?.id ?? "", position: 0 };
  },
};

export function Shares() {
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
  // The desktop's Add to memory card, through the share outbox; what it holds is listed under it.
  return <SatellitePage title="Shared" description={SHARED} width="narrow">
    <PhoneSource api={SHARE_API}><QuickIngest actions={ADD} outbox={OUTBOX} onQueued={() => void act("shares")} /></PhoneSource>
    {!!items?.length && <h2 className="mt-2 text-sm font-medium">Sent from this phone</h2>}
    {items?.length === 0 && <p className={hint}>Nothing shared yet.</p>}
    {items?.map(s => <PageCard key={s.id} role="article" className="gap-1">
      <span className={hint}>{s.kind} · {new Date(s.at * 1000).toLocaleString()}</span>
      <span className="line-clamp-3">{s.preview}</span>
      <span role={s.state === "failed" || s.state === "unconfirmed" ? "alert" : undefined}>{stateText(s)}</span>
      <div className="flex gap-2">
        {(s.state === "failed" || s.state === "unconfirmed") &&
          <Button variant="outline" className="min-h-10" onClick={() => void act("share-retry", { id: s.id })}>Send again</Button>}
        <Button variant="ghost" className="min-h-10" onClick={() => void act("share-remove", { id: s.id })}>Remove</Button>
      </div>
    </PageCard>)}
  </SatellitePage>;
}
