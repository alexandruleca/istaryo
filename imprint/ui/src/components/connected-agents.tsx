"use client";

import { useEffect, useRef, useState } from "react";
import { RotateCw } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/loaders";
import { getCommandCatalog, getJobDetail, streamCommand, tailJobStream, type ClientTarget } from "@/lib/api";
import { useCached } from "@/lib/use-cached";

type Action = "connect" | "disconnect";
/** What a row shows besides the client's state: a run in progress, a run
 * that failed and why, a run whose end nobody could tell, or a run that
 * finished without the state it asked for (a client that is not installed
 * connects nothing). */
type RowRun = {
  action: Action; state: "running" | "failed" | "unknown" | "unchanged"; reason?: string;
  /** It failed although the client is as asked, or nobody saw it end, so the list does not contradict its message. */
  partly?: boolean;
  /** True if the client's state could not be read after the run.
   * False after the first readable list or if the queue refused the request. */
  unread?: boolean;
};

const VERB: Record<Action, { doing: string; failed: string; unknown: string }> = {
  connect: { doing: "Connecting…", failed: "Could not connect", unknown: "Connecting may not have finished" },
  disconnect: { doing: "Disconnecting…", failed: "Could not disconnect", unknown: "Disconnecting may not have finished" },
};

// How often a row asks the queue about its job, and how many failed reads in
// a row it takes to give up: a restarting dashboard answers within seconds.
const JOB_READ_MS = 2000;
const JOB_READ_TRIES = 5;
// How long a row waits for an ended job's log before it goes by what it has.
const JOB_LOG_MS = 5000;

