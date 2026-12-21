import { useEffect, useState } from "react";
import { Disc3, Square } from "lucide-react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { clock } from "@/components/recording-indicator";
import { MeetingRecordings, type DeviceRecordings } from "@/components/recordings";
import type { Recording, RecordingStatus } from "@/lib/api";
import { useApi, type LocalApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";
import { change, hint, PhoneSource, readView, useLocal } from "./local";
import { PageCard, SatellitePage } from "./frame";

/** A recording as read/recordings lists it (ADR 0514): `audio` is where its audio is served (ADR 0558). */
type Row = {
  id: string; title: string; project: string; status: RecordingStatus; started_at: number; duration: number; error: string;
  audio_bytes: number; transcript: boolean; speakers: string[]; transcriber: string; takes_recordings: boolean; audio: string;
};
type Device = { fingerprint: string; name: string };
type Listed = { recordings: Row[]; devices: Device[] };
type Detail = Row & { parts: { speaker: string; start: number; text: string }[]; text: string };
/** A recording as the desktop page reads it, with what the phone knows besides: who transcribes it and which
 * paired laptops take recordings. How many memories it made only the laptop knows, so it says none. */
type PhoneRecording = Recording & Pick<Row, "transcriber" | "takes_recordings" | "audio"> & { devices: Device[] };

const RECORDINGS = "Meetings recorded on this device. A paired laptop transcribes each one and tells the voices apart.";

async function listed() {
  const { recordings, devices } = await readView<Listed>("recordings");
  return recordings.map((row): PhoneRecording => ({ ...row, others: false, stopped_at: null, memories: 0, transcribed_at: null, devices }));
}

/** The time of a turn, as the laptop's transcript writes it. */
function at(seconds: number) {
  const s = Math.max(0, Math.floor(seconds || 0));
  return [Math.floor(s / 3600), Math.floor(s % 3600 / 60), s % 60].map(n => String(n).padStart(2, "0")).join(":");
}

/** The desktop Recordings page's readers and writers, answered by the phone's own views (ADR 0554). */
const RECORDINGS_API: LocalApi = {
  async getRecordings() {
    return { recordings: await listed(), default_project: "meetings" };
  },
  async getRecordingTranscript(id) {
    const { parts, text } = await readView<Detail>("recording", { id });
    // A paragraph a turn, as the laptop writes it, with the speakers' current names. Renaming them is the laptop's.
    return { text: parts.length ? parts.map(part => `**${part.speaker}** (${at(part.start)}): ${part.text}`).join("\n\n") : text, speakers: {} };
  },
  async transcribeRecording(id) {
    // The phone transcribes nothing: it names the laptop a stop would, the most recently seen one that syncs recordings.
    await change("transcriber", { id });
    return { job: { job_id: "", position: 0 } };
  },
  async deleteRecordingAudio(id) {
    await change("delete-audio", { id });
    const kept = (await listed()).find(r => r.id === id);
    if (!kept) throw Error("This recording is no longer on this phone.");
    return kept;
  },
};

/** The host answers "" when it acted, or what stopped it. */
function native(message: string, payload = "") {
  const reply = window.prompt(message, payload);
  if (reply === null) throw Error("Canceled.");
  if (reply) throw Error(reply);
}

/** The desktop's New recording card on the phone's own recorder (ADR 0523): the room's microphone, also with the screen off. */
function Recorder({ active, refresh }: { active?: Recording; refresh: () => Promise<void> }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [title, setTitle] = useState("");
  const [consent, setConsent] = useState(false);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [active]);
  const ask = (message: string, payload?: string) => {
    try { native(message, payload); setTimeout(() => void refresh(), 1500); return true; }
    catch (error) { toast.error((error as Error).message); return false; }
  };
  if (active) return <Card>
    <CardHeader className="flex flex-row flex-wrap items-center gap-3">
      <span className="size-2.5 animate-pulse rounded-full bg-destructive" aria-hidden />
      <CardTitle role="status" className="tabular-nums">{active.title} · {clock(now - active.started_at)}</CardTitle>
      <Button className="ml-auto" variant="destructive" onClick={() => ask("stop-recording")}><Square className="fill-current" /> Stop recording</Button>
    </CardHeader>
    <CardContent><p className={hint}>It keeps recording with the screen off. Stop it here or in the notification.</p></CardContent>
  </Card>;
  return <Card data-tour="recordings-start">
    <CardHeader>
      <CardTitle>New recording</CardTitle>
      <CardDescription>The phone records the room with its microphone, also with the screen off. A paired laptop transcribes it and tells the voices apart.</CardDescription>
    </CardHeader>
    <CardContent className="space-y-3">
      <Input aria-label="Recording title" placeholder="Weekly sync" value={title} maxLength={200} autoComplete="off"
        onChange={e => setTitle(e.target.value)} />
      <label className="flex items-start gap-2 text-sm">
        <Checkbox checked={consent} onCheckedChange={v => setConsent(v === true)} className="mt-0.5" />
        Everyone in the room knows this meeting is being recorded.
      </label>
      <Button disabled={!consent} onClick={() => {
        if (ask("record", JSON.stringify({ title, consent: true }))) { setTitle(""); setConsent(false); }
      }}><Disc3 /> Start recording</Button>
      <p className={hint}>Android does not let apps record calls held in other apps, such as the phone, Meet, Zoom or
        Teams. Record those calls on your laptop.</p>
    </CardContent>
  </Card>;
}

/** Stopped and not transcribed: it waits for a paired laptop (ADR 0514). */
const waits = (r: Recording) => r.status === "stopped" && !r.transcript && r.audio_bytes > 0;

