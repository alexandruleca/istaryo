"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Spinner } from "@/components/loaders";
import { useApi } from "@/lib/data-source";
import { PathBrowserDialog } from "@/components/path-browser-dialog";
import { ArrowRight, Globe, FileText, FolderOpen, GraduationCap, Mic, X, Play, CheckCircle2, CircleAlert } from "lucide-react";
import { useUiMode } from "@/lib/ui-mode";

export type IngestField = {
  key: string;
  label: string;
  placeholder?: string;
  type?: "text" | "textarea" | "checkbox";
  // Offers the server-side path picker for this field.
  browse?: "dir" | "file";
  // Left out of the simple dashboard (ADR 0182).
  advanced?: boolean;
  showWhen?: { key: string; value: boolean };
};

/** A way to add something to memory, as the card offers it. */
export type IngestAction = {
  id: string;
  /** The command it queues (enqueueCommand's). */
  command: string;
  label: string;
  desc: string;
  icon: React.ElementType;
  fields: IngestField[];
  required?: string[];
};

// What can be added to memory from here. Keeping memory current (refresh,
// retag, scrub) and clients live on the Commands page.
export const INGEST_ACTIONS: IngestAction[] = [
  {
    id: "ingest-directory",
    command: "ingest",
    label: "Folder",
    desc: "Every supported file in a project or folder",
    icon: FolderOpen,
    fields: [
      { key: "dir", label: "Folder", placeholder: "/home/user/my-project", browse: "dir" },
    ],
    required: ["dir"],
  },
  {
    id: "ingest-document",
    command: "ingest",
    label: "Document",
    desc: "One PDF, Word, EPUB or text file",
    icon: FileText,
    fields: [
      { key: "dir", label: "Document", placeholder: "/home/user/Documents/report.pdf", browse: "file" },
    ],
    required: ["dir"],
  },
  {
    id: "ingest-audio",
    command: "ingest",
    label: "Audio",
    desc: "Romanian, English or detected language",
    icon: Mic,
    fields: [{ key: "dir", label: "Audio file", placeholder: "/home/user/Recordings/meeting.m4a", browse: "file" }],
    required: ["dir"],
  },
  {
    id: "ingest-url",
    command: "ingest-url",
    label: "Web page",
    desc: "A page, PDF or document at a URL",
    icon: Globe,
    fields: [
      { key: "url", label: "URL", placeholder: "https://example.com/page.html" },
      { key: "project", label: "Project (optional)", placeholder: "my-project" },
      { key: "force", label: "Fetch again", type: "checkbox", advanced: true },
      { key: "follow", label: "Follow links", type: "checkbox", advanced: true },
      { key: "follow_depth", label: "Follow depth", placeholder: "1", showWhen: { key: "follow", value: true }, advanced: true },
    ],
    required: ["url"],
  },
  {
    id: "learn",
    command: "learn",
    label: "Conversations",
    desc: "Your coding assistants' chats and memory files",
    icon: GraduationCap,
    fields: [],
  },
];

type Status =
  | { kind: "idle" }
  | { kind: "submitting" }
  | { kind: "enqueued"; jobId: string; position: number; merged: boolean }
  | { kind: "error"; message: string };

/**
 * The Add to memory card. The desktop's Home offers every way to add.
 * - `actions`: the ways this card offers.
 * - `outbox` (Ranyar, ADR 0554): what is added goes to the phone's share
 *   outbox, which sends it to a paired laptop. The card says `description`
 *   and, once something is added, `kept`, where it would speak of the queue,
 *   and links to none of the laptop's own pages.
 * - `onQueued`: called once something is queued, or kept in the outbox.
 */
