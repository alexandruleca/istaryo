import { useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { History, MessageSquareText, SendHorizontal, User } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Timestamp } from "@/components/timestamp";
import { LinkedText } from "@/components/linked-text";
import { Markdown } from "@/components/markdown";
import { ArtifactThumb, authorName, kindOf, ProjectDot } from "@/components/artifacts/artifact-card";
import type { ArtifactCard, ArtifactComment, ArtifactComments, ArtifactLink, ArtifactVersion } from "@/lib/api";
import { useNear } from "@/lib/use-near";
import { cn } from "@/lib/utils";
import { change, useLocal } from "../local";

// Comments, Versions and About of the open Artifact, as the desktop's
// panels.tsx and comments.tsx draw them, for the phone's local views: the
// phone reads and adds Comments, and opens any Version; resolving, keeping and
// restoring stay on the desktop. Its Public links are in sharing.tsx.

/** What `read/artifact` answers (satellite_http.py): the card, the file read, every Version and the Comments placed on
 * the Version read. */
export type Opened = ArtifactCard & {
  version: string; path: string; files: string[]; type: string; image: string | null; text: string | null;
  versions: ArtifactVersion[]; discussion: ArtifactComments;
  /** Its Public links, without their addresses. */
  links?: ArtifactLink[];
  /** The Version asked for, when this device does not have it: the latest is shown in its place. */
  absent?: string | null;
};

/** A Comment's text, as imprint/artifacts/comments.py takes it. */
const TEXT_CHARS = 2000;

/** Where a Comment is, said for the Version shown; null when it is simply here (comments.tsx). */
function whereText(comment: ArtifactComment, shown: number): string | null {
  switch (comment.where) {
    case "whole": return "On the whole Artifact";
    case "own": return null;
    case "carried": return `From v${comment.number}, its spot found again here`;
    case "elsewhere": return `On v${comment.number}; its spot is not in v${shown}`;
    case "later": return `On v${comment.number}, a later Version`;
  }
}

const visitorName = (comment: ArtifactComment) => (comment.author.kind === "visitor" ? comment.author.name : null);

/** The person, or the visitor's initials. */
export function Avatar({ comment, className }: { comment: ArtifactComment; className?: string }) {
  const name = visitorName(comment);
  return (
    <span aria-hidden className={cn("flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
      name ? "bg-violet-100 text-violet-700 dark:bg-violet-950 dark:text-violet-300" : "bg-foreground text-background", className)}>
      {name ? name.split(/\s+/).map((word) => word[0]).join("").slice(0, 2).toUpperCase() : <User className="size-4" />}
    </span>
  );
}

function Author({ comment }: { comment: ArtifactComment }) {
  const name = visitorName(comment);
  if (name === null) return <span className="font-medium text-foreground">You</span>;
  return (
    // Its parts wrap with the line's others, so the name keeps to the Version and time on a phone.
    <span className="contents">
      <Badge variant="outline" className="border-violet-500/50 text-violet-700 dark:text-violet-300">Visitor via a Public link</Badge>
      <span className="min-w-0 truncate" title="The name the visitor gave; nobody checked it">“{name}” (unverified)</span>
    </span>
  );
}

function CommentItem({ comment, label, shown, now }: { comment: ArtifactComment; label: number; shown: number; now: Date }) {
  const where = whereText(comment, shown);
  const resolved = comment.state === "resolved";
  return (
    <li aria-label={`Comment ${label}`} className={cn("flex gap-3 rounded-xl border border-border bg-card px-3 py-2.5 shadow-xs", resolved && "opacity-75")}>
      <Avatar comment={comment} />
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          {comment.pin && !resolved
            ? <span className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded-full rounded-bl-sm px-1.5 text-[11px] font-semibold text-white",
              visitorName(comment) === null ? "bg-amber-600" : "bg-violet-600")}>{label}</span>
            : <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full border border-border px-1.5 text-[11px] font-semibold">{label}</span>}
          <Author comment={comment} />
          <span className="inline-flex items-center gap-x-2 whitespace-nowrap">
            <span aria-hidden>·</span><span>v{comment.number}</span>
            <span aria-hidden>·</span><Timestamp seconds={comment.at} now={now} />
          </span>
        </div>
        {where && <p className="text-xs text-muted-foreground">{where}</p>}
        {/* A visitor's words are nobody's this device knows: an address in them stays text. */}
        <p className="text-sm break-words whitespace-pre-wrap">{visitorName(comment) === null ? <LinkedText text={comment.text} /> : comment.text}</p>
        {(resolved || comment.addressed.length > 0) && (
          <div className="flex flex-wrap gap-1">
            {resolved && comment.resolved && <Badge variant="secondary">Resolved <Timestamp seconds={comment.resolved.at} now={now} /></Badge>}
            {comment.addressed.map((item) => <Badge key={item.version} variant="outline">Addressed in v{item.number}</Badge>)}
          </div>
        )}
      </div>
    </li>
  );
}

