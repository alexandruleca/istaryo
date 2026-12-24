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
import { getCommandCatalog, streamCommand, type ClientTarget } from "@/lib/api";
import { useCached } from "@/lib/use-cached";

type Action = "connect" | "disconnect";
/** What a row shows besides the client's state: a run in progress, a run
 * that failed and why, or a run that finished without the state it asked
 * for (a client that is not installed connects nothing). */
type RowRun = { action: Action; state: "running" | "failed" | "unchanged"; reason?: string };

const VERB: Record<Action, { doing: string; failed: string }> = {
  connect: { doing: "Connecting…", failed: "Could not connect" },
  disconnect: { doing: "Disconnecting…", failed: "Could not disconnect" },
};

// eslint-disable-next-line no-control-regex
const ANSI = /\u001b\[[0-9;]*m/g;

/** The line of a run's output that says why it ended as it did: the CLI's
 * failure ("[x] …"), else its last warning ("[!] …"), else its last line. */
function runReason(output: string): string {
  const lines = output.replace(ANSI, "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const line = [...lines].reverse().find((l) => l.startsWith("[x]"))
    ?? [...lines].reverse().find((l) => l.startsWith("[!]"))
    ?? lines.at(-1)
    ?? "";
  return line.replace(/^\[[x!+*-]\]\s*/, "");
}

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
  const { refresh, mutate } = catalog;
  const clients = catalog.data?.clients ?? null;
  const error = catalog.error ? catalog.error.message : "";
  const checking = catalog.loading || catalog.refreshing;
  const [runs, setRuns] = useState<Record<string, RowRun>>({});
  const [disconnecting, setDisconnecting] = useState<ClientTarget | null>(null);
  const streams = useRef(new Map<string, AbortController>());

  useEffect(() => {
    const open = streams.current;
    // Leaving the page stops following the runs, not the runs themselves.
    return () => open.forEach((stream) => stream.abort());
  }, []);

  /** The clients as they are now, for the row that just ran; null when
   * they could not be read, which the next check reports. */
  async function reload() {
    try {
      const fresh = await getCommandCatalog();
      mutate(fresh);
      return fresh.clients;
    } catch {
      void refresh();
      return null;
    }
  }

  function run(client: ClientTarget, action: Action) {
    setRuns((all) => ({ ...all, [client.name]: { action, state: "running" } }));
    let output = "";
    const settle = (next: RowRun | null) => {
      streams.current.delete(client.name);
      setRuns((all) => {
        const rest = { ...all };
        if (next) rest[client.name] = next;
        else delete rest[client.name];
        return rest;
      });
    };
    const stream = streamCommand(action, { target: client.name }, (ev) => {
      if (ev.type === "output") {
        output += String(ev.text ?? "");
      } else if (ev.type === "done") {
        if (ev.exit_code !== 0) {
          settle({ action, state: "failed", reason: runReason(output) || `It ended with exit code ${String(ev.exit_code)}.` });
          void reload();
          return;
        }
        void reload().then((found) => {
          const now = found?.find((c) => c.name === client.name);
          const wanted = action === "connect";
          settle(now && now.connected !== wanted ? { action, state: "unchanged", reason: runReason(output) } : null);
        });
      } else if (ev.type === "error") {
        settle({ action, state: "failed", reason: String(ev.error ?? "") });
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
  return (
    <div className="space-y-4" aria-busy={checking}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          {connected === 0 ? "None of them uses Istaryo yet." : `${connected} of ${clients.length} use Istaryo on this computer.`}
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
          const row = runs[client.name];
          const running = row?.state === "running";
          return (
            <li key={client.name} aria-label={client.label} aria-busy={running}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5">
              <span className="min-w-32 text-sm font-medium">{client.label}</span>
              {client.connected ? (
                <Badge variant="secondary" className="bg-success/10 text-success">Connected</Badge>
              ) : (
                <span className="text-xs text-muted-foreground">{client.wsl_places?.length ? "Not connected here" : "Not connected"}</span>
              )}
              {client.wsl_places?.length ? (
                <span className="text-xs text-muted-foreground">
                  {client.connected ? "Also in" : "Connected in"} {client.wsl_places.join(", ")}
                </span>
              ) : null}
              <span className="ml-auto">
                {running ? (
                  <Button variant="outline" size="sm" disabled>
                    <Spinner />
                    {VERB[row.action].doing}
                  </Button>
                ) : client.connected ? (
                  <Button variant="outline" size="sm" className="text-destructive" aria-label={`Disconnect ${client.label}`}
                    onClick={() => setDisconnecting(client)}>
                    Disconnect
                  </Button>
                ) : (
                  <Button variant="outline" size="sm" aria-label={`Connect ${client.label}`} onClick={() => run(client, "connect")}>
                    Connect
                  </Button>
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
              {row?.state === "unchanged" && (
                <p role="status" className="w-full text-xs text-muted-foreground">
                  {row.action === "connect" ? "Still not connected" : "Still connected"}
                  {row.reason ? `: ${row.reason}` : "."}
                </p>
              )}
            </li>
          );
        })}
      </ul>

      <AlertDialog open={disconnecting !== null} onOpenChange={(open) => { if (!open) setDisconnecting(null); }}>
        {disconnecting && (
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Disconnect {disconnecting.label}?</AlertDialogTitle>
              <AlertDialogDescription>
                {disconnecting.label} stops using Istaryo: its MCP server, hooks and instructions are removed from its
                settings. Memories, the runtime and this dashboard stay, and Connect brings it back.
                {disconnecting.wsl_places?.length
                  ? ` It is removed in ${disconnecting.wsl_places.join(", ")} too; enroll it there again under WSL profiles.`
                  : ""}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <Button variant="destructive" onClick={() => { run(disconnecting, "disconnect"); setDisconnecting(null); }}>
                Disconnect
              </Button>
            </AlertDialogFooter>
          </AlertDialogContent>
        )}
      </AlertDialog>
    </div>
  );
}
