import { useEffect, useState, type ReactNode } from "react";
import { Disc3, Square } from "lucide-react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { SearchSelect } from "@/components/ui/search-select";
import { clock } from "@/components/recording-indicator";
import { MeetingRecordings, type DeviceRecordings } from "@/components/recordings";
import { Reminders as DesktopReminders, type DeviceReminders } from "@/components/reminders";
import type { Recording, RecordingStatus } from "@/lib/api";
import { useApi, type LocalApi } from "@/lib/data-source";
import { scheduleChanged, type ScheduleEntry, type SchedulePage } from "@/lib/schedule";
import { useCached } from "@/lib/use-cached";
import { change, hint, PhoneSource, readView } from "./local";
import { SatellitePage } from "./frame";

/** A recording as read/recordings lists it (ADR 0514): `audio` is where its audio is served (ADR 0562). */
type Row = {
  id: string; title: string; project: string; status: RecordingStatus; started_at: number; duration: number; error: string;
  audio_bytes: number; transcript: boolean; speakers: string[]; transcriber: string; takes_recordings: boolean; audio: string;
  retry_pending: boolean;
};
type Device = { fingerprint: string; name: string };
type Listed = { recordings: Row[]; devices: Device[] };
type Detail = Row & { parts: { speaker: string; start: number; text: string }[]; text: string };
/** A recording as the desktop page reads it, with what the phone knows besides: who transcribes it and which
 * paired laptops take recordings. How many memories it made only the laptop knows, so it says none. */
type PhoneRecording = Recording & Pick<Row, "transcriber" | "takes_recordings" | "audio" | "retry_pending"> & { devices: Device[] };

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

/** The desktop Recordings page's readers and writers, answered by the phone's own views (ADR 0556). */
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
    // The phone asks the named laptop again if it can, otherwise the one a stop would choose.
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

const waits = (r: PhoneRecording) => r.status === "stopped" && (!r.transcript || r.retry_pending) && r.audio_bytes > 0;
const canRetry = (r: Recording) => (r.status === "ready" || r.status === "failed") && r.audio_bytes > 0;

/** Name the laptop that will get the request, or explain why it needs another. */
function Transcriber({ recording, refresh }: { recording: PhoneRecording; refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  if (!waits(recording) && !canRetry(recording)) return null;
  const { transcriber, takes_recordings: takes, devices } = recording;
  const chooseAnother = devices.length > 0 && !takes && !!transcriber;
  const canChoose = chooseAnother || (devices.length > 1 && !recording.retry_pending);
  let text = "";
  if (transcriber && !takes) {
    text = `${transcriber} does not sync recordings. Turn it on in Devices and sync.`;
  } else if (!devices.length) {
    text = "No paired laptop syncs recordings yet. Turn it on in Devices and sync.";
  } else if (waits(recording)) {
    text = transcriber ? `Waiting for ${transcriber} to transcribe it.` : "Waiting for a paired laptop that syncs recordings.";
  } else if (transcriber) {
    text = `Transcribe again will ask ${transcriber}.`;
  }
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
    {text && <p role="status" className={hint}>{text}</p>}
    {canChoose && <SearchSelect aria-label="Transcribe on" placeholder="Transcribe on…" searchPlaceholder="Find a laptop" disabled={busy}
      className="min-w-0 bg-card data-[size=default]:h-9" items={devices.map(device => ({ value: device.fingerprint, label: device.name }))}
      value={null} onValueChange={fingerprint => void choose(fingerprint)} />}
  </div>;
}

/** What the desktop page asks of the device whose recordings it shows. */
const PHONE: DeviceRecordings = {
  start: (recordings, refresh) => <Recorder active={recordings.find(r => r.status === "recording")} refresh={refresh} />,
  audio: (recording, download) => {
    const address = (recording as PhoneRecording).audio;
    return address && download ? address + "?download=1" : address;
  },
  transcribes: recording => {
    const phone = recording as PhoneRecording;
    return phone.devices.length > 0 && (canRetry(phone) || (waits(phone) && !phone.takes_recordings));
  },
  detail: (recording, refresh) => <Transcriber recording={recording as PhoneRecording} refresh={refresh} />,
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

const REMINDERS = "Reminders and timers from your paired devices, and those set here, ring here at their time, also offline. What you set, change, finish or snooze here reaches them at the next exchange.";

/** A write to the phone's schedule: the lists, and the alerts the page reads, read it again. */
async function written(saved: Promise<ScheduleEntry>) {
  const entry = await saved;
  scheduleChanged();
  return entry;
}

/** The desktop Reminders page's readers and writers, answered by the phone's own schedule (ADRs 0556, 0564). It
 * rings what is set or changed here with its own alarm, and sends it to the other devices at the next exchange. */
const REMINDERS_API: LocalApi = {
  getSchedule: (view, before, limit = 25) => readView<SchedulePage>("schedule", { view, before: before ?? null, limit }),
  getAlerts: () => readView("schedule-alerts"),
  createEntry: entry => written(change("reminder", { action: "create", entry })),
  updateEntry: (id, changes) => written(change("reminder", { action: "update", id, changes })),
  snoozeEntry: (id, minutes) => written(change("reminder", { action: "snooze", id, minutes })),
  doneEntry: id => written(change("reminder", { action: "done", id })),
  cancelEntry: id => written(change("reminder", { action: "cancel", id })),
};

/** The page frame, with the count of what is coming up and New. The lead line is the header's description
 * from 768 px. */
function RemindersFrame({ count, actions, children }: { count?: number; actions: ReactNode; children: ReactNode }) {
  return <SatellitePage title="Reminders" count={count} description={REMINDERS} actions={actions} width="narrow">
    <p className={cn(hint, "md:hidden")}>{REMINDERS}</p>
    {children}
  </SatellitePage>;
}

/** What the desktop page asks of the phone whose reminders it shows. A job needs the queue and a question a
 * laptop's chat, and each runs only on the device that made it: the phone sets reminders and timers, and leaves
 * a laptop's job to be changed there. */
const PHONE_REMINDERS: DeviceReminders = {
  Frame: RemindersFrame,
  kinds: ["reminder", "timer"],
  edits: entry => entry.kind !== "job",
};

/** Reminders: the desktop Reminders page on the phone's own schedule. */
export function Reminders() {
  return <PhoneSource api={REMINDERS_API}><DesktopReminders device={PHONE_REMINDERS} /></PhoneSource>;
}