/** The Comments on the Version shown: the counts, then each with who wrote it, on which Version and when. */
export function CommentsList({ discussion, now }: { discussion: ArtifactComments; now: Date }) {
  const { comments, open, number } = discussion;
  if (!comments.length) {
    return (
      <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
        No Comments yet. Write what should change below: the agent that made it reads them.
      </p>
    );
  }
  return (
    <section aria-label="Comments" className="space-y-3">
      <p className="text-xs text-muted-foreground">{open} open · {comments.length - open} resolved · the agent that made it reads the open ones</p>
      <ol className="space-y-2">
        {comments.map((comment, i) => <CommentItem key={comment.id} comment={comment} label={i + 1} shown={number} now={now} />)}
      </ol>
    </section>
  );
}

/** The Comment box, pinned under the Comments. A Comment is kept on the phone at once and syncs with the next exchange. */
export function CommentBox({ artifact, version, number, done, inputRef, className }: {
  artifact: string; version: string; number: number; done: () => void; inputRef?: Ref<HTMLTextAreaElement>; className?: string;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (busy || !text.trim()) return;
    setBusy(true);
    try {
      await change("artifact-comment", { id: artifact, version, text: text.trim() });
      setText("");
      done();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : String(error));
    } finally { setBusy(false); }
  };
  return (
    <form aria-label="New Comment" className={cn("flex shrink-0 items-end gap-2 border-t bg-background p-3", className)}
      onSubmit={(event) => { event.preventDefault(); void send(); }}>
      <Textarea ref={inputRef} aria-label="Comment" value={text} maxLength={TEXT_CHARS} rows={1} placeholder={`Comment on v${number}…`}
        onChange={(event) => setText(event.target.value)}
        className="max-h-32 min-h-11 min-w-0 flex-1 resize-none rounded-3xl bg-card px-4 py-2.5 text-[15px] md:text-sm" />
      <Button type="submit" size="icon" className="size-11 shrink-0 rounded-full" disabled={busy || !text.trim()}
        aria-label={busy ? "Saving the Comment" : "Add Comment"}>
        <SendHorizontal className="size-5" />
      </Button>
    </form>
  );
}

/** A Version's thumbnail once it comes near the view, read from the phone; the Kind's poster without one. */
function VersionThumb({ artifact, version }: { artifact: string; version: ArtifactVersion }) {
  const box = useRef<HTMLSpanElement>(null);
  const near = useNear(box);
  return (
    <span ref={box} className="relative aspect-[16/10] w-24 shrink-0 self-start overflow-hidden rounded-md border border-border bg-muted/40">
      {near && version.thumbnail ? <LoadedThumb artifact={artifact} version={version} />
        : <ArtifactThumb id={artifact} version={version.id} kind={version.kind} has={false} compact />}
    </span>
  );
}

function LoadedThumb({ artifact, version }: { artifact: string; version: ArtifactVersion }) {
  const { data } = useLocal<{ type: string | null; image: string | null }>("artifact-thumbnail", { id: artifact, version: version.id });
  const [failed, setFailed] = useState(false);
  if (!data?.image || !data.type || failed) return <ArtifactThumb id={artifact} version={version.id} kind={version.kind} has={false} compact />;
  return <img alt="" src={`data:${data.type};base64,${data.image}`} onError={() => setFailed(true)} className="size-full object-cover object-top" />;
}