/** Who transcribes a recording that waits, and a laptop that never will; with two laptops or more that take
 * recordings, another can be chosen. */
function Waiting({ recording, refresh }: { recording: PhoneRecording; refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  if (!waits(recording)) return null;
  const { transcriber, takes_recordings: takes, devices } = recording;
  const text = !transcriber ? "Waiting for a paired laptop that syncs recordings."
    : takes ? `Waiting for ${transcriber} to transcribe it.`
      : `${transcriber} does not sync recordings: turn it on there in Devices and sync, or transcribe it on another laptop.`;
  async function choose(fingerprint: string) {
    setBusy(true);
    try {
      await change("transcriber", { id: recording.id, fingerprint });
      toast.success(`${devices.find(d => d.fingerprint === fingerprint)?.name ?? "That laptop"} transcribes it`);
      await refresh();
    } catch (error) { toast.error(error instanceof Error ? error.message : String(error)); }
    finally { setBusy(false); }
  }
  return <div className="flex flex-wrap items-center gap-2">
    <p role="status" className={hint}>{text}</p>
    {devices.length > 1 && <select aria-label="Transcribe on" value="" disabled={busy} onChange={e => void choose(e.target.value)}
      className="h-9 min-w-0 rounded-lg border bg-card px-2 text-sm">
      <option value="" disabled>Transcribe on…</option>
      {devices.map(device => <option key={device.fingerprint} value={device.fingerprint}>{device.name}</option>)}
    </select>}
  </div>;
}

/** What the desktop page asks of the device whose recordings it shows. */
const PHONE: DeviceRecordings = {
  start: (recordings, refresh) => <Recorder active={recordings.find(r => r.status === "recording")} refresh={refresh} />,
  audio: (recording, download) => {
    const address = (recording as PhoneRecording).audio;
    return address && download ? address + "?download=1" : address;
  },
  // Naming a laptop is all the phone can do: Transcribe again shows when the one named will not, and another will.
  transcribes: recording => waits(recording) && !(recording as PhoneRecording).takes_recordings
    && (recording as PhoneRecording).devices.length > 0,
  detail: (recording, refresh) => <Waiting recording={recording as PhoneRecording} refresh={refresh} />,
};

/** The page frame, with the count of the list the page below reads (the same cached read). */
function RecordingsFrame() {
  const api = useApi();
  const count = useCached("recordings", api.getRecordings).data?.recordings.length;
  // Download is a link: as tall as the frame makes every button (ADR 0537's 44 px targets).
  return <SatellitePage title="Recordings" count={count} description={RECORDINGS} width="narrow">
    <div className="contents [&_a[download]]:min-h-11"><MeetingRecordings device={PHONE} /></div>
  </SatellitePage>;
}

/** Recordings: the desktop Recordings page on the phone's own recordings, recorder and audio. */
export function Recordings() {
  return <PhoneSource api={RECORDINGS_API}><RecordingsFrame /></PhoneSource>;
}

type Alert = { entry: string; kind: string; title: string; message: string; when: string; late: boolean; owned?: boolean; owner_name?: string };
type Upcoming = { id: string; kind: string; title: string; message: string; when: string; repeat: string; owned?: boolean; owner_name?: string };

/** The device a job or question runs on, when that is not this phone. */
function ownerOf(item: { kind: string; owned?: boolean; owner_name?: string }) {
  if ((item.kind !== "job" && item.kind !== "prompt") || item.owned !== false) return "";
  return item.owner_name || "another device";
}

const REMINDERS = "Reminders and timers from your paired devices ring here at their time, also offline. Done or snoozed here reaches them at the next exchange.";

export function Reminders() {
  const { data, notice, reload } = useLocal<{ alerts: Alert[]; upcoming: Upcoming[] }>("reminders", {}, 5000);
  const act = async (id: string, action: string) => {
    try { await change("reminder", { id, action }); reload(); }
    catch (error) { toast.error((error as Error).message); }
  };
  // The lead line is the header's description from 768 px.
  return <SatellitePage title="Reminders" count={data?.upcoming.length} description={REMINDERS} width="narrow">
    <p className={cn(hint, "md:hidden")}>{REMINDERS}</p>
    {notice}
    {data?.alerts.map(alert => {
      const owner = ownerOf(alert);
      return <PageCard key={alert.entry} role="article">
        <span className={hint}>{alert.late ? "Was due " : "Due "}{alert.when}</span>
        <strong>{alert.title}</strong>
        {alert.message && <p>{alert.message}</p>}
        {owner && <p>{alert.kind === "prompt" ? `Answered in chat on ${owner}.` : `Runs on ${owner}.`}</p>}
        <div className="flex gap-2">
          <Button className="h-11 flex-1" onClick={() => act(alert.entry, "done")}>Done</Button>
          {(alert.kind === "reminder" || alert.kind === "timer") &&
            <Button className="h-11 flex-1" variant="outline" onClick={() => act(alert.entry, "snooze")}>Snooze 10 min</Button>}
        </div>
      </PageCard>;
    })}
    {data && <h2 className="font-semibold">Coming up</h2>}
    {data?.upcoming.length === 0 && <p>No reminders coming up.</p>}
    {data?.upcoming.map(entry => {
      const owner = ownerOf(entry);
      return <PageCard key={entry.id} role="article" className="gap-1">
        <span className={hint}>{entry.when}{entry.repeat ? " · " + entry.repeat : ""}{owner ? ` · ${entry.kind === "prompt" ? "answered" : "runs"} on ${owner}` : ""}</span>
        <strong>{entry.title}</strong>
        {entry.message && <span className="text-muted-foreground">{entry.message}</span>}
      </PageCard>;
    })}
  </SatellitePage>;
}