export function QuickIngest({ actions = INGEST_ACTIONS, outbox, onQueued }: {
  actions?: IngestAction[];
  outbox?: { description: string; kept: ReactNode };
  onQueued?: () => void;
}) {
  const api = useApi();
  const [active, setActive] = useState<string | null>(null);
  const [params, setParams] = useState<Record<string, string | boolean>>({});
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const [browsing, setBrowsing] = useState<IngestField | null>(null);
  const { simple } = useUiMode();

  function selectAction(id: string | undefined) {
    setActive(id ?? null);
    if (id) {
      setParams({});
      setStatus({ kind: "idle" });
    }
  }

  async function run() {
    if (!active || status.kind === "submitting") return;
    const action = actions.find((a) => a.id === active);
    if (!action) return;

    for (const r of action.required ?? []) {
      if (!params[r]) {
        const label = action.fields.find((f) => f.key === r)?.label ?? r;
        setStatus({ kind: "error", message: `${label} is required` });
        return;
      }
    }

    const body: Record<string, unknown> = {};
    for (const f of action.fields) {
      const v = params[f.key];
      if (f.type === "checkbox") {
        if (v) body[f.key] = true;
      } else if (typeof v === "string" && v.trim()) {
        const n = Number(v.trim());
        body[f.key] = f.key === "follow_depth" && !isNaN(n) ? n : v.trim();
      }
    }

    setStatus({ kind: "submitting" });
    try {
      const { job_id, position, merged } = await api.enqueueCommand(action.command, body);
      setStatus({ kind: "enqueued", jobId: job_id, position, merged: !!merged });
      onQueued?.();
    } catch (e) {
      setStatus({
        kind: "error",
        message: e instanceof Error ? e.message : String(e),
      });
    }
  }

  const activeAction = active ? actions.find((a) => a.id === active) ?? null : null;
  const submitting = status.kind === "submitting";

  return (
    <Card data-tour="home-add">
      <CardHeader className="max-sm:has-data-[slot=card-action]:grid-cols-1">
        <CardTitle><h2>Add to memory</h2></CardTitle>
        <CardDescription>{outbox ? outbox.description : simple ? "Add something new for Istaryo to remember. It reads one thing at a time." : "Index something new. It runs in the queue, one job at a time."}</CardDescription>
        {!simple && !outbox && (
          <CardAction className="max-sm:col-start-1 max-sm:row-span-1 max-sm:row-start-3 max-sm:-ml-2.5 max-sm:justify-self-start">
            <Button variant="ghost" size="sm" nativeButton={false} render={<Link href="/commands/" />} className="text-muted-foreground">
              Refresh, retag and more <ArrowRight aria-hidden />
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        <ToggleGroup
          aria-label="Add to memory"
          spacing={2}
          value={active ? [active] : []}
          onValueChange={(value) => selectAction(value[0])}
          className={actions.length < 3 ? "grid w-full grid-cols-2" : "grid w-full grid-cols-2 sm:grid-cols-3 xl:grid-cols-5"}
        >
          {actions.map((a) => {
            const Icon = a.icon;
            return (
              <ToggleGroupItem
                key={a.id}
                value={a.id}
                variant="outline"
                className="h-auto min-w-0 justify-start gap-2 border-border p-3 text-left font-normal whitespace-normal hover:border-muted-foreground/40 hover:bg-muted/20 aria-pressed:border-primary aria-pressed:bg-muted/40"
              >
                <span className="grid size-7 shrink-0 place-items-center rounded-md bg-muted text-foreground">
                  <Icon aria-hidden />
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">{a.label}</span>
                  <span className="hidden truncate text-[11px] text-muted-foreground sm:block">{a.desc}</span>
                </span>
              </ToggleGroupItem>
            );
          })}
        </ToggleGroup>

        {activeAction && (
          <div className="space-y-3 pt-2 border-t">
            {activeAction.id === "ingest-audio" && <p className="text-xs text-muted-foreground">
              Import a WAV, MP3, M4A, AAC, FLAC, OGG, Opus, AIFF or WMA file. The first import downloads
              the selected model (about 1.51 GiB by default); transcription runs locally.
              {simple
                ? <>Choose the quality or the language under <Link href="/settings/" className="underline">Settings</Link>, in Recordings.</>
                : <>Choose a lighter model or language under <Link href="/settings/#settings-audio" className="underline">Audio ingestion settings</Link>.</>}
            </p>}
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">
                {simple || outbox ? activeAction.desc : <code className="bg-muted px-1.5 py-0.5 rounded">istaryo {activeAction.command}</code>}
              </p>
              <Button variant="ghost" size="icon-sm" onClick={() => setActive(null)} aria-label="Close">
                <X />
              </Button>
            </div>
            <div className="space-y-2">
              {activeAction.fields.filter((f) =>
                (!simple || !f.advanced) && (!f.showWhen || !!params[f.showWhen.key] === f.showWhen.value)
              ).map((f) => {
                const id = `quick-${activeAction.id}-${f.key}`;
                return (
                  <div key={f.key} className={`flex flex-col gap-1.5 sm:flex-row sm:gap-2 ${f.type === "textarea" ? "sm:items-start" : "sm:items-center"}`}>
                    <Label htmlFor={id} className="text-xs font-normal text-muted-foreground shrink-0 sm:w-36">
                      {f.label}
                    </Label>
                    {f.type === "checkbox" ? (
                      <Switch
                        id={id}
                        checked={!!params[f.key]}
                        onCheckedChange={(checked: boolean) =>
                          setParams({ ...params, [f.key]: checked })
                        }
                      />
                    ) : f.type === "textarea" ? (
                      <Textarea
                        id={id}
                        value={(params[f.key] as string) ?? ""}
                        onChange={(e) => setParams({ ...params, [f.key]: e.target.value })}
                        placeholder={f.placeholder}
                        className="min-h-28 min-w-0 flex-1 text-sm"
                      />
                    ) : (
                      <div className="flex min-w-0 flex-1 gap-2">
                        <Input
                          id={id}
                          value={(params[f.key] as string) ?? ""}
                          onChange={(e) =>
                            setParams({ ...params, [f.key]: e.target.value })
                          }
                          placeholder={f.placeholder}
                          className="min-w-0 flex-1 text-sm"
                        />
                        {f.browse && (
                          <Button
                            type="button"
                            variant="outline"
                            onClick={() => setBrowsing(f)}
                          >
                            {f.browse === "file" ? "Browse…" : "Pick folder"}
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
              {activeAction.fields.some((f) => f.browse) && (
                <p className="text-[11px] text-muted-foreground sm:pl-[152px]">
                  {simple
                    ? "The picker shows the folders of the computer Istaryo runs on."
                    : "Paths are resolved on the server (not in your browser). The picker browses the filesystem of the device running Istaryo."}
                </p>
              )}
            </div>

            <div className="flex items-center gap-2">
              <Button onClick={run} disabled={submitting}>
                {submitting ? <Spinner /> : <Play aria-hidden />}
                {outbox ? submitting ? "Sending…" : "Send to memory" : submitting ? (simple ? "Adding…" : "Queuing…") : simple ? "Add" : "Run"}
              </Button>
            </div>

            {status.kind === "enqueued" && (
              <Alert role="status" className="border-success/30 bg-success/10">
                <CheckCircle2 className="text-success" aria-hidden />
                <AlertDescription className="flex items-center gap-2 text-xs text-foreground">
                  <span className="flex-1">
                    {outbox ? outbox.kept : simple ? (
                      status.position > 0
                        ? <>Waiting its turn: Istaryo finishes what it is reading first. The top of the window shows how far it is.</>
                        : <>Started. The top of the window shows how far it is.</>
                    ) : status.merged ? (
                      <>
                        Already queued
                        {status.position > 0 && <> at position <strong>{status.position}</strong></>}: an
                        identical job was waiting, so it runs once.
                      </>
                    ) : status.position > 0 ? (
                      <>
                        Queued at position <strong>{status.position}</strong> — will
                        start when the current job finishes.
                      </>
                    ) : (
                      <>Started now.</>
                    )}
                  </span>
                  {!simple && !outbox && (
                    <Link
                      href="/queue"
                      className="text-success no-underline underline-offset-2 hover:underline shrink-0"
                    >
                      view queue
                    </Link>
                  )}
                </AlertDescription>
              </Alert>
            )}
            {status.kind === "error" && (
              <Alert variant="destructive" className="border-destructive/30 bg-destructive/5">
                <CircleAlert aria-hidden />
                <AlertDescription className="text-xs">{status.message}</AlertDescription>
              </Alert>
            )}
          </div>
        )}
      </CardContent>
      <PathBrowserDialog
        open={browsing !== null}
        mode={browsing?.browse ?? "dir"}
        title={browsing?.browse === "file" ? activeAction?.id === "ingest-audio" ? "Pick an audio file" : "Pick a document" : "Pick a folder"}
        initialPath={browsing ? (params[browsing.key] as string) || "" : ""}
        onCancel={() => setBrowsing(null)}
        onSelect={(abs) => {
          if (browsing) setParams((p) => ({ ...p, [browsing.key]: abs }));
          setBrowsing(null);
        }}
      />
    </Card>
  );
}
