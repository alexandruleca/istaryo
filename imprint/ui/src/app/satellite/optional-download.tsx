import { useState } from "react";
import { Button } from "@/components/ui/button";
import { hint } from "./local";

/** An optional part of the app as OptionalDownload.kt reports it: `downloading` counts the bytes there so far, null
 * while it does not download, and `kept` those of a stopped download. */
export type OptionalPart = { bytes: number; installed: boolean; downloading: number | null; kept: number; error: string | null };

export const size = (bytes: number) => bytes < 1e9 ? Math.round(bytes / 1e6) + " MB" : (bytes / 1e9).toFixed(1) + " GB";

export function DownloadError({ part }: { part: OptionalPart }) {
  return part.error && <p role="alert" className="text-sm text-destructive">{part.error}</p>;
}

/** Download, its progress and Pause, for a part that is not installed. */
export function DownloadPart({ part, act }: { part: OptionalPart; act: (action: "download" | "cancel") => void }) {
  const percent = (done: number) => Math.floor(100 * done / part.bytes);
  if (part.downloading !== null) {
    const done = percent(part.downloading);
    return <>
      <div role="progressbar" aria-label="Download" aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}
        className="h-2 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: done + "%" }} /></div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm">{part.downloading ? `${done} % of ${size(part.bytes)}` : "Waiting for Wi-Fi…"}</span>
        <Button variant="outline" className="min-h-11" onClick={() => act("cancel")}>Pause</Button>
      </div>
    </>;
  }
  return <div className="grid gap-1.5">
    <div><Button className="min-h-11" onClick={() => act("download")}>{part.kept
      ? `Go on, ${percent(part.kept)} % of ${size(part.bytes)} done` : `Download, ${size(part.bytes)}`}</Button></div>
    <p className={hint}>Over Wi-Fi only. It goes on in the background, and where it stopped after a break.</p>
  </div>;
}

/** Remove, asked once more. `what` is what it removes: "model". */
export function RemovePart({ what, part, remove }: { what: string; part: OptionalPart; remove: () => void }) {
  const [asked, setAsked] = useState(false);
  if (!asked) return <div><Button variant="outline" className="min-h-11" onClick={() => setAsked(true)}>Remove</Button></div>;
  return <div className="flex flex-wrap items-center gap-2">
    <span className="text-sm">Remove the {what} and free {size(part.bytes)}?</span>
    <Button variant="destructive" className="min-h-11" onClick={() => { remove(); setAsked(false); }}>Remove {what}</Button>
    <Button variant="outline" className="min-h-11" onClick={() => setAsked(false)}>Keep</Button>
  </div>;
}