const sizeLabel = (bytes: number) => (bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${Math.round(bytes / 102.4) / 10} KB`
  : `${Math.round(bytes / 104857.6) / 10} MB`);

/** Every Version, newest first, with its thumbnail, note and maker; any other than the one shown opens. */
export function VersionsList({ opened, now, onOpen }: { opened: Opened; now: Date; onOpen: (version: ArtifactVersion) => void }) {
  return (
    <section aria-label="Versions" className="space-y-3">
      <h3 className="text-sm font-medium">Versions <span className="font-normal text-muted-foreground">· {opened.versions.length}</span></h3>
      <ol className="space-y-2">
        {opened.versions.map((version) => {
          const shown = version.id === opened.version;
          return (
            <li key={version.id} aria-current={shown || undefined}
              className={cn("flex min-w-0 gap-3 rounded-xl border p-2.5", shown ? "border-foreground/30 bg-muted/60" : "border-border")}>
              <VersionThumb artifact={opened.id} version={version} />
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-sm font-semibold">v{version.number}</span>
                  {version.id === opened.latest && <Badge variant="secondary">Latest</Badge>}
                  {version.kept && <Badge variant="outline">Kept</Badge>}
                  {version.pruned && <Badge variant="outline">Pruned</Badge>}
                  {shown && <span className="ml-auto text-[11px] text-muted-foreground">Showing</span>}
                </div>
                <p className="line-clamp-2 text-[13px] leading-snug">{version.note || (version.pruned ? "Pruned" : "No note")}</p>
                <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                  <span>{authorName(version.by)}</span><span aria-hidden>·</span><Timestamp seconds={version.at} now={now} />
                  {version.by.device_name && <><span aria-hidden>·</span><span>{version.by.device_name}</span></>}
                  {version.task && <><span aria-hidden>·</span><span>{version.task}</span></>}
                  {!version.pruned && <><span aria-hidden>·</span><span>{version.files.length === 1 ? "1 file" : `${version.files.length} files`}, {sizeLabel(version.size)}</span></>}
                </p>
                {!shown && !version.pruned && (
                  <Button size="sm" variant="outline" className="-ml-0.5 h-11" aria-label={`Open v${version.number}`} onClick={() => onOpen(version)}>Open</Button>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** What the Artifact is, who made it and this Version's files (panels.tsx's About, without the desktop's edits). */
export function AboutList({ opened, shown, now }: { opened: Opened; shown: ArtifactVersion; now: Date }) {
  return (
    <section aria-label="About" className="space-y-4 text-sm">
      <p className="leading-relaxed text-muted-foreground">{opened.description || "No description yet."}</p>
      <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-[13px]">
        <dt className="text-muted-foreground">Kind</dt><dd>{kindOf(shown.kind).label}</dd>
        <dt className="text-muted-foreground">Project</dt>
        <dd className="flex min-w-0 items-center gap-1.5"><ProjectDot name={opened.project} /><span className="truncate">{opened.project ?? "None"}</span></dd>
        <dt className="text-muted-foreground">Tags</dt>
        <dd className="flex flex-wrap gap-1">
          {opened.tags.length ? opened.tags.map((tag) => <Badge key={tag} variant="outline">{tag}</Badge>) : <span className="text-muted-foreground">None</span>}
        </dd>
        <dt className="text-muted-foreground">Made by</dt><dd>{authorName(opened.created_by)}, <Timestamp seconds={opened.created_at} now={now} /></dd>
        <dt className="text-muted-foreground">This Version</dt>
        <dd>v{shown.number} by {authorName(shown.by)}{shown.by.device_name ? ` on ${shown.by.device_name}` : ""}, <Timestamp seconds={shown.at} now={now} />
          {shown.task && ` for ${shown.task}`}</dd>
        {!shown.pruned && <>
          <dt className="text-muted-foreground">Files</dt>
          <dd><ul className="space-y-0.5 font-mono text-xs">{shown.files.map((file) => <li key={file.path} className="break-all">{file.path}</li>)}</ul></dd>
        </>}
        <dt className="text-muted-foreground">ID</dt><dd className="font-mono text-xs">{opened.id}</dd>
      </dl>
    </section>
  );
}

/** The bottom sheet, peeking (layout C): the newest open Comment, the open count and the Version; each opens the sheet. */
export function Peek({ opened, shown, onOpen }: { opened: Opened; shown: ArtifactVersion; onOpen: (tab: "comments" | "versions") => void }) {
  const open = opened.discussion.comments.filter((c) => c.state === "open");
  const newest = [...open].sort((a, b) => b.at - a.at)[0];
  return (
    <div className="relative z-10 mx-auto w-full max-w-2xl shrink-0 rounded-t-3xl border border-b-0 border-border bg-popover text-popover-foreground shadow-[0_-12px_40px_-12px_rgb(0_0_0/0.35)]">
      <span aria-hidden className="mx-auto mt-2 block h-1 w-10 rounded-full bg-muted-foreground/30" />
      <div className="flex items-center gap-2 px-3 pt-1 pb-2">
        <button type="button" onClick={() => onOpen("comments")} aria-label={newest ? `Comments: newest from ${visitorName(newest) ?? "you"}, ${newest.text}` : "Comments"}
          className="flex min-h-11 min-w-0 flex-1 items-center gap-3 rounded-2xl px-1 text-left text-sm active:bg-muted">
          {newest ? <>
            <Avatar comment={newest} />
            <span className="min-w-0 flex-1 truncate">
              <span className="font-medium">{visitorName(newest) ?? "You"}</span> <span className="text-muted-foreground">{newest.text}</span>
            </span>
          </> : <span className="min-w-0 flex-1 truncate text-muted-foreground">No open Comments. Tap to write one.</span>}
        </button>
        <button type="button" onClick={() => onOpen("comments")} aria-label={`${open.length} open Comments`}
          className="inline-flex h-11 shrink-0 items-center gap-1 rounded-full bg-amber-500/15 px-3 text-xs font-medium text-amber-700 dark:text-amber-300">
          <MessageSquareText className="size-3.5" aria-hidden />{open.length}
        </button>
        <button type="button" onClick={() => onOpen("versions")} aria-label={`Versions: showing v${shown.number} of ${opened.versions.length}`}
          className="inline-flex h-11 shrink-0 items-center gap-1 rounded-full bg-muted px-3 text-xs font-medium">
          <History className="size-3.5" aria-hidden />v{shown.number}
        </button>
      </div>
    </div>
  );
}

/** A document Version's Markdown, rendered here: its viewer page needs markdown-it, which the phone does not ship. */
export function DocumentView({ text }: { text: string }) {
  return (
    <div className="size-full overflow-y-auto bg-background">
      <Markdown text={text} className="mx-auto max-w-3xl px-5 py-6 text-[15px] leading-relaxed [&_h1]:text-2xl [&_h1]:font-semibold [&_h2]:mt-5 [&_h2]:text-lg [&_h3]:text-base [&_table]:my-3 [&_td]:border [&_td]:px-2 [&_td]:py-1 [&_th]:border [&_th]:px-2 [&_th]:py-1" />
    </div>
  );
}

/** A code Version's source with its line numbers. */
export function CodeView({ text, path }: { text: string; path: string }) {
  const lines = text.replace(/\n$/, "").split("\n");
  return (
    <div role="region" aria-label={path} tabIndex={0} className="size-full overflow-auto bg-background">
      <table className="font-mono text-[13px] leading-relaxed">
        <tbody>
          {lines.map((line, i) => (
            <tr key={i}>
              <td aria-hidden className="sticky left-0 bg-background pr-3 pl-4 text-right align-top text-muted-foreground select-none tabular-nums">{i + 1}</td>
              <td className="pr-4 whitespace-pre">{line}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A message in the stage's place: the Version cannot be shown here. */
export function StageNote({ children }: { children: ReactNode }) {
  return <div className="flex size-full items-center justify-center p-6 text-center text-sm text-muted-foreground"><p className="max-w-md">{children}</p></div>;
}

/** Calls `onEscape` on Escape while `on`; the sheet closes so. */
export function useEscape(on: boolean, onEscape: () => void) {
  const latest = useRef(onEscape);
  useEffect(() => { latest.current = onEscape; });
  useEffect(() => {
    if (!on) return;
    const key = (event: KeyboardEvent) => { if (event.key === "Escape" && !event.defaultPrevented) latest.current(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [on]);
}