// eslint-disable-next-line no-control-regex
const ANSI = /\u001b\[[0-9;]*m/g;

const names = (all: { name: string }[]) => all.map((one) => one.name).join(", ");

/** The WSL profiles a client is connected in: not those whose setup failed. */
const connectedIn = (client: ClientTarget) => client.wsl_places?.filter((place) => !place.unfinished) ?? [];

/** Whether a client is as the action asks. Disconnecting covers its WSL
 * profiles too, one of which can stay behind when WSL does not answer. */
function achieved(client: ClientTarget, action: Action): boolean {
  return action === "connect" ? client.connected : !client.connected && !client.wsl_places?.length;
}

/** A run that ended, given the client as the fresh list has it. Without the
 * client's state nothing says how it ended yet: a client whose settings could
 * not be read is listed as not connected. A run that failed can have done
 * part of what it was asked. One that nobody saw end may still be at it, so a
 * client that is as asked, now or in a later list, never shows it finished. */
function judge(run: RowRun, client: ClientTarget | undefined): RowRun {
  if (!client || client.error) return { ...run, unread: true };
  return { ...run, unread: false, partly: run.state === "unknown" || (run.state === "failed" && achieved(client, run.action)) };
}

/** Whether the list has overtaken a judged run's message, whoever changed the client. */
function overtaken(run: RowRun, client: ClientTarget | undefined): boolean {
  return run.unread === false && !run.partly && !!client && !client.error && achieved(client, run.action);
}

/** The runs once a new list is in: it judges those still unread, and those it has overtaken go. */
function judged(runs: Record<string, RowRun>, clients: ClientTarget[]): Record<string, RowRun> {
  const next = { ...runs };
  for (const client of clients) {
    if (!runs[client.name]) continue;
    const run = runs[client.name].unread ? judge(runs[client.name], client) : runs[client.name];
    if (overtaken(run, client)) delete next[client.name];
    else next[client.name] = run;
  }
  return next;
}

/** The last line of a run's output with one of these marks, without it;
 * "" is any line. The CLI marks a failure "[x]", a warning "[!]" and a skip "[-]". */
function lastLine(output: string, ...marks: string[]): string {
  const lines = output.replace(ANSI, "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean).reverse();
  const line = marks.map((mark) => lines.find((l) => l.startsWith(mark))).find(Boolean) ?? "";
  return line.replace(/^\[[x!+*-]\]\s*/, "");
}
/** The line that says most about how a run ended. A skip explains why setup
 * left a client's entry alone, which the numbered steps after it do not. */
const runReason = (output: string) => lastLine(output, "[x]", "[!]", "[-]", "");

/** Settings → Connected agents: the AI apps on this computer that Istaryo can
 * connect to, as `istaryo clients --json` reports them through
 * GET /api/commands, with whether each uses Istaryo here and the WSL profiles
 * it is registered in. Connect and Disconnect run `istaryo connect <name>` and
 * `istaryo disconnect <name>` through the queue, as the Commands page does, so
 * there is no second client table (ADR 0053). Each row runs on its own:
 * a failure shows on its row and leaves the others as they are. */
export function ConnectedAgents() {
  // The Commands page's catalog, cached the same way: it shows at once from
  // the last answer and is fetched again when a job ends (ADR 0152).
  const catalog = useCached("commands", getCommandCatalog, { global: true });
  const { refresh } = catalog;
  const clients = catalog.data?.clients ?? null;
  const error = catalog.error ? catalog.error.message : "";
  const checking = catalog.loading || catalog.refreshing;
  const [runs, setRuns] = useState<Record<string, RowRun>>({});
  const [listed, setListed] = useState(clients);
  if (clients !== listed) {
    setListed(clients);
    if (clients) setRuns((all) => judged(all, clients));
  }
  // By name: the dialog shows the client as the latest list has it.
  const [asking, setAsking] = useState<string | null>(null);
  const streams = useRef(new Map<string, AbortController>());
  const alive = useRef(true);

  useEffect(() => {
    const open = streams.current;
    return () => {
      alive.current = false;
      // Leaving the page stops following the runs, not the runs themselves.
      open.forEach((stream) => stream.abort());
    };
  }, []);

  /** The clients as they are now, for the row that just ran; null when
   * they could not be read, which the next check reports. Every read goes
   * through the cache's one ordered refresh, so an older answer arriving
   * late cannot undo a newer row's state. */
  async function reload(): Promise<ClientTarget[] | null> {
    const fresh = await refresh();
    return fresh?.clients ?? null;
  }

  function run(client: ClientTarget, action: Action) {
    setRuns((all) => ({ ...all, [client.name]: { action, state: "running" } }));
    let output = "";
    let jobId: string | null = null;
    let settled = false;
    let finished = false;
    let poll: ReturnType<typeof setTimeout> | undefined;
    const settle = (next: RowRun | null) => {
      if (settled) return;
      settled = true;
      clearTimeout(poll);
      streams.current.delete(client.name);
      setRuns((all) => {
        const rest = { ...all };
        if (next) rest[client.name] = next;
        else delete rest[client.name];
        return rest;
      });
    };
    /** The run's outcome, read from the fresh catalog: what it asked for
     * and got leaves the row alone; anything else says why. */
    const finish = async () => {
      const now = (await reload())?.find((c) => c.name === client.name);
      const ended = judge({ action, state: "unchanged", reason: runReason(output) }, now);
      settle(overtaken(ended, now) ? null : ended);
    };
    /** Say at once that the run did not end well, then learn from the fresh
     * list whether it did part of its work. */
    const tell = async (ended: RowRun) => {
      settle(ended);
      const told = judge(ended, (await reload())?.find((c) => c.name === client.name));
      setRuns((all) => (all[client.name] === ended ? { ...all, [client.name]: told } : all));
    };
    const fail = (reason: string) => tell({ action, state: "failed", reason });
    /** The ended job's log from its first line, in place of what the row saw
     * before its stream dropped. */
    const wholeLog = (id: string) => new Promise<void>((resolve) => {
      let text = "";
      const read = () => {
        clearTimeout(poll);
        if (text) output = text;
        resolve();
      };
      const log = tailJobStream(id, (ev) => {
        if (ev.type === "output") text += String(ev.text ?? "");
        else if (ev.type === "end") read();
      });
      streams.current.set(client.name, log);
      poll = setTimeout(() => { log.abort(); read(); }, JOB_LOG_MS);
    });
    /** The stream did not say how or why the run ended: it dropped, or the
     * job was cancelled, could not start or printed nothing. Ask the queue
     * and show what it recorded, without running the job again; while the
     * job is still on, look again. */
    const reconcile = async (failedReads = 0) => {
      const job = jobId ? await getJobDetail(jobId).catch(() => null) : null;
      if (settled || !alive.current) return;
      if (!job) {
        if (failedReads + 1 < JOB_READ_TRIES) {
          poll = setTimeout(() => void reconcile(failedReads + 1), JOB_READ_MS);
          return;
        }
        // A connected client does not show that the run finished: its server
        // entry is written before its hooks and instructions.
        void tell({ action, state: "unknown", reason: runReason(output) });
      } else if (job.status === "queued" || job.status === "running" || job.status === "yielded") {
        poll = setTimeout(() => void reconcile(), JOB_READ_MS);
      } else if (job.status === "cancelled") {
        void fail("The run was cancelled.");
      } else {
        if (jobId && !lastLine(output, "[x]")) await wholeLog(jobId);
        if (settled || !alive.current) return;
        if (job.status === "done") {
          await finish();
          return;
        }
        // A line of progress is not why it failed.
        const last = runReason(output);
        void fail(lastLine(output, "[x]") || job.error?.trim() || lastLine(output, "[!]")
          || `It ended with exit code ${job.exit_code ?? "unknown"}.${last ? ` Its last message: ${last}` : ""}`);
      }
    };
    const stream = streamCommand(action, { target: client.name }, (ev) => {
      if (ev.type === "queued") {
        jobId = String(ev.job_id ?? "") || jobId;
      } else if (ev.type === "output") {
        output += String(ev.text ?? "");
      } else if (ev.type === "done") {
        finished = true;
        const reason = lastLine(output, "[x]");
        if (ev.exit_code === 0) void finish();
        else if (reason && ev.status !== "cancelled") void fail(reason);
        else void reconcile();
      } else if (ev.type === "error") {
        finished = true;
        if (jobId) {
          // Once the queue has the job, this says only that its output could not be read.
          void reconcile();
        } else {
          // A refused submission did no work. Even the first check can clear its error.
          settle({ action, state: "failed", reason: String(ev.error ?? ""), unread: false });
        }
      } else if (ev.type === "end" && !finished && !settled) {
        void reconcile();
      }
    }, false);
    streams.current.set(client.name, stream);
  }

  if (!clients) {
    if (error) {
      return (
        <div className="space-y-3">
          <p role="alert" className="text-sm text-destructive">Connected agents could not be listed: {error}</p>
          <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={checking}>
            {checking ? <Spinner /> : <RotateCw />}
            Try again
          </Button>
        </div>
      );
    }
    return (
      <div className="space-y-2" aria-busy="true" aria-label="Loading connected agents">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-11 w-full rounded-lg" />)}
      </div>
    );
  }

  const connected = clients.filter((c) => c.connected).length;
  const summary = connected === 0
    ? clients.some((c) => connectedIn(c).length)
      ? "None of them uses Istaryo on this computer, though some are connected in WSL."
      : "None of them uses Istaryo yet."
    : `${connected} of ${clients.length} use Istaryo on this computer.`;
  const disconnecting = clients.find((c) => c.name === asking);
  const places = disconnecting?.wsl_places ?? [];
  const customPlaces = places.filter((place) => place.custom);
  const defaultPlaces = places.filter((place) => !place.custom);
  const shared = disconnecting
    ? (disconnecting.shared_with ?? [])
        .map((name) => clients.find((c) => c.name === name))
        .filter((c): c is ClientTarget => !!c?.connected)
    : [];
  return (
    <div className="space-y-4" aria-busy={checking}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          {summary}
          {" "}Connecting adds Istaryo&apos;s tools, hooks and instructions to the agent&apos;s settings; it installs nothing.
        </p>
        <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={checking}>
          {checking ? <Spinner /> : <RotateCw />}
          Check again
        </Button>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>Connected agents could not be checked again: {error}</AlertDescription>
        </Alert>
      )}

      <ul aria-label="Agents" className="divide-y divide-border rounded-lg border border-border">
        {clients.map((client) => {
          const told = runs[client.name];
          // Without the client's state, a run that finished well has nothing to say yet.
          const row = told?.unread && told.state === "unchanged" ? undefined : told;
          const running = row?.state === "running";
          const inWsl = connectedIn(client);
          const halfway = client.wsl_places?.filter((place) => place.unfinished) ?? [];
          return (
            <li key={client.name} aria-label={client.label} aria-busy={running}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5">
              <span className="min-w-32 text-sm font-medium">{client.label}</span>
              {client.connected ? (
                <Badge variant="secondary" className="bg-success/10 text-success">Connected</Badge>
              ) : (
                <span className="text-xs text-muted-foreground">{inWsl.length ? "Not connected here" : "Not connected"}</span>
              )}
              {inWsl.length > 0 && (
                <span className="text-xs text-muted-foreground">
                  {client.connected ? "Also in" : "Connected in"} {names(inWsl)}
                </span>
              )}
              {halfway.length > 0 && (
                <span className="text-xs text-destructive">Setup did not finish in {names(halfway)}</span>
              )}
              <span className="ml-auto flex flex-wrap justify-end gap-2">
                {running ? (
                  <Button variant="outline" size="sm" disabled>
                    <Spinner />
                    {VERB[row.action].doing}
                  </Button>
                ) : client.connected ? (
                  <Button variant="outline" size="sm" className="text-destructive" aria-label={`Disconnect ${client.label}`}
                    disabled={!!error} onClick={() => setAsking(client.name)}>
                    Disconnect
                  </Button>
                ) : (
                  <>
                    {client.wsl_places?.length ? (
                      <Button variant="outline" size="sm" className="text-destructive" aria-label={`Disconnect in WSL: ${client.label}`}
                        disabled={!!error} onClick={() => setAsking(client.name)}>
                        Disconnect in WSL
                      </Button>
                    ) : null}
                    <Button variant="outline" size="sm" aria-label={`Connect ${client.label}`} onClick={() => run(client, "connect")}>
                      Connect
                    </Button>
                  </>
                )}
              </span>
              {client.error && (
                <p className="w-full text-xs text-destructive">Its state could not be read: {client.error}</p>
              )}
              {row?.state === "failed" && (
                <p role="alert" className="w-full text-xs text-destructive">
                  {VERB[row.action].failed}: {row.reason}
                </p>
              )}
              {row?.state === "unknown" && (
                <p role="alert" className="w-full text-xs text-destructive">
                  {VERB[row.action].unknown}: the dashboard lost track of the run.
                  {row.reason ? ` Its last message: ${row.reason}` : ""}
                </p>
              )}
              {row?.state === "unchanged" && (
                <p role="status" className="w-full text-xs text-muted-foreground">
                  {row.action === "connect" ? "Still not connected"
                    : client.connected ? "Still connected" : `Still connected in ${names(client.wsl_places ?? [])}`}
                  {row.reason ? `: ${row.reason}` : "."}
                </p>
              )}
            </li>
          );
        })}
      </ul>

      <AlertDialog open={disconnecting !== undefined} onOpenChange={(open) => { if (!open) setAsking(null); }}>
        {disconnecting && (
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Disconnect {disconnecting.label}?</AlertDialogTitle>
              <AlertDialogDescription>
                {achieved(disconnecting, "disconnect")
                  ? disconnecting.error
                    ? `${disconnecting.label}'s state could not be read, so nothing can be disconnected now.`
                    : `${disconnecting.label} is not connected any more.`
                  : disconnecting.connected
                    ? `${disconnecting.label} stops using Istaryo: its MCP server, hooks and instructions are removed from its settings. Memories, the runtime and this dashboard stay, and Connect brings it back.`
                    : `${disconnecting.label} stops using Istaryo in WSL. Memories, the runtime and this dashboard stay.`}
                {shared.length === 1
                  ? ` Disconnecting also removes the settings ${shared[0].label} is connected through, so it stops using Istaryo too.`
                  : shared.length > 1
                    ? ` Disconnecting also removes the settings ${shared.map((c) => c.label).join(", ")} are connected through, so they stop using Istaryo too.`
                    : ""}
                {places.length > 0 ? ` It is removed in ${names(places)}${disconnecting.connected ? " too" : ""}.` : ""}
                {defaultPlaces.length > 0 ? ` Enroll ${names(defaultPlaces)} again under WSL profiles.` : ""}
                {customPlaces.length > 0
                  ? ` To bring back ${names(customPlaces)}, run istaryo wsl setup with the same distribution, user and home options as before; the WSL profiles screen cannot do it.`
                  : ""}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              {/* A failed refresh keeps the last list, which can omit a WSL
                  profile enrolled since: confirm only a list that was read. */}
              <Button variant="destructive" disabled={checking || !!error || achieved(disconnecting, "disconnect")}
                onClick={() => { run(disconnecting, "disconnect"); setAsking(null); }}>
                {checking && <Spinner />}
                Disconnect
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </div>
  );
}
